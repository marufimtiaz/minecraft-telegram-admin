"""How every bot message looks. Telegram HTML: <b>, <i>, <code>, <pre>."""

import re
import time
from html import escape

from .telegram import Msg, details

DEFAULT_NAME = "Minecraft server"

# (command, menu description) — also fills Telegram's "/" menu.
MENU = [
    ("status", "Server state, load and who's online"),
    ("panel", "Open the control panel"),
    ("players", "Who's online, with kick / password reset"),
    ("logs", "Recent server log lines"),
    ("backup", "Back up the world now"),
    ("backups", "List backups and restore one"),
    ("restart", "Restart the server"),
    ("update", "Move to the newest supported Minecraft"),
    ("resetworld", "Archive this world, start a new one"),
    ("worlds", "Archived worlds: switch or delete"),
    ("resetpass", "Reset a player's password"),
    ("notify", "Join/leave pings on or off"),
    ("help", "All commands"),
]


def e(text):
    return escape(str(text), quote=False)


# Button colours: red for anything destructive, green for the main action,
# blue for navigation. Cancel stays plain.
def red(label, data):
    return (label, data, "danger")


def green(label, data):
    return (label, data, "success")


def blue(label, data):
    return (label, data, "primary")


def rbutton(label, data, style=None):
    """A button inside a rich message (e.g. in a table row)."""
    st = f' style="{style}"' if style else ""
    return f'<tg-button type="callback_data"{st} data="{e(data)}">{e(label)}</tg-button>'


def table(head, rows):
    """Rich-message table; cells are already-formatted HTML."""
    th = "".join(f"<th>{h}</th>" for h in head)
    body = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows)
    return f"<table bordered striped compact><tr>{th}</tr>{body}</table>"


def stamp_unix(name):
    """Unix time from a world-YYYY-MM-DD-HHMM name (server local time), or None."""
    m = re.search(r"(\d{4}-\d{2}-\d{2})-(\d{2})(\d{2})", name)
    if not m:
        return None
    try:
        return time.mktime(time.strptime(f"{m.group(1)} {m.group(2)}:{m.group(3)}", "%Y-%m-%d %H:%M"))
    except ValueError:
        return None


def when(unix, fmt="dt"):
    """A time Telegram shows in the reader's own timezone; server time is the fallback."""
    fallback = time.strftime("%Y-%m-%d %H:%M", time.localtime(unix))
    return f'<tg-time unix="{int(unix)}" format="{fmt}">{fallback}</tg-time>'


def age(unix, now=None):
    """'3 h ago', 'yesterday', '5 days ago': the same in any timezone."""
    s = max(0, (time.time() if now is None else now) - unix)
    if s < 60:
        return "just now"
    if s < 3600:
        return f"{int(s // 60)} min ago"
    if s < 86400:
        return f"{int(s // 3600)} h ago"
    if s < 2 * 86400:
        return "yesterday"
    return f"{int(s // 86400)} days ago"


def ago(unix):
    """For rich messages, which don't convert times yet: the age, marked as a
    relative time so Telegram renders the same thing once it does."""
    return f'<tg-time unix="{int(unix)}" format="r">{age(unix)}</tg-time>'


def code(text):
    return f"<code>{e(text)}</code>"


def mb(path):
    try:
        return f"{path.stat().st_size / 1e6:.1f} MB"
    except OSError:
        return "?"


# ---- general -----------------------------------------------------------------

HOME = ("🏠 Home", "home", "primary")


def _title(st):
    """Bold server name, plus the address players connect to when it's configured."""
    address = st.get("address")
    return f"🎮 <b>{e(st.get('name') or DEFAULT_NAME)}</b>\n" + (f"Server {code(address)}\n" if address else "")


def home_msg(st, note=None):
    rows = [[("📊 Status", "st"), ("👥 Players", "pl")],
            [("💾 Backups", "bl"), ("🌍 Worlds", "wl")],
            [("📜 Logs", "lg:30"), ("❓ Commands", "hp")]]
    if st.get("panel_url"):
        rows.append([("🧭 Open panel", {"web_app": {"url": st["panel_url"]}}, "primary")])
    head = f"<i>{e(note)}</i>\n\n" if note else ""
    return Msg(head + _title(st) + "<i>Pick a screen, or type a command.</i>", buttons=rows)


