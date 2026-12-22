# Setup and Operations

> Experimental sample only. It may not be suitable for industrial deployment at scale, and data
> security and stability are not guaranteed. See [README](../README.md).

## Prerequisites

- Docker Engine or Docker Desktop with Docker Compose v2.24.4 or newer
- A Telegram bot token from [@BotFather](https://t.me/BotFather)
- About 1 GB of free disk space for the local Engine image and database volume
- On Windows: PowerShell 5.1+ for the `.ps1` launcher

## One-click setup

**Windows:** start Docker, double-click `Start-Bot.cmd`, paste the BotFather token when prompted,
and wait for `=== READY ===`.

**Linux / macOS:**

```bash
chmod +x start-bot.sh stop-bot.sh
./start-bot.sh
# or pass the token non-interactively:
./start-bot.sh --token "123456789:AA..."
```

Then open a private chat with your bot in Telegram and send `/start`.

The launchers write local secrets and configuration only to ignored paths:

- `.env` — local configuration and bot token
- `secrets/` — generated database passwords, runtime/migration URLs, JWT keys and 14-day TLS
  certificates
- `bot-data/` — non-sensitive bot preferences (`settings.json`, storing each chat's language:
  English default or Persian)
- Docker named volume `database` — local PostgreSQL data

The bot UI is bilingual (English default, Persian). On the first `/start` the user chooses a
language; it can be changed later from the **Settings** button or `/settings` / `/language`.

They also print the local demo admin/bot credentials so you can use Swagger or API calls.

Local endpoints after launch:

- Swagger UI: `https://localhost:8443/docs` (trust `secrets/ca_cert` or accept the local warning)
- Health: `https://localhost:8443/health/ready`
- Bot logs: `docker compose -f compose.yaml -f telegram-bot.compose.yaml logs -f bot`

## Manual setup

Use `.env.example` as the template and set at least `TELEGRAM_BOT_TOKEN`,
`OMNIBOOK_BOT_ADMIN_PASSWORD` and `OMNIBOOK_BOT_PASSWORD` (long random values):

```bash
cp .env.example .env
# Edit .env first, then:
docker build -t omnibook-engine:local ./engine
mkdir -p secrets bot-data
chmod 1777 bot-data
docker run --rm --user "$(id -u):$(id -g)" -v "$PWD/secrets:/secrets" omnibook-engine:local \
  omnibook create-dev-secrets /secrets --env-secret-dir /secrets

docker compose -f compose.yaml -f telegram-bot.compose.yaml up -d --wait db migrate api proxy
docker compose -f compose.yaml -f telegram-bot.compose.yaml run --rm -T --no-deps seed
docker compose -f compose.yaml -f telegram-bot.compose.yaml up -d --wait bot
```

`seed_demo.py` is idempotent. It prints `TENANT_ID=<id>`; if your tenant is not ID `1`, set
`OMNIBOOK_BOT_TENANT_ID` in `.env` and recreate the bot service:

```bash
docker compose -f compose.yaml -f telegram-bot.compose.yaml up -d --force-recreate bot
```

## Configuration

All local variables are documented with placeholders in `.env.example`. The main ones:

| Variable | Purpose |
| --- | --- |
| `TELEGRAM_BOT_TOKEN` | Token from BotFather. Secret; never commit it. |
| `TELEGRAM_ALLOWED_USER_IDS` | Optional comma-separated Telegram user IDs allowed to use the bot. Empty means a public demo bot. |
| `OMNIBOOK_BOT_USERNAME` / `OMNIBOOK_BOT_PASSWORD` | Restricted `RECEPTIONIST` service account used by the bot. |
| `OMNIBOOK_BOT_ADMIN_USERNAME` / `OMNIBOOK_BOT_ADMIN_PASSWORD` | Local first administrator used by the seed. |
| `OMNIBOOK_BOT_TENANT_ID` | Tenant the bot logs into. |
| `OMNIBOOK_SECRET_FILES` | Directory with file-backed database/JWT/TLS secrets (default `./secrets`). |
| `OMNIBOOK_ENABLE_DOCS` | Enables Swagger UI at `https://localhost:8443/docs`; keep `0` outside local demos. |
| `BOT_SETTINGS_FILE` | Compose sets `/var/lib/omnibook-bot/settings.json` (inside `./bot-data`) for per-chat language preferences. |

Engine-specific settings, deployment guidance and hardening are documented in the main repository:
[Deployment](https://github.com/AryanGh-imp/OmniBook-Engine/blob/main/docs/deployment.md) and
[Development](https://github.com/AryanGh-imp/OmniBook-Engine/blob/main/docs/development.md)
(currently private; to be published later).

## Operations

```bash
# Logs
docker compose -f compose.yaml -f telegram-bot.compose.yaml logs -f bot
docker compose -f compose.yaml -f telegram-bot.compose.yaml logs -f api

# Stop without deleting data (same as Stop-Bot.cmd / ./stop-bot.sh)
docker compose -f compose.yaml -f telegram-bot.compose.yaml stop

# Full reset: deletes the local database volume, generated secrets, preferences and .env
docker compose -f compose.yaml -f telegram-bot.compose.yaml down -v
rm -rf secrets bot-data .env
```

The bot logs only timestamps, event types and error classes/status codes; it does not log message
contents, tokens or phone numbers. Re-running the launcher reuses existing database data and saved
`.env` / `secrets/`.

## Tests

```bash
python -m py_compile bot/bot.py bot/seed_demo.py
python -m unittest discover -s bot/tests -v
```

The bot tests use only the standard library; on Windows, the `tzdata` package is needed by
`zoneinfo` (`pip install tzdata`).

The Engine checks are documented in the main repository's
[Development guide](https://github.com/AryanGh-imp/OmniBook-Engine/blob/main/docs/development.md)
and run in `.github/workflows/checks.yml`.

## Troubleshooting

| Symptom | Likely cause | Fix |
| --- | --- | --- |
| `TELEGRAM_BOT_TOKEN is required` or token format error | Token missing or invalid in `.env`. | Set a complete BotFather token and recreate the bot. |
| `docker compose up` says a secret file is missing | `secrets/` is missing or incomplete. | Remove `secrets/` and re-run the launcher, or regenerate with `create-dev-secrets`. |
| Bot replies `دسترسی ... فعال نیست` | `TELEGRAM_ALLOWED_USER_IDS` is set and your ID is not listed. | Add your numeric Telegram ID or clear the variable. |
| Bot does not answer in a group | Groups and channels are intentionally rejected. | Use a private chat with the bot. |
| `Engine is not reachable` / API login errors | API unhealthy, wrong host header or seed not completed. | Check `api` logs/health, re-run seed, verify bot credentials and tenant ID. |
| Certificate warning in browser | Local 14-day self-signed certificate. | Trust `secrets/ca_cert` for local testing only. |

Security reminders: never commit `.env`, `secrets/`, dumps or certificates; if a bot token was ever
exposed, revoke it with `/revoke` in BotFather and create a new one. Do not reuse demo credentials
or certificates in production.
