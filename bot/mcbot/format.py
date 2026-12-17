"""How every bot message looks. Telegram HTML: <b>, <i>, <code>, <pre>."""

from html import escape

from .telegram import Msg

SERVER = "203.0.113.10"

# (command, menu description) — also fills Telegram's "/" menu.
MENU = [
    ("status", "Server state and who's online"),
    ("logs", "Recent server log lines"),
    ("backup", "Back up the world now"),
    ("restart", "Restart the server"),
    ("update", "Move to the newest supported Minecraft"),
    ("resetworld", "Archive this world, start a new one"),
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
        "/status — state and who's online\n"
        "/logs <i>[n]</i> — last n log lines (default 30)\n"
        "/restart — restart the server\n"
        "\n"
        "<b>World</b>\n"
        "/backup — back up the world now\n"
        "/resetworld — archive this world, start a new one\n"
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

def status_msg(st, version):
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
    return Msg("\n".join(lines))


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
        f"Send /confirm within <b>{window} s</b> to go ahead."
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


def offsite_failed_msg(output):
    return Msg("⚠️ <b>Weekly off-site copy failed</b>\nThe backup is saved on this server; "
               "the copy to the other server will be retried next week.", pre=output or "")
