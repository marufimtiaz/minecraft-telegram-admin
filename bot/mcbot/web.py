"""JSON API for the control panel (a Telegram Mini App; the app is in /panel).

Caddy (deploy/panel) terminates TLS, serves the built app and proxies /api here. Every API call carries
Telegram's signed initData; only the owner's account gets in. Actions reuse
the bot's own button handlers, so chat and panel behave the same.
"""

import calendar
import collections
import hashlib
import hmac
import json
import os
import re
import shutil
import tempfile
import threading
import time
import urllib.parse
import zipfile
from datetime import datetime
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import format as fmt
from .main import VERSION_RE, _version, handle, handle_callback
from .versions import UpgradeCheckError, find_upgrade
from .ops import BACKUP_RE, NAME_RE, WORLD_RE
from .rcon import RconError
from .telegram import visible

LOGIN_MAX_AGE = 86400
UNITS = {"B": 1e-9, "KiB": 2**10 / 2**30, "kB": 1e3 / 2**30, "MiB": 2**20 / 2**30,
         "MB": 1e6 / 2**30, "GiB": 1.0, "GB": 1e9 / 2**30, "TiB": 2**10}

# What the panel may ask for, and how it names the action while running and once done.
ACTIONS = [
    (r"act:restart", "Restarting the server", "Server restarted"),
    (r"/backup", "Backing up the world", "Backup made"),
    (rf"up!:{VERSION_RE.pattern}", "Updating Minecraft", "Minecraft updated"),
    (r"rw:ok", "Starting a new world", "New world started"),
    (rf"rs!:{BACKUP_RE.pattern}", "Restoring a backup", "Backup restored"),
    (rf"bd!:{BACKUP_RE.pattern}", "Deleting a backup", "Backup deleted"),
    (rf"ws!:{WORLD_RE.pattern}", "Switching worlds", "Switched worlds"),
    (rf"wd!:{WORLD_RE.pattern}", "Deleting a world", "World deleted"),
    (rf"kick:{NAME_RE.pattern}", "Kicking a player", "Player kicked"),
    (rf"rp!:{NAME_RE.pattern}", "Resetting a password", "Password reset"),
]

# Game rules the panel shows as switches (names as of Minecraft 26).
GAMERULES = ["keep_inventory", "advance_time", "advance_weather", "spawn_mobs", "mob_griefing",
             "pvp", "fall_damage", "spawn_phantoms", "immediate_respawn"]
COLOR_CODES = re.compile("\u00a7.")


def parse_tick(text):
    """'tick query' output -> {'tps', 'mspt', 'rate', 'note'}, or None."""
    mspt = re.search(r"Average time per tick: ([\d.]+)ms", text or "")
    if not mspt:
        return None
    rate = re.search(r"Target tick rate: ([\d.]+)", text)
    rate, mspt = float(rate.group(1)) if rate else 20.0, float(mspt.group(1))
    return {"tps": round(min(rate, 1000 / mspt) if mspt else rate, 1), "mspt": mspt, "rate": rate,
            "note": text.split("Target tick rate")[0].strip().rstrip(".")}


def _read_json(path, default):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return default


class Seen:
    """Who has played and for how long, kept from the regular player-list checks."""

    def __init__(self, path):
        self.path = path
        self.data = _read_json(path, {})
        self.prev = None

    def update(self, names, now):
        # count the time since the last check, unless the bot was down in between
        step = min(now - self.prev, 300) if self.prev else 0
        self.prev = now
        for name in names:
            p = self.data.setdefault(name, {"first": int(now), "last": int(now), "secs": 0})
            p["last"], p["secs"] = int(now), int(p["secs"] + step)
        if names:
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.data))
            tmp.replace(self.path)

