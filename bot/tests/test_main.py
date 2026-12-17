import unittest
from pathlib import Path

from mcbot.main import handle, handle_callback, monitor_tick, process_update, weekly
from mcbot.ops import BusyError
from mcbot.versions import UpgradeCheckError

OWNER = 111


class FakeOps:
    def __init__(self, fail_backup=False, changed=True):
        self.calls = []
        self.fail_backup = fail_backup
        self.changed = changed

    def needs_backup(self):
        return self.changed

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
        return {"state": "running", "detail": "Up 1 hour", "error": None,
                "players": {"online": 1, "max": 20, "names": ["Alice"]}}

    def backups(self):
        return [Path("world-2026-12-20-0500.tar.gz"), Path("world-2026-12-13-0500.tar.gz")]

    def players(self):
        return {"online": 2, "max": 20, "names": ["Alice", "Bob"]}

    def kick(self, name):
        self.calls.append(("kick", name))

    def reset_password(self, name):
        self.calls.append(("reset_password", name))

    def restore_backup(self, name):
        self.calls.append(("restore", name))
        return {"backup": Path(name), "archived": Path("world-before-restore-x"), "running": True}

    def worlds(self):
        return [{"name": "halloween", "size_mb": 95.0, "mtime": 1700000000},
                {"name": "world-2026-12-20-1100", "size_mb": 180.0, "mtime": 1700000000}]

    def world_info(self, name):
        return next(w for w in self.worlds() if w["name"] == name)

    def live_world_mb(self):
        return 2.4

    def switch_world(self, name):
        self.calls.append(("switch", name))
        return {"switched_to": name, "archived": Path("world-2026-12-21-0900"), "running": True}

    def delete_world(self, name):
        self.calls.append(("delete_world", name))

    def delete_backup(self, name):
        self.calls.append(("delete_backup", name))

    def load(self):
        return {"cpu": "3%", "mem": "1.2GiB / 4GiB", "disk_free_gb": 700.0,
                "disk_total_gb": 788.0, "world_mb": 2.4}

    def restart(self):
        self.calls.append(("restart",))
        return {"ok": True, "seconds": 9, "error": None, "logs": None}

    def logs(self, n=30):
        return "log line"


def state(**kw):
    st = {"owner_id": OWNER, "env": Path("/nonexistent/.env"), "bot_username": "mc_bot",
          "version": lambda env: "26.4"}
    st.update(kw)
    return st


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
        self.assertEqual(reply.pre, "Set the time to 1000")
        self.assertIn("/time set day", reply.html)

    def test_resetworld_requires_confirm(self):
        ops, st = FakeOps(), state()
        reply = handle("/resetworld", OWNER, st, ops, now=100)
        self.assertIn("/confirm", reply.html)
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

    def test_unexpected_error_is_reported_not_raised(self):
        ops = FakeOps()
        ops.status = lambda: (_ for _ in ()).throw(RuntimeError("docker gone"))
        reply = handle("/status", OWNER, state(), ops, now=0)
        self.assertIn("docker gone", reply.html)

    def test_busy_reply_when_another_operation_runs(self):
        ops = FakeOps()
        ops.backup = lambda: (_ for _ in ()).throw(BusyError("x"))
        reply = handle("/backup", OWNER, state(), ops, now=0)
        self.assertIn("Busy", reply.html)

    def test_update_check_failure_is_not_reported_as_up_to_date(self):
        def boom(cur):
            raise UpgradeCheckError("offline")

        ops = FakeOps()
        st = state(find=boom, version=lambda env: "26.4")
        reply = handle("/update", OWNER, st, ops, now=0)
        self.assertIn("Couldn't check", reply.html)
        self.assertNotIn("Up to date", reply.html)

    def test_command_for_another_bot_is_ignored(self):
        ops = FakeOps()
        self.assertIsNone(handle("/status@OtherBot", OWNER, state(), ops, now=0))
        self.assertEqual(ops.calls, [])
        reply = handle("/status@mc_bot", OWNER, state(), ops, now=0)
        self.assertIn("online", reply.html)