def help_msg(st):
    return Msg(
        _title(st) +
        "\n"
        "<b>Server</b>\n"
        "/panel — the control panel: live charts, backups, worlds, logs\n"
        "/status — state, load and who's online\n"
        "/logs <i>[n]</i> — last n log lines (default 30)\n"
        "/restart — restart the server (asks first)\n"
        "/notify <i>on|off</i> — join/leave pings\n"
        "\n"
        "<b>Players</b>\n"
        "/players — who's online, with kick and password-reset buttons\n"
        "/resetpass <i>name</i> — clear a forgotten password\n"
        "\n"
        "<b>World</b>\n"
        "/backup — back up the world now\n"
        "/backups — list backups; restore or delete one\n"
        "/resetworld — archive this world, start a new one\n"
        "/worlds — archived worlds; switch to or delete one\n"
        "\n"
        "<b>Version</b>\n"
        "/update — check for a newer Minecraft; asks before updating\n"
        "\n"
        "<b>Game commands</b>\n"
        "Anything else starting with / goes to the server console:\n"
        f"{code('/time set day')}  {code('/weather clear')}\n"
        f"{code('/tp Alice Bob')}  {code('/gamemode creative Alice')}",
        buttons=[[HOME]],
    )


def hint_msg():
    return Msg("Send /help to see what I can do.")


def working_title(cmd):
    return {
        "/restart": "Restarting the server…",
        "/backup": "Backing up the world…",
        "/update": "Checking for a new version…",
        "/confirm": "Archiving the world and starting a new one…",
        "/restore": "Restoring the backup and restarting…",
        "/upgrade": "Updating Minecraft…",
        "/switch": "Switching worlds and restarting…",
    }.get(cmd, "Working on it…")


def working_msg(cmd):
    return Msg(f"⏳ <i>{e(working_title(cmd))}</i>")


def progress_msg(title, step, elapsed):
    m, s = divmod(int(elapsed), 60)
    line = f"\n{e(step)}…" if step else ""
    return Msg(f"⏳ <b>{e(title)}</b>{line}\n<i>{m}:{s:02d} elapsed</i>")


def error_msg(exc):
    return Msg(f"⚠️ <b>Something went wrong</b>\n{code(f'{type(exc).__name__}: {exc}')}")


def busy_msg():
    return Msg(
        "⏳ <b>Busy</b>\n"
        "Another backup, restart, reset or update is running. Try again in a minute."
    )


# ---- status / logs -----------------------------------------------------------

def status_msg(st, version, load=None):
    if st["state"] == "running":
        head = "🟢 <b>Server online</b>"
    elif st["state"] == "unknown":
        return Msg("⚠️ <b>Couldn't read the server state</b>", pre=st["error"] or "")
    else:
        head = "🔴 <b>Server offline</b>"
    lines = [head, f"Version {code(version or '?')}"]
    if st["detail"]:
        lines.append(f"<i>{e(st['detail'])}</i>")
    p = st.get("players")
    if st["state"] == "running":
        if p is None:
            lines.append("\nPlayers: <i>unavailable (server still starting?)</i>")
        elif p["online"] == 0:
            lines.append(f"\n👥 <b>0/{p['max']}</b> online")
        else:
            names = ", ".join(e(n) for n in p["names"])
            lines.append(f"\n👥 <b>{p['online']}/{p['max']}</b> online\n{names}")
    if load:
        lines.append(
            f"\n<b>Load</b>\n"
            f"CPU {e(load['cpu'])} · RAM {e(load['mem'])}\n"
            f"World {load['world_mb']:.1f} MB · Disk {load['disk_free_gb']:.0f} GB free"
        )
    rows = [["Version", code(version or "?")]]
    if st["detail"]:
        rows.append(["State", f"<i>{e(st['detail'])}</i>"])
    if st["state"] == "running":
        if p is None:
            rows.append(["Players", "<i>unavailable (still starting?)</i>"])
        else:
            names = ", ".join(e(n) for n in p["names"])
            rows.append(["Players", f"<b>{p['online']}/{p['max']}</b>" + (f" · {names}" if names else "")])
    if load:
        rows += [["CPU", e(load["cpu"])], ["RAM", e(load["mem"])],
                 ["World", f"{load['world_mb']:.1f} MB"],
                 ["Disk", f"{load['disk_free_gb']:.0f} GB free"]]
    rich = f"<h3>{head}</h3>" + table(["", ""], rows)
    return Msg("\n".join(lines), buttons=[[blue("🔄 Refresh", "st"), ("👥 Players", "pl")], [HOME]],
               rich=rich)


