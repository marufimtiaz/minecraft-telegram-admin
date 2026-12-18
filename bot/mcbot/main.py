"""Telegram command dispatch, button presses, the background monitor and the weekly job."""

import functools
import json
import os
import re
import sys
import threading
import time
from pathlib import Path

from . import format as fmt
from .ops import BusyError, Ops
from .rcon import Rcon
from .telegram import Telegram
from .versions import (DEFAULT_MODS, UpgradeCheckError, find_upgrade, mod_pins, parse_mods, read_env, read_version,
                       write_env)

CONFIRM_WINDOW = 60
SLOW = {"/update", "/confirm", "/backup"}
SLOW_BUTTONS = {"rw:ok": "/confirm", "rs!": "/restore", "ws!": "/switch", "act:restart": "/restart",
                "rt!": "/restart", "up!": "/upgrade"}
VERSION_RE = re.compile(r"[0-9][0-9A-Za-z.\-]{0,31}")
# where Cancel / Expired lead back to, by confirm action
BACK = {"rs!": "bl", "bd!": "bl", "ws!": "wl", "wd!": "wl", "rp!": "pl"}
MONITOR_INTERVAL = 30   # seconds between checks
DOWN_AFTER = 3          # consecutive bad checks before alerting (~90 s)


def _version(st):
    return st.get("version", read_version)(st["env"])


def notify_enabled(st):
    try:
        return st["notify_file"].read_text().strip() != "off"
    except (KeyError, OSError):
        return True


# ---- typed commands --------------------------------------------------------------

def _command(ops, cmd, args, st, now):
    if cmd == "/start":
        return fmt.home_msg(st)
    if cmd == "/help":
        return fmt.help_msg(st)
    if cmd == "/status":
        return fmt.status_msg(ops.status(), _version(st), ops.load())
    if cmd == "/players":
        return fmt.players_msg(ops.players())
    if cmd == "/panel":
        return fmt.panel_msg(st.get("panel_url"))
    if cmd == "/restart":
        return fmt.restart_prompt_msg()
    if cmd == "/backup":
        path = ops.backup()
        return fmt.backup_msg(path, len(ops.backups()))
    if cmd == "/backups":
        return fmt.backups_msg(ops.backups())
    if cmd == "/restore":
        name = args.strip()
        if not name:
            return fmt.backups_msg(ops.backups())
        return fmt.restore_prompt_msg(name)
    if cmd == "/worlds":
        return fmt.worlds_msg(ops.live_world_mb(), ops.worlds())
    if cmd == "/resetpass":
        if not args.strip():
            return fmt.players_msg(ops.players())
        return fmt.resetpass_prompt_msg(args.strip())
    if cmd == "/notify":
        choice = args.strip().lower()
        if choice in ("on", "off"):
            st["notify_file"].write_text(choice)
        return fmt.notify_msg(notify_enabled(st))
    if cmd == "/logs":
        n = min(int(args), 1000) if args.strip().isdigit() else 30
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
        return fmt.update_prompt_msg(current, target)
    command = f"{cmd[1:]} {args}".strip()
    return fmt.game_msg(command, ops.rcon(command))


def parse_command(text, bot_username):
    """('/cmd', 'args'), or None when the command is addressed to another bot."""
    cmd, _, args = text.strip().partition(" ")
    name, _, addressee = cmd.partition("@")
    if addressee and addressee.lower() != (bot_username or "").lower():
        return None
    return name.lower(), args


def _guard(fn):
    try:
        return fn()
    except BusyError:
        return fmt.busy_msg()
    except ValueError as exc:
        return fmt.Msg(f"⚠️ {fmt.e(exc)}")
    except Exception as exc:  # report, never crash the bot
        return fmt.error_msg(exc)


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
    return _guard(lambda: _command(ops, cmd, args, state, now))


# ---- button presses -------------------------------------------------------------

