import os
import tarfile
import tempfile
import time
import unittest
from unittest import mock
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

    def _update_setup(self, ready_results):
        env = self.root / ".env"
        env.write_text("VERSION=26.4\n")
        world = self.root / "data" / "world"

        def on_up():
            # a new version "upgrades" the world on start
            if (self.root / ".env").read_text().strip() == "VERSION=26.5":
                (world / "level.dat").write_text("upgraded")
            return ""

        run = FakeRun({"up -d": on_up})
        ops = make(self.root, run=run)
        results = iter(ready_results)
        ops.wait_ready = lambda since, timeout=300: next(results)
        return ops, env, world

    def test_update_success_writes_new_version(self):
        ops, env, _ = self._update_setup([True])
        ok, msg = ops.update("26.5", env)
        self.assertTrue(ok)
        self.assertEqual(env.read_text(), "VERSION=26.5\n")
        self.assertIn("26.5", msg)
        self.assertEqual(len(list((self.root / "backups").glob("world-*.tar.gz"))), 1)

    def test_update_failure_restores_version_and_world(self):
        ops, env, world = self._update_setup([False, True])
        ok, msg = ops.update("26.5", env)
        self.assertFalse(ok)
        self.assertEqual(env.read_text(), "VERSION=26.4\n")
        self.assertEqual((world / "level.dat").read_text(), "w1")
        self.assertIn("26.4", msg)


    def test_backup_failure_leaves_no_partial_file(self):
        ops = make(self.root)
        with mock.patch("tarfile.TarFile.add", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                ops.backup()
        self.assertEqual(list((self.root / "backups").iterdir()), [])

    def test_update_rollback_aborts_if_stop_fails(self):
        ops, env, world = self._update_setup([False])
        ops.run.fail_on = "stop"
        ok, msg = ops.update("26.5", env)
        self.assertFalse(ok)
        self.assertTrue(world.exists())  # nothing deleted while server may still run
        self.assertIn("world-2026-12-20-0500.tar.gz", msg)

    def test_update_rollback_keeps_failed_world_when_restore_fails(self):
        ops, env, world = self._update_setup([False])
        real_on_up = ops.run.outputs["up -d"]

        def corrupt_backup_then_up():
            for b in (self.root / "backups").glob("world-*.tar.gz"):
                b.write_bytes(b"not a tarball")
            return real_on_up()

        ops.run.outputs["up -d"] = corrupt_backup_then_up
        ok, msg = ops.update("26.5", env)
        self.assertFalse(ok)
        self.assertIn("world-2026-12-20-0500.tar.gz", msg)
        failed = list((self.root / "archive").glob("world-failed-*"))
        self.assertEqual(len(failed), 1)
        self.assertEqual((failed[0] / "level.dat").read_text(), "upgraded")


if __name__ == "__main__":
    unittest.main()