LOG_SIZES = (30, 100, 300)


def logs_msg(n, text):
    rows = [[blue("🔄 Refresh", f"lg:{n}"), HOME],
            [(f"{k} lines", f"lg:{k}") for k in LOG_SIZES if k != n]]
    return Msg(f"📜 <b>Last {n} log lines</b>", pre=text, buttons=rows,
               rich=f"<h3>📜 Last {n} log lines</h3>" + details(text, "Server log", open_=True))


def game_msg(command, output):
    return Msg(f"🎮 {code('/' + command)}", pre=output or "")


# ---- actions -----------------------------------------------------------------

AFTER_RESTART = [[("📊 Status", "st"), ("📜 Logs", "lg:30")]]


def restart_prompt_msg():
    return Msg("🔄 <b>Restart the server?</b>\nPlayers are disconnected for about a minute.\n"
               "\n<i>Confirm within 60 s.</i>",
               buttons=[[green("🔄 Yes, restart", "rt!"), ("Cancel", "x")]])


def restart_msg(res):
    if res["ok"]:
        return Msg(f"✅ <b>Server restarted</b>\nReady in {res['seconds']} s.", buttons=AFTER_RESTART)
    if res["error"]:
        return Msg("❌ <b>Restart failed</b>", pre=res["error"], buttons=AFTER_RESTART)
    return Msg("❌ <b>Server didn't finish starting within 5 minutes</b>\nLast log lines:",
               pre=res["logs"] or "", buttons=AFTER_RESTART)


def backup_msg(path, count):
    return Msg(
        "💾 <b>Backup saved</b>\n"
        f"{code(path.name)} · {mb(path)}\n"
        f"<i>{count} backup{'s' if count != 1 else ''} kept (30 days)</i>"
    )


def reset_prompt_msg(window):
    return Msg(
        "⚠️ <b>Reset the world?</b>\n"
        "The current world is archived (not deleted) and a brand-new one generates. "
        "Players keep their passwords.\n"
        "\n"
        f"<i>Tap below or send /confirm within {window} s.</i>",
        buttons=[[red("🌱 Yes, new world", "rw:ok"), ("Cancel", "x")]],
    )


def nothing_to_confirm_msg():
    return Msg("Nothing to confirm. Send /resetworld first.")


def reset_done_msg(archived):
    return Msg(
        "🌱 <b>New world generating</b>\n"
        f"Old world archived as {code(archived.name)}\n"
        "<i>Players can join again in a few seconds. Switch back any time from Worlds.</i>",
        buttons=[[blue("🌍 Worlds", "wl"), ("📊 Status", "st")]],
    )


# ---- versions ----------------------------------------------------------------

def up_to_date_msg(version):
    return Msg(
        f"✅ <b>Up to date</b>\nOn {code(version)}. No newer Minecraft release is "
        "supported by all your mods yet."
    )


def update_prompt_msg(current, target):
    return Msg(
        f"🆕 <b>Minecraft {e(target)} is available</b>\n"
        f"You're on {code(current)}, and every mod supports {e(target)}.\n"
        "A backup is taken first. If the server doesn't start, it rolls back on its own.\n"
        "\n<i>Confirm within 60 s.</i>",
        buttons=[[green(f"⬆️ Update to {target}", f"up!:{target}"), ("Cancel", "x")]],
    )


def check_failed_msg(err):
    return Msg("⚠️ <b>Couldn't check for updates</b>\nMojang or Modrinth didn't answer.",
               pre=str(err))


def update_msg(res):
    msg = _update_msg(res)
    return msg._replace(buttons=AFTER_RESTART)


