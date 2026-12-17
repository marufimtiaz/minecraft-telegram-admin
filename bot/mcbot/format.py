"""How every bot message looks. Telegram HTML: <b>, <i>, <code>, <pre>."""

import re
import time
from html import escape

from .telegram import Msg

SERVER = "203.0.113.10"

# (command, menu description) — also fills Telegram's "/" menu.
MENU = [
    ("status", "Server state, load and who's online"),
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


def code(text):
    return f"<code>{e(text)}</code>"


def mb(path):
    try:
        return f"{path.stat().st_size / 1e6:.1f} MB"
    except OSError:
        return "?"


# ---- general -----------------------------------------------------------------

def help_msg():
    return Msg(
        "🎮 <b>Office Minecraft</b>\n"
        f"Server {code(SERVER)}\n"
        "\n"
        "<b>Server</b>\n"
        "/status — state, load and who's online\n"
        "/logs <i>[n]</i> — last n log lines (default 30)\n"
        "/restart — restart the server\n"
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
        "/update — move to the newest Minecraft all mods support\n"
        "\n"
        "<b>Game commands</b>\n"
        "Anything else starting with / goes to the server console:\n"
        f"{code('/time set day')}  {code('/weather clear')}\n"
        f"{code('/tp Alice Bob')}  {code('/gamemode creative Alice')}"
    )


def hint_msg():
    return Msg("Send /help to see what I can do.")


def working_msg(cmd):
    text = {
        "/restart": "Restarting the server…",
        "/backup": "Backing up the world…",
        "/update": "Checking for a new version…",
        "/confirm": "Archiving the world and starting a new one…",
        "/restore": "Restoring the backup and restarting…",
        "/switch": "Switching worlds and restarting…",
    }.get(cmd, "Working on it…")
    return Msg(f"⏳ <i>{e(text)}</i>")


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
    return Msg("\n".join(lines), buttons=[[("🔄 Refresh", "st"), ("👥 Players", "pl")]])


def logs_msg(n, text):
    return Msg(f"📜 <b>Last {n} log lines</b>", pre=text)


def game_msg(command, output):
    return Msg(f"🎮 {code('/' + command)}", pre=output or "")


# ---- actions -----------------------------------------------------------------

def restart_msg(res):
    if res["ok"]:
        return Msg(f"✅ <b>Server restarted</b>\nReady in {res['seconds']} s.")
    if res["error"]:
        return Msg("❌ <b>Restart failed</b>", pre=res["error"])
    return Msg("❌ <b>Server didn't finish starting within 5 minutes</b>\nLast log lines:",
               pre=res["logs"] or "")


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
        buttons=[[("🌱 Yes, new world", "rw:ok"), ("Cancel", "x")]],
    )


def nothing_to_confirm_msg():
    return Msg("Nothing to confirm. Send /resetworld first.")


def reset_done_msg(archived):
    return Msg(
        "🌱 <b>New world generating</b>\n"
        f"Old world archived as {code(archived.name)}\n"
        "<i>Players can join again in a few seconds.</i>"
    )


# ---- versions ----------------------------------------------------------------

def up_to_date_msg(version):
    return Msg(
        f"✅ <b>Up to date</b>\nOn {code(version)}. No newer Minecraft release is "
        "supported by all your mods yet."
    )


def check_failed_msg(err):
    return Msg("⚠️ <b>Couldn't check for updates</b>\nMojang or Modrinth didn't answer.",
               pre=str(err))


def update_msg(res):
    old, new = res["old"], res["target"]
    b = code(res["backup"].name) if res["backup"] else None
    outcome = res["outcome"]
    if outcome == "updated":
        return Msg(
            f"⬆️ <b>Updated {e(old)} → {e(new)}</b>\n"
            f"Backup from before: {b}\n"
            f"\nTell players to pick <b>{e(new)}</b> in TLauncher."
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
        "Send /update to upgrade. A backup is taken first, and it rolls back on its own "
        "if the server doesn't start."
    )


