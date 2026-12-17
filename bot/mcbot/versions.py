"""Pinned game version (.env) and the check for a safe upgrade."""

import json
import re
import urllib.parse
import urllib.request

MANIFEST = "https://launchermeta.mojang.com/mc/game/version_manifest_v2.json"
MODRINTH = "https://api.modrinth.com/v2/project/{slug}/version?"

# Mirrors MODRINTH_PROJECTS in deploy/compose.yaml: (slug, alpha builds allowed)
MODS = [
    ("fabric-api", False),
    ("lithium", False),
    ("ferrite-core", False),
    ("scalablelux", True),
    ("krypton", False),
    ("easyauth", False),
]


class UpgradeCheckError(Exception):
    """Mojang or Modrinth could not be reached or answered with nonsense."""


def http_json(url):
    req = urllib.request.Request(url, headers={"User-Agent": "office-minecraft-bot"})
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.load(r)


def read_version(env):
    m = re.search(r"^VERSION=(.+)$", env.read_text(), re.M)
    return m.group(1).strip() if m else None


def write_version(env, version):
    text = env.read_text()
    if re.search(r"^VERSION=", text, re.M):
        text = re.sub(r"^VERSION=.*$", f"VERSION={version}", text, flags=re.M)
    else:
        text += f"VERSION={version}\n"
    env.write_text(text)


def _mod_supports(slug, allow_alpha, game_version, fetch):
    query = urllib.parse.urlencode(
        {"loaders": json.dumps(["fabric"]), "game_versions": json.dumps([game_version])}
    )
    builds = fetch(MODRINTH.format(slug=slug) + query)
    ok_types = {"release", "beta", "alpha"} if allow_alpha else {"release"}
    return any(b.get("version_type") in ok_types for b in builds)


def find_upgrade(current, fetch=http_json):
    """Newest Mojang release newer than `current` that every mod supports, else None.

    Raises UpgradeCheckError when Mojang or Modrinth can't be checked."""
    try:
        releases = [v["id"] for v in fetch(MANIFEST)["versions"] if v["type"] == "release"]
        if current not in releases:
            return None
        for candidate in releases[: releases.index(current)]:  # newest first
            if all(_mod_supports(s, a, candidate, fetch) for s, a in MODS):
                return candidate
        return None
    except (OSError, ValueError, KeyError, TypeError) as e:
        raise UpgradeCheckError(f"{type(e).__name__}: {e}") from e
