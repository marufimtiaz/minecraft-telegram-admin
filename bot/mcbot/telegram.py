"""Tiny Telegram Bot API client using only the standard library."""

import json
import time
import urllib.error
import urllib.parse
import urllib.request

LIMIT = 4096


def split_message(text, limit=LIMIT):
    """Split text into Telegram-sized parts, preferring line breaks."""
    if not text.strip():
        return ["(no output)"]
    parts = []
    while len(text) > limit:
        cut = text.rfind("\n", 0, limit + 1)
        if cut <= 0:
            parts.append(text[:limit])
            text = text[limit:]
        else:
            parts.append(text[:cut])
            text = text[cut + 1:]
    parts.append(text)
    return parts


class Telegram:
    def __init__(self, token):
        self.base = f"https://api.telegram.org/bot{token}/"

    def _call(self, method, params, timeout):
        data = urllib.parse.urlencode(params).encode()
        with urllib.request.urlopen(self.base + method, data=data, timeout=timeout) as r:
            return json.load(r)

    def get_updates(self, offset, timeout=50):
        try:
            res = self._call("getUpdates", {"offset": offset, "timeout": timeout}, timeout + 10)
            return res.get("result", [])
        except (urllib.error.URLError, OSError, ValueError):
            time.sleep(5)
            return []

    def send(self, chat_id, text):
        for part in split_message(text):
            self._call("sendMessage", {"chat_id": chat_id, "text": part}, 30)
