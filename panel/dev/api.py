"""Local backend for panel development: the real API (mcbot.web) over demo data.

    python3 panel/dev/api.py      # then: cd panel && pnpm dev

Prints the VITE_INIT_DATA line the dev build needs (a login signed with a dev token).
"""

import hashlib
import hmac
import json
import os
import random
import sys
import time
import urllib.parse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "bot"))
from mcbot import web  # noqa: E402

TOKEN, OWNER = "1:dev", 42
NOW = time.time()


def stamp(hours_ago, prefix="world-"):
    return prefix + time.strftime("%Y-%m-%d-%H%M", time.localtime(NOW - hours_ago * 3600))


class DemoOps:
    # DEMO_ROOT may hold registries/<version>.json copied from a real server, for the console's pickers
    root = Path(os.environ.get("DEMO_ROOT", "."))

    def __init__(self):
        self.names = ["Rafi", "Nadia", "Tanvir"]
        self.backup_names = [stamp(h) + ".tar.gz" for h in (2, 26, 50, 74, 170, 338)]
        self.world_list = [{"name": stamp(30, "world-before-restore-"), "size_mb": 182.0, "mtime": NOW - 30 * 3600},
                           {"name": "halloween", "size_mb": 96.4, "mtime": NOW - 900 * 3600},
                           {"name": stamp(1300), "size_mb": 41.2, "mtime": NOW - 1300 * 3600}]
        self.on_step = None
        self.game = {"difficulty": "easy", **{r: "true" for r in web.GAMERULES}, "keep_inventory": "false"}

    def run(self, cmd):
        return 1, "the demo has no docker"

    def rcon(self, cmd, **kw):
        """Just enough of the server console for the panel."""
        words = cmd.split()
        if words == ["tick", "query"]:
            return ("The game is running normallyTarget tick rate: 20.0 per second.\n"
                    f"Average time per tick: {random.uniform(2, 9):.1f}ms (Target: 50.0ms)")
        if words[0] == "difficulty":
            if len(words) > 1:
                self.game["difficulty"] = words[1]
            return f"The difficulty is {self.game['difficulty'].capitalize()}"
        if words[0] == "gamerule":
            if len(words) > 2:
                self.game[words[1]] = words[2]
            return f"Game rule {words[1]} is currently set to {self.game[words[1]]}"
        if words[0] == "help":  # Minecraft runs the usages together with no separator
            usages = {"give": ["/give <targets> <item> [<count>]"],
                      "time": ["/time set (<time>|<timemarker>)", "/time add <time>", "/time query (time|gametime)"],
                      "tp": ["/tp (<location>|<destination>|<targets>)"], "gamemode": ["/gamemode <gamemode> [<target>]"],
                      "weather": ["/weather (clear|rain|thunder)"], "gamerule": ["/gamerule <rule> [<value>]"]}
            if len(words) > 1:
                return "".join(usages.get(words[1], []))
            return "".join(u[0].split(" (")[0].split(" <")[0] + " ..." for u in usages.values())
        return f"Ran: {cmd}"

    def status(self):
        return {"state": "running", "detail": "Up 3 hours (healthy)", "error": None,
                "players": {"online": len(self.names), "max": 20, "names": list(self.names)}}

    def players(self):
        return self.status()["players"]

    def stats(self):
        return f"{random.uniform(18, 46):.1f}%", f"{random.uniform(2.1, 2.4):.2f}GiB / 4GiB"

    def is_busy(self):
        return False

    def backups(self):
        return [Path(n) for n in self.backup_names]

    def worlds(self):
        return self.world_list

    def live_world_mb(self):
        return 214.7

    def logs(self, n):
        if os.environ.get("DEMO_LOG"):  # a saved server log, to try the formatting on real lines
            return "\n".join(Path(os.environ["DEMO_LOG"]).read_text().splitlines()[-n:])
        lines = []
        for i in range(n):
            t = time.strftime("%H:%M:%S", time.localtime(NOW - (n - i) * 37))
            kind = random.choice(["INFO"] * 8 + ["WARN"])
            msg = random.choice(["Saving chunks for level 'ServerLevel[world]'", "Rafi joined the game",
                                 "Can't keep up! Is the server overloaded? Running 2104ms behind",
                                 "Nadia has made the advancement [Stone Age]", "ThreadedAnvilChunkStorage: All chunks are saved"])
            lines.append(f"[{t}] [Server thread/{kind}]: {msg}")
        return "\n".join(lines)

    # actions
    def restart(self):
        self._steps("Restarting the server", "Waiting for the world to load")
        return {"ok": True, "seconds": 41, "error": None, "logs": None}

    def backup(self):
        self._steps("Saving the world", "Compressing the backup")
        name = stamp(0) + ".tar.gz"
        self.backup_names.insert(0, name)
        return Path(name)

    def restore_backup(self, name):
        self._steps("Stopping the server", "Unpacking the backup", "Starting the server", "Waiting for the world to load")
        return {"backup": Path(name), "archived": Path(stamp(0, "world-before-restore-")), "running": True}

    def delete_backup(self, name):
        self.backup_names.remove(name)

    def switch_world(self, name):
        self._steps("Stopping the server", "Starting the server", "Waiting for the world to load")
        return {"switched_to": name, "archived": Path(stamp(0)), "running": True}

    def delete_world(self, name):
        self.world_list = [w for w in self.world_list if w["name"] != name]

    def reset_world(self):
        self._steps("Stopping the server", "Starting the server")
        return Path(stamp(0))

    def kick(self, name):
        self.names.remove(name)

    def reset_password(self, name):
        pass

    def update(self, target, env):
        self._steps("Saving the world", "Compressing the backup", "Starting the server", "Waiting for the world to load")
        return {"ok": True, "outcome": "updated", "old": "26.4", "target": target, "backup": Path(stamp(0) + ".tar.gz"),
                "failed_world": None, "running": True, "logs": None, "error": None}

    def _steps(self, *steps):
        for s in steps:
            if self.on_step:
                self.on_step(s)
            time.sleep(1.4)


