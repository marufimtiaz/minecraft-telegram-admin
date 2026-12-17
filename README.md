# minecraft-telegram-admin

A Fabric Minecraft server in Docker, run from a private Telegram bot.

- **Server:** `itzg/minecraft-server` with Fabric and server-side mods (Lithium, FerriteCore,
  ScalableLux, Krypton, EasyAuth). The game version is pinned in `.env`.
- **Bot:** a Python script using only the standard library, run by systemd. It answers one
  Telegram account, sends game commands over RCON, and handles restart, backup, world
  reset and version updates (with automatic rollback).
- **Weekly job:** a systemd timer. If the world changed, it backs up, deletes backups older
  than 30 days, and copies them off-site. It also messages you when a newer Minecraft
  version is supported by every mod.

Layout:

- `deploy/`: compose file and systemd units
- `bot/mcbot/`: the bot
- `bot/tests/`: unit tests (`cd bot && python3 -m unittest discover -s tests`)
- `docs/`: design and implementation plan

Host layout: `/srv/minecraft/{compose.yaml,.env,data,backups,archive,bot,secrets}`.
