<p align="center">
  <img src="engine/docs/assets/logo.png" alt="OmniBook Engine" width="360">
</p>

# OmniBook Engine — Telegram Bot Sample

> **Experimental sample only.** This is a small, experimental demo showing how the main
> [OmniBook Engine](https://github.com/AryanGh-imp/OmniBook-Engine) can be connected to Telegram.
> It is **not production-ready** and may not be suitable for industrial deployment at practical
> scale. Data security and data stability are **not guaranteed** in this sample.

This repository contains a thin Telegram bot in [`bot/`](bot/) that talks to the Engine only over
its `/v1` HTTP API. It is not the main project. Engine architecture, API and deployment docs live in
the [main repository](https://github.com/AryanGh-imp/OmniBook-Engine) (currently private; it will be
made public later). A source snapshot is included in [`engine/`](engine/) so the demo can run
locally.

## Quick start

Prerequisites: Docker (with Docker Compose v2.24.4 or newer) and a bot token from
[@BotFather](https://t.me/BotFather).

**Windows (PowerShell):** run `Start-Bot.cmd` (or `./Start-Bot.ps1`) and paste the token.

**Linux / macOS (Bash):**

```bash
chmod +x start-bot.sh stop-bot.sh
./start-bot.sh
```

The launcher builds the local Engine image, generates disposable secrets, starts PostgreSQL,
migrations, API, proxy, demo seed and bot, then prints the local credentials. Open a private chat
with your bot and send `/start`. Stop with `Stop-Bot.cmd` or `./stop-bot.sh`. More detail is in
[`docs/setup.md`](docs/setup.md).

The bot UI is **bilingual (English by default, Persian)**. On the first `/start` it asks the user to
choose a language; the choice can be changed later from **Settings** or `/settings`.

Bot commands: `/start`, `/services`, `/book`, `/my`, `/cancel`, `/history <appointment-id>`,
`/settings`.

## Docs

- [Setup and operations](docs/setup.md)
- [Sample architecture](docs/architecture.md)
- [Security notes](docs/security.md) and [security policy](SECURITY.md)
- [Telegram integration guide](docs/telegram-integration.md)
- [فارسی](README_FA.md)

Engine (main repository): [repository](https://github.com/AryanGh-imp/OmniBook-Engine) ·
[architecture](https://github.com/AryanGh-imp/OmniBook-Engine/blob/main/docs/architecture.md) ·
[API](https://github.com/AryanGh-imp/OmniBook-Engine/blob/main/docs/api.md) ·
[deployment](https://github.com/AryanGh-imp/OmniBook-Engine/blob/main/docs/deployment.md)

## License

MIT — see [LICENSE](LICENSE).
