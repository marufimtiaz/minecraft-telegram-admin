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


def write_env(env, key, value):
    """Set KEY=value in the .env file, adding the line if it's missing."""
    text = env.read_text()
    if re.search(rf"^{key}=", text, re.M):
        text = re.sub(rf"^{key}=.*$", lambda _: f"{key}={value}", text, flags=re.M)
    else:
        text += ("" if not text or text.endswith("\n") else "\n") + f"{key}={value}\n"
    env.write_text(text)


def write_version(env, version):
    write_env(env, "VERSION", version)


def _builds(slug, allow_alpha, game_version, fetch):
    """The mod's Fabric builds for `game_version` that we'd accept (alphas only where allowed)."""
    query = urllib.parse.urlencode(
        {"loaders": json.dumps(["fabric"]), "game_versions": json.dumps([game_version])}
    )
    ok_types = {"release", "beta", "alpha"} if allow_alpha else {"release"}
    return [b for b in fetch(MODRINTH.format(slug=slug) + query) if b.get("version_type") in ok_types]


def _mod_supports(slug, allow_alpha, game_version, fetch):
    return bool(_builds(slug, allow_alpha, game_version, fetch))


def mod_pins(game_version, fetch=http_json, mods=(("fabric-api", False),)):
    """The exact build of every mod to run on `game_version`, as MOD_PINS for .env
    ("fabric-api:<version id>,..."), so a restart never swaps mods on its own. None if a mod
    has no build for that version yet. Raises UpgradeCheckError when Modrinth can't be reached."""
    try:
        pins = []
        for slug, allow_alpha in mods:
            builds = _builds(slug, allow_alpha, game_version, fetch)
            if not builds:
                return None
            pins.append(f"{slug}:{max(builds, key=lambda b: b['date_published'])['id']}")
        return ",".join(pins)
    except (OSError, ValueError, KeyError, TypeError) as e:
        raise UpgradeCheckError(f"{type(e).__name__}: {e}") from e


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
