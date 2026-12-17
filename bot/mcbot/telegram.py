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
    optional inline buttons: rows of (label, callback_data[, style])."""

    html: str
    pre: Optional[str] = None
    buttons: Optional[list] = None
    rich: Optional[str] = None  # rich-message HTML (tables, headings…); `html` is the fallback
    rich_buttons: Optional[list] = None  # keyboard under the rich version; None = same as buttons


def keyboard(buttons):
    """Rows of (label, callback_data) or (label, callback_data, style).
    style is "danger" (red), "success" (green) or "primary" (blue)."""
    def button(b):
        out = {"text": b[0], "callback_data": b[1]}
        if len(b) > 2 and b[2]:
            out["style"] = b[2]
        return out
    return json.dumps({"inline_keyboard": [[button(b) for b in row] for row in (buttons or [])]})


RICH_LIMIT = 32768   # characters in a rich message
FOLD_LINES = 15      # longer output is folded into a collapsed block


def details(text, summary, open_=False):
    """A collapsible block of raw text for a rich message; keeps the newest end."""
    text = text if text.strip() else "(no output)"
    text = text[-(RICH_LIMIT - 2000):]
    return (f"<details{' open' if open_ else ''}><summary>{summary}</summary>"
            f"<pre>{html.escape(text, quote=False)}</pre></details>")


def paragraphs(html_text):
    """Plain-message HTML (lines with <b>/<i>/<code>) as rich-message paragraphs."""
    return "".join(f"<p>{line}</p>" for line in html_text.split("\n") if line.strip())


def rich_of(msg):
    """The rich version of a message, if it has (or needs) one."""
    if msg.rich:
        return msg.rich
    if msg.pre is not None and (msg.pre.count("\n") >= FOLD_LINES or len(render(msg)) > 1):
        n = msg.pre.count("\n") + 1
        return paragraphs(msg.html) + details(msg.pre, f"📜 Output · {n} lines")
    return None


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
            if params.pop("message_thread_id", None):
                # The topic may have been deleted: deliver to the main chat instead.
                return self._send_one(chat_id, text, buttons, method,
                                      {k: v for k, v in (extra or {}).items()
                                       if k != "message_thread_id"})
            # Formatting rejected: send the same words without formatting.
            params.pop("parse_mode")
            params["text"] = visible(text)
            self._call(method, params, 30)

    def _rich(self, method, chat_id, msg, extra=None):
        """Try to send `msg` as a rich message. False if it has none or Telegram refused it."""
        rich = rich_of(msg)
        if not rich or len(rich) > RICH_LIMIT:
            return False
        params = {"chat_id": chat_id, "rich_message": json.dumps({"html": rich}), **(extra or {})}
        buttons = msg.buttons if msg.rich_buttons is None else msg.rich_buttons
        if buttons is not None or method == "editMessageText":
            params["reply_markup"] = keyboard(buttons or [])
        try:
            self._call(method, params, 30)
            return True
        except urllib.error.HTTPError as err:
            if err.code != 400:
                raise
            print(f"{method} (rich) refused, sending plain: {err}", file=sys.stderr, flush=True)
            return False

    def edit(self, chat_id, message_id, msg):
        """Replace a message's text and buttons (no buttons = remove them)."""
        if self._rich("editMessageText", chat_id, msg, {"message_id": message_id}):
            return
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

    def draft(self, chat_id, msg, thread=None, draft_id=1):
        """Show a temporary preview that updates in place (gone after 30 s or
        once a real message is sent). Raises if Telegram refuses it."""
        params = {"chat_id": chat_id, "draft_id": draft_id,
                  "text": render(msg)[0], "parse_mode": "HTML"}
        if thread:
            params["message_thread_id"] = thread
        self._call("sendMessageDraft", params, 30)

    def create_topic(self, chat_id, name, color):
        """New topic in the private chat; returns its message_thread_id."""
        res = self._call("createForumTopic", {"chat_id": chat_id, "name": name,
                                              "icon_color": color}, 30)
        return res["result"]["message_thread_id"]

    def send_widget(self, chat_id, html_code, data, caption, thread=None):
        """Send an HTML widget message; returns its message_id."""
        params = {"chat_id": chat_id, "html": html_code, "chat_data": data, "caption": caption}
        if thread:
            params["message_thread_id"] = thread
        try:
            return self._call("sendWidget", params, 30)["result"]["message_id"]
        except urllib.error.HTTPError as err:
            body = err.read().decode(errors="replace") if err.fp else ""
            try:
                reason = json.loads(body)["description"]
            except (ValueError, KeyError):
                reason = body or str(err)
            raise RuntimeError(f"Telegram refused the widget: {reason}") from None

    def edit_widget(self, chat_id, message_id, data):
        """Replace a widget's chat data. False if the message is gone."""
        try:
            self._call("editMessageWidgetData", {"chat_id": chat_id, "message_id": message_id,
                                                 "chat_data": data}, 30)
            return True
        except urllib.error.HTTPError as err:
            body = err.read().decode(errors="replace").lower() if err.fp else ""
            if err.code == 400 and "not found" in body:
                return False
            if err.code == 400 and "not modified" in body:
                return True
            raise

    def pin(self, chat_id, message_id):
        try:
            self._call("pinChatMessage", {"chat_id": chat_id, "message_id": message_id,
                                          "disable_notification": "true"}, 30)
        except Exception:
            pass  # pinning is a nicety

    def send(self, chat_id, msg, thread=None):
        """Send to the chat, or into one of its topics when `thread` is given."""
        if isinstance(msg, str):
            msg = Msg(html.escape(msg, quote=False))
        where = {"message_thread_id": thread} if thread else {}
        if self._rich("sendRichMessage", chat_id, msg, where):
            return
        parts = render(msg)
        failed = []
        for i, part in enumerate(parts, 1):
            try:
                self._send_one(chat_id, part, msg.buttons if i == len(parts) else None,
                               extra=where)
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
                    extra=where,
                )
            except Exception:
                pass