def _update_msg(res):
    old, new = res["old"], res["target"]
    b = code(res["backup"].name) if res["backup"] else None
    outcome = res["outcome"]
    if outcome == "updated":
        return Msg(
            f"⬆️ <b>Updated {e(old)} → {e(new)}</b>\n"
            f"Backup from before: {b}\n"
            f"\nTell players to pick <b>{e(new)}</b> in their launcher."
        )
    if outcome == "no_version":
        return Msg("⚠️ <b>Can't update</b>\n.env has no <code>VERSION=</code> line, "
                   "so there'd be nothing to roll back to. Nothing was changed.")
    if outcome == "stop_failed":
        return Msg(
            f"❌ <b>{e(new)} didn't start, and the rollback couldn't stop the server</b>\n"
            f"The world wasn't touched. Version is set back to {code(old)}.\n"
            f"Backup from before: {b}\nTry /restart.",
            pre=res["error"] or "",
        )
    if outcome == "restore_failed":
        return Msg(
            f"❌ <b>{e(new)} didn't start, and restoring the backup failed</b>\n"
            "The server is <b>stopped</b>. Nothing is lost:\n"
            f"• backup from before: {b}\n"
            f"• world as {e(new)} left it: {code(res['failed_world'].name) if res['failed_world'] else '—'}\n"
            "Restoring needs SSH.",
            pre=res["error"] or "",
        )
    running = "running again" if res["running"] else "<b>not back up yet</b> (check /status)"
    return Msg(
        f"↩️ <b>{e(new)} didn't start — rolled back to {e(old)}</b>\n"
        f"World restored from {b}; server is {running}.\n"
        f"Last log lines from {e(new)}:",
        pre=res["logs"] or "",
    )


# ---- weekly ------------------------------------------------------------------

def weekly_upgrade_msg(current, target):
    return Msg(
        f"🆕 <b>Minecraft {e(target)} is ready</b>\n"
        f"All your mods support it. You're on {code(current)}.\n"
        "\n"
        "A backup is taken first, and it rolls back on its own if the server doesn't start.",
        buttons=[[green(f"⬆️ Update to {target}", f"up:{target}")]],
    )


def weekly_failed_msg(exc):
    return Msg("⚠️ <b>Weekly backup failed</b>\nOld backups were kept.",
               pre=f"{type(exc).__name__}: {exc}")



# ---- buttons: generic ---------------------------------------------------------

def cancelled_msg():
    return Msg("✖️ <i>Cancelled.</i>")


def expired_msg(back="home"):
    label = {"bl": "💾 Backups", "wl": "🌍 Worlds", "pl": "👥 Players"}.get(back, "🏠 Home")
    return Msg("⌛ <b>Expired</b>\nThat confirmation is older than a minute. Start again.",
               buttons=[[blue(label, back)]])


# ---- players -----------------------------------------------------------------

def players_msg(p):
    if p is None:
        return Msg("⚠️ <b>Couldn't get the player list</b>\nIs the server running? Try /status.")
    if not p["names"]:
        return Msg(f"👥 <b>Nobody online</b> (0/{p['max']})", buttons=[[blue("🔄 Refresh", "pl"), HOME]])
    rows = [[red(f"👢 Kick {n}", f"kick:{n}"), (f"🔑 Reset {n}'s password", f"rp:{n}")] for n in p["names"]]
    rows.append([blue("🔄 Refresh", "pl"), HOME])
    names = "\n".join(f"• {e(n)}" for n in p["names"])
    rich = (f"<h3>👥 {p['online']}/{p['max']} online</h3>" + table(
        ["Player", ""],
        [[f"<b>{e(n)}</b>", rbutton("Kick", f"kick:{n}", "danger") + " "
          + rbutton("Reset password", f"rp:{n}")] for n in p["names"]]))
    return Msg(f"👥 <b>{p['online']}/{p['max']} online</b>\n{names}", buttons=rows,
               rich=rich, rich_buttons=rows[-1:])


def kicked_msg(name):
    return Msg(f"👢 Kicked <b>{e(name)}</b>.", buttons=[[blue("👥 Players", "pl")]])


def resetpass_prompt_msg(name):
    return Msg(
        f"🔑 <b>Reset {e(name)}'s password?</b>\n"
        "Their registration is removed and they're kicked if online. "
        "Next time they join they <code>/register</code> a new password.",
        buttons=[[red("🔑 Yes, reset", f"rp!:{name}"), ("Cancel", "pl")]],
    )


def resetpass_done_msg(name):
    return Msg(f"🔑 <b>{e(name)}'s password was reset</b>\n"
               "Tell them to rejoin and <code>/register</code> a new one.",
               buttons=[[blue("👥 Players", "pl")]])


# ---- backups / restore -------------------------------------------------------

def backup_label(name):
    """world-2026-12-20-0500.tar.gz -> 2026-12-20 05:00"""
    stem = name.removeprefix("world-").removesuffix(".tar.gz")
    return f"{stem[:10]} {stem[11:13]}:{stem[13:15]}" if len(stem) == 15 else stem


def backup_time(name):
    """Backup time for plain messages, converted to the reader's timezone."""
    unix = stamp_unix(name)
    return when(unix) if unix else e(backup_label(name))