def init_data():
    fields = {"auth_date": str(int(time.time())), "query_id": "dev",
              "user": json.dumps({"id": OWNER, "first_name": "Dev"})}
    check = "\n".join(f"{k}={v}" for k, v in sorted(fields.items()))
    secret = hmac.new(b"WebAppData", TOKEN.encode(), hashlib.sha256).digest()
    fields["hash"] = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
    return urllib.parse.urlencode(fields)


if __name__ == "__main__":
    ops = DemoOps()
    seen = web.Seen(Path("/nonexistent/players.json"))
    seen.data = {"Rafi": {"first": NOW - 20 * 86400, "last": NOW, "secs": 41 * 3600},
                 "Nadia": {"first": NOW - 9 * 86400, "last": NOW, "secs": 12 * 3600},
                 "Tanvir": {"first": NOW - 2 * 86400, "last": NOW, "secs": 3 * 3600},
                 "Mitu": {"first": NOW - 30 * 86400, "last": NOW - 2 * 86400, "secs": 25 * 3600},
                 "Sakib": {"first": NOW - 5 * 86400, "last": NOW - 7200, "secs": 50 * 60}}
    history = web.History(seen=seen)
    for i in range(720, 0, -1):  # a believable day: busier around lunch and evening
        t = NOW - i * 120
        hour = time.localtime(t).tm_hour
        busy = 6 if 12 <= hour <= 14 else 8 if 18 <= hour <= 22 else 1 if 9 <= hour <= 17 else 0
        history.add(t, random.uniform(10, 40), random.uniform(1.9, 2.5), max(0, busy + random.randint(-1, 1)))
    state = {"owner_id": OWNER, "env": Path("/nonexistent"), "version": lambda env: "26.4",
             "name": "Demo server", "address": "mc.example.com",
             "find": lambda cur: "26.5", "notify_file": Path("/tmp/mcbot-dev-notify")}
    web.serve(web.Panel(ops, state, TOKEN, OWNER, history), "127.0.0.1", 8095)
    Path(__file__).with_name(".env.development.local").write_text(f"VITE_INIT_DATA={init_data()}\n")
    print("dev API on http://127.0.0.1:8095 (login written to panel/dev/.env.development.local)")
    while True:
        time.sleep(3600)
