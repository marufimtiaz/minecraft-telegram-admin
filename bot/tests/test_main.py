import unittest
from pathlib import Path

from mcbot.main import handle, handle_callback, monitor_tick, process_update, weekly
from mcbot.ops import BusyError
from mcbot.telegram import render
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

    def test_confirm_without_pending_reset_does_nothing(self):
        ops = FakeOps()
        handle("/confirm", OWNER, state(), ops, now=0)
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

    def test_status_lists_players(self):
        reply = handle("/status", OWNER, state(version=lambda env: "26.4"), FakeOps(), now=0)
        self.assertIn("1/20", reply.html)
        self.assertIn("Alice", reply.html)
        self.assertIn("26.4", reply.html)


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


def styles(msg):
    return {b[1]: (b[2] if len(b) > 2 else None) for row in (msg.buttons or []) for b in row}


class ButtonsTest(unittest.TestCase):
    def cb(self, data, ops, st=None, now=1000, sent_at=1000, user=OWNER):
        return handle_callback(data, user, st or state(), ops, now=now, sent_at=sent_at)

    def test_callback_from_stranger_does_nothing(self):
        ops = FakeOps()
        self.assertIsNone(self.cb("rw:ok", ops, user=999))
        self.assertEqual(ops.calls, [])

    def test_resetworld_offers_confirm_and_cancel_buttons(self):
        reply = handle("/resetworld", OWNER, state(), FakeOps(), now=0)
        self.assertEqual(labels(reply), ["rw:ok", "x"])

    def test_reset_button_within_window_resets(self):
        ops = FakeOps()
        self.cb("rw:ok", ops, now=1030, sent_at=1000)
        self.assertIn(("reset_world",), ops.calls)

    def test_reset_button_after_window_expires(self):
        ops = FakeOps()
        reply = self.cb("rw:ok", ops, now=1061, sent_at=1000)
        self.assertNotIn(("reset_world",), ops.calls)
        self.assertIn("expired", reply.html.lower())

    def test_status_has_refresh_button_and_load(self):
        reply = handle("/status", OWNER, state(), FakeOps(), now=0)
        self.assertIn("st", labels(reply))
        self.assertIn("1.2GiB", reply.html)
        self.assertIn("2.4 MB", reply.html)

    def test_players_list_has_kick_and_reset_buttons(self):
        reply = handle("/players", OWNER, state(), FakeOps(), now=0)
        self.assertIn("kick:Alice", labels(reply))
        self.assertIn("rp:Bob", labels(reply))

    def test_kick_button_kicks(self):
        ops = FakeOps()
        self.cb("kick:Alice", ops)
        self.assertIn(("kick", "Alice"), ops.calls)

    def test_reset_password_asks_then_resets(self):
        ops = FakeOps()
        ask = self.cb("rp:Bob", ops)
        self.assertIn("rp!:Bob", labels(ask))
        self.assertEqual(ops.calls, [])
        self.cb("rp!:Bob", ops, now=1010, sent_at=1000)
        self.assertIn(("reset_password", "Bob"), ops.calls)

    def test_resetpass_command(self):
        ops = FakeOps()
        reply = handle("/resetpass Bob", OWNER, state(), ops, now=0)
        self.assertIn("rp!:Bob", labels(reply))

    def test_backups_list_has_one_button_per_backup(self):
        reply = handle("/backups", OWNER, state(), FakeOps(), now=0)
        self.assertEqual(labels(reply), ["b:world-2026-12-20-0500.tar.gz", "b:world-2026-12-13-0500.tar.gz", "home"])

    def test_backup_page_has_restore_delete_back(self):
        page = self.cb("b:world-2026-12-20-0500.tar.gz", FakeOps())
        self.assertEqual(labels(page), ["rs:world-2026-12-20-0500.tar.gz",
                                        "bd:world-2026-12-20-0500.tar.gz", "bl"])
        self.assertIn("2026-12-20 05:00", page.html)

    def test_delete_backup_asks_then_deletes(self):
        ops = FakeOps()
        ask = self.cb("bd:world-2026-12-20-0500.tar.gz", ops)
        self.assertIn("bd!:world-2026-12-20-0500.tar.gz", labels(ask))
        self.assertEqual(ops.calls, [])
        self.cb("bd!:world-2026-12-20-0500.tar.gz", ops, now=1010, sent_at=1000)
        self.assertIn(("delete_backup", "world-2026-12-20-0500.tar.gz"), ops.calls)

    def test_worlds_list_has_one_button_per_world(self):
        reply = handle("/worlds", OWNER, state(), FakeOps(), now=0)
        self.assertEqual(labels(reply), ["w:halloween", "w:world-2026-12-20-1100", "home"])
        self.assertIn("2.4 MB", reply.html)

    def test_world_page_has_switch_delete_back(self):
        page = self.cb("w:halloween", FakeOps())
        self.assertEqual(labels(page), ["ws:halloween", "wd:halloween", "wl"])
        self.assertIn("halloween", page.html)

    def test_switch_world_asks_then_switches(self):
        ops = FakeOps()
        ask = self.cb("ws:halloween", ops)
        self.assertIn("ws!:halloween", labels(ask))
        self.assertEqual(ops.calls, [])
        done = self.cb("ws!:halloween", ops, now=1010, sent_at=1000)
        self.assertIn(("switch", "halloween"), ops.calls)
        self.assertIn("world-2026-12-21-0900", done.html)

    def test_delete_world_asks_then_deletes_and_expires(self):
        ops = FakeOps()
        ask = self.cb("wd:halloween", ops)
        self.assertIn("wd!:halloween", labels(ask))
        self.cb("wd!:halloween", ops, now=1100, sent_at=1000)  # too late
        self.assertEqual(ops.calls, [])
        self.cb("wd!:halloween", ops, now=1010, sent_at=1000)
        self.assertIn(("delete_world", "halloween"), ops.calls)

    def test_buttons_are_colored_by_what_they_do(self):
        page = self.cb("w:halloween", FakeOps())
        self.assertEqual(styles(page), {"ws:halloween": "success", "wd:halloween": "danger", "wl": "primary"})
        ask = self.cb("wd:halloween", FakeOps())
        self.assertEqual(styles(ask)["wd!:halloween"], "danger")
        self.assertIsNone(styles(ask)["wl"])  # cancel stays plain
        self.assertEqual(styles(handle("/resetworld", OWNER, state(), FakeOps(), now=0))["rw:ok"], "danger")

    def test_times_show_in_the_readers_own_timezone(self):
        page = self.cb("w:halloween", FakeOps())
        self.assertRegex(page.html, r'<tg-time unix="\d+" format="[a-zA-Z]+">[^<]+</tg-time>')

    def test_age_reads_the_same_in_every_timezone(self):
        from mcbot.format import age
        self.assertEqual(age(1000, now=1030), "just now")
        self.assertEqual(age(0, now=600), "10 min ago")
        self.assertEqual(age(0, now=3 * 3600 + 5), "3 h ago")
        self.assertEqual(age(0, now=30 * 3600), "yesterday")
        self.assertEqual(age(0, now=5 * 86400 + 10), "5 days ago")

    def test_rich_lists_put_actions_in_each_row(self):
        import re
        reply = handle("/backups", OWNER, state(), FakeOps(), now=0)
        data = re.findall(r'data="([^"]+)"', reply.rich)
        self.assertEqual(data, ["rs:world-2026-12-20-0500.tar.gz", "bd:world-2026-12-20-0500.tar.gz",
                                "rs:world-2026-12-13-0500.tar.gz", "bd:world-2026-12-13-0500.tar.gz"])
        self.assertRegex(reply.rich, r'<tg-time unix="\d+" format="r">\d+ days ago</tg-time>')
        self.assertEqual([b[1] for r in reply.rich_buttons for b in r], ["home"])
        worlds = handle("/worlds", OWNER, state(), FakeOps(), now=0)
        self.assertIn('data="ws:halloween"', worlds.rich)
        self.assertIn("<b>halloween</b>", worlds.rich)
        players = handle("/players", OWNER, state(), FakeOps(), now=0)
        self.assertIn('data="kick:Alice"', players.rich)
        self.assertEqual([b[1] for r in players.rich_buttons for b in r], ["pl", "home"])

    def test_back_buttons_return_to_lists(self):
        self.assertIn("w:halloween", labels(self.cb("wl", FakeOps())))
        self.assertIn("b:world-2026-12-20-0500.tar.gz", labels(self.cb("bl", FakeOps())))

    def test_restore_asks_then_restores(self):
        ops = FakeOps()
        ask = self.cb("rs:world-2026-12-20-0500.tar.gz", ops)
        self.assertIn("rs!:world-2026-12-20-0500.tar.gz", labels(ask))
        self.assertEqual(ops.calls, [])
        self.cb("rs!:world-2026-12-20-0500.tar.gz", ops, now=1010, sent_at=1000)
        self.assertIn(("restore", "world-2026-12-20-0500.tar.gz"), ops.calls)

    def test_restore_command_asks_first(self):
        ops = FakeOps()
        reply = handle("/restore world-2026-12-20-0500.tar.gz", OWNER, state(), ops, now=0)
        self.assertIn("rs!:world-2026-12-20-0500.tar.gz", labels(reply))
        self.assertEqual(ops.calls, [])

    def test_cancel_button_returns_home(self):
        reply = self.cb("x", FakeOps())
        self.assertIn("Cancelled", reply.html)
        self.assertIn("bl", labels(reply))

    def test_alert_restart_button(self):
        ops = FakeOps()
        self.cb("act:restart", ops)
        self.assertIn(("restart",), ops.calls)

    def test_notify_toggle_persists(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            st = state(notify_file=Path(d) / "notify")
            handle("/notify off", OWNER, st, FakeOps(), now=0)
            self.assertEqual((Path(d) / "notify").read_text(), "off")
            reply = handle("/notify", OWNER, st, FakeOps(), now=0)
            self.assertIn("off", reply.html)


class FlowTest(unittest.TestCase):
    """Every screen leads somewhere: home, lists, confirm, result, back."""

    def cb(self, data, ops, st=None, now=1000, sent_at=1000):
        return handle_callback(data, OWNER, st or state(), ops, now=now, sent_at=sent_at)

    def test_start_is_a_home_screen(self):
        home = handle("/start", OWNER, state(), FakeOps(), now=0)
        for d in ("st", "pl", "bl", "wl", "lg:30"):
            self.assertIn(d, labels(home))
        self.assertEqual(labels(self.cb("home", FakeOps())), labels(home))

    def test_home_offers_the_panel_when_there_is_one(self):
        home = handle("/start", OWNER, state(panel_url="https://p"), FakeOps(), now=0)
        self.assertIn({"web_app": {"url": "https://p"}}, labels(home))

    def test_help_lists_commands_and_leads_home(self):
        reply = handle("/help", OWNER, state(), FakeOps(), now=0)
        self.assertIn("/backup", reply.html)
        self.assertIn("home", labels(reply))

    def test_lists_lead_home(self):
        for cmd in ("/status", "/players", "/backups", "/worlds", "/logs"):
            reply = handle(cmd, OWNER, state(), FakeOps(), now=0)
            keys = reply.rich_buttons if reply.rich_buttons is not None else reply.buttons
            self.assertIn("home", [b[1] for row in keys for b in row], cmd)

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

    def test_weekly_button_opens_the_update_prompt(self):
        self.assertIn("up!:26.5", labels(self.cb("up:26.5", FakeOps())))

    def test_new_world_result_leads_to_worlds(self):
        self.assertIn("wl", labels(self.cb("rw:ok", FakeOps())))

    def test_cancel_returns_to_the_list(self):
        self.assertEqual(labels(self.cb("rp:Bob", FakeOps()))[-1], "pl")

    def test_expired_offers_a_way_back(self):
        late = self.cb("bd!:world-2026-12-20-0500.tar.gz", FakeOps(), now=2000, sent_at=1000)
        self.assertIn("bl", labels(late))

    def test_results_lead_back(self):
        self.assertIn("bl", labels(self.cb("rs!:world-2026-12-20-0500.tar.gz", FakeOps())))
        self.assertIn("pl", labels(self.cb("rp!:Bob", FakeOps())))

    def test_resetpass_without_a_name_opens_players(self):
        reply = handle("/resetpass", OWNER, state(), FakeOps(), now=0)
        self.assertIn("rp:Alice", labels(reply))

    def test_logs_have_refresh_and_more(self):
        reply = handle("/logs", OWNER, state(), FakeOps(), now=0)
        for d in ("lg:30", "lg:100", "lg:300"):
            self.assertIn(d, labels(reply))
        self.assertIn("100", self.cb("lg:100", FakeOps()).html)

    def test_notify_is_a_toggle(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            st = state(notify_file=Path(d) / "notify")
            reply = handle("/notify", OWNER, st, FakeOps(), now=0)
            self.assertIn("nt:off", labels(reply))
            after = self.cb("nt:off", FakeOps(), st)
            self.assertEqual((Path(d) / "notify").read_text(), "off")
            self.assertIn("nt:on", labels(after))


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

    def test_unhealthy_counts_as_down(self):
        sent = self.ticks(MonitorOps([("running", "unhealthy")] * 3), 3)
        self.assertEqual(len(sent), 1)

    def test_no_alerts_during_planned_operations(self):
        sent = self.ticks(MonitorOps([("exited", "")] * 5, busy=True), 5)
        self.assertEqual(sent, [])

    def test_join_leave_pings_only_when_enabled(self):
        evts = [("joined", "Alice"), ("left", "Bob")]
        on = self.ticks(MonitorOps([("running", "healthy")], events=evts), 1, events_on=True)
        self.assertEqual(len(on), 1)
        self.assertIn("Alice", on[0].html)
        self.assertIn("Bob", on[0].html)
        off = self.ticks(MonitorOps([("running", "healthy")], events=evts), 1, events_on=False)
        self.assertEqual(off, [])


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

    def test_empty_reply_still_answers(self):
        ops = FakeOps()
        ops.rcon = lambda cmd: ""
        events = self.run_updates(ops, [upd(OWNER, "/say hi", 100)])
        sent = [render(m) for kind, _, m in [e for e in events if e[0] == "send"]]
        self.assertTrue(any("(no output)" in part for parts in sent for part in parts))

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

    def test_timely_confirm_resets(self):
        ops = FakeOps()
        self.run_updates(ops, [upd(OWNER, "/resetworld", 1000, 1), upd(OWNER, "/confirm", 1030, 2)])
        self.assertIn(("reset_world",), ops.calls)


class PanelCommandTest(unittest.TestCase):
    def test_panel_command_offers_an_open_button(self):
        reply = handle("/panel", OWNER, state(panel_url="https://p.example"), FakeOps(), now=0)
        self.assertEqual(reply.buttons[0][0][1], {"web_app": {"url": "https://p.example"}})

    def test_panel_command_without_a_panel(self):
        reply = handle("/panel", OWNER, state(), FakeOps(), now=0)
        self.assertIn("isn't set up", reply.html)


class TopicsTest(unittest.TestCase):
    def test_join_pings_can_go_to_their_own_topic(self):
        alerts, events = [], []
        ops = MonitorOps([("running", "healthy")], events=[("joined", "Alice")])
        monitor_tick(ops, {}, alerts.append, now=1000, events_on=True, notify_events=events.append)
        self.assertEqual(alerts, [])
        self.assertIn("Alice", events[0].html)

    def test_reply_goes_to_the_topic_the_command_came_from(self):
        sent = []
        u = upd(OWNER, "/status", 100)
        u["message"]["message_thread_id"] = 77
        process_update(u, state(), FakeOps(), send=lambda c, m, **kw: sent.append(kw),
                       save_offset=lambda o: None)
        self.assertEqual(sent, [{"thread": 77}])

    def test_topics_are_created_once_and_remembered(self):
        import tempfile
        from mcbot.main import ensure_topics
        made = []

        def create(name, color):
            made.append(name)
            return 100 + len(made)
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "topics.json"
            first = ensure_topics(create, f)
            again = ensure_topics(create, f)
        self.assertEqual(first, again)
        self.assertEqual(set(first), {"alerts", "events"})
        self.assertEqual(len(made), 2)

    def test_no_topics_when_telegram_refuses(self):
        import tempfile
        from mcbot.main import ensure_topics

        def create(name, color):
            raise OSError("topics are off")
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(ensure_topics(create, Path(d) / "topics.json"), {})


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

    def test_slow_command_streams_steps_as_a_draft_then_sends_result(self):
        ops = self.stepping_ops()
        drafts, sent = [], []
        process_update(upd(OWNER, "/backup", 100), state(), ops,
                       send=lambda c, m: sent.append(m), save_offset=lambda o: None,
                       draft=lambda c, m: drafts.append(m.html))
        self.assertTrue(any("Saving the world" in d for d in drafts))
        self.assertTrue(any("Compressing the backup" in d for d in drafts))
        self.assertEqual(len(sent), 1)           # only the result is kept in the chat
        self.assertIn("Backup saved", sent[0].html)
        self.assertIsNone(ops.on_step)           # hook removed afterwards

    def test_identical_progress_is_not_shown_twice(self):
        from mcbot.main import Progress
        shown = []
        p = Progress(shown.append, "Restarting", clock=lambda: 0)
        p.step("Stopping")
        p.refresh()
        p.step("Stopping")
        self.assertEqual(len(shown), 1)

    def test_draft_failure_falls_back_to_a_working_message(self):
        ops = self.stepping_ops()
        sent = []

        def broken(c, m):
            raise OSError("no drafts here")
        process_update(upd(OWNER, "/backup", 100), state(), ops,
                       send=lambda c, m: sent.append(m), save_offset=lambda o: None, draft=broken)
        self.assertEqual(len(sent), 2)
        self.assertIn("Backing up", sent[0].html)

    def test_slow_button_edits_its_message_with_steps(self):
        ops = self.stepping_ops()
        edits = []
        cq = {"update_id": 1, "callback_query": {
            "id": "q", "from": {"id": OWNER}, "data": "act:restart",
            "message": {"chat": {"id": OWNER}, "message_id": 5, "date": 100}}}
        process_update(cq, state(), ops, send=lambda c, m: None, save_offset=lambda o: None,
                       edit=lambda c, mid, m: edits.append(m.html), answer=lambda i: None)
        self.assertTrue(any("Waiting for the world to load" in h for h in edits))
        self.assertIn("restarted", edits[-1])


if __name__ == "__main__":
    unittest.main()
