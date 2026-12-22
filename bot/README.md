# Telegram bot files

| File | Purpose |
| --- | --- |
| `bot.py` | Bilingual (English default, Persian) long-polling Telegram bot and thin OmniBook Engine HTTP client. |
| `seed_demo.py` | Idempotent local demo seed (tenant, admin, bot service account, catalog, schedule). |
| `tests/test_bot.py` | Standard-library unit tests for the bot's security boundaries. |

The bot only calls the Engine HTTP API. It does not import Engine modules and never connects to
PostgreSQL directly. Setup, configuration, security notes and architecture are documented in the
repository root and in [`docs/`](../docs/).
