"""Server actions: status, restart, logs, backup, prune, reset, update.

Every action returns plain facts (paths, dicts); mcbot.format turns them into messages.
"""

import contextlib
import fcntl
import re
import shutil
import subprocess
import tarfile
import time
from datetime import datetime
from pathlib import Path

from .rcon import RconError
from .versions import read_version, write_version

OFFSITE_BWLIMIT_KBPS = 5000  # keep the copy from crowding out players' traffic
FLUSH_TIMEOUT = 180  # "save-all flush" writes every loaded chunk; big worlds take a while
PLAYERS_RE = re.compile(r"There are (\d+) of a max(?:imum)? of (\d+) players online:?\s*(.*)", re.S)


class BusyError(Exception):
    """Another backup, restart, reset or update is already running."""


def subprocess_run(cmd):
    p = subprocess.run(cmd, capture_output=True, text=True)
    return p.returncode, (p.stdout + p.stderr).strip()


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
        self._lock_depth = 0
        self._lock_file = None

    @property
    def world(self):
        return self.root / "data" / "world"

    def compose(self, *args):
        return self.run(["docker", "compose", "--project-directory", str(self.root), *args])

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

    # ---- read-only -------------------------------------------------------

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
        _, out = self.compose("logs", "--no-log-prefix", "--tail", str(lines), "mc")
        return out

    def wait_ready(self, since, timeout=300, interval=5):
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
            self._rcon_quiet("save-off")
            self._rcon_quiet("save-all flush", timeout=FLUSH_TIMEOUT)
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

    def offsite_sync(self):
        """Mirror backups/ to the host in secrets/offsite, at low priority.

        Returns (ok, output); ok is None when no off-site host is configured."""
        conf = self.root / "secrets" / "offsite"
        if not conf.exists():
            return None, "not configured"
        dest = conf.read_text().strip()
        key = self.root / "secrets" / "offsite_key"
        ssh = f"ssh -i {key} -o BatchMode=yes -o ConnectTimeout=20 -o StrictHostKeyChecking=accept-new"
        code, out = self.run([
            "nice", "-n", "19", "ionice", "-c3",
            "rsync", "-a", "--delete", f"--bwlimit={OFFSITE_BWLIMIT_KBPS}", "-e", ssh,
            str(self.root / "backups") + "/", f"{dest}:./",
        ])
        return code == 0, out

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
            self.compose("up", "-d")
            return dest

    def update(self, target, env):
        """Back up, switch to `target`, start; on failure roll back version and world.

        Returns a dict: ok, outcome (updated | no_version | stop_failed |
        restore_failed | rolled_back), old, target, backup, failed_world,
        running, logs, error.
        """
        with self.exclusive():
            old = read_version(env)
            res = {"ok": False, "outcome": None, "old": old, "target": target, "backup": None,
                   "failed_world": None, "running": None, "logs": None, "error": None}
            if not old:
                res["outcome"] = "no_version"
                return res
            res["backup"] = backup = self.backup()
            write_version(env, target)
            since = self._since()
            self.compose("up", "-d")
            if self.wait_ready(since):
                res.update(ok=True, outcome="updated", running=True)
                return res
            res["logs"] = self.logs(20)
            write_version(env, old)
            code, out = self.compose("stop", "mc")
            if code != 0:
                res.update(outcome="stop_failed", error=out)
                return res
            failed = self.root / "archive" / f"world-failed-{self._stamp()}"
            if self.world.exists():
                shutil.move(str(self.world), str(failed))
                res["failed_world"] = failed
            restore = self.world.with_name("world.restore")
            try:
                shutil.rmtree(restore, ignore_errors=True)
                restore.mkdir()
                with tarfile.open(backup) as tar:
                    if hasattr(tarfile, "data_filter"):  # Python >= 3.11.4
                        tar.extractall(restore, filter="data")
                    else:
                        tar.extractall(restore)
                (restore / "world").rename(self.world)
                restore.rmdir()
            except Exception as e:
                shutil.rmtree(restore, ignore_errors=True)
                res.update(outcome="restore_failed", error=f"{type(e).__name__}: {e}", running=False)
                return res
            since = self._since()
            self.compose("up", "-d")
            res.update(outcome="rolled_back", running=self.wait_ready(since))
            return res
