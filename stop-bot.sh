#!/usr/bin/env bash
# Stop the local OmniBook Engine + Telegram bot sample without deleting data.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

command -v docker >/dev/null 2>&1 || { printf 'Error: Docker was not found.\n' >&2; exit 1; }
docker compose -f compose.yaml -f telegram-bot.compose.yaml stop
printf 'OmniBook Engine and the Telegram bot are stopped. Database data is preserved.\n'
