"""The live dashboard: one widget message whose data the monitor keeps fresh.

The widget (dashboard.html) has no network; it redraws when the bot edits its
chat data. `d` is the saved dashboard state: message_id, hourly player
history, and what was last pushed.
"""

import json
import os
import re
from pathlib import Path

PUSH_EVERY = 300   # seconds: refresh "updated …" even when nothing changed
HOURS = 24
UNITS = {"B": 1e-9, "KiB": 2**10 / 2**30, "MiB": 2**20 / 2**30, "GiB": 1.0, "TiB": 2**10}


def widget_html():
    return (Path(__file__).parent / "dashboard.html").read_text()


def parse_cpu(text):
    try:
        return float(text.strip().rstrip("%"))
    except ValueError:
        return None


def parse_mem(text):
    """'1.5GiB / 4GiB' -> (1.5, 4.0) in GiB."""
    vals = re.findall(r"([\d.]+)\s*([KMGT]?i?B)", text)
    if len(vals) != 2:
        return None, None
    try:
        return tuple(round(float(n) * UNITS.get(u, 1.0), 2) for n, u in vals)
    except ValueError:
        return None, None


def _history(d, online, now):
    hist = d.get("history") or [0] * HOURS
    hour = int(now // 3600)
    passed = hour - d.get("hour", hour)
    if passed > 0:
        hist = (hist + [0] * min(passed, HOURS))[-HOURS:]
    hist[-1] = max(hist[-1], online or 0)
    d["history"], d["hour"] = hist, hour
    return hist


def payload(ops, version, d, now):
    st = ops.status()
    p = st.get("players") or {}
    cpu, mem = ops.stats() if st["state"] == "running" else ("?", "?")
    used, limit = parse_mem(mem)
    data = {"s": st["state"], "v": version, "n": p.get("online"), "m": p.get("max"),
            "p": p.get("names", [])[:20], "c": parse_cpu(cpu), "k": os.cpu_count() or 1,
            "u": used, "l": limit, "h": _history(d, p.get("online"), now), "t": int(now)}
    return json.dumps(data, separators=(",", ":"))


def tick(ops, version, d, edit, now):
    """`edit(message_id, data)` returns False if the message no longer exists.

    Push fresh data into the dashboard if something changed (or every 5 min)."""
    if not d.get("message_id"):
        return
    data = payload(ops, version, d, now)
    same = json.loads(data)
    same.pop("t")
    if same == d.get("last") and now - d.get("pushed_at", 0) < PUSH_EVERY:
        return
    if edit(d["message_id"], data) is False:  # the message was deleted
        d.pop("message_id", None)
        return
    d["last"], d["pushed_at"] = same, now


def load(path):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return {}


def save(path, d):
    try:
        path.write_text(json.dumps(d))
    except OSError:
        pass
