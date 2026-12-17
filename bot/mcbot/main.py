"""Telegram command dispatch and the weekly job."""

import functools
import os
import sys
import time
from pathlib import Path

from .ops import Ops
from .rcon import rcon_command
from .telegram import Telegram
from .versions import find_upgrade, read_version

CONFIRM_WINDOW = 60
SLOW = {"/restart", "/update", "/confirm", "/backup"}

HELP = """Commands:
/status – server state and who's online
/restart – restart the server
/backup – back up the world now
/logs [n] – last n log lines (default 30)
/resetworld – archive this world and start a new one (asks to /confirm)
/update – move to the newest Minecraft version all mods support
Anything else starting with / is sent to the server as a game command,
e.g. /time set day, /tp Alice Bob, /gamemode creative Alice"""


def _command(ops, cmd, args, st, now):
    if cmd in ("/help", "/start"):
        return HELP
    if cmd == "/status":
        return ops.status()
    if cmd == "/restart":
        return ops.restart()
    if cmd == "/backup":
        path = ops.backup()
        return f"✅ Backup saved: {path.name} ({path.stat().st_size / 1e6:.1f} MB)"
    if cmd == "/logs":
        n = int(args) if args.strip().isdigit() else 30
        return ops.logs(min(n, 500))
    if cmd == "/resetworld":
        st["reset_at"] = now
        return (
            "⚠️ This archives the current world and starts a brand-new one.\n"
            f"Send /confirm within {CONFIRM_WINDOW} seconds to go ahead."
        )
    if cmd == "/confirm":
        asked = st.pop("reset_at", None)
        if asked is None or now - asked > CONFIRM_WINDOW:
            return "Nothing to confirm. Send /resetworld first."
        archived = ops.reset_world()
        return f"✅ New world is generating. Old world archived as {archived.name}."
    if cmd == "/update":
        current = read_version(st["env"])
        target = find_upgrade(current)
        if target is None:
            return f"Already on {current}; no newer version is supported by all mods yet."
        ok, msg = ops.update(target, st["env"])
        return msg
    return ops.rcon(f"{cmd[1:]} {args}".strip())


def handle(text, user_id, state, ops, now):
    """Reply text for a message, or None when the sender is not the owner."""
    if user_id != state["owner_id"]:
        return None
    text = (text or "").strip()
    if not text.startswith("/"):
        return "Send /help for the list of commands."
    cmd, _, args = text.partition(" ")
    cmd = cmd.split("@")[0].lower()
    try:
        return _command(ops, cmd, args, state, now)
    except Exception as e:  # report, never crash the bot
        return f"⚠️ {type(e).__name__}: {e}"


def weekly(ops, current, notify, find=find_upgrade):
    """Sunday job: back up, prune old backups, announce a safe upgrade."""
    try:
        ops.backup()
    except Exception as e:
        notify(f"⚠️ Weekly backup failed: {type(e).__name__}: {e}")
        return
    ops.prune_backups(30)
    try:
        target = find(current)
    except Exception:
        target = None
    if target:
        notify(
            f"🆕 Minecraft {target} is supported by all your mods (you're on {current}).\n"
            "Send /update to upgrade. Players will need to pick the new version in TLauncher."
        )


def _setup():
    root = Path(os.environ.get("MC_ROOT", "/srv/minecraft"))
    secrets = root / "secrets"
    password = (secrets / "rcon_password").read_text().strip()
    ops = Ops(root, functools.partial(rcon_command, password=password))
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
    if text.split(" ")[0].split("@")[0].lower() in SLOW:
        send(chat, "⏳ Working on it…")
    reply = handle(text, uid, state, ops, msg.get("date", time.time()))
    if reply is not None:
        send(chat, reply if reply.strip() else "(no output)")


def serve():
    root, ops, tg, owner = _setup()
    state = {"owner_id": owner, "env": root / ".env"}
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
            except Exception as e:
                print(f"error handling update: {e}", file=sys.stderr, flush=True)


def run_weekly():
    root, ops, tg, owner = _setup()
    weekly(ops, read_version(root / ".env"), lambda text: tg.send(owner, text))


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv == ["serve"]:
        serve()
    elif argv == ["weekly"]:
        run_weekly()
    else:
        print("usage: python3 -m mcbot serve|weekly", file=sys.stderr)
        sys.exit(2)
