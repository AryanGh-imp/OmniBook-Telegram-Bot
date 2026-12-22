#!/usr/bin/env bash
# One-click local launcher for the OmniBook Engine + Telegram bot sample (Linux / macOS).
# Experimental sample only: not suitable for production deployment.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

ENV_PATH="$SCRIPT_DIR/.env"
COMPOSE=(docker compose -f compose.yaml -f telegram-bot.compose.yaml)
SECRET_FILES=(db_password runtime_password migration_password runtime_url migration_url \
    ca_cert db_cert db_key jwt_private jwt_public proxy_cert proxy_key)

info() { printf '\033[36m%s\033[0m\n' "$*"; }
warn() { printf '\033[33m%s\033[0m\n' "$*" >&2; }
die() { printf '\033[31mError: %s\033[0m\n' "$*" >&2; exit 1; }

usage() {
    cat <<'EOF'
Usage: ./start-bot.sh [--token <BOTFATHER_TOKEN>]

Starts the local OmniBook Engine + Telegram bot demo stack.
The token can also come from the TELEGRAM_BOT_TOKEN environment variable,
the existing .env file, or an interactive prompt.
EOF
}

TOKEN_ARG=""
while [ "$#" -gt 0 ]; do
    case "$1" in
        -t|--token)
            [ "$#" -ge 2 ] || die "Missing value for $1"
            TOKEN_ARG="$2"
            shift 2
            ;;
        -h|--help)
            usage
            exit 0
            ;;
        *)
            die "Unknown argument: $1 (try --help)"
            ;;
    esac
done