def world_title(name):
    """World name for plain messages: kind plus a converted time, or the custom name."""
    unix = stamp_unix(name)
    if not unix:
        return e(name)
    kind = world_label(name).partition(" · ")
    return (f"{e(kind[0])} · " if kind[1] else "") + when(unix)


def backup_when(path):
    unix = stamp_unix(path.name)
    return ago(unix) if unix else e(backup_label(path.name))


def taken(path):
    try:
        return f"Taken {when(path.stat().st_mtime, 'wDt')} · "
    except OSError:
        return ""


def backups_msg(paths):
    if not paths:
        return Msg("💾 <b>No backups yet</b>\nSend /backup to make one.", buttons=[[HOME]])
    newest = sorted(paths, key=lambda p: p.name, reverse=True)[:8]
    rows = [[(f"💾 {backup_label(p.name)} · {mb(p)}", f"b:{p.name}")] for p in newest] + [[HOME]]
    more = f"\n<i>Showing the newest 8 of {len(paths)}.</i>" if len(paths) > 8 else ""
    title = f"💾 {len(paths)} backup{'s' if len(paths) != 1 else ''}"
    newest10 = sorted(paths, key=lambda p: p.name, reverse=True)[:10]
    rich = f"<h3>{title}</h3>" + table(
        ["Taken", "Size", ""],
        [[backup_when(p), mb(p), rbutton("Restore", f"rs:{p.name}", "success") + " "
          + rbutton("Delete", f"bd:{p.name}", "danger")] for p in newest10])
    if len(paths) > 10:
        rich += f"<p><i>Showing the newest 10 of {len(paths)}.</i></p>"
    return Msg(f"<b>{title}</b>\nTap one to restore or delete it." + more, buttons=rows,
               rich=rich, rich_buttons=[[HOME]])


def backup_page_msg(path):
    return Msg(
        f"💾 <b>Backup from {backup_time(path.name)}</b>\n"
        f"{taken(path)}{mb(path)}\n{code(path.name)}",
        buttons=[[green("↩️ Restore this backup", f"rs:{path.name}"), red("🗑 Delete", f"bd:{path.name}")],
                 [blue("← Back", "bl")]],
    )


def delete_backup_prompt_msg(name):
    return Msg(
        f"🗑 <b>Delete the backup from {backup_time(name)}?</b>\nThis can't be undone.",
        buttons=[[red("🗑 Yes, delete", f"bd!:{name}"), ("Cancel", "bl")]],
    )


def backup_deleted_msg(name):
    return Msg(f"🗑 Deleted the backup from <b>{backup_time(name)}</b>.",
               buttons=[[blue("← Backups", "bl")]])


def restore_prompt_msg(name):
    return Msg(
        f"↩️ <b>Restore the backup from {backup_time(name)}?</b>\n"
        "The server restarts. The current world is archived first, not deleted.\n"
        "\n<i>Confirm within 60 s.</i>",
        buttons=[[green("↩️ Yes, restore", f"rs!:{name}"), ("Cancel", "bl")]],
    )


def restore_done_msg(res):
    running = "and is running" if res["running"] else "but <b>hasn't come back up yet</b> (check /status)"
    return Msg(
        f"↩️ <b>Restored the backup from {backup_time(res['backup'].name)}</b>\n"
        f"The server restarted {running}.\n"
        f"Previous world archived as {code(res['archived'].name)}.",
        buttons=[[blue("💾 Backups", "bl"), ("📊 Status", "st")]],
    )


# ---- monitor -----------------------------------------------------------------

def down_alert_msg(state, health):
    what = "unhealthy" if state == "running" else state
    return Msg(
        "🚨 <b>Server is down</b>\n"
        f"Container state: <code>{e(what)}</code> for over a minute.",
        buttons=[[green("🔄 Restart", "act:restart"), blue("📜 Logs", "act:logs")]],
    )


def recovered_msg():
    return Msg("✅ <b>Server is back up</b>")


def events_msg(events):
    icon = {"joined": "🟢", "left": "⚪"}
    return Msg("\n".join(f"{icon[k]} <b>{e(n)}</b> {k}" for k, n in events))


def notify_msg(on):
    toggle = ("🔕 Turn off", "nt:off") if on else ("🔔 Turn on", "nt:on")
    return Msg(f"🔔 Join/leave pings are <b>{'on' if on else 'off'}</b>.\n"
               "<i>They go to the 👋 Joins &amp; leaves topic.</i>",
               buttons=[[toggle, HOME]])


