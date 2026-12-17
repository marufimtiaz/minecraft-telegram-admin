import unittest
from pathlib import Path

from mcbot.main import handle, weekly

OWNER = 111


class FakeOps:
    def __init__(self, fail_backup=False):
        self.calls = []
        self.fail_backup = fail_backup

    def rcon(self, cmd):
        self.calls.append(("rcon", cmd))
        return "Set the time to 1000"

    def reset_world(self):
        self.calls.append(("reset_world",))
        return Path("/srv/minecraft/archive/world-x")

    def backup(self):
        self.calls.append(("backup",))
        if self.fail_backup:
            raise OSError("disk full")
        return Path("/srv/minecraft/backups/world-x.tar.gz")

    def prune_backups(self, days=30):
        self.calls.append(("prune", days))
        return 0

    def status(self):
        self.calls.append(("status",))
        return "running"


def state():
    return {"owner_id": OWNER, "env": Path("/nonexistent/.env")}


class HandleTest(unittest.TestCase):
    def test_non_owner_ignored(self):
        ops = FakeOps()
        self.assertIsNone(handle("/status", 999, state(), ops, now=0))
        self.assertIsNone(handle("/time set day", 999, state(), ops, now=0))
        self.assertEqual(ops.calls, [])

    def test_game_command_forwarded_over_rcon(self):
        ops = FakeOps()
        reply = handle("/time set day", OWNER, state(), ops, now=0)
        self.assertEqual(ops.calls, [("rcon", "time set day")])
        self.assertEqual(reply, "Set the time to 1000")

    def test_resetworld_requires_confirm(self):
        ops, st = FakeOps(), state()
        reply = handle("/resetworld", OWNER, st, ops, now=100)
        self.assertIn("/confirm", reply)
        self.assertEqual(ops.calls, [])
        handle("/confirm", OWNER, st, ops, now=150)
        self.assertEqual(ops.calls, [("reset_world",)])

    def test_confirm_after_60s_does_nothing(self):
        ops, st = FakeOps(), state()
        handle("/resetworld", OWNER, st, ops, now=100)
        handle("/confirm", OWNER, st, ops, now=161)
        self.assertEqual(ops.calls, [])
        handle("/confirm", OWNER, st, ops, now=162)  # pending was cleared
        self.assertEqual(ops.calls, [])

    def test_confirm_without_pending_reset_does_nothing(self):
        ops = FakeOps()
        handle("/confirm", OWNER, state(), ops, now=0)
        self.assertEqual(ops.calls, [])

    def test_unexpected_error_is_reported_not_raised(self):
        ops = FakeOps()
        ops.status = lambda: (_ for _ in ()).throw(RuntimeError("docker gone"))
        reply = handle("/status", OWNER, state(), ops, now=0)
        self.assertIn("docker gone", reply)


class WeeklyTest(unittest.TestCase):
    def run_weekly(self, ops, find):
        sent = []
        weekly(ops, current="26.4", notify=sent.append, find=find)
        return sent

    def test_weekly_backs_up_prunes_and_notifies_only_when_upgrade(self):
        ops = FakeOps()
        sent = self.run_weekly(ops, lambda cur: "26.5")
        self.assertEqual(ops.calls, [("backup",), ("prune", 30)])
        self.assertEqual(len(sent), 1)
        self.assertIn("26.5", sent[0])
        self.assertIn("/update", sent[0])
        self.assertEqual(self.run_weekly(FakeOps(), lambda cur: None), [])

    def test_weekly_backup_still_runs_when_version_check_fails(self):
        ops = FakeOps()

        def boom(cur):
            raise OSError("offline")

        sent = self.run_weekly(ops, boom)
        self.assertEqual(ops.calls, [("backup",), ("prune", 30)])
        self.assertEqual(sent, [])

    def test_weekly_reports_backup_failure_and_skips_prune(self):
        ops = FakeOps(fail_backup=True)
        sent = self.run_weekly(ops, lambda cur: None)
        self.assertEqual(ops.calls, [("backup",)])
        self.assertEqual(len(sent), 1)
        self.assertIn("disk full", sent[0])


if __name__ == "__main__":
    unittest.main()
