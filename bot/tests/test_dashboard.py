import json
import unittest
import zlib

from mcbot import dashboard as dash


class FakeOps:
    def __init__(self, state="running", names=("Alice",), cpu="12.5%", mem="1.5GiB / 4GiB"):
        self.st = {"state": state, "detail": "", "error": None,
                   "players": {"online": len(names), "max": 20, "names": list(names)}
                   if state == "running" else None}
        self.cpu, self.mem = cpu, mem

    def status(self):
        return self.st

    def stats(self):
        return self.cpu, self.mem


class ParseTest(unittest.TestCase):
    def test_memory_in_gb(self):
        self.assertEqual(dash.parse_mem("1.5GiB / 4GiB"), (1.5, 4.0))
        self.assertEqual(dash.parse_mem("512MiB / 4GiB"), (0.5, 4.0))
        self.assertEqual(dash.parse_mem("?"), (None, None))

    def test_cpu_percent(self):
        self.assertEqual(dash.parse_cpu("12.5%"), 12.5)
        self.assertIsNone(dash.parse_cpu("?"))


class WidgetTest(unittest.TestCase):
    def test_widget_fits_telegrams_limits(self):
        html = dash.widget_html().encode()
        self.assertLessEqual(len(html), 32768)
        self.assertLessEqual(len(zlib.compress(html, 9)), 4096)

    def test_payload_fits_in_chat_data_even_when_full(self):
        names = tuple(f"Player_{i:09d}" for i in range(20))
        d = {"history": [20] * 24}
        data = dash.payload(FakeOps(names=names), "26.4", d, now=0)
        self.assertLessEqual(len(data.encode()), 1024)
        self.assertEqual(json.loads(data)["n"], 20)


class TickTest(unittest.TestCase):
    def setUp(self):
        self.edits = []

    def edit(self, mid, data):
        self.edits.append((mid, data))

    def test_nothing_without_a_dashboard(self):
        dash.tick(FakeOps(), "26.4", {}, self.edit, now=1000)
        self.assertEqual(self.edits, [])

    def test_pushes_only_on_change_or_every_five_minutes(self):
        d = {"message_id": 9}
        dash.tick(FakeOps(), "26.4", d, self.edit, now=1000)
        dash.tick(FakeOps(), "26.4", d, self.edit, now=1030)      # same numbers
        self.assertEqual(len(self.edits), 1)
        dash.tick(FakeOps(names=("Alice", "Bob")), "26.4", d, self.edit, now=1060)
        self.assertEqual(len(self.edits), 2)
        dash.tick(FakeOps(names=("Alice", "Bob")), "26.4", d, self.edit, now=1060 + 301)
        self.assertEqual(len(self.edits), 3)

    def test_hourly_history_keeps_the_peak(self):
        d = {"message_id": 9}
        dash.tick(FakeOps(names=("A", "B", "C")), "26.4", d, self.edit, now=3600 * 10)
        dash.tick(FakeOps(names=("A",)), "26.4", d, self.edit, now=3600 * 10 + 60)
        dash.tick(FakeOps(names=()), "26.4", d, self.edit, now=3600 * 11)
        self.assertEqual(d["history"][-2:], [3, 0])
        self.assertEqual(len(d["history"]), 24)

    def test_deleted_dashboard_is_forgotten(self):
        d = {"message_id": 9}

        def gone(mid, data):
            return False
        dash.tick(FakeOps(), "26.4", d, gone, now=1000)
        self.assertNotIn("message_id", d)


if __name__ == "__main__":
    unittest.main()
