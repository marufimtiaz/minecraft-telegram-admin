"""Telegram command dispatch and the weekly job."""

import functools
import os
import sys
import time
from pathlib import Path

from . import format as fmt
from .ops import BusyError, Ops
from .rcon import rcon_command
from .telegram import Telegram
from .versions import UpgradeCheckError, find_upgrade, read_version

CONFIRM_WINDOW = 60
SLOW = {"/restart", "/update", "/confirm", "/backup"}


def _version(st):
    return st.get("version", read_version)(st["env"])


def _command(ops, cmd, args, st, now):
    if cmd in ("/help", "/start"):
        return fmt.help_msg()
    if cmd == "/status":
        return fmt.status_msg(ops.status(), _version(st))
    if cmd == "/restart":
        return fmt.restart_msg(ops.restart())
    if cmd == "/backup":
        path = ops.backup()
        return fmt.backup_msg(path, len(ops.backups()))
    if cmd == "/logs":
        n = min(int(args), 500) if args.strip().isdigit() else 30
        return fmt.logs_msg(n, ops.logs(n))
    if cmd == "/resetworld":
        st["reset_at"] = now
        return fmt.reset_prompt_msg(CONFIRM_WINDOW)
    if cmd == "/confirm":
        asked = st.pop("reset_at", None)
        if asked is None or now - asked > CONFIRM_WINDOW:
            return fmt.nothing_to_confirm_msg()
        return fmt.reset_done_msg(ops.reset_world())
    if cmd == "/update":
        current = _version(st)
        try:
            target = st.get("find", find_upgrade)(current)
        except UpgradeCheckError as err:
            return fmt.check_failed_msg(err)
        if target is None:
            return fmt.up_to_date_msg(current)
        return fmt.update_msg(ops.update(target, st["env"]))
    command = f"{cmd[1:]} {args}".strip()
    return fmt.game_msg(command, ops.rcon(command))


def parse_command(text, bot_username):
    """('/cmd', 'args'), or None when the command is addressed to another bot."""
    cmd, _, args = text.strip().partition(" ")
    name, _, addressee = cmd.partition("@")
    if addressee and addressee.lower() != (bot_username or "").lower():
        return None
    return name.lower(), args


def handle(text, user_id, state, ops, now):
    """The reply Msg for a message, or None when it must be ignored."""
    if user_id != state["owner_id"]:
        return None
    text = (text or "").strip()
    if not text.startswith("/"):
        return fmt.hint_msg()
    parsed = parse_command(text, state.get("bot_username"))
    if parsed is None:
        return None
    cmd, args = parsed
    try:
        return _command(ops, cmd, args, state, now)
    except BusyError:
        return fmt.busy_msg()
    except Exception as exc:  # report, never crash the bot
        return fmt.error_msg(exc)


def weekly(ops, current, notify, find=find_upgrade):
    """Sunday job: if the world changed, back up, prune, copy off-site;
    then announce a safe upgrade."""
    if ops.needs_backup():
        try:
            ops.backup()
        except Exception as exc:
            notify(fmt.weekly_failed_msg(exc))
            return
        ops.prune_backups(30)
        ok, out = ops.offsite_sync()
        if ok is False:
            notify(fmt.offsite_failed_msg(out))
    try:
        target = find(current)
    except Exception:
        target = None
    if target:
        notify(fmt.weekly_upgrade_msg(current, target))


def _setup(wait_for_lock=False):
    root = Path(os.environ.get("MC_ROOT", "/srv/minecraft"))
    secrets = root / "secrets"
    password = (secrets / "rcon_password").read_text().strip()
    ops = Ops(root, functools.partial(rcon_command, password=password), wait_for_lock=wait_for_lock)
    tg = Telegram((secrets / "telegram_token").read_text().strip())
    owner = int((secrets / "owner_id").read_text().strip())
    return root, ops, tg, owner


def process_update(upd, state, ops, send, save_offset):
    """Handle one Telegram update. The offset is saved first, so a crash
    mid-command never replays it; timing uses the message's send time."""
    save_offset(upd["update_id"] + 1)
    msg = upd.get("message") or {}
    uid = (msg.get("from") or {}).get("id")
    if uid != state["owner_id"]:
        return
    chat = (msg.get("chat") or {}).get("id")
    text = msg.get("text", "")
    parsed = parse_command(text, state.get("bot_username")) if text.startswith("/") else None
    if parsed and parsed[0] in SLOW:
        send(chat, fmt.working_msg(parsed[0]))
    reply = handle(text, uid, state, ops, msg.get("date", time.time()))
    if reply is not None:
        send(chat, reply)


def serve():
    root, ops, tg, owner = _setup()
    state = {"owner_id": owner, "env": root / ".env"}
    try:
        state["bot_username"] = tg.username()
        tg.set_commands(fmt.MENU)
    except Exception as exc:
        print(f"startup: couldn't reach Telegram: {exc}", file=sys.stderr, flush=True)
    offset_file = root / "bot" / "offset"
    try:
        offset = int(offset_file.read_text())
    except (OSError, ValueError):
        offset = 0

    def save_offset(value):
        nonlocal offset
        offset = value
        offset_file.write_text(str(value))

    while True:
        for upd in tg.get_updates(offset):
            try:
                process_update(upd, state, ops, tg.send, save_offset)
            except Exception as exc:
                print(f"error handling update: {exc}", file=sys.stderr, flush=True)


def run_weekly():
    root, ops, tg, owner = _setup(wait_for_lock=True)
    weekly(ops, read_version(root / ".env"), lambda msg: tg.send(owner, msg))


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv == ["serve"]:
        serve()
    elif argv == ["weekly"]:
        run_weekly()
    else:
        print("usage: python3 -m mcbot serve|weekly", file=sys.stderr)
        sys.exit(2)
