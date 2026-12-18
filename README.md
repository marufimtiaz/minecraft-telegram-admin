# minecraft-telegram-admin

A Fabric Minecraft server in Docker, run from a private Telegram bot.

- **Server:** `itzg/minecraft-server` with Fabric and server-side mods (Lithium, FerriteCore,
  ScalableLux, Krypton, EasyAuth). The game version is pinned in `.env`.
- **Bot:** a Python script using only the standard library, run by systemd. It answers one
  Telegram account, sends game commands over RCON, and handles restart, backup, world
  reset and version updates (with automatic rollback). Lists (status, backups, worlds,
  players, logs) are Telegram rich messages: tables with buttons in each row and
  collapsible logs, with a plain-text fallback. Slow actions show live progress. Times
  appear in the reader's own timezone. Alerts and join/leave pings go to their own
  topics in the bot chat (ids kept in `bot/topics.json`).
- **Control panel:** a Telegram Mini App (`/panel`, or the button next to the message box)
  with live status, a 24-hour player chart, CPU/memory, backups, worlds, logs and every
  action. It's a React app in `panel/`; the bot serves its JSON API on
  `172.17.0.1:8095`. `deploy/panel` runs Caddy, which serves the built app, proxies
  `/api` to the bot, and gets a Let's Encrypt certificate for `panel.example.com` (the host's Traefik
  passes that hostname through untouched). Only the owner's Telegram login is accepted.
  The panel turns on when `/srv/minecraft/panel/url` exists.
- **Weekly job:** a systemd timer. If the world changed, it backs up, deletes backups older
  than 30 days. It also messages you when a newer Minecraft
  version is supported by every mod.

Layout:

- `deploy/`: compose file and systemd units
- `bot/mcbot/`: the bot
- `panel/`: the control panel (see `panel/README.md`)
- `bot/tests/`: unit tests (`cd bot && python3 -m unittest discover -s tests`)
- `docs/`: design and implementation plan

Host layout: `/srv/minecraft/{compose.yaml,.env,data,backups,archive,bot,secrets}`.