class WeeklyTest(unittest.TestCase):
    def test_weekly_skips_backup_and_copy_when_world_unchanged(self):
        ops = FakeOps(changed=False)
        sent = self.run_weekly(ops, lambda cur: None)
        self.assertEqual(ops.calls, [])
        self.assertEqual(sent, [])

    def run_weekly(self, ops, find):
        sent = []
        weekly(ops, current="26.4", notify=sent.append, find=find)
        return sent

    def test_weekly_backs_up_prunes_and_notifies_only_when_upgrade(self):
        ops = FakeOps()
        sent = self.run_weekly(ops, lambda cur: "26.5")
        self.assertEqual(ops.calls, [("backup",), ("prune", 30)])
        self.assertEqual(len(sent), 1)
        self.assertIn("26.5", sent[0].html)
        self.assertIn("up:26.5", labels(sent[0]))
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
        self.assertIn("disk full", sent[0].pre)


def labels(msg):
    return [b[1] for row in (msg.buttons or []) for b in row]


class ButtonsTest(unittest.TestCase):
    def cb(self, data, ops, st=None, now=1000, sent_at=1000, user=OWNER):
        return handle_callback(data, user, st or state(), ops, now=now, sent_at=sent_at)

    def test_callback_from_stranger_does_nothing(self):
        ops = FakeOps()
        self.assertIsNone(self.cb("rw:ok", ops, user=999))
        self.assertEqual(ops.calls, [])

    def test_reset_button_after_window_expires(self):
        ops = FakeOps()
        reply = self.cb("rw:ok", ops, now=1061, sent_at=1000)
        self.assertNotIn(("reset_world",), ops.calls)
        self.assertIn("expired", reply.html.lower())

    def test_delete_world_asks_then_deletes_and_expires(self):
        ops = FakeOps()
        ask = self.cb("wd:halloween", ops)
        self.assertIn("wd!:halloween", labels(ask))
        self.cb("wd!:halloween", ops, now=1100, sent_at=1000)  # too late
        self.assertEqual(ops.calls, [])
        self.cb("wd!:halloween", ops, now=1010, sent_at=1000)
        self.assertIn(("delete_world", "halloween"), ops.calls)


class FlowTest(unittest.TestCase):
    """Every screen leads somewhere: home, lists, confirm, result, back."""

    def cb(self, data, ops, st=None, now=1000, sent_at=1000):
        return handle_callback(data, OWNER, st or state(), ops, now=now, sent_at=sent_at)

    def test_restart_asks_first(self):
        ops = FakeOps()
        ask = handle("/restart", OWNER, state(), ops, now=0)
        self.assertEqual(ops.calls, [])
        self.assertIn("rt!", labels(ask))
        done = self.cb("rt!", ops, now=1010, sent_at=1000)
        self.assertIn(("restart",), ops.calls)
        self.assertIn("lg:30", labels(done))
        self.assertIn("expired", self.cb("rt!", FakeOps(), now=1100, sent_at=1000).html.lower())

    def test_update_shows_the_target_then_updates(self):
        ops = FakeOps()
        ops.update = lambda target, env: ops.calls.append(("update", target)) or {
            "ok": True, "outcome": "updated", "old": "26.4", "target": target,
            "backup": Path("world-x.tar.gz"), "failed_world": None, "running": True,
            "logs": None, "error": None}
        st = state(find=lambda cur: "26.5")
        ask = handle("/update", OWNER, st, ops, now=0)
        self.assertEqual(ops.calls, [])
        self.assertIn("26.5", ask.html)
        self.assertIn("up!:26.5", labels(ask))
        self.cb("up!:26.5", ops, st, now=1010, sent_at=1000)
        self.assertIn(("update", "26.5"), ops.calls)

    def test_update_target_is_checked(self):
        ops = FakeOps()
        self.cb("up!:26.5;rm -rf", ops)
        self.assertEqual(ops.calls, [])


