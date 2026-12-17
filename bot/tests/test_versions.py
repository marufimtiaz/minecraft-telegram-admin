import json
import tempfile
import unittest
import urllib.parse
from pathlib import Path

from mcbot.versions import UpgradeCheckError, find_upgrade, read_version, write_version

MANIFEST = "https://launchermeta.mojang.com/mc/game/version_manifest_v2.json"


def manifest(*versions):
    return {"versions": [{"id": v, "type": t} for v, t in versions]}


def fake_fetch(supported, mojang):
    """supported: {slug: {game_version: version_type}}"""

    def fetch(url):
        if url == MANIFEST:
            return mojang
        if url == "ERROR":
            raise OSError
        parsed = urllib.parse.urlparse(url)
        slug = parsed.path.split("/")[3]
        q = urllib.parse.parse_qs(parsed.query)
        gv = json.loads(q["game_versions"][0])[0]
        vt = supported.get(slug, {}).get(gv)
        return [{"version_type": vt}] if vt else []

    return fetch


ALL = ["fabric-api", "lithium", "ferrite-core", "scalablelux", "krypton", "easyauth"]
MOJANG = manifest(("26.5-rc-1", "snapshot"), ("26.4.1", "release"), ("26.4", "release"), ("26.3", "release"))


class VersionsTest(unittest.TestCase):
    def test_upgrade_found_when_all_mods_support_it(self):
        sup = {m: {"26.4.1": "release"} for m in ALL}
        self.assertEqual(find_upgrade("26.4", fake_fetch(sup, MOJANG)), "26.4.1")

    def test_no_upgrade_when_one_mod_missing(self):
        sup = {m: {"26.4.1": "release"} for m in ALL if m != "krypton"}
        self.assertIsNone(find_upgrade("26.4", fake_fetch(sup, MOJANG)))

    def test_alpha_only_counts_for_allowed_mods(self):
        sup = {m: {"26.4.1": "release"} for m in ALL}
        sup["scalablelux"] = {"26.4.1": "alpha"}
        self.assertEqual(find_upgrade("26.4", fake_fetch(sup, MOJANG)), "26.4.1")
        sup["lithium"] = {"26.4.1": "alpha"}
        self.assertIsNone(find_upgrade("26.4", fake_fetch(sup, MOJANG)))

    def test_snapshots_and_rcs_ignored(self):
        sup = {m: {"26.5-rc-1": "release"} for m in ALL}
        self.assertIsNone(find_upgrade("26.4", fake_fetch(sup, MOJANG)))

    def test_network_error_raises_check_error(self):
        def boom(url):
            raise OSError("offline")

        with self.assertRaises(UpgradeCheckError):
            find_upgrade("26.4", boom)

    def test_no_upgrade_when_already_newest(self):
        sup = {m: {"26.4.1": "release"} for m in ALL}
        self.assertIsNone(find_upgrade("26.4.1", fake_fetch(sup, MOJANG)))

    def test_write_version_preserves_other_lines(self):
        with tempfile.TemporaryDirectory() as d:
            env = Path(d) / ".env"
            env.write_text("FOO=1\nVERSION=26.4\nBAR=2\n")
            write_version(env, "26.4.1")
            self.assertEqual(env.read_text(), "FOO=1\nVERSION=26.4.1\nBAR=2\n")
            self.assertEqual(read_version(env), "26.4.1")


if __name__ == "__main__":
    unittest.main()