def weekly_failed_msg(exc):
    return Msg("⚠️ <b>Weekly backup failed</b>\nOld backups were kept.",
               pre=f"{type(exc).__name__}: {exc}")



# ---- buttons: generic ---------------------------------------------------------

def cancelled_msg():
    return Msg("✖️ <i>Cancelled.</i>")


def expired_msg():
    return Msg("⌛ <b>Expired</b>\nThat confirmation is older than a minute. Start again.")


# ---- players -----------------------------------------------------------------

def players_msg(p):
    if p is None:
        return Msg("⚠️ <b>Couldn't get the player list</b>\nIs the server running? Try /status.")
    if not p["names"]:
        return Msg(f"👥 <b>Nobody online</b> (0/{p['max']})", buttons=[[("🔄 Refresh", "pl")]])
    rows = [[(f"👢 Kick {n}", f"kick:{n}"), (f"🔑 Reset {n}'s password", f"rp:{n}")] for n in p["names"]]
    rows.append([("🔄 Refresh", "pl")])
    names = "\n".join(f"• {e(n)}" for n in p["names"])
    return Msg(f"👥 <b>{p['online']}/{p['max']} online</b>\n{names}", buttons=rows)


def kicked_msg(name):
    return Msg(f"👢 Kicked <b>{e(name)}</b>.", buttons=[[("👥 Players", "pl")]])


def resetpass_prompt_msg(name):
    return Msg(
        f"🔑 <b>Reset {e(name)}'s password?</b>\n"
        "Their registration is removed and they're kicked if online. "
        "Next time they join they <code>/register</code> a new password.",
        buttons=[[("🔑 Yes, reset", f"rp!:{name}"), ("Cancel", "x")]],
    )


def resetpass_done_msg(name):
    return Msg(f"🔑 <b>{e(name)}'s password was reset</b>\n"
               "Tell them to rejoin and <code>/register</code> a new one.")


# ---- backups / restore -------------------------------------------------------

def backup_label(name):
    """world-2026-12-20-0500.tar.gz -> 2026-12-20 05:00"""
    stem = name.removeprefix("world-").removesuffix(".tar.gz")
    return f"{stem[:10]} {stem[11:13]}:{stem[13:15]}" if len(stem) == 15 else stem


def backups_msg(paths):
    if not paths:
        return Msg("💾 <b>No backups yet</b>\nSend /backup to make one.")
    newest = sorted(paths, key=lambda p: p.name, reverse=True)[:8]
    rows = [[(f"💾 {backup_label(p.name)} · {mb(p)}", f"b:{p.name}")] for p in newest]
    more = f"\n<i>Showing the newest 8 of {len(paths)}.</i>" if len(paths) > 8 else ""
    return Msg(f"💾 <b>{len(paths)} backup{'s' if len(paths) != 1 else ''}</b>\n"
               "Tap one to restore or delete it." + more, buttons=rows)


def backup_page_msg(path):
    return Msg(
        f"💾 <b>Backup from {e(backup_label(path.name))}</b>\n"
        f"{mb(path)} · {code(path.name)}",
        buttons=[[("↩️ Restore this backup", f"rs:{path.name}"), ("🗑 Delete", f"bd:{path.name}")],
                 [("← Back", "bl")]],
    )


def delete_backup_prompt_msg(name):
    return Msg(
        f"🗑 <b>Delete the backup from {e(backup_label(name))}?</b>\nThis can't be undone.",
        buttons=[[("🗑 Yes, delete", f"bd!:{name}"), ("Cancel", "bl")]],
    )


def backup_deleted_msg(name):
    return Msg(f"🗑 Deleted the backup from <b>{e(backup_label(name))}</b>.",
               buttons=[[("← Backups", "bl")]])