env_get() {
    local key="$1" line=""
    [ -f "$ENV_PATH" ] || return 0
    line="$(grep -E "^[[:space:]]*${key}=" "$ENV_PATH" 2>/dev/null | tail -n 1 || true)"
    [ -n "$line" ] || return 0
    line="${line#*=}"
    line="${line%$'\r'}"
    line="${line#"${line%%[![:space:]]*}"}"
    line="${line%"${line##*[![:space:]]}"}"
    if [ "${#line}" -ge 2 ] && [ "${line:0:1}" = '"' ] && [ "${line: -1}" = '"' ]; then
        line="${line:1:${#line}-2}"
    fi
    printf '%s' "$line"
}

env_set() {
    local key="$1" value="$2" tmp
    tmp="$(mktemp "${TMPDIR:-/tmp}/omnibook-env.XXXXXX")"
    if [ -f "$ENV_PATH" ]; then
        KEY="$key" VALUE="$value" awk '
            BEGIN { key = ENVIRON["KEY"]; value = ENVIRON["VALUE"]; done = 0 }
            {
                line = $0
                sub(/^[[:space:]]+/, "", line)
                if (index(line, key "=") == 1) {
                    if (!done) { print key "=" value; done = 1 }
                    next
                }
                print
            }
            END { if (!done) print key "=" value }
        ' "$ENV_PATH" > "$tmp"
    else
        printf '%s=%s\n' "$key" "$value" > "$tmp"
    fi
    mv "$tmp" "$ENV_PATH"
}

get_or() {
    local key="$1" default="$2" value
    value="$(env_get "$key")"
    if [ -n "$value" ]; then
        printf '%s' "$value"
    else
        printf '%s' "$default"
    fi
}

random_secret() {
    if [ -r /dev/urandom ]; then
        od -An -N16 -tx1 /dev/urandom | tr -d ' \n'
    else
        openssl rand -hex 16
    fi
}

printf '== OmniBook Engine + Telegram Bot (experimental sample) ==\n'
printf 'Folder: %s\n' "$SCRIPT_DIR"
warn "Reminder: this is a small experimental sample, not a production deployment."
printf '\n'

# 1. Verify Docker
command -v docker >/dev/null 2>&1 || die "Docker was not found. Install Docker Engine or Docker Desktop first."
docker compose version >/dev/null 2>&1 || die "Docker Compose v2.24.4 or newer is required."
docker info >/dev/null 2>&1 || die "Docker is not running. Start Docker and try again."

# 2. Prepare .env values
SECRET_SETTING="$(get_or OMNIBOOK_SECRET_FILES ./secrets)"
IMAGE="$(get_or OMNIBOOK_IMAGE omnibook-engine:local)"
JWT_ISSUER="$(get_or OMNIBOOK_JWT_ISSUER https://localhost)"
JWT_AUDIENCE="$(get_or OMNIBOOK_JWT_AUDIENCE omnibook-engine)"
ALLOWED_HOSTS="$(get_or OMNIBOOK_ALLOWED_HOSTS '["localhost"]')"
CORS_ORIGINS="$(get_or OMNIBOOK_CORS_ORIGINS '[]')"
ENABLE_DOCS="$(get_or OMNIBOOK_ENABLE_DOCS 1)"
BIND_ADDRESS="$(get_or OMNIBOOK_BIND_ADDRESS 127.0.0.1)"
HTTPS_PORT="$(get_or OMNIBOOK_HTTPS_PORT 8443)"
TENANT_NAME="$(get_or OMNIBOOK_TENANT_NAME 'OmniBook Demo')"
TENANT_TIMEZONE="$(get_or OMNIBOOK_TENANT_TIMEZONE Asia/Tehran)"
TENANT_INDUSTRY="$(get_or OMNIBOOK_TENANT_INDUSTRY general)"
ADMIN_USERNAME="$(get_or OMNIBOOK_BOT_ADMIN_USERNAME first_admin)"
ADMIN_PASSWORD="$(env_get OMNIBOOK_BOT_ADMIN_PASSWORD)"
[ -n "$ADMIN_PASSWORD" ] || ADMIN_PASSWORD="$(random_secret)"
BOT_USERNAME="$(get_or OMNIBOOK_BOT_USERNAME bot_service)"
BOT_PASSWORD="$(env_get OMNIBOOK_BOT_PASSWORD)"
[ -n "$BOT_PASSWORD" ] || BOT_PASSWORD="$(random_secret)"
TENANT_ID="$(get_or OMNIBOOK_BOT_TENANT_ID 1)"
ALLOWED_USER_IDS="$(env_get TELEGRAM_ALLOWED_USER_IDS)"

# 3. Telegram token (flag, environment, saved .env, or interactive prompt)
TOKEN="$TOKEN_ARG"
[ -n "$TOKEN" ] || TOKEN="${TELEGRAM_BOT_TOKEN:-}"
[ -n "$TOKEN" ] || TOKEN="$(env_get TELEGRAM_BOT_TOKEN)"
TOKEN_REGEX='^[0-9]{5,}:[A-Za-z0-9_-]{20,}$'
while [ -z "$TOKEN" ] || ! [[ "$TOKEN" =~ $TOKEN_REGEX ]]; do
    if [ -n "$TOKEN" ]; then
        warn "The token format looks invalid. It should look like 123456789:AA..."
    fi
    [ -t 0 ] || die "TELEGRAM_BOT_TOKEN is required. Pass --token or set the environment variable."
    if ! read -r -p "Paste your Telegram bot token from @BotFather: " TOKEN; then
        die "No token provided."
    fi
    TOKEN="$(printf '%s' "$TOKEN" | tr -d '[:space:]')"
done

if [ ! -f "$ENV_PATH" ]; then
    printf '%s\n' "# Generated local OmniBook + Telegram bot configuration. Keep private." > "$ENV_PATH"
fi
env_set OMNIBOOK_SECRET_FILES "$SECRET_SETTING"
env_set OMNIBOOK_IMAGE "$IMAGE"
env_set OMNIBOOK_JWT_ISSUER "$JWT_ISSUER"
env_set OMNIBOOK_JWT_AUDIENCE "$JWT_AUDIENCE"
env_set OMNIBOOK_ALLOWED_HOSTS "$ALLOWED_HOSTS"
env_set OMNIBOOK_CORS_ORIGINS "$CORS_ORIGINS"
env_set OMNIBOOK_ENABLE_DOCS "$ENABLE_DOCS"
env_set OMNIBOOK_BIND_ADDRESS "$BIND_ADDRESS"
env_set OMNIBOOK_HTTPS_PORT "$HTTPS_PORT"
env_set OMNIBOOK_TENANT_NAME "$TENANT_NAME"
env_set OMNIBOOK_TENANT_TIMEZONE "$TENANT_TIMEZONE"
env_set OMNIBOOK_TENANT_INDUSTRY "$TENANT_INDUSTRY"
env_set OMNIBOOK_BOT_ADMIN_USERNAME "$ADMIN_USERNAME"
env_set OMNIBOOK_BOT_ADMIN_PASSWORD "$ADMIN_PASSWORD"
env_set OMNIBOOK_BOT_USERNAME "$BOT_USERNAME"
env_set OMNIBOOK_BOT_PASSWORD "$BOT_PASSWORD"
env_set OMNIBOOK_BOT_TENANT_ID "$TENANT_ID"
env_set TELEGRAM_BOT_TOKEN "$TOKEN"
env_set TELEGRAM_ALLOWED_USER_IDS "$ALLOWED_USER_IDS"
chmod 600 "$ENV_PATH" 2>/dev/null || true
printf 'Configuration saved to .env\n'

# Writable directory for the bot's non-sensitive language preferences.
BOT_DATA_DIR="$SCRIPT_DIR/bot-data"
mkdir -p "$BOT_DATA_DIR"
chmod 1777 "$BOT_DATA_DIR" 2>/dev/null || true

# Resolve file-backed secrets directory exactly like Compose (relative to this folder)
case "$SECRET_SETTING" in
    /*) SECRET_DIR="$SECRET_SETTING" ;;
    *) SECRET_DIR="$SCRIPT_DIR/${SECRET_SETTING#./}" ;;
esac

# 4. Build local Engine image from engine/ (no Docker Hub publication needed)
info "Building local OmniBook Engine image from engine/ source..."
docker build -t "$IMAGE" ./engine

# 5. Generate disposable local secrets and certificates if needed
missing=0
for name in "${SECRET_FILES[@]}"; do
    [ -f "$SECRET_DIR/$name" ] || missing=1
done
if [ "$missing" -eq 1 ]; then
    if [ -d "$SECRET_DIR" ] && [ -n "$(ls -A "$SECRET_DIR" 2>/dev/null)" ]; then
        die "The secrets folder exists but is incomplete. Remove '$SECRET_DIR' and run again."
    fi
    mkdir -p "$SECRET_DIR"
    info "Generating disposable development secrets and 14-day certificates..."
    docker run --rm --user "$(id -u):$(id -g)" -v "$SECRET_DIR:/secrets" "$IMAGE" \
        omnibook create-dev-secrets /secrets --env-secret-dir /secrets
fi
for name in "${SECRET_FILES[@]}"; do
    [ -f "$SECRET_DIR/$name" ] || die "Missing secret file: $SECRET_DIR/$name"
done

# 6. Start database, migrations, API and TLS proxy
info "Starting PostgreSQL, migrations, API and proxy..."
"${COMPOSE[@]}" up -d --wait db migrate api proxy

# 7. Run idempotent demo seed (tenant, admin, bot account, catalog, schedule)
info "Seeding demo tenant, bot service account and catalog..."
if ! seed_output="$("${COMPOSE[@]}" run --rm -T --no-deps seed 2>&1)"; then
    printf '%s\n' "$seed_output"
    die "Demo seed failed."
fi
printf '%s\n' "$seed_output"
tenant_marker="$(printf '%s\n' "$seed_output" | tr -d '\r' | sed -n 's/^TENANT_ID=\([0-9][0-9]*\)$/\1/p' | tail -n 1)"
if [ -n "$tenant_marker" ] && [ "$tenant_marker" != "$TENANT_ID" ]; then
    TENANT_ID="$tenant_marker"
    env_set OMNIBOOK_BOT_TENANT_ID "$TENANT_ID"
fi

# 8. Start the long-polling bot
info "Starting Telegram bot..."
"${COMPOSE[@]}" up -d --wait bot

printf '\n=== READY ===\n'
printf 'Open Telegram and send /start to your bot in a private chat.\n'
printf 'API docs    : https://localhost:%s/docs (trust secrets/ca_cert or accept the local warning)\n' "$HTTPS_PORT"
printf 'Admin login : %s / %s\n' "$ADMIN_USERNAME" "$ADMIN_PASSWORD"
printf 'Bot account : %s / %s\n' "$BOT_USERNAME" "$BOT_PASSWORD"
printf 'Tenant ID   : %s\n' "$TENANT_ID"
printf 'Logs        : docker compose -f compose.yaml -f telegram-bot.compose.yaml logs -f bot\n'
printf 'Stop        : ./stop-bot.sh\n'
printf '\n'
"${COMPOSE[@]}" ps
