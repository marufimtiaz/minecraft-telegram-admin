import unittest

from mcbot.telegram import split_message


class SplitTest(unittest.TestCase):
    def test_split_short_text_single_part(self):
        self.assertEqual(split_message("hello"), ["hello"])

    def test_split_long_text_breaks_on_newlines_and_each_part_le_4096(self):
        text = "\n".join("x" * 99 for _ in range(100))  # 100-char lines incl. newline
        parts = split_message(text)
        self.assertGreater(len(parts), 1)
        self.assertTrue(all(len(p) <= 4096 for p in parts))
        self.assertTrue(all(not p.startswith("\n") for p in parts))
        self.assertEqual("\n".join(parts), text)

    def test_split_single_huge_line_hard_cuts(self):
        parts = split_message("a" * 9000)
        self.assertEqual([len(p) for p in parts], [4096, 4096, 808])

    def test_empty_text_becomes_no_output(self):
        self.assertEqual(split_message(""), ["(no output)"])
        self.assertEqual(split_message("   \n"), ["(no output)"])


if __name__ == "__main__":
    unittest.main()
