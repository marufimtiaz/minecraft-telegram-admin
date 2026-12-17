import unittest
import urllib.error

from mcbot.telegram import Msg, Telegram, render, split_message, utf16_len


class SplitTest(unittest.TestCase):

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

    def test_split_counts_utf16_units_for_emoji(self):
        text = "😀" * 3000  # 2 UTF-16 units each = 6000 units
        parts = split_message(text)
        self.assertTrue(all(utf16_len(p) <= 4096 for p in parts))
        self.assertEqual("".join(parts), text)

    def test_exact_limit_plus_trailing_newline_has_no_empty_part(self):
        parts = split_message("a" * 4096 + "\n")
        self.assertTrue(all(p.strip() for p in parts))


class RenderTest(unittest.TestCase):

    def test_pre_is_escaped_and_attached(self):
        out = render(Msg("<b>Logs</b>", pre="a < b & c"))
        self.assertEqual(out, ["<b>Logs</b>\n<pre>a &lt; b &amp; c</pre>"])


class FakeTelegram(Telegram):
    def __init__(self, fail_texts=(), bad_html=(), no_rich=False, bad_thread=None):
        super().__init__("token")
        self.bad_thread = bad_thread
        self.no_rich = no_rich
        self.sent = []
        self.calls = []
        self.fail_texts = fail_texts
        self.bad_html = bad_html

    def _call(self, method, params, timeout):
        if "rich_message" in params and self.no_rich:
            raise urllib.error.HTTPError("u", 400, "Bad Request: rich messages unsupported", None, None)
        if self.bad_thread and params.get("message_thread_id") == self.bad_thread:
            raise urllib.error.HTTPError("u", 400, "Bad Request: message thread not found", None, None)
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
        tg = FakeTelegram(fail_texts=["PART2"], no_rich=True)
        tg.send(1, Msg("<b>h</b>", pre="PART1" + "x" * 4092 + "\nPART2" + "y" * 4092 + "\nPART3"))
        texts = [t for _, t in tg.sent]
        self.assertTrue(any("PART3" in t for t in texts))
        self.assertTrue(any("couldn't be delivered" in t for t in texts))

    def test_html_rejected_falls_back_to_plain_text(self):
        tg = FakeTelegram(bad_html=["<b>"])
        tg.send(1, Msg("<b>Status</b> ok"))
        self.assertEqual(tg.sent, [(None, "Status ok")])


if __name__ == "__main__":
    unittest.main()


class RichTest(unittest.TestCase):

    def test_rich_rejected_falls_back_to_the_plain_version(self):
        tg = FakeTelegram(no_rich=True)
        tg.send(1, Msg("<b>plain</b>", rich="<h3>Rich</h3>"))
        self.assertEqual(tg.sent, [("HTML", "<b>plain</b>")])


class TopicSendTest(unittest.TestCase):

    def test_deleted_topic_falls_back_to_main_chat(self):
        tg = FakeTelegram(bad_thread=5)
        tg.send(1, Msg("<b>alert</b>"), thread=5)
        self.assertEqual(tg.sent, [("HTML", "<b>alert</b>")])
        self.assertNotIn("message_thread_id", tg.calls[-1][1])