def known_players(data, seen):
    """Everyone who has joined. The game's own records (its name cache and play-time stats) catch
    short visits that fall between the panel's checks; `seen` remembers when the panel first saw them."""
    known = {n: dict(v) for n, v in seen.items()}
    for u in _read_json(data / "usercache.json", []):
        try:  # the cache entry expires one month after the last login
            exp = datetime.strptime(u["expiresOn"], "%Y-%m-%d %H:%M:%S %z")
            y, m = (exp.year, exp.month - 1) if exp.month > 1 else (exp.year - 1, 12)
            last = int(exp.replace(year=y, month=m, day=min(exp.day, calendar.monthrange(y, m)[1])).timestamp())
            name = u["name"]
        except (KeyError, ValueError, TypeError):
            continue
        stats = _read_json(data / "world" / "players" / "stats" / f"{u.get('uuid')}.json", {})
        ticks = stats.get("stats", {}).get("minecraft:custom", {}).get("minecraft:play_time", 0) if isinstance(stats, dict) else 0
        p = known.setdefault(name, {"first": last, "last": last, "secs": 0})  # first: the earliest login on record
        p["last"] = max(p["last"], last)
        p["secs"] = max(p.get("secs", 0), int(ticks) // 20)
    return [{"name": n, **v} for n, v in known.items()]


# summonable things that have no spawn egg
SUMMON_EXTRAS = ["lightning_bolt", "tnt", "firework_rocket", "armor_stand", "item_frame", "boat", "minecart",
                 "ender_dragon", "wither", "iron_golem", "snow_golem", "falling_block", "experience_orb"]


def build_registries(root, version, run):
    """Every item, mob, effect, enchantment, structure and biome of this Minecraft version, for the
    panel's pickers. Asks the game itself (its data export, ~20 s once per version) and caches the result."""
    cache = root / "registries" / f"{version}.json"
    if cache.is_file():
        return json.loads(cache.read_text())
    data = root / "data"
    bundler = next((p for p in (data / ".fabric" / "server" / f"{version}-server.jar",
                                data / f"minecraft_server.{version}.jar") if p.is_file()), None)
    if bundler is None:
        raise RuntimeError(f"can't find the Minecraft {version} server jar")
    code, image = run(["docker", "inspect", "-f", "{{.Config.Image}}", "mc"])
    if code != 0:
        raise RuntimeError(image)
    with tempfile.TemporaryDirectory() as tmp:
        code, out = run(["docker", "run", "--rm", "--entrypoint", "java", "-w", "/work", "-v", f"{tmp}:/work",
                         "-v", f"{bundler}:/server.jar:ro", image.strip(), "-Xmx1G",
                         "-DbundlerMainClass=net.minecraft.data.Main", "-jar", "/server.jar",
                         "--reports", "--output", "/work/out"])
        report = Path(tmp) / "out" / "reports" / "registries.json"
        if not report.is_file():
            raise RuntimeError(f"the data export failed: {out[-300:]}")
        reg = json.loads(report.read_text())

    def ids(key):
        return sorted(k.removeprefix("minecraft:") for k in reg[f"minecraft:{key}"]["entries"])

    # enchantments, structures and biomes are data files inside the game jar (nested in the bundler)
    with zipfile.ZipFile(bundler) as outer:
        inner = next(n for n in outer.namelist() if re.fullmatch(r"META-INF/versions/.+/server-.+\.jar", n))
        with zipfile.ZipFile(outer.open(inner)) as jar:
            names = jar.namelist()

    def files(folder):
        prefix = f"data/minecraft/{folder}/"
        return sorted(n[len(prefix):-5] for n in names
                      if n.startswith(prefix) and n.endswith(".json") and "/" not in n[len(prefix):])

    items = ids("item")
    eggs = [i.removesuffix("_spawn_egg") for i in items if i.endswith("_spawn_egg")]
    out = {"items": [i for i in items if i != "air"], "blocks": ids("block"), "effects": ids("mob_effect"),
           "mobs": sorted(set(eggs + SUMMON_EXTRAS) & set(ids("entity_type"))),
           "enchantments": files("enchantment"), "biomes": files("worldgen/biome"),
           "structures": [f"#{t}" for t in files("tags/worldgen/structure") if not t.startswith(("on_", "cats_"))]
                         + files("worldgen/structure")}
    cache.parent.mkdir(exist_ok=True)
    cache.write_text(json.dumps(out))
    return out


def check_init_data(init_data, token, now=None, max_age=LOGIN_MAX_AGE):
    """Telegram's signed Mini App login: the user dict if genuine and fresh, else None."""
    try:
        fields = dict(urllib.parse.parse_qsl(init_data, keep_blank_values=True, strict_parsing=True))
    except ValueError:
        return None
    given = fields.pop("hash", "")
    check = "\n".join(f"{k}={v}" for k, v in sorted(fields.items()))
    secret = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
    expected = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
    if not given or not hmac.compare_digest(given, expected):
        return None
    try:
        if (time.time() if now is None else now) - int(fields["auth_date"]) > max_age:
            return None
        return json.loads(fields["user"])
    except (KeyError, ValueError):
        return None


def parse_cpu(text):
    try:
        return float(text.strip().rstrip("%"))
    except ValueError:
        return None


def parse_mem(text):
    """docker's '512MiB / 4GiB' -> (0.5, 4.0) in GiB."""
    vals = re.findall(r"([\d.]+)\s*([KMGT]?i?B|kB)", text)
    if len(vals) != 2:
        return None, None
    try:
        return tuple(round(float(n) * UNITS.get(u, 1.0), 2) for n, u in vals)
    except ValueError:
        return None, None


class History:
    """A day of (time, cpu %, memory GiB, players) samples for the charts."""

    def __init__(self, every=120, seen=None):
        self.every, self.seen = every, seen
        self.samples = collections.deque(maxlen=86400 // every)
        self.last = 0

    def add(self, t, cpu, mem, players):
        self.samples.append((int(t), cpu, mem, players))
        self.last = t

    def sample(self, ops, now):
        """Called by the monitor loop; records at most one sample per `every` seconds."""
        if now - self.last < self.every:
            return
        cpu, mem = ops.stats()
        try:
            p = ops.players()
        except RconError:
            p = None
        self.add(now, parse_cpu(cpu), parse_mem(mem)[0], p["online"] if p else None)
        if self.seen and p:
            self.seen.update(p["names"], now)


def _stamp_or_mtime(path):
    unix = fmt.stamp_unix(path.name)
    if unix:
        return unix
    try:
        return path.stat().st_mtime
    except OSError:
        return None


def _size_mb(path):
    try:
        return round(path.stat().st_size / 1e6, 1)
    except OSError:
        return None


class Panel:
    def __init__(self, ops, state, token, owner, history=None, spawn=None, clock=time.time):
        self.ops, self.state, self.token, self.owner = ops, state, token, owner
        self.history = history or History()
        self.spawn = spawn or (lambda fn: threading.Thread(target=fn, daemon=True).start())
        self.clock = clock
        self.job = None
        self._lock = threading.Lock()
        self._registry_lock = threading.Lock()

    # ---- API -------------------------------------------------------------

    def api(self, method, path, body, init_data):
        """-> (http status, JSON-able body)."""
        user = check_init_data(init_data, self.token, now=self.clock())
        if user is None:
            return 401, {"error": "Open the panel from the bot in Telegram."}
        if user.get("id") != self.owner:
            return 403, {"error": "This panel belongs to someone else."}
        url = urllib.parse.urlsplit(path)
        query = dict(urllib.parse.parse_qsl(url.query))
        route = (method, url.path)
        if route == ("GET", "/api/state"):
            return 200, self.get_state()
        if route == ("GET", "/api/backups"):
            return 200, [{"name": p.name, "unix": _stamp_or_mtime(p), "mb": _size_mb(p)}
                         for p in sorted(self.ops.backups(), key=lambda p: p.name, reverse=True)]
        if route == ("GET", "/api/worlds"):
            return 200, {"live_mb": self.ops.live_world_mb(), "worlds": [
                {"name": w["name"], "label": fmt.world_label(w["name"]),
                 "unix": fmt.stamp_unix(w["name"]) or w["mtime"], "mb": w["size_mb"]}
                for w in self.ops.worlds()]}
        if route == ("GET", "/api/logs"):
            n = min(int(query["n"]), 1000) if query.get("n", "").isdigit() else 200
            return 200, {"text": self.ops.logs(n)}
        if route == ("GET", "/api/update"):
            current = _version(self.state)
            try:
                target = self.state.get("find", find_upgrade)(current)
                return 200, {"current": current, "target": target, "error": None}
            except UpgradeCheckError as err:
                return 200, {"current": current, "target": None, "error": str(err)}
        if route == ("GET", "/api/players"):
            return 200, self.get_players()
        if route == ("GET", "/api/registries"):
            with self._registry_lock:  # the first call for a version takes ~20 s; don't run it twice
                try:
                    return 200, build_registries(self.ops.root, _version(self.state), self.ops.run)
                except (RuntimeError, OSError, ValueError, KeyError, StopIteration) as err:
                    return 503, {"error": f"Couldn't read the game's item list: {err}"}
        if route == ("GET", "/api/game"):
            try:
                rules = {r: self.ops.rcon(f"gamerule {r}").rsplit(" ", 1)[-1] for r in GAMERULES}
                difficulty = self.ops.rcon("difficulty").rsplit(" ", 1)[-1].lower()
            except RconError as err:
                return 503, {"error": str(err)}
            return 200, {"difficulty": difficulty, "rules": rules}
        if route == ("POST", "/api/command"):
            try:
                cmd = str(json.loads(body or b"{}")["command"]).strip().lstrip("/")
            except (ValueError, KeyError, TypeError):
                return 400, {"error": "Bad request."}
            if not cmd or len(cmd) > 1000 or "\n" in cmd:
                return 400, {"error": "That command can't be sent."}
            try:
                return 200, {"output": COLOR_CODES.sub("", self.ops.rcon(cmd))}
            except RconError as err:
                return 503, {"error": str(err)}
        if route == ("GET", "/api/job"):
            return 200, self.job
        if route == ("POST", "/api/action"):
            try:
                data = json.loads(body or b"{}")["data"]
            except (ValueError, KeyError, TypeError):
                return 400, {"error": "Bad request."}
            return self.start(data)
        return 404, {"error": "Not found."}

    def get_players(self):
        data = self.ops.root / "data"
        seen = self.history.seen.data if self.history.seen else {}
        return {"known": known_players(data, seen),
                "ops": [o["name"] for o in _read_json(data / "ops.json", [])],
                "banned": [{"name": b["name"], "reason": b.get("reason", "")}
                           for b in _read_json(data / "banned-players.json", [])]}

    def get_state(self):
        st = self.ops.status()
        cpu, mem = self.ops.stats() if st["state"] == "running" else ("?", "?")
        used, limit = parse_mem(mem)
        tick = None
        if st["state"] == "running":
            try:
                tick = parse_tick(self.ops.rcon("tick query"))
            except RconError:
                pass
        try:
            disk = shutil.disk_usage(self.ops.root)
            disk = {"free_gb": round(disk.free / 1e9, 1), "total_gb": round(disk.total / 1e9, 1)}
        except (AttributeError, OSError):
            disk = None
        return {"name": self.state.get("name") or fmt.DEFAULT_NAME, "address": self.state.get("address"),
                "status": st, "version": _version(self.state),
                "load": {"cpu": parse_cpu(cpu), "cores": os.cpu_count() or 1,
                         "mem": used, "mem_limit": limit, "disk": disk},
                "tick": tick, "history": list(self.history.samples), "job": self.job,
                "busy": self.ops.is_busy() if hasattr(self.ops, "is_busy") else False}

    # ---- actions ---------------------------------------------------------

    def start(self, data):
        titles = next((t for pat, *t in ACTIONS if isinstance(data, str) and re.fullmatch(pat, data)), None)
        if titles is None:
            return 400, {"error": "That action isn't allowed."}
        with self._lock:
            if self.job and not self.job["done"]:
                return 409, {"error": "Another action is still running."}
            self.job = job = {"id": (self.job or {}).get("id", 0) + 1, "title": titles[0], "done_title": titles[1], "data": data,
                              "step": None, "started": self.clock(), "done": False,
                              "ok": None, "result": None}
        self.spawn(lambda: self._run(job))
        return 200, job

    def _run(self, job):
        self.ops.on_step = lambda text: job.update(step=text)
        try:
            now, data = self.clock(), job["data"]
            if data.startswith("/"):
                msg = handle(data, self.owner, self.state, self.ops, now)
            else:
                msg = handle_callback(data, self.owner, self.state, self.ops, now, now)
            text = visible(msg.html) + (f"\n\n{msg.pre}" if msg.pre else "")
            ok = not text.lstrip().startswith(("❌", "⚠️", "⏳ Busy"))
            job.update(result=text.strip(), ok=ok)
        except Exception as exc:  # shown in the panel, never kills the server
            job.update(result=f"{type(exc).__name__}: {exc}", ok=False)
        finally:
            self.ops.on_step = None
            job.update(done=True, finished=self.clock())


def serve(panel, host, port):
    """Run the panel's HTTP server in a background thread."""

    class Handler(BaseHTTPRequestHandler):
        def _send(self, code, body, ctype="application/json"):
            data = body if isinstance(body, bytes) else json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _api(self, method):
            length = int(self.headers.get("Content-Length") or 0)
            if length > 4096:
                return self._send(413, {"error": "Too large."})
            body = self.rfile.read(length) if length else b""
            try:
                code, out = panel.api(method, self.path, body, self.headers.get("X-Init-Data", ""))
            except Exception as exc:
                code, out = 500, {"error": f"{type(exc).__name__}: {exc}"}
            self._send(code, out)

        def do_GET(self):
            return self._api("GET")

        def do_POST(self):
            return self._api("POST")

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer((host, port), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server
