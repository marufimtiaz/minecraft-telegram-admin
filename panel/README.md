# Control panel

The Telegram Mini App behind `/panel`. React, TypeScript, Vite, Telegram UI and
TanStack Query. It talks only to the bot's JSON API (`bot/mcbot/web.py`), which
checks Telegram's signed login on every request.

## Develop

```sh
pnpm install
python3 dev/api.py &   # demo API on 127.0.0.1:8095 with fake players, backups and logs
pnpm dev               # Vite proxies /api to it
```

`dev/api.py` writes a signed dev login to `dev/.env.development.local`, so the app
works in a normal browser.

## Deploy

```sh
pnpm build
rsync -a --delete dist/ your-host:/srv/minecraft/panel/site/
```

Caddy (`deploy/panel`) serves `site/` and proxies `/api` to the bot. First-time setup
is in the main README.