def _callback(data, st, ops, now, sent_at):
    action, _, arg = data.partition(":")
    confirmed = action in ("rw", "rs!", "rp!", "ws!", "wd!", "bd!", "rt!", "up!")
    if confirmed and now - sent_at > CONFIRM_WINDOW:
        return fmt.expired_msg(BACK.get(action, "home"))
    if data in ("x", "home"):
        return fmt.home_msg(st, "Cancelled." if data == "x" else None)
    if data == "hp":
        return fmt.help_msg(st)
    if action == "lg":
        n = int(arg) if arg in {str(k) for k in fmt.LOG_SIZES} else 30
        return fmt.logs_msg(n, ops.logs(n))
    if action == "nt" and arg in ("on", "off"):
        st["notify_file"].write_text(arg)
        return fmt.notify_msg(notify_enabled(st))
    if data == "rt!":
        return fmt.restart_msg(ops.restart())
    if action in ("up", "up!"):
        if not VERSION_RE.fullmatch(arg):
            return fmt.Msg("⚠️ That isn't a Minecraft version.")
        if action == "up":
            return fmt.update_prompt_msg(_version(st), arg)
        if "pins" not in st:
            return fmt.update_msg(ops.update(arg, st["env"]))
        try:  # pin the exact mod builds for the new version, so later restarts don't swap them
            pins = st["pins"](arg)
        except UpgradeCheckError as e:
            return fmt.Msg(f"⚠️ Couldn't look up the mods for Minecraft {arg}, so nothing changed.\n<code>{fmt.e(e)}</code>")
        if pins is None:
            return fmt.Msg(f"⚠️ Not every mod has a build for Minecraft {arg} yet, so nothing changed.")
        return fmt.update_msg(ops.update(arg, st["env"], pins))
    if data == "st":
        return fmt.status_msg(ops.status(), _version(st), ops.load())
    if data == "pl":
        return fmt.players_msg(ops.players())
    if data == "rw:ok":
        return fmt.reset_done_msg(ops.reset_world())
    if action == "kick":
        ops.kick(arg)
        return fmt.kicked_msg(arg)
    if action == "rp":
        return fmt.resetpass_prompt_msg(arg)
    if action == "rp!":
        ops.reset_password(arg)
        return fmt.resetpass_done_msg(arg)
    if data == "bl":
        return fmt.backups_msg(ops.backups())
    if action == "b":
        path = next((p for p in ops.backups() if p.name == arg), None)
        if path is None:
            raise ValueError(f"no backup called {arg!r}")
        return fmt.backup_page_msg(path)
    if action == "bd":
        return fmt.delete_backup_prompt_msg(arg)
    if action == "bd!":
        ops.delete_backup(arg)
        return fmt.backup_deleted_msg(arg)
    if data == "wl":
        return fmt.worlds_msg(ops.live_world_mb(), ops.worlds())
    if action == "w":
        return fmt.world_page_msg(ops.world_info(arg))
    if action == "ws":
        return fmt.switch_prompt_msg(arg)
    if action == "ws!":
        return fmt.switched_msg(ops.switch_world(arg))
    if action == "wd":
        return fmt.delete_world_prompt_msg(arg)
    if action == "wd!":
        ops.delete_world(arg)
        return fmt.world_deleted_msg(arg)
    if action == "rs":
        return fmt.restore_prompt_msg(arg)
    if action == "rs!":
        return fmt.restore_done_msg(ops.restore_backup(arg))
    if data == "act:restart":
        return fmt.restart_msg(ops.restart())
    if data == "act:logs":
        return fmt.logs_msg(30, ops.logs(30))
    return fmt.Msg("⚠️ Unknown button.")


def handle_callback(data, user_id, state, ops, now, sent_at):
    """The Msg that replaces the pressed message, or None for strangers."""
    if user_id != state["owner_id"]:
        return None
    return _guard(lambda: _callback(data or "", state, ops, now, sent_at))


# ---- background monitor -----------------------------------------------------------

def monitor_tick(ops, mon, notify, now, events_on, notify_events=None):
    """One check: alert after DOWN_AFTER bad checks, say when it's back,
    and (if enabled) ping joins/leaves. Planned operations are never alerts."""
    since = mon.get("since", now)
    mon["since"] = now
    if ops.is_busy():
        mon["bad"] = 0
        return
    state, health = ops.health()
    bad = state != "running" or health == "unhealthy"
    if bad:
        mon["bad"] = mon.get("bad", 0) + 1
        if mon["bad"] >= DOWN_AFTER and not mon.get("alerted"):
            mon["alerted"] = True
            notify(fmt.down_alert_msg(state, health))
        return
    mon["bad"] = 0
    if mon.get("alerted"):
        mon["alerted"] = False
        notify(fmt.recovered_msg())
    if events_on:
        events = ops.player_events(since)
        if events:
            (notify_events or notify)(fmt.events_msg(events))


def _monitor_loop(ops, state, notify, notify_events, sample=None):
    mon = {}
    while True:
        try:
            monitor_tick(ops, mon, notify, time.time(), notify_enabled(state), notify_events)
        except Exception as exc:
            print(f"monitor: {exc}", file=sys.stderr, flush=True)
        if sample:
            try:
                sample(time.time())
            except Exception as exc:
                print(f"history: {exc}", file=sys.stderr, flush=True)
        time.sleep(MONITOR_INTERVAL)


