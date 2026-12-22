# Sample Architecture

> This is an experimental sample only, not a production architecture. See the disclaimer in
> [README](../README.md).

The sample adds a Telegram presentation layer in front of an unchanged OmniBook Engine snapshot.
It consists of:

| Part | Location | Role |
| --- | --- | --- |
| Telegram bot | `bot/bot.py` | Long polling, Persian menus, booking conversation state, formatting replies. |
| Demo seed | `bot/seed_demo.py` | Idempotent local seed: tenant, admin, restricted `RECEPTIONIST` bot account, catalog and schedule. |
| Compose stack | `compose.yaml`, `telegram-bot.compose.yaml` | Local demo services: PostgreSQL, migrations, API, TLS proxy, seed and bot. |
| Launchers | `start-bot.sh`, `Start-Bot.ps1` | Local convenience wrappers for Linux/macOS and Windows. |

The bot is a thin HTTP client: it imports no Engine modules, never connects to the database and
calls only the Engine `/v1` API. Tenant isolation, authentication, booking rules and persistence
remain in OmniBook Engine.

## Chat-to-customer mapping

Each private chat is bound to a customer with the deterministic membership code
`TG-CHAT-<chat_id>`. The bot looks up customers only by this code, never by the submitted phone
number, so one chat cannot read or cancel another customer's bookings. Booking wizard state and
rate limits are kept in memory.

## Language and settings

The bot is bilingual: English is the default language and Persian (فارسی) is also supported. On the
first `/start`, the bot asks the user to choose a language and shows every screen, menu, status and
error message in that language. Users can change the language at any time from the **Settings**
button in the main menu or with `/settings` (or `/language`). The non-sensitive preference
(`chat_id` → `en`/`fa`) is saved to `bot-data/settings.json`; if that file is unavailable, the
choice is kept in memory only.

## Engine architecture and API

OmniBook Engine is maintained in a separate repository. See the main repository for architecture,
HTTP API contract, authentication details and deployment guides:

- [OmniBook Engine repository](https://github.com/AryanGh-imp/OmniBook-Engine)
- [Engine architecture](https://github.com/AryanGh-imp/OmniBook-Engine/blob/main/docs/architecture.md)
- [HTTP API](https://github.com/AryanGh-imp/OmniBook-Engine/blob/main/docs/api.md)
- [Deployment](https://github.com/AryanGh-imp/OmniBook-Engine/blob/main/docs/deployment.md)

> The main repository is currently private and will be made public later. The `engine/` folder here
> is an unmodified snapshot included only so the sample can run locally; its own docs belong to the
> main repository.
