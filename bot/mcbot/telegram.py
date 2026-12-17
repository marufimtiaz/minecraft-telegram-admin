"""Tiny Telegram Bot API client using only the standard library."""

import html
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import NamedTuple, Optional

LIMIT = 4096  # Telegram counts message length in UTF-16 code units


class Msg(NamedTuple):
    """A reply: an HTML header, optional raw text shown as a code block, and
    optional inline buttons: rows of (label, callback_data)."""

    html: str
    pre: Optional[str] = None
    buttons: Optional[list] = None


def keyboard(buttons):
    rows = [[{"text": t, "callback_data": d} for t, d in row] for row in (buttons or [])]
    return json.dumps({"inline_keyboard": rows})


def utf16_len(text):
    return len(text.encode("utf-16-le")) // 2


def visible(html_text):
    """The text a user sees once Telegram has parsed the HTML."""
    return html.unescape(re.sub(r"<[^>]+>", "", html_text))


def _cut_index(text, limit):
    """Largest prefix length (in characters) whose UTF-16 length fits `limit`."""
    units = 0
    for i, ch in enumerate(text):
        units += 2 if ord(ch) > 0xFFFF else 1
        if units > limit:
            return i
    return len(text)


def split_message(text, limit=LIMIT):
    """Split text into Telegram-sized parts, preferring line breaks."""
    if not text.strip():
        return ["(no output)"]
    parts = []
    while utf16_len(text) > limit:
        fit = _cut_index(text, limit)
        cut = text.rfind("\n", 0, fit + 1)
        if cut <= 0:
            parts.append(text[:fit])
            text = text[fit:]
        else:
            parts.append(text[:cut])
            text = text[cut + 1:]
    parts.append(text)
    return [p for p in parts if p.strip()] or ["(no output)"]


def render(msg, limit=LIMIT):
    """Turn a Msg into the HTML strings to send, each within Telegram's limit."""
    if msg.pre is None:
        return [msg.html]
    if not msg.pre.strip():
        return [msg.html + "\n<i>(no output)</i>"]
    budget = limit - utf16_len(visible(msg.html)) - 1
    if utf16_len(msg.pre) <= budget:
        return [msg.html + "\n<pre>" + html.escape(msg.pre, quote=False) + "</pre>"]
    return [msg.html] + [
        "<pre>" + html.escape(part, quote=False) + "</pre>" for part in split_message(msg.pre, limit)
    ]


class Telegram:
    def __init__(self, token):
        self.base = f"https://api.telegram.org/bot{token}/"

    def _call(self, method, params, timeout):
        data = urllib.parse.urlencode(params).encode()
        with urllib.request.urlopen(self.base + method, data=data, timeout=timeout) as r:
            return json.load(r)

    def get_updates(self, offset, timeout=50):
        try:
            params = {"offset": offset, "timeout": timeout,
                      "allowed_updates": json.dumps(["message", "callback_query"])}
            res = self._call("getUpdates", params, timeout + 10)
            return res.get("result", [])
        except (urllib.error.URLError, OSError, ValueError):
            time.sleep(5)
            return []

    def username(self):
        return self._call("getMe", {}, 15)["result"]["username"]

    def set_commands(self, commands):
        """Fill Telegram's '/' menu. commands: list of (name, description)."""
        payload = json.dumps([{"command": c, "description": d} for c, d in commands])
        self._call("setMyCommands", {"commands": payload}, 15)

    def _send_one(self, chat_id, text, buttons=None, method="sendMessage", extra=None):
        params = {"chat_id": chat_id, "text": text, "parse_mode": "HTML",
                  "disable_web_page_preview": "true", **(extra or {})}
        if buttons is not None:
            params["reply_markup"] = keyboard(buttons)
        try:
            self._call(method, params, 30)
        except urllib.error.HTTPError as e:
            if e.code != 400:
                raise
            # Formatting rejected: send the same words without formatting.
            params.pop("parse_mode")
            params["text"] = visible(text)
            self._call(method, params, 30)

    def edit(self, chat_id, message_id, msg):
        """Replace a message's text and buttons (no buttons = remove them)."""
        parts = render(msg)
        self._send_one(chat_id, parts[0], msg.buttons or [], "editMessageText",
                       {"message_id": message_id})
        for part in parts[1:]:
            self._send_one(chat_id, part)

    def answer(self, callback_id, text=""):
        """Stop the button's loading spinner; optional short toast."""
        try:
            self._call("answerCallbackQuery", {"callback_query_id": callback_id, "text": text}, 15)
        except Exception:
            pass

    def send(self, chat_id, msg):
        if isinstance(msg, str):
            msg = Msg(html.escape(msg, quote=False))
        parts = render(msg)
        failed = []
        for i, part in enumerate(parts, 1):
            try:
                self._send_one(chat_id, part, msg.buttons if i == len(parts) else None)
            except Exception as e:
                failed.append(i)
                print(f"sendMessage failed for part {i}: {e}", file=sys.stderr, flush=True)
        if failed:
            which = ", ".join(map(str, failed))
            try:
                self._send_one(
                    chat_id,
                    f"⚠️ Part {which} of {len(parts)} couldn't be delivered. "
                    "Try again, or use /logs for the details.",
                )
            except Exception:
                pass
