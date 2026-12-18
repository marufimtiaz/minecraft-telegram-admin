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


if __name__ == "__main__":
    unittest.main()


class KnownPlayersTest(unittest.TestCase):
    def test_short_visits_come_from_the_games_records(self):
        import tempfile
        from datetime import datetime, timezone
        from pathlib import Path
        with tempfile.TemporaryDirectory() as d:
            data = Path(d)
            (data / "usercache.json").write_text(json.dumps([
                {"uuid": "u1", "name": "Quick", "expiresOn": "2027-03-31 10:00:00 +0000"}]))
            (data / "world/players/stats").mkdir(parents=True)
            (data / "world/players/stats/u1.json").write_text(json.dumps(
                {"stats": {"minecraft:custom": {"minecraft:play_time": 800}}}))
            known = web.known_players(data, {"Old": {"first": 1, "last": 5, "secs": 60}})
        by = {k["name"]: k for k in known}
        self.assertEqual(by["Quick"]["secs"], 40)
        self.assertEqual(by["Quick"]["last"], int(datetime(2027, 2, 28, 10, tzinfo=timezone.utc).timestamp()))
        self.assertEqual(by["Quick"]["first"], by["Quick"]["last"])
        self.assertEqual(by["Old"]["secs"], 60)