# ---- weekly ---------------------------------------------------------------------

def weekly(ops, current, notify, find=find_upgrade):
    """Sunday job: if the world changed, back up and prune; then announce a safe upgrade."""
    if ops.needs_backup():
        try:
            ops.backup()
        except Exception as exc:
            notify(fmt.weekly_failed_msg(exc))
            return
        ops.prune_backups(30)
    try:
        target = find(current)
    except Exception:
        target = None
    if target:
        notify(fmt.weekly_upgrade_msg(current, target))


# ---- wiring ---------------------------------------------------------------------

def _setup(wait_for_lock=False):
    root = Path(os.environ.get("MC_ROOT", "/srv/minecraft"))
    secrets = root / "secrets"
    password = (secrets / "rcon_password").read_text().strip()
    ops = Ops(root, Rcon(password), wait_for_lock=wait_for_lock)
    tg = Telegram((secrets / "telegram_token").read_text().strip())
    owner = int((secrets / "owner_id").read_text().strip())
    return root, ops, tg, owner


def _settings(root):
    """What .env says about this server (see deploy/env.example), as bot state."""
    env = read_env(root / ".env")
    domain = env.get("PANEL_DOMAIN")
    return {
        "name": env.get("SERVER_NAME") or None,
        "address": env.get("SERVER_ADDRESS") or None,
        "panel_url": f"https://{domain}/" if domain else None,
        "find": functools.partial(find_upgrade, mods=parse_mods(env.get("MODS") or DEFAULT_MODS)),
        "pins": functools.partial(mod_pins, mods=parse_mods(env.get("MODS") or DEFAULT_MODS)),
    }


class Progress:
    """Live "what's happening now" display for a slow action.

    `show(msg)` is called on every step and every `interval` seconds (so the
    elapsed time ticks and a 30-second draft never lapses). If the very first
    show fails, `fallback()` runs once and the display stays quiet after that.
    """

    def __init__(self, show, title, fallback=None, interval=4, clock=time.monotonic):
        self.show, self.title, self.fallback = show, title, fallback
        self.interval, self.clock = interval, clock
        self.step_text = None
        self.started = clock()
        self.dead = False
        self._last = None
        self._stop = threading.Event()
        self._lock = threading.Lock()

    def step(self, text):
        self.step_text = text
        self.refresh()

    def refresh(self):
        with self._lock:
            if self.dead:
                return
            msg = fmt.progress_msg(self.title, self.step_text, self.clock() - self.started)
            if msg == self._last:  # Telegram rejects an edit that changes nothing
                return
            self._last = msg
            try:
                self.show(msg)
            except Exception:
                self.dead = True
                if self.fallback:
                    self.fallback()

    def _tick(self):
        while not self._stop.wait(self.interval):
            self.refresh()

    def __enter__(self):
        self.refresh()
        threading.Thread(target=self._tick, daemon=True).start()
        return self

    def __exit__(self, *exc):
        self._stop.set()
        with self._lock:
            self.dead = True


def _with_progress(ops, progress, work):
    with progress:
        ops.on_step = progress.step
        try:
            return work()
        finally:
            ops.on_step = None


TOPICS = {"alerts": ("🚨 Alerts", 16478047), "events": ("👋 Joins & leaves", 9367192)}


def ensure_topics(create, path):
    """Topic ids for alerts and join/leave pings, created on first run and kept
    in `path`. Returns what exists; {} if topics are unavailable."""
    try:
        topics = json.loads(path.read_text())
    except (OSError, ValueError):
        topics = {}
    for key, (name, color) in TOPICS.items():
        if key not in topics:
            try:
                topics[key] = create(name, color)
            except Exception as exc:
                print(f"topics: couldn't create {name}: {exc}", file=sys.stderr, flush=True)
                break
    try:
        path.write_text(json.dumps(topics))
    except OSError:
        pass
    return topics


