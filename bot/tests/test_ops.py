import os
import tarfile
import tempfile
import time
import unittest
from unittest import mock
from datetime import datetime
from pathlib import Path

from mcbot.ops import BusyError, Ops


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
    def __init__(self, replies=None):
        self.calls = []
        self.kwargs = {}
        self.replies = replies or {}

    def __call__(self, cmd, **kw):
        self.calls.append(cmd)
        self.kwargs[cmd] = kw
        return self.replies.get(cmd, "ok")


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

    def test_long_actions_report_their_steps(self):
        run = FakeRun(outputs={"logs --since": "Done (3.1s)!"})
        ops = make(self.root, run=run)
        steps = []
        ops.on_step = steps.append
        ops.backup()
        self.assertEqual(steps, ["Saving the world", "Compressing the backup"])
        steps.clear()
        ops.reset_world()
        self.assertEqual(steps, ["Stopping the server", "Starting the server"])
        steps.clear()
        ops.restart()
        self.assertEqual(steps, ["Restarting the server", "Waiting for the world to load"])

    def test_step_hook_belongs_to_one_thread(self):
        import threading
        ops = make(self.root)
        mine = []
        ops.on_step = mine.append
        other = []
        t = threading.Thread(target=lambda: other.append(ops.on_step))
        t.start(); t.join()
        self.assertEqual(other, [None])

    def test_steps_are_optional(self):
        make(self.root).backup()  # no on_step set: nothing breaks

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
        res = ops.update("26.5", env)
        self.assertTrue(res["ok"])
        self.assertEqual((res["old"], res["target"], res["outcome"]), ("26.4", "26.5", "updated"))
        self.assertEqual(env.read_text(), "VERSION=26.5\n")
        self.assertEqual(len(list((self.root / "backups").glob("world-*.tar.gz"))), 1)

    def test_update_failure_restores_version_and_world(self):
        ops, env, world = self._update_setup([False, True])
        res = ops.update("26.5", env)
        self.assertFalse(res["ok"])
        self.assertEqual(res["outcome"], "rolled_back")
        self.assertTrue(res["running"])
        self.assertEqual(env.read_text(), "VERSION=26.4\n")
        self.assertEqual((world / "level.dat").read_text(), "w1")


    def test_backup_failure_leaves_no_partial_file(self):
        ops = make(self.root)
        with mock.patch("tarfile.TarFile.add", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                ops.backup()
        self.assertEqual(list((self.root / "backups").iterdir()), [])

    def test_update_rollback_aborts_if_stop_fails(self):
        ops, env, world = self._update_setup([False])
        ops.run.fail_on = "stop"
        res = ops.update("26.5", env)
        self.assertFalse(res["ok"])
        self.assertEqual(res["outcome"], "stop_failed")
        self.assertTrue(world.exists())  # nothing deleted while server may still run
        self.assertEqual(res["backup"].name, "world-2026-12-20-0500.tar.gz")

    def test_update_rollback_keeps_failed_world_when_restore_fails(self):
        ops, env, world = self._update_setup([False])
        real_on_up = ops.run.outputs["up -d"]

        def corrupt_backup_then_up():
            for b in (self.root / "backups").glob("world-*.tar.gz"):
                b.write_bytes(b"not a tarball")
            return real_on_up()

        ops.run.outputs["up -d"] = corrupt_backup_then_up
        res = ops.update("26.5", env)
        self.assertFalse(res["ok"])
        self.assertEqual(res["outcome"], "restore_failed")
        self.assertEqual(res["backup"].name, "world-2026-12-20-0500.tar.gz")
        failed = list((self.root / "archive").glob("world-failed-*"))
        self.assertEqual(len(failed), 1)
        self.assertEqual((failed[0] / "level.dat").read_text(), "upgraded")


    def test_status_running_with_players(self):
        run = FakeRun({"ps": "running|Up 3 hours (healthy)"})
        rcon = FakeRcon({"list": "There are 2 of a max of 20 players online: Alice, Bob"})
        st = make(self.root, run=run, rcon=rcon).status()
        self.assertEqual(st["state"], "running")
        self.assertEqual(st["detail"], "Up 3 hours (healthy)")
        self.assertEqual(st["players"], {"online": 2, "max": 20, "names": ["Alice", "Bob"]})

    def test_status_stopped(self):
        st = make(self.root, run=FakeRun({"ps": ""})).status()
        self.assertEqual(st["state"], "stopped")

    def test_status_docker_error_is_not_shown_as_state(self):
        st = make(self.root, run=FakeRun(fail_on="ps")).status()
        self.assertEqual(st["state"], "unknown")
        self.assertEqual(st["error"], "boom")

    def test_flush_uses_long_timeout(self):
        rcon = FakeRcon()
        make(self.root, rcon=rcon).backup()
        self.assertGreaterEqual(rcon.kwargs["save-all flush"].get("timeout", 0), 120)

    def test_update_refuses_without_version_line(self):
        ops = make(self.root)
        env = self.root / ".env"
        env.write_text("FOO=1\n")
        res = ops.update("26.5", env)
        self.assertFalse(res["ok"])
        self.assertEqual(res["outcome"], "no_version")
        self.assertEqual(env.read_text(), "FOO=1\n")
        self.assertEqual(list((self.root / "backups").iterdir()), [])

    def test_second_operation_is_refused_while_one_runs(self):
        ops = make(self.root)
        other = Ops(self.root, FakeRcon(), run=FakeRun(), now=lambda: FIXED, sleep=lambda s: None)
        with other.exclusive():
            with self.assertRaises(BusyError):
                ops.backup()
            with self.assertRaises(BusyError):
                ops.reset_world()

    def test_weekly_style_ops_waits_for_lock(self):
        import threading
        holder = make(self.root)
        waiter = Ops(self.root, FakeRcon(), run=FakeRun(), now=lambda: FIXED,
                     sleep=lambda s: None, wait_for_lock=True)
        got = []
        with holder.exclusive():
            t = threading.Thread(target=lambda: got.append(waiter.backup()))
            t.start()
            time.sleep(0.2)
            self.assertEqual(got, [])  # still waiting
        t.join(5)
        self.assertEqual(len(got), 1)


    def _touch(self, path, when):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("x")
        os.utime(path, (when, when))

    def test_needs_backup_when_there_are_no_backups(self):
        self.assertTrue(make(self.root).needs_backup())

    def test_no_backup_needed_when_only_level_dat_changed(self):
        ops = make(self.root)
        self._touch(self.root / "data/world/region/r.0.0.mca", 1000)
        self._touch(self.root / "backups/world-old.tar.gz", 2000)
        self._touch(self.root / "data/world/level.dat", 3000)  # autosave of game time only
        self.assertFalse(ops.needs_backup())

    def test_backup_needed_when_region_changed(self):
        ops = make(self.root)
        self._touch(self.root / "backups/world-old.tar.gz", 2000)
        self._touch(self.root / "data/world/region/r.0.0.mca", 3000)
        self.assertTrue(ops.needs_backup())

    # ---- restore / players / load / monitor ----

    def test_restore_archives_live_world_then_restores_backup(self):
        run = FakeRun({"logs": "Done (1.0s)!"})
        ops = make(self.root, run=run)
        backup = ops.backup()
        (self.root / "data/world/level.dat").write_text("w2")
        res = ops.restore_backup(backup.name)
        self.assertTrue(res["running"])
        self.assertEqual((self.root / "data/world/level.dat").read_text(), "w1")
        kept = res["archived"]
        self.assertEqual((kept / "level.dat").read_text(), "w2")
        self.assertTrue(kept.name.startswith("world-before-restore-"))
        self.assertEqual([c[4] for c in run.calls if c[4] in ("stop", "up")], ["stop", "up"])

    def test_restore_rejects_unknown_or_unsafe_names(self):
        ops = make(self.root)
        for bad in ("world-2026-12-20-0500.tar.gz", "../secrets/x", "x.tar.gz"):
            with self.assertRaises(ValueError):
                ops.restore_backup(bad)
        self.assertTrue((self.root / "data/world/level.dat").exists())

    def test_players_parsed_from_list(self):
        rcon = FakeRcon({"list": "There are 2 of a max of 20 players online: Alice, Bob_2"})
        self.assertEqual(make(self.root, rcon=rcon).players()["names"], ["Alice", "Bob_2"])

    def test_resetpass_removes_registration_and_kicks(self):
        rcon = FakeRcon()
        make(self.root, rcon=rcon).reset_password("Alice")
        self.assertEqual(rcon.calls[0], "auth remove Alice")
        self.assertTrue(rcon.calls[1].startswith("kick Alice"))

    def test_player_names_are_validated(self):
        rcon = FakeRcon()
        ops = make(self.root, rcon=rcon)
        for bad in ("Al ice", "x;stop", "a" * 17, ""):
            with self.assertRaises(ValueError):
                ops.reset_password(bad)
            with self.assertRaises(ValueError):
                ops.kick(bad)
        self.assertEqual(rcon.calls, [])

    def test_load_parses_docker_stats(self):
        run = FakeRun({"": "unused"})
        ops = make(self.root, run=run)
        ops.run = lambda cmd: (0, "3.25%|1.2GiB / 4GiB") if cmd[:2] == ["docker", "stats"] else (0, "")
        load = ops.load()
        self.assertEqual((load["cpu"], load["mem"]), ("3.25%", "1.2GiB / 4GiB"))
        self.assertGreater(load["disk_free_gb"], 0)
        self.assertGreater(load["world_mb"], 0)

    def test_health_reads_state_and_healthcheck(self):
        ops = make(self.root)
        ops.run = lambda cmd: (0, "running|unhealthy") if cmd[:2] == ["docker", "inspect"] else (0, "")
        self.assertEqual(ops.health(), ("running", "unhealthy"))
        ops.run = lambda cmd: (1, "Error: No such object: mc")
        self.assertEqual(ops.health(), ("missing", ""))

    def test_player_events_from_logs(self):
        log = ("[10:00:01] [Server thread/INFO]: Alice joined the game\n"
               "[10:00:02] [Server thread/INFO]: <Alice> hi\n"
               "[10:05:00] [Server thread/INFO]: Bob_2 left the game\n")
        ops = make(self.root)
        ops.run = lambda cmd: (0, log)
        self.assertEqual(ops.player_events(since=123), [("joined", "Alice"), ("left", "Bob_2")])

    def test_is_busy_while_an_operation_runs(self):
        ops = make(self.root)
        other = make_other(self.root)
        self.assertFalse(ops.is_busy())
        with other.exclusive():
            self.assertTrue(ops.is_busy())


    # ---- worlds ----

    def _archive(self, name, content="old"):
        d = self.root / "archive" / name
        d.mkdir(parents=True)
        (d / "level.dat").write_text(content)
        return d

    def test_worlds_lists_archived_world_folders(self):
        ops = make(self.root)
        self._archive("world-2026-12-20-1100")
        self._archive("halloween")
        (self.root / "archive" / "stray.txt").write_text("x")
        names = sorted(w["name"] for w in ops.worlds())
        self.assertEqual(names, ["halloween", "world-2026-12-20-1100"])

    def test_switch_world_swaps_live_and_archived(self):
        run = FakeRun({"logs": "Done (1.0s)!"})
        ops = make(self.root, run=run)
        self._archive("halloween", "spooky")
        res = ops.switch_world("halloween")
        self.assertTrue(res["running"])
        self.assertEqual((self.root / "data/world/level.dat").read_text(), "spooky")
        self.assertFalse((self.root / "archive/halloween").exists())
        self.assertEqual((res["archived"] / "level.dat").read_text(), "w1")
        self.assertEqual([c[4] for c in run.calls if c[4] in ("stop", "up")], ["stop", "up"])

    def test_switch_world_refuses_when_stop_fails(self):
        ops = make(self.root, run=FakeRun(fail_on="stop"))
        self._archive("halloween", "spooky")
        with self.assertRaises(RuntimeError):
            ops.switch_world("halloween")
        self.assertEqual((self.root / "data/world/level.dat").read_text(), "w1")
        self.assertTrue((self.root / "archive/halloween").exists())

    def test_delete_world_removes_only_that_archive(self):
        ops = make(self.root)
        self._archive("halloween")
        self._archive("keep")
        ops.delete_world("halloween")
        self.assertFalse((self.root / "archive/halloween").exists())
        self.assertTrue((self.root / "archive/keep").exists())

    def test_world_names_cannot_escape_archive(self):
        ops = make(self.root)
        for bad in ("../data", "..", ".", "", "a/b", "missing"):
            with self.assertRaises(ValueError):
                ops.delete_world(bad)
            with self.assertRaises(ValueError):
                ops.switch_world(bad)
        self.assertTrue((self.root / "data/world").exists())

    def test_delete_backup_removes_only_that_file(self):
        ops = make(self.root)
        b = ops.backup()
        ops.delete_backup(b.name)
        self.assertFalse(b.exists())
        with self.assertRaises(ValueError):
            ops.delete_backup("../secrets/rcon_password")


def make_other(root):
    return Ops(root, FakeRcon(), run=FakeRun(), now=lambda: FIXED, sleep=lambda s: None)


if __name__ == "__main__":
    unittest.main()
