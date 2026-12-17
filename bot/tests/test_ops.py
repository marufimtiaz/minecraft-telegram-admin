import os
import tarfile
import tempfile
import time
import unittest
from datetime import datetime
from pathlib import Path

from mcbot.ops import Ops


class FakeRun:
    def __init__(self, outputs=None, fail_on=None):
        self.calls = []
        self.outputs = outputs or {}
        self.fail_on = fail_on

    def __call__(self, cmd):
        self.calls.append(cmd)
        key = " ".join(cmd[4:])  # strip: docker compose --project-directory <root>
        if self.fail_on and self.fail_on in key:
            return 1, "boom"
        for k, v in self.outputs.items():
            if key.startswith(k):
                return 0, v() if callable(v) else v
        return 0, ""


class FakeRcon:
    def __init__(self):
        self.calls = []

    def __call__(self, cmd):
        self.calls.append(cmd)
        return "ok"


FIXED = datetime(2026, 12, 20, 5, 0)


def make(root, run=None, rcon=None):
    (root / "data" / "world").mkdir(parents=True)
    (root / "data" / "world" / "level.dat").write_text("w1")
    (root / "backups").mkdir()
    (root / "archive").mkdir()
    return Ops(root, rcon or FakeRcon(), run=run or FakeRun(), now=lambda: FIXED, sleep=lambda s: None)


class OpsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_backup_saves_off_flush_then_on(self):
        rcon = FakeRcon()
        ops = make(self.root, rcon=rcon)
        path = ops.backup()
        self.assertEqual(rcon.calls, ["save-off", "save-all flush", "save-on"])
        self.assertEqual(path.name, "world-2026-12-20-0500.tar.gz")
        with tarfile.open(path) as t:
            self.assertIn("world/level.dat", t.getnames())

    def test_backup_turns_save_on_even_if_tar_fails(self):
        rcon = FakeRcon()
        ops = make(self.root, rcon=rcon)
        (self.root / "backups").rmdir()  # tar target dir missing -> failure
        (self.root / "backups").write_text("not a dir")
        with self.assertRaises(Exception):
            ops.backup()
        self.assertEqual(rcon.calls[-1], "save-on")

    def test_prune_keeps_recent_and_deletes_older_than_30_days(self):
        ops = make(self.root)
        recent = self.root / "backups" / "world-recent.tar.gz"
        old = self.root / "backups" / "world-old.tar.gz"
        for f, days in ((recent, 10), (old, 31)):
            f.write_text("x")
            t = FIXED.timestamp() - days * 86400
            os.utime(f, (t, t))
        self.assertEqual(ops.prune_backups(30), 1)
        self.assertTrue(recent.exists())
        self.assertFalse(old.exists())

    def test_reset_world_stops_moves_world_to_archive_and_starts(self):
        run = FakeRun()
        ops = make(self.root, run=run)
        archived = ops.reset_world()
        self.assertEqual([c[4:] for c in run.calls], [["stop", "mc"], ["up", "-d"]])
        self.assertEqual(archived, self.root / "archive" / "world-2026-12-20-0500")
        self.assertTrue((archived / "level.dat").exists())
        self.assertFalse((self.root / "data" / "world").exists())

    def test_wait_ready_true_on_done_line(self):
        run = FakeRun({"logs": "[Server thread/INFO]: Done (12.3s)! For help"})
        ops = make(self.root, run=run)
        self.assertTrue(ops.wait_ready("2026-12-20T05:00:00", timeout=0))

    def test_wait_ready_false_on_timeout(self):
        run = FakeRun({"logs": "still loading"})
        ops = make(self.root, run=run)
        self.assertFalse(ops.wait_ready("2026-12-20T05:00:00", timeout=0))


if __name__ == "__main__":
    unittest.main()
