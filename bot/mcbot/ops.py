"""Server actions: status, restart, logs, backup, prune, reset, update."""

import shutil
import subprocess
import tarfile
import time
from datetime import datetime
from pathlib import Path

from .rcon import RconError
from .versions import read_version, write_version


def subprocess_run(cmd):
    p = subprocess.run(cmd, capture_output=True, text=True)
    return p.returncode, (p.stdout + p.stderr).strip()


class Ops:
    def __init__(self, root, rcon, run=subprocess_run, now=datetime.now, sleep=time.sleep):
        self.root = Path(root)
        self.rcon = rcon
        self.run = run
        self.now = now
        self.sleep = sleep

    @property
    def world(self):
        return self.root / "data" / "world"

    def compose(self, *args):
        return self.run(["docker", "compose", "--project-directory", str(self.root), *args])

    def _stamp(self):
        return self.now().strftime("%Y-%m-%d-%H%M")

    def _rcon_quiet(self, cmd):
        try:
            return self.rcon(cmd)
        except RconError:
            return None

    def status(self):
        _, state = self.compose("ps", "--format", "{{.State}} ({{.Status}})", "mc")
        players = self._rcon_quiet("list") or "(RCON not reachable)"
        return f"Container: {state or 'not running'}\n{players}"

    def wait_ready(self, since, timeout=300, interval=5):
        deadline = time.monotonic() + timeout
        while True:
            _, out = self.compose("logs", "--since", since, "mc")
            if "Done (" in out:
                return True
            if time.monotonic() >= deadline:
                return False
            self.sleep(interval)

    def _since(self):
        return self.now().astimezone().isoformat(timespec="seconds")

    def restart(self):
        since = self._since()
        code, out = self.compose("restart", "mc")
        if code != 0:
            return f"❌ restart failed:\n{out}"
        if self.wait_ready(since):
            return "✅ Server restarted."
        return "❌ Server did not finish starting within 5 minutes.\n" + self.logs(20)

    def logs(self, lines=30):
        _, out = self.compose("logs", "--no-log-prefix", "--tail", str(lines), "mc")
        return out

    def backup(self):
        """Archive data/world into backups/; pauses autosave while copying."""
        self._rcon_quiet("save-off")
        self._rcon_quiet("save-all flush")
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

    def prune_backups(self, days=30):
        cutoff = self.now().timestamp() - days * 86400
        removed = 0
        for f in (self.root / "backups").glob("world-*.tar.gz"):
            if f.stat().st_mtime < cutoff:
                f.unlink()
                removed += 1
        return removed

    def reset_world(self):
        """Stop, move the world into archive/, start (a fresh world generates)."""
        self.compose("stop", "mc")
        dest = self.root / "archive" / f"world-{self._stamp()}"
        if self.world.exists():
            shutil.move(str(self.world), str(dest))
        self.compose("up", "-d")
        return dest

    def update(self, target, env):
        """Back up, switch to `target`, start; on failure roll back version and world."""
        old = read_version(env)
        backup = self.backup()
        write_version(env, target)
        since = self._since()
        self.compose("up", "-d")
        if self.wait_ready(since):
            return True, f"✅ Updated {old} → {target}. Backup: {backup.name}"
        failure_logs = self.logs(20)
        write_version(env, old)
        code, out = self.compose("stop", "mc")
        if code != 0:
            return False, (
                f"❌ {target} did not start, and stopping the server for rollback failed:\n{out}\n"
                f"The world was NOT touched. .env is back on {old}. "
                f"Pre-update backup: {backup.name}. Try /restart."
            )
        failed = self.root / "archive" / f"world-failed-{self._stamp()}"
        if self.world.exists():
            shutil.move(str(self.world), str(failed))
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
            return False, (
                f"❌ {target} did not start, and restoring {backup.name} failed: {e}\n"
                f"The server is stopped. The world {target} touched is kept as {failed.name}; "
                f"the pre-update backup is {backup.name}. .env is back on {old}."
            )
        since = self._since()
        self.compose("up", "-d")
        back = "and it is running again" if self.wait_ready(since) else "but it has NOT come back up yet"
        return False, (
            f"❌ {target} did not start. Rolled back to {old} and restored the world "
            f"from {backup.name}, {back}.\n\nLast log lines from {target}:\n{failure_logs}"
        )
