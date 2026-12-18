"""Server actions: status, restart, logs, backup, prune, reset, update.

Every action returns plain facts (paths, dicts); mcbot.format turns them into messages.
"""

import contextlib
import fcntl
import re
import shutil
import subprocess
import tarfile
import threading
import time
from datetime import datetime
from pathlib import Path

from .rcon import RconError
from .versions import read_env, read_version, write_env, write_version

RCON_NOISE = re.compile(r"Thread RCON Client /\S+ (started|shutting down)$")

FLUSH_TIMEOUT = 180  # "save-all flush" writes every loaded chunk; big worlds take a while
BACKUP_RE = re.compile(r"world-\d{4}-\d{2}-\d{2}-\d{4}\.tar\.gz")
WORLD_RE = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,49}")
NAME_RE = re.compile(r"[A-Za-z0-9_]{1,16}")
EVENT_RE = re.compile(r"\]: ([A-Za-z0-9_]{1,16}) (joined|left) the game")
PLAYERS_RE = re.compile(r"There are (\d+) of a max(?:imum)? of (\d+) players online:?\s*(.*)", re.S)


class BusyError(Exception):
    """Another backup, restart, reset or update is already running."""


def subprocess_run(cmd):
    p = subprocess.run(cmd, capture_output=True, text=True)
    return p.returncode, (p.stdout + p.stderr).strip()


def check_name(name):
    """Minecraft names are 1-16 letters, digits or _; anything else could smuggle RCON text."""
    if not NAME_RE.fullmatch(name or ""):
        raise ValueError(f"not a valid player name: {name!r}")
    return name


def parse_players(text):
    m = PLAYERS_RE.search(text or "")
    if not m:
        return None
    names = [n.strip() for n in m.group(3).split(",") if n.strip()]
    return {"online": int(m.group(1)), "max": int(m.group(2)), "names": names}