# ---- archived worlds ----------------------------------------------------------

def world_label(name):
    """Readable name for an archive folder."""
    m = re.fullmatch(r"world-(before-restore-|failed-)?(\d{4}-\d{2}-\d{2})-(\d{2})(\d{2})", name)
    if not m:
        return name
    when = f"{m.group(2)} {m.group(3)}:{m.group(4)}"
    kind = {"before-restore-": "before restore · ", "failed-": "failed update · "}.get(m.group(1) or "", "")
    return kind + when


def worlds_msg(live_mb, worlds):
    head = f"🌍 <b>Worlds</b>\nLive world: {live_mb:.1f} MB"
    if not worlds:
        return Msg(head + "\n\n<i>No archived worlds yet. /resetworld archives the live one.</i>",
                   buttons=[[HOME]])
    shown = worlds[:8]
    rows = [[(f"📦 {world_label(w['name'])} · {w['size_mb']:.0f} MB", f"w:{w['name']}")] for w in shown] + [[HOME]]
    more = f"\n<i>Showing the newest 8 of {len(worlds)}.</i>" if len(worlds) > 8 else ""
    rich = (f"<h3>🌍 Worlds</h3><p>Live world: <b>{live_mb:.1f} MB</b></p>" + table(
        ["Archived world", "Size", ""],
        [[world_cell(w), f"{w['size_mb']:.0f} MB",
          rbutton("Switch", f"ws:{w['name']}", "success") + " "
          + rbutton("Delete", f"wd:{w['name']}", "danger")] for w in worlds[:10]]))
    if len(worlds) > 10:
        rich += f"<p><i>Showing the newest 10 of {len(worlds)}.</i></p>"
    return Msg(head + f"\n\n{len(worlds)} archived. Tap one to switch to it or delete it." + more,
               buttons=rows, rich=rich, rich_buttons=[[HOME]])


def world_cell(w):
    unix = stamp_unix(w["name"])
    if not unix:
        return f"<b>{e(w['name'])}</b>"
    kind = world_label(w["name"]).partition(" · ")
    prefix = f"<i>{e(kind[0])}</i> · " if kind[1] else ""
    return prefix + ago(unix)


def world_page_msg(w):
    return Msg(
        f"📦 <b>{world_title(w['name'])}</b>\n"
        f"{w['size_mb']:.1f} MB · archived {when(w['mtime'], 'wDt')}\n{code(w['name'])}",
        buttons=[[green("🔀 Switch to this world", f"ws:{w['name']}"), red("🗑 Delete", f"wd:{w['name']}")],
                 [blue("← Back", "wl")]],
    )


def switch_prompt_msg(name):
    return Msg(
        f"🔀 <b>Switch to {world_title(name)}?</b>\n"
        "The server restarts. The live world is archived, so you can switch back.\n"
        "\n<i>Confirm within 60 s.</i>",
        buttons=[[green("🔀 Yes, switch", f"ws!:{name}"), ("Cancel", "wl")]],
    )


def switched_msg(res):
    running = "and is running" if res["running"] else "but <b>hasn't come back up yet</b> (check /status)"
    return Msg(
        f"🔀 <b>Now playing {world_title(res['switched_to'])}</b>\n"
        f"The server restarted {running}.\n"
        f"Previous world archived as {code(res['archived'].name)}.",
        buttons=[[blue("🌍 Worlds", "wl")]],
    )


def delete_world_prompt_msg(name):
    return Msg(
        f"🗑 <b>Delete {world_title(name)} for good?</b>\nThis can't be undone.\n"
        "\n<i>Confirm within 60 s.</i>",
        buttons=[[red("🗑 Yes, delete", f"wd!:{name}"), ("Cancel", "wl")]],
    )


def world_deleted_msg(name):
    return Msg(f"🗑 Deleted <b>{world_title(name)}</b>.", buttons=[[blue("← Worlds", "wl")]])


# ---- panel ---------------------------------------------------------------------

def panel_msg(url):
    if not url:
        return Msg("🧭 <b>The panel isn't set up</b>\nSee <code>deploy/panel</code> in the repo.")
    return Msg("🧭 <b>Control panel</b>\nLive status and charts, backups, worlds and logs. "
               "It's also behind the button next to the message box.",
               buttons=[[("🧭 Open panel", {"web_app": {"url": url}}, "primary")]])
