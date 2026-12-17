import unittest
import urllib.error

from mcbot.telegram import Msg, Telegram, render, split_message, utf16_len, visible


class SplitTest(unittest.TestCase):
    def test_split_short_text_single_part(self):
        self.assertEqual(split_message("hello"), ["hello"])

    def test_split_long_text_breaks_on_newlines_and_each_part_le_4096(self):
        text = "\n".join("x" * 99 for _ in range(100))  # 100-char lines incl. newline
        parts = split_message(text)
        self.assertGreater(len(parts), 1)
        self.assertTrue(all(utf16_len(p) <= 4096 for p in parts))
        self.assertTrue(all(not p.startswith("\n") for p in parts))
        self.assertEqual("\n".join(parts), text)

    def test_split_single_huge_line_hard_cuts(self):
        parts = split_message("a" * 9000)
        self.assertEqual([len(p) for p in parts], [4096, 4096, 808])

    def test_empty_text_becomes_no_output(self):
        self.assertEqual(split_message(""), ["(no output)"])
        self.assertEqual(split_message("   \n"), ["(no output)"])

    def test_split_counts_utf16_units_for_emoji(self):
        text = "😀" * 3000  # 2 UTF-16 units each = 6000 units
        parts = split_message(text)
        self.assertTrue(all(utf16_len(p) <= 4096 for p in parts))
        self.assertEqual("".join(parts), text)

    def test_exact_limit_plus_trailing_newline_has_no_empty_part(self):
        parts = split_message("a" * 4096 + "\n")
        self.assertTrue(all(p.strip() for p in parts))


class RenderTest(unittest.TestCase):
    def test_header_only(self):
        self.assertEqual(render(Msg("<b>Hi</b>")), ["<b>Hi</b>"])

    def test_pre_is_escaped_and_attached(self):
        out = render(Msg("<b>Logs</b>", pre="a < b & c"))
        self.assertEqual(out, ["<b>Logs</b>\n<pre>a &lt; b &amp; c</pre>"])

    def test_blank_pre_shows_no_output(self):
        out = render(Msg("<b>Cmd</b>", pre="  "))
        self.assertEqual(out, ["<b>Cmd</b>\n<i>(no output)</i>"])

    def test_long_pre_split_into_separate_code_messages(self):
        body = "\n".join("line %04d " % i + "x" * 80 for i in range(200))
        out = render(Msg("<b>Logs</b>", pre=body))
        self.assertEqual(out[0], "<b>Logs</b>")
        self.assertTrue(all(o.startswith("<pre>") for o in out[1:]))
        self.assertTrue(all(utf16_len(visible(o)) <= 4096 for o in out))


class FakeTelegram(Telegram):
    def __init__(self, fail_texts=(), bad_html=()):
        super().__init__("token")
        self.sent = []
        self.calls = []
        self.fail_texts = fail_texts
        self.bad_html = bad_html

    def _call(self, method, params, timeout):
        text = params.get("text", "")
        if any(f in text for f in self.fail_texts):
            raise OSError("network down")
        if params.get("parse_mode") == "HTML" and any(b in text for b in self.bad_html):
            raise urllib.error.HTTPError("u", 400, "Bad Request: can't parse entities", None, None)
        self.calls.append((method, params))
        self.sent.append((params.get("parse_mode"), text))
        return {"ok": True}


class SendTest(unittest.TestCase):
    def test_failed_part_does_not_drop_the_rest(self):
        tg = FakeTelegram(fail_texts=["PART2"])
        tg.send(1, Msg("<b>h</b>", pre="PART1" + "x" * 4092 + "\nPART2" + "y" * 4092 + "\nPART3"))
        texts = [t for _, t in tg.sent]
        self.assertTrue(any("PART3" in t for t in texts))
        self.assertTrue(any("couldn't be delivered" in t for t in texts))

    def test_html_rejected_falls_back_to_plain_text(self):
        tg = FakeTelegram(bad_html=["<b>"])
        tg.send(1, Msg("<b>Status</b> ok"))
        self.assertEqual(tg.sent, [(None, "Status ok")])


class ButtonsTest(unittest.TestCase):
    def test_buttons_attach_to_last_part_only(self):
        tg = FakeTelegram()
        body = "\n".join("x" * 90 for _ in range(100))
        tg.send(1, Msg("<b>h</b>", pre=body, buttons=[[("Refresh", "st:ref")]]))
        marks = [p.get("reply_markup") for m, p in tg.calls if m == "sendMessage"]
        self.assertTrue(all(m is None for m in marks[:-1]))
        self.assertIn("st:ref", marks[-1])

    def test_edit_replaces_text_and_buttons(self):
        tg = FakeTelegram()
        tg.edit(1, 42, Msg("<b>new</b>"))
        method, params = tg.calls[-1]
        self.assertEqual(method, "editMessageText")
        self.assertEqual((params["chat_id"], params["message_id"]), (1, 42))
        self.assertIn('"inline_keyboard": []', params["reply_markup"])

    def test_poll_asks_for_button_presses(self):
        tg = FakeTelegram()
        tg._call = lambda m, p, t: tg.calls.append((m, p)) or {"result": []}
        tg.get_updates(5, timeout=0)
        self.assertIn("callback_query", tg.calls[0][1]["allowed_updates"])


if __name__ == "__main__":
    unittest.main()
