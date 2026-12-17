import hashlib
import hmac
import json
import unittest
import urllib.parse

from mcbot import web
from test_main import OWNER, FakeOps, state

TOKEN = "123:abc"


def init_data(user_id=OWNER, auth_date=1000, token=TOKEN, tamper=False):
    fields = {"auth_date": str(auth_date), "query_id": "q1",
              "user": json.dumps({"id": user_id, "first_name": "M"})}
    check = "\n".join(f"{k}={v}" for k, v in sorted(fields.items()))
    secret = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
    fields["hash"] = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
    if tamper:
        fields["user"] = json.dumps({"id": 999, "first_name": "M"})
    return urllib.parse.urlencode(fields)


class InitDataTest(unittest.TestCase):
    def test_valid_signature_gives_the_user(self):
        self.assertEqual(web.check_init_data(init_data(), TOKEN, now=1100)["id"], OWNER)

    def test_tampered_or_foreign_data_is_rejected(self):
        self.assertIsNone(web.check_init_data(init_data(tamper=True), TOKEN, now=1100))
        self.assertIsNone(web.check_init_data(init_data(token="9:other"), TOKEN, now=1100))
        self.assertIsNone(web.check_init_data("", TOKEN, now=1100))
        self.assertIsNone(web.check_init_data("hash=zz&user=%7B%7D", TOKEN, now=1100))

    def test_stale_login_is_rejected(self):
        self.assertIsNone(web.check_init_data(init_data(auth_date=1000), TOKEN, now=1000 + 2 * 86400))


class PanelTest(unittest.TestCase):
    def setUp(self):
        self.ops = FakeOps()
        self.ops.stats = lambda: ("12.5%", "1.5GiB / 4GiB")
        self.panel = web.Panel(self.ops, state(), TOKEN, OWNER, spawn=lambda fn: fn(),
                               clock=lambda: 1100)

    def call(self, method, path, body=None, auth=None):
        auth = init_data() if auth is None else auth
        return self.panel.api(method, path, json.dumps(body).encode() if body else b"", auth)

    def test_requires_the_owners_telegram_login(self):
        self.assertEqual(self.call("GET", "/api/state", auth="")[0], 401)
        self.assertEqual(self.call("GET", "/api/state", auth=init_data(user_id=5))[0], 403)

    def test_state_has_status_load_and_players(self):
        code, body = self.call("GET", "/api/state")
        self.assertEqual(code, 200)
        self.assertEqual(body["status"]["state"], "running")
        self.assertEqual(body["version"], "26.4")
        self.assertEqual(body["status"]["players"]["names"], ["Alice"])
        self.assertEqual(body["load"]["cpu"], 12.5)
        self.assertIn("history", body)

    def test_lists(self):
        _, backups = self.call("GET", "/api/backups")
        self.assertEqual(backups[0]["name"], "world-2026-12-20-0500.tar.gz")
        self.assertIsInstance(backups[0]["unix"], (int, float))
        _, worlds = self.call("GET", "/api/worlds")
        self.assertEqual(worlds["live_mb"], 2.4)
        self.assertEqual(worlds["worlds"][0]["name"], "halloween")
        _, logs = self.call("GET", "/api/logs?n=50")
        self.assertEqual(logs["text"], "log line")

    def test_actions_run_as_a_job_with_the_bots_result_text(self):
        code, body = self.call("POST", "/api/action", {"data": "rs!:world-2026-12-20-0500.tar.gz"})
        self.assertEqual(code, 200)
        self.assertIn(("restore", "world-2026-12-20-0500.tar.gz"), self.ops.calls)
        _, job = self.call("GET", "/api/job")
        self.assertTrue(job["done"])
        self.assertIn("Restored", job["result"])

    def test_update_check_then_confirmed_update(self):
        self.panel.state["find"] = lambda cur: "26.5"
        code, body = self.call("GET", "/api/update")
        self.assertEqual(body, {"current": "26.4", "target": "26.5", "error": None})
        self.ops.update = lambda target, env: self.ops.calls.append(("update", target)) or {
            "ok": True, "outcome": "updated", "old": "26.4", "target": target, "backup": None,
            "failed_world": None, "running": True, "logs": None, "error": None}
        self.assertEqual(self.call("POST", "/api/action", {"data": "up!:26.5"})[0], 200)
        self.assertIn(("update", "26.5"), self.ops.calls)
        self.assertEqual(self.call("POST", "/api/action", {"data": "/update"})[0], 400)

    def test_only_known_actions_are_allowed(self):
        self.assertEqual(self.call("POST", "/api/action", {"data": "say hi"})[0], 400)
        self.assertEqual(self.call("POST", "/api/action", {"data": "rs!:../../etc"})[0], 400)
        self.assertEqual(self.ops.calls, [])

    def test_one_job_at_a_time(self):
        self.panel.job = {"id": 1, "done": False}
        self.assertEqual(self.call("POST", "/api/action", {"data": "act:restart"})[0], 409)


class HistoryTest(unittest.TestCase):
    def test_samples_are_kept_for_a_day(self):
        h = web.History(every=120)
        for i in range(800):
            h.add(i * 120, cpu=1.0, mem=2.0, players=i % 3)
        self.assertEqual(len(h.samples), 720)
        self.assertEqual(h.samples[-1][0], 799 * 120)

    def test_parse_docker_numbers(self):
        self.assertEqual(web.parse_mem("512MiB / 4GiB"), (0.5, 4.0))
        self.assertEqual(web.parse_mem("?"), (None, None))
        self.assertEqual(web.parse_cpu("12.5%"), 12.5)
        self.assertIsNone(web.parse_cpu("?"))


if __name__ == "__main__":
    unittest.main()
