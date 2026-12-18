# minecraft-telegram-admin

Run a Minecraft server from a private Telegram bot: restarts, backups, world
switching, safe version updates, player management and logs, plus a control panel
that opens inside Telegram.

- **Server:** Fabric in Docker (`itzg/minecraft-server`). The game version and the
  exact mod builds are pinned in `.env`, so a restart never changes them; mods come
  from Modrinth and are re-pinned when you update Minecraft.
- **Bot:** Python standard library only, run by systemd. It answers one Telegram
  account and ignores everyone else. It talks to the server over RCON.
  - Lists (status, backups, worlds, players, logs) are tables with buttons in each row.
  - Slow actions (restart, backup, restore, update) show live progress.
  - Updates take a backup first and roll back automatically if the new version fails
    to start.
  - Alerts and join/leave pings go to their own topics in the bot chat.
- **Control panel (optional):** a Telegram Mini App with live status, a 24-hour
  player chart, CPU/memory/disk, backups, worlds, logs, a recipe book (brewing
  included), an optional live world map and every action. It's a React
  app in `panel/`, served by Caddy with a Let's Encrypt certificate. Only the owner's
  signed Telegram login is accepted.
- **Weekly job:** every Sunday, backs up if the world changed, deletes backups older
  than 30 days, and tells you when a newer Minecraft version is supported by all your
  mods.

## Requirements

A Linux host with Docker (Compose v2), systemd and Python 3.11+. Port 25565 open for
players; 443 too if you want the panel.

## Setup

Everything lives in `/srv/minecraft`. For another path, change `WorkingDirectory` in
the systemd units and add `Environment=MC_ROOT=/your/path`.

1. **Server.**

   ```sh
   mkdir -p /srv/minecraft/{data,backups,archive,bot,secrets}
   cp deploy/compose.yaml /srv/minecraft/
   cp deploy/env.example /srv/minecraft/.env   # then edit it
   ```

   `.env` holds the version, server name, address, mod list and online/offline mode.
   The comments in [`deploy/env.example`](deploy/env.example) explain each line.

2. **Secrets.** Three files in `/srv/minecraft/secrets/`, readable by root only:

   ```sh
   cd /srv/minecraft/secrets
   openssl rand -hex 16 > rcon_password
   echo '123456:ABC…' > telegram_token   # from @BotFather
   echo '987654321' > owner_id           # your Telegram user id (ask @userinfobot)
   chmod 600 *
   ```

   Then start the server: `cd /srv/minecraft && docker compose up -d`.

3. **Bot.**

   ```sh
   cp -r bot/mcbot /srv/minecraft/bot/
   cp deploy/mcbot*.service deploy/mcbot-weekly.timer /etc/systemd/system/
   systemctl daemon-reload
   systemctl enable --now mcbot mcbot-weekly.timer
   ```

   Message your bot `/start`.

4. **Panel (optional).** You need a domain pointing at the host. Without one, an
   [sslip.io](https://sslip.io) name works: `1-2-3-4.sslip.io` resolves to `1.2.3.4`.

   ```sh
   # in /srv/minecraft/.env
   PANEL_DOMAIN=panel.example.com

   # on your machine: build the app (needs Node and pnpm)
   cd panel && pnpm install && pnpm build

   # on the host
   mkdir -p /srv/minecraft/panel
   cp deploy/panel/{compose.yaml,Caddyfile} /srv/minecraft/panel/
   cp -r panel/dist /srv/minecraft/panel/site
   cd /srv/minecraft/panel && docker compose --env-file ../.env up -d
   systemctl restart mcbot
   ```

   The bot adds a **Panel** button next to the message box. If another reverse proxy
   (Traefik) already owns port 443, copy `deploy/panel/compose.traefik.yaml` to
   `compose.override.yaml` next to the panel's `compose.yaml`.

5. **World map (optional).** Add `bluemap` to `MODS`, run `python3 -m mcbot pin` in
   `/srv/minecraft/bot`, and `docker compose up -d` in `/srv/minecraft`. On first start
   BlueMap writes `data/config/bluemap/core.conf`: set `accept-download: true` there
   (it downloads the game's textures from Mojang) and run `bluemap reload` from the
   console. The panel's **World › Map** shows it. Anyone who knows the panel's address
   can open `/map/`, player positions included; BlueMap's `plugin.conf` can hide them.

## Updating

Copy `bot/mcbot` to `/srv/minecraft/bot/` and `systemctl restart mcbot`. For the panel,
rebuild and replace `/srv/minecraft/panel/site`.

## Layout

- `bot/mcbot/`: the bot (`main.py` commands and wiring, `ops.py` server operations,
  `format.py` messages, `web.py` the panel's API)
- `bot/tests/`: unit tests (`cd bot && python3 -m unittest discover -s tests`)
- `panel/`: the control panel (see [`panel/README.md`](panel/README.md))
- `deploy/`: compose files, systemd units, `.env` template, panel's Caddy setup
- On the host: `/srv/minecraft/{compose.yaml,.env,data,backups,archive,bot,secrets,panel}`

## License

MIT, see [LICENSE](LICENSE).