class Ops:
    def __init__(self, root, rcon, run=subprocess_run, now=datetime.now, sleep=time.sleep,
                 wait_for_lock=False):
        self.root = Path(root)
        self.rcon = rcon
        self.run = run
        self.now = now
        self.sleep = sleep
        self.wait_for_lock = wait_for_lock
        self._local = threading.local()  # on_step is per thread: chat and panel don't mix
        self._lock_depth = 0
        self._lock_file = None

    @property
    def on_step(self):
        """callable(text) told what a long action in this thread is doing now."""
        return getattr(self._local, "on_step", None)

    @on_step.setter
    def on_step(self, fn):
        self._local.on_step = fn

    @property
    def world(self):
        return self.root / "data" / "world"

    def _forget_map(self):
        """Drop BlueMap's tiles of the old world; it renders the new one from scratch."""
        shutil.rmtree(self.root / "data" / "bluemap" / "web" / "maps", ignore_errors=True)

    def compose(self, *args):
        step = {"stop": "Stopping the server", "up": "Starting the server",
                "restart": "Restarting the server"}.get(args[0] if args else "")
        if step:
            self._step(step)
        return self.run(["docker", "compose", "--project-directory", str(self.root), *args])

    def _step(self, text):
        if self.on_step:
            try:
                self.on_step(text)
            except Exception:  # progress display must never break the action
                pass

    def _stamp(self):
        return self.now().strftime("%Y-%m-%d-%H%M")

    def _since(self):
        return self.now().astimezone().isoformat(timespec="seconds")

    def _rcon_quiet(self, cmd, **kw):
        try:
            return self.rcon(cmd, **kw)
        except RconError:
            return None

    @contextlib.contextmanager
    def exclusive(self):
        """One server-changing action at a time, across the bot and the weekly job."""
        if self._lock_depth:
            self._lock_depth += 1
            try:
                yield
            finally:
                self._lock_depth -= 1
            return
        f = open(self.root / ".ops.lock", "w")
        try:
            flags = fcntl.LOCK_EX | (0 if self.wait_for_lock else fcntl.LOCK_NB)
            try:
                fcntl.flock(f, flags)
            except BlockingIOError:
                raise BusyError("another backup, restart, reset or update is running") from None
            self._lock_depth = 1
            try:
                yield
            finally:
                self._lock_depth = 0
                fcntl.flock(f, fcntl.LOCK_UN)
        finally:
            f.close()

    def is_busy(self):
        try:
            with self.exclusive():
                return False
        except BusyError:
            return True

    def _extract(self, backup):
        """Unpack a backup tarball into data/world (which must not exist)."""
        self._step("Unpacking the backup")
        restore = self.world.with_name("world.restore")
        shutil.rmtree(restore, ignore_errors=True)
        restore.mkdir()
        try:
            with tarfile.open(backup) as tar:
                if hasattr(tarfile, "data_filter"):  # Python >= 3.11.4
                    tar.extractall(restore, filter="data")
                else:
                    tar.extractall(restore)
            (restore / "world").rename(self.world)
            restore.rmdir()
        except Exception:
            shutil.rmtree(restore, ignore_errors=True)
            raise

    # ---- read-only -------------------------------------------------------

    def players(self):
        return parse_players(self.rcon("list"))

    def health(self):
        """(container state, healthcheck status) — ('missing', '') if there is no container."""
        code, out = self.run(["docker", "inspect", "-f",
                              "{{.State.Status}}|{{if .State.Health}}{{.State.Health.Status}}{{end}}", "mc"])
        if code != 0:
            return "missing", ""
        state, _, health = out.strip().partition("|")
        return state, health

    def stats(self):
        """(cpu, memory) as docker reports them, e.g. ('12.5%', '1.5GiB / 4GiB')."""
        code, out = self.run(["docker", "stats", "--no-stream", "--format",
                              "{{.CPUPerc}}|{{.MemUsage}}", "mc"])
        cpu, _, mem = out.strip().partition("|") if code == 0 else ("?", "", "?")
        return cpu or "?", mem or "?"

    def load(self):
        cpu, mem = self.stats()
        disk = shutil.disk_usage(self.root)
        world = sum(f.stat().st_size for f in self.world.rglob("*") if f.is_file()) if self.world.exists() else 0
        return {"cpu": cpu, "mem": mem, "disk_free_gb": disk.free / 1e9,
                "disk_total_gb": disk.total / 1e9, "world_mb": world / 1e6}

    def player_events(self, since):
        """[(joined|left, name)] from the server log since a unix timestamp."""
        _, out = self.run(["docker", "logs", "--since", str(int(since)), "mc"])
        return [(m.group(2), m.group(1)) for m in EVENT_RE.finditer(out)]

    def status(self):
        code, out = self.compose("ps", "--format", "{{.State}}|{{.Status}}", "mc")
        if code != 0:
            return {"state": "unknown", "detail": "", "players": None, "error": out}
        if not out.strip():
            return {"state": "stopped", "detail": "", "players": None, "error": None}
        state, _, detail = out.strip().splitlines()[0].partition("|")
        players = parse_players(self._rcon_quiet("list")) if state == "running" else None
        return {"state": state, "detail": detail, "players": players, "error": None}

    def logs(self, lines=30):
        # The bot checks the player list over RCON, and the server logs two
        # lines per connection; read extra so `lines` real lines remain.
        _, out = self.compose("logs", "--no-log-prefix", "--tail", str(lines * 10), "mc")
        kept = [l for l in out.splitlines() if not RCON_NOISE.search(l)]
        return "\n".join(kept[-lines:]) + ("\n" if kept else "")

    def wait_ready(self, since, timeout=300, interval=5):
        self._step("Waiting for the world to load")
        deadline = time.monotonic() + timeout
        while True:
            _, out = self.compose("logs", "--since", since, "mc")
            if "Done (" in out:
                return True
            if time.monotonic() >= deadline:
                return False
            self.sleep(interval)

    # ---- actions -----------------------------------------------------------

    def restart(self):
        with self.exclusive():
            started = time.monotonic()
            since = self._since()
            code, out = self.compose("restart", "mc")
            if code != 0:
                return {"ok": False, "seconds": 0, "error": out, "logs": None}
            ok = self.wait_ready(since)
            return {"ok": ok, "seconds": round(time.monotonic() - started),
                    "error": None, "logs": None if ok else self.logs(20)}

    def backup(self):
        """Archive data/world into backups/; pauses autosave while copying."""
        with self.exclusive():
            self._step("Saving the world")
            self._rcon_quiet("save-off")
            self._rcon_quiet("save-all flush", timeout=FLUSH_TIMEOUT)
            self._step("Compressing the backup")
            path = self.root / "backups" / f"world-{self._stamp()}.tar.gz"
            part = path.with_name(path.name + ".part")
            try:
                with tarfile.open(part, "w:gz") as tar:
                    tar.add(self.world, arcname="world")
                part.rename(path)
                return path
            except BaseException:
                part.unlink(missing_ok=True)
                raise
            finally:
                self._rcon_quiet("save-on")

    def kick(self, name, reason="Kicked by the admin"):
        return self.rcon(f"kick {check_name(name)} {reason}")

    def reset_password(self, name):
        """Delete the player's EasyAuth registration so they can /register again."""
        out = self.rcon(f"auth remove {check_name(name)}")
        self._rcon_quiet(f"kick {name} Your password was reset. Rejoin and /register a new one.")
        return out

    def restore_backup(self, name):
        """Archive the live world, put the named backup in its place, start."""
        backup = self._backup_path(name)
        with self.exclusive():
            code, out = self.compose("stop", "mc")
            if code != 0:
                raise RuntimeError(f"couldn't stop the server: {out}")
            archived = self.root / "archive" / f"world-before-restore-{self._stamp()}"
            if self.world.exists():
                shutil.move(str(self.world), str(archived))
            try:
                self._extract(backup)
            except Exception:
                if archived.exists():  # put the live world back so the server still works
                    shutil.move(str(archived), str(self.world))
                self.compose("up", "-d")
                raise
            self._forget_map()
            since = self._since()
            self.compose("up", "-d")
            return {"backup": backup, "archived": archived, "running": self.wait_ready(since)}

    def _backup_path(self, name):
        if not BACKUP_RE.fullmatch(name or "") or not (self.root / "backups" / name).is_file():
            raise ValueError(f"no backup called {name!r}")
        return self.root / "backups" / name

    def delete_backup(self, name):
        path = self._backup_path(name)
        with self.exclusive():
            path.unlink()

    # ---- archived worlds ----

    @staticmethod
    def _size_mb(path):
        return sum(f.stat().st_size for f in path.rglob("*") if f.is_file()) / 1e6

    def _archived(self, name):
        if not WORLD_RE.fullmatch(name or "") or ".." in name:
            raise ValueError(f"no archived world called {name!r}")
        path = self.root / "archive" / name
        if not path.is_dir():
            raise ValueError(f"no archived world called {name!r}")
        return path

    def worlds(self):
        """Archived worlds, newest first: [{name, size_mb, mtime}]."""
        base = self.root / "archive"
        found = [d for d in base.iterdir() if d.is_dir()] if base.exists() else []
        found.sort(key=lambda d: d.stat().st_mtime, reverse=True)
        return [{"name": d.name, "size_mb": self._size_mb(d), "mtime": d.stat().st_mtime} for d in found]

    def world_info(self, name):
        d = self._archived(name)
        return {"name": d.name, "size_mb": self._size_mb(d), "mtime": d.stat().st_mtime}

    def live_world_mb(self):
        return self._size_mb(self.world) if self.world.exists() else 0.0

    def switch_world(self, name):
        """Archive the live world and make the named archived world live."""
        target = self._archived(name)
        with self.exclusive():
            code, out = self.compose("stop", "mc")
            if code != 0:
                raise RuntimeError(f"couldn't stop the server: {out}")
            archived = self.root / "archive" / f"world-{self._stamp()}"
            if self.world.exists():
                shutil.move(str(self.world), str(archived))
            try:
                shutil.move(str(target), str(self.world))
            except Exception:
                if archived.exists() and not self.world.exists():
                    shutil.move(str(archived), str(self.world))
                self.compose("up", "-d")
                raise
            self._forget_map()
            since = self._since()
            self.compose("up", "-d")
            return {"switched_to": name, "archived": archived, "running": self.wait_ready(since)}

    def delete_world(self, name):
        path = self._archived(name)
        with self.exclusive():
            shutil.rmtree(path)

    def backups(self):
        return sorted((self.root / "backups").glob("world-*.tar.gz"))

    def needs_backup(self):
        """True when gameplay changed the world since the newest backup.

        Top-level files (level.dat, session.lock) are ignored: the server rewrites
        them on every autosave even when nobody plays."""
        existing = self.backups()
        if not existing:
            return True
        last = max(b.stat().st_mtime for b in existing)
        for f in self.world.rglob("*"):
            if f.parent != self.world and f.is_file() and f.stat().st_mtime > last:
                return True
        return False

    def prune_backups(self, days=30):
        cutoff = self.now().timestamp() - days * 86400
        removed = 0
        for f in self.backups():
            if f.stat().st_mtime < cutoff:
                f.unlink()
                removed += 1
        return removed

    def reset_world(self):
        """Stop, move the world into archive/, start (a fresh world generates)."""
        with self.exclusive():
            self.compose("stop", "mc")
            dest = self.root / "archive" / f"world-{self._stamp()}"
            if self.world.exists():
                shutil.move(str(self.world), str(dest))
            self._forget_map()
            self.compose("up", "-d")
            return dest

    def update(self, target, env, pins=None):
        """Back up, switch to `target` (and the mod builds in `pins`), start; on failure roll
        back version, mods and world.

        Returns a dict: ok, outcome (updated | no_version | stop_failed |
        restore_failed | rolled_back), old, target, backup, failed_world,
        running, logs, error.
        """
        with self.exclusive():
            old = read_version(env)
            old_pins = read_env(env).get("MOD_PINS", "")
            res = {"ok": False, "outcome": None, "old": old, "target": target, "backup": None,
                   "failed_world": None, "running": None, "logs": None, "error": None}
            if not old:
                res["outcome"] = "no_version"
                return res
            res["backup"] = backup = self.backup()
            write_version(env, target)
            if pins is not None:
                write_env(env, "MOD_PINS", pins)
            since = self._since()
            self.compose("up", "-d")
            if self.wait_ready(since):
                res.update(ok=True, outcome="updated", running=True)
                return res
            res["logs"] = self.logs(20)
            write_version(env, old)
            if pins is not None:
                write_env(env, "MOD_PINS", old_pins)
            code, out = self.compose("stop", "mc")
            if code != 0:
                res.update(outcome="stop_failed", error=out)
                return res
            failed = self.root / "archive" / f"world-failed-{self._stamp()}"
            if self.world.exists():
                shutil.move(str(self.world), str(failed))
                res["failed_world"] = failed
            try:
                self._extract(backup)
            except Exception as e:
                res.update(outcome="restore_failed", error=f"{type(e).__name__}: {e}", running=False)
                return res
            since = self._since()
            self.compose("up", "-d")
            res.update(outcome="rolled_back", running=self.wait_ready(since))
            return res