def process_update(upd, state, ops, send, save_offset, edit=None, answer=None, draft=None):
    """Handle one Telegram update. The offset is saved first, so a crash
    mid-command never replays it; timing uses the message's send time."""
    save_offset(upd["update_id"] + 1)
    cq = upd.get("callback_query")
    if cq:
        if (cq.get("from") or {}).get("id") != state["owner_id"]:
            return
        msg = cq.get("message") or {}
        chat, mid, data = (msg.get("chat") or {}).get("id"), msg.get("message_id"), cq.get("data", "")
        slow = SLOW_BUTTONS.get(data) or SLOW_BUTTONS.get(data.partition(":")[0])
        if answer:
            answer(cq["id"])
        def run():
            return handle_callback(data, cq["from"]["id"], state, ops, time.time(),
                                   msg.get("date", time.time()))
        if slow and edit:
            reply = _with_progress(ops, Progress(lambda m: edit(chat, mid, m),
                                                 fmt.working_title(slow), interval=5), run)
        else:
            reply = run()
        if reply is not None:
            (edit(chat, mid, reply) if edit else send(chat, reply))
        return
    msg = upd.get("message") or {}
    uid = (msg.get("from") or {}).get("id")
    if uid != state["owner_id"]:
        return
    chat = (msg.get("chat") or {}).get("id")
    text = msg.get("text", "")
    thread = msg.get("message_thread_id")
    if thread:  # answer in the topic the command was typed in
        send = functools.partial(send, thread=thread)
        draft = draft and functools.partial(draft, thread=thread)
    parsed = parse_command(text, state.get("bot_username")) if text.startswith("/") else None
    def run():
        return handle(text, uid, state, ops, msg.get("date", time.time()))
    if parsed and parsed[0] in SLOW:
        if draft:
            fallback = functools.partial(send, chat, fmt.working_msg(parsed[0]))
            reply = _with_progress(ops, Progress(lambda m: draft(chat, m),
                                                 fmt.working_title(parsed[0]), fallback), run)
        else:
            send(chat, fmt.working_msg(parsed[0]))
            reply = run()
    else:
        reply = run()
    if reply is not None:
        send(chat, reply)


PANEL_ADDR = ("172.17.0.1", 8095)  # docker0: reachable by the Caddy container, not the internet


def _start_panel(ops, state, tg, owner):
    """Start the Mini App backend if PANEL_DOMAIN is set. Returns the chart sampler, or None."""
    url = state.get("panel_url")
    if not url:
        return None
    from . import web  # imported here: web imports this module
    history = web.History()
    try:
        web.serve(web.Panel(ops, state, tg.token, owner, history), *PANEL_ADDR)
    except OSError as exc:
        print(f"panel: couldn't listen on {PANEL_ADDR}: {exc}", file=sys.stderr, flush=True)
        state["panel_url"] = None
        return None
    try:
        tg.set_menu_button(owner, "Panel", url)
    except Exception as exc:
        print(f"panel: couldn't set the menu button: {exc}", file=sys.stderr, flush=True)
    return lambda now: history.sample(ops, now)


def serve():
    root, ops, tg, owner = _setup()
    state = {"owner_id": owner, "env": root / ".env", "notify_file": root / "bot" / "notify",
             **_settings(root)}
    try:
        state["bot_username"] = tg.username()
        tg.set_commands(fmt.MENU)
    except Exception as exc:
        print(f"startup: couldn't reach Telegram: {exc}", file=sys.stderr, flush=True)
    topics = ensure_topics(lambda name, color: tg.create_topic(owner, name, color),
                           root / "bot" / "topics.json")
    sample = _start_panel(ops, state, tg, owner)
    threading.Thread(target=_monitor_loop,
                     args=(ops, state,
                           lambda m: tg.send(owner, m, thread=topics.get("alerts")),
                           lambda m: tg.send(owner, m, thread=topics.get("events")),
                           sample),
                     daemon=True).start()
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
                process_update(upd, state, ops, tg.send, save_offset, tg.edit, tg.answer, tg.draft)
            except Exception as exc:
                print(f"error handling update: {exc}", file=sys.stderr, flush=True)


def run_weekly():
    root, ops, tg, owner = _setup(wait_for_lock=True)
    topics = ensure_topics(lambda name, color: tg.create_topic(owner, name, color),
                           root / "bot" / "topics.json")
    weekly(ops, read_version(root / ".env"),
           lambda msg: tg.send(owner, msg, thread=topics.get("alerts")),
           find=_settings(root)["find"])


def run_pin():
    """Pin the newest build of every mod for the current version (MOD_PINS in .env).
    Takes effect the next time the server starts."""
    root = Path(os.environ.get("MC_ROOT", "/srv/minecraft"))
    env = root / ".env"
    version = read_version(env)
    pins = _settings(root)["pins"](version)
    if pins is None:
        sys.exit(f"Not every mod has a build for Minecraft {version}; nothing changed.")
    write_env(env, "MOD_PINS", pins)
    print(f"MOD_PINS={pins}")


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv == ["serve"]:
        serve()
    elif argv == ["weekly"]:
        run_weekly()
    elif argv == ["pin"]:
        run_pin()
    else:
        print("usage: python3 -m mcbot serve|weekly|pin", file=sys.stderr)
        sys.exit(2)