class MonitorOps(FakeOps):
    def __init__(self, healths, events=(), busy=False):
        super().__init__()
        self.healths = list(healths)
        self.events = list(events)
        self.busy = busy

    def is_busy(self):
        return self.busy

    def health(self):
        return self.healths.pop(0)

    def player_events(self, since):
        out, self.events = self.events, []
        return out


class MonitorTest(unittest.TestCase):
    def ticks(self, ops, n, events_on=False):
        mon, sent = {}, []
        for i in range(n):
            monitor_tick(ops, mon, sent.append, now=1000 + i * 30, events_on=events_on)
        return sent

    def test_one_bad_check_is_not_an_alert(self):
        sent = self.ticks(MonitorOps([("restarting", ""), ("running", "healthy")]), 2)
        self.assertEqual(sent, [])

    def test_down_alert_once_then_recovery(self):
        healths = [("exited", "")] * 4 + [("running", "healthy")]
        sent = self.ticks(MonitorOps(healths), 5)
        self.assertEqual(len(sent), 2)
        self.assertIn("down", sent[0].html.lower())
        self.assertIn("act:restart", labels(sent[0]))
        self.assertIn("back", sent[1].html.lower())

    def test_no_alerts_during_planned_operations(self):
        sent = self.ticks(MonitorOps([("exited", "")] * 5, busy=True), 5)
        self.assertEqual(sent, [])


def upd(uid_, text, date, update_id=1):
    return {"update_id": update_id,
            "message": {"from": {"id": uid_}, "chat": {"id": uid_}, "text": text, "date": date}}


class ProcessUpdateTest(unittest.TestCase):
    def run_updates(self, ops, updates, st=None):
        st = st or state()
        events = []
        for u in updates:
            process_update(u, st, ops,
                           send=lambda chat, text: events.append(("send", chat, text)),
                           save_offset=lambda off: events.append(("offset", off)))
        return events

    def test_non_owner_gets_nothing_but_offset_advances(self):
        events = self.run_updates(FakeOps(), [upd(999, "/status", 100, update_id=7)])
        self.assertEqual(events, [("offset", 8)])

    def test_offset_saved_before_command_runs(self):
        ops = FakeOps()
        order = []
        real = ops.status
        ops.status = lambda: order.append("ran") or real()
        st = state()
        process_update(upd(OWNER, "/status", 100, update_id=4), st, ops,
                       send=lambda c, t: None, save_offset=lambda off: order.append(("offset", off)))
        self.assertEqual(order, [("offset", 5), "ran"])

    def test_queued_late_confirm_uses_send_time(self):
        ops = FakeOps()
        # both processed back to back, but /confirm was SENT 120 s later
        self.run_updates(ops, [upd(OWNER, "/resetworld", 1000, 1), upd(OWNER, "/confirm", 1120, 2)])
        self.assertNotIn(("reset_world",), ops.calls)


class ProgressTest(unittest.TestCase):
    def stepping_ops(self):
        ops = FakeOps()
        ops.on_step = None

        def restart():
            ops.on_step("Restarting the server")
            ops.on_step("Waiting for the world to load")
            return {"ok": True, "seconds": 9, "error": None, "logs": None}
        ops.restart = restart

        def backup():
            ops.on_step("Saving the world")
            ops.on_step("Compressing the backup")
            return Path("/srv/minecraft/backups/world-x.tar.gz")
        ops.backup = backup
        return ops

    def test_draft_failure_falls_back_to_a_working_message(self):
        ops = self.stepping_ops()
        sent = []

        def broken(c, m):
            raise OSError("no drafts here")
        process_update(upd(OWNER, "/backup", 100), state(), ops,
                       send=lambda c, m: sent.append(m), save_offset=lambda o: None, draft=broken)
        self.assertEqual(len(sent), 2)
        self.assertIn("Backing up", sent[0].html)


if __name__ == "__main__":
    unittest.main()