def restore_prompt_msg(name):
    return Msg(
        f"↩️ <b>Restore the backup from {e(backup_label(name))}?</b>\n"
        "The server restarts. The current world is archived first, not deleted.\n"
        "\n<i>Confirm within 60 s.</i>",
        buttons=[[("↩️ Yes, restore", f"rs!:{name}"), ("Cancel", "x")]],
    )


def restore_done_msg(res):
    running = "and is running" if res["running"] else "but <b>hasn't come back up yet</b> (check /status)"
    return Msg(
        f"↩️ <b>Restored the backup from {e(backup_label(res['backup'].name))}</b>\n"
        f"The server restarted {running}.\n"
        f"Previous world archived as {code(res['archived'].name)}."
    )


# ---- monitor -----------------------------------------------------------------

def down_alert_msg(state, health):
    what = "unhealthy" if state == "running" else state
    return Msg(
        "🚨 <b>Server is down</b>\n"
        f"Container state: <code>{e(what)}</code> for over a minute.",
        buttons=[[("🔄 Restart", "act:restart"), ("📜 Logs", "act:logs")]],
    )


def recovered_msg():
    return Msg("✅ <b>Server is back up</b>")


def events_msg(events):
    icon = {"joined": "🟢", "left": "⚪"}
    return Msg("\n".join(f"{icon[k]} <b>{e(n)}</b> {k}" for k, n in events))


def notify_msg(on):
    return Msg(f"🔔 Join/leave pings are <b>{'on' if on else 'off'}</b>.\n"
               f"<i>Send /notify {'off' if on else 'on'} to change.</i>")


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
        return Msg(head + "\n\n<i>No archived worlds yet. /resetworld archives the live one.</i>")
    shown = worlds[:8]
    rows = [[(f"📦 {world_label(w['name'])} · {w['size_mb']:.0f} MB", f"w:{w['name']}")] for w in shown]
    more = f"\n<i>Showing the newest 8 of {len(worlds)}.</i>" if len(worlds) > 8 else ""
    return Msg(head + f"\n\n{len(worlds)} archived. Tap one to switch to it or delete it." + more,
               buttons=rows)


def world_page_msg(w):
    archived = time.strftime("%Y-%m-%d %H:%M", time.localtime(w["mtime"]))
    return Msg(
        f"📦 <b>{e(world_label(w['name']))}</b>\n"
        f"{w['size_mb']:.1f} MB · archived {archived}\n{code(w['name'])}",
        buttons=[[("🔀 Switch to this world", f"ws:{w['name']}"), ("🗑 Delete", f"wd:{w['name']}")],
                 [("← Back", "wl")]],
    )


def switch_prompt_msg(name):
    return Msg(
        f"🔀 <b>Switch to {e(world_label(name))}?</b>\n"
        "The server restarts. The live world is archived, so you can switch back.\n"
        "\n<i>Confirm within 60 s.</i>",
        buttons=[[("🔀 Yes, switch", f"ws!:{name}"), ("Cancel", f"w:{name}")]],
    )


def switched_msg(res):
    running = "and is running" if res["running"] else "but <b>hasn't come back up yet</b> (check /status)"
    return Msg(
        f"🔀 <b>Now playing {e(world_label(res['switched_to']))}</b>\n"
        f"The server restarted {running}.\n"
        f"Previous world archived as {code(res['archived'].name)}.",
        buttons=[[("🌍 Worlds", "wl")]],
    )


def delete_world_prompt_msg(name):
    return Msg(
        f"🗑 <b>Delete {e(world_label(name))} for good?</b>\nThis can't be undone.\n"
        "\n<i>Confirm within 60 s.</i>",
        buttons=[[("🗑 Yes, delete", f"wd!:{name}"), ("Cancel", f"w:{name}")]],
    )


def world_deleted_msg(name):
    return Msg(f"🗑 Deleted <b>{e(world_label(name))}</b>.", buttons=[[("← Worlds", "wl")]])
