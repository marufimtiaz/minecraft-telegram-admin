"""Server settings (.env), the pinned game version, and the check for a safe upgrade."""

import json
import re
import urllib.parse
import urllib.request

MANIFEST = "https://launchermeta.mojang.com/mc/game/version_manifest_v2.json"
MODRINTH = "https://api.modrinth.com/v2/project/{slug}/version?"

DEFAULT_MODS = "fabric-api"


class UpgradeCheckError(Exception):
    """Mojang or Modrinth could not be reached or answered with nonsense."""


def http_json(url):
    req = urllib.request.Request(url, headers={"User-Agent": "minecraft-telegram-admin"})
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.load(r)


def read_env(env):
    """KEY=value lines of the .env file as a dict ({} if it's missing)."""
    try:
        text = env.read_text()
    except OSError:
        return {}
    pairs = (line.split("=", 1) for line in text.splitlines()
             if "=" in line and not line.lstrip().startswith("#"))
    return {k.strip(): v.strip().strip("'\"") for k, v in pairs}


def parse_mods(text):
    """MODS as compose passes it to the server image, e.g. "lithium,scalablelux:alpha",
    as (Modrinth slug, alpha builds allowed) pairs."""
    mods = []
    for item in filter(None, (part.strip() for part in text.split(","))):
        slug, _, kind = item.partition(":")
        mods.append((slug, kind == "alpha"))
    return mods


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


def find_upgrade(current, fetch=http_json, mods=(("fabric-api", False),)):
    """Newest Mojang release newer than `current` that every mod in `mods` supports, else None.

    Raises UpgradeCheckError when Mojang or Modrinth can't be checked."""
    try:
        releases = [v["id"] for v in fetch(MANIFEST)["versions"] if v["type"] == "release"]
        if current not in releases:
            return None
        for candidate in releases[: releases.index(current)]:  # newest first
            if all(_mod_supports(s, a, candidate, fetch) for s, a in mods):
                return candidate
        return None
    except (OSError, ValueError, KeyError, TypeError) as e:
        raise UpgradeCheckError(f"{type(e).__name__}: {e}") from e
