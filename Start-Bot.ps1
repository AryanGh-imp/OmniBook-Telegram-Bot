param(
    [string]$BotToken = ""
)

$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest

$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location -LiteralPath $Root

$ComposeFiles = @("-f", "compose.yaml", "-f", "telegram-bot.compose.yaml")
$EnvPath = Join-Path $Root ".env"
$SecretDir = Join-Path $Root "secrets"

function Read-DotEnv {
    param([string]$Path)
    $values = [ordered]@{}
    if (-not (Test-Path -LiteralPath $Path)) { return $values }
    foreach ($line in Get-Content -LiteralPath $Path -Encoding UTF8) {
        $trimmed = $line.Trim()
        if (-not $trimmed -or $trimmed.StartsWith("#")) { continue }
        $index = $trimmed.IndexOf("=")
        if ($index -lt 1) { continue }
        $key = $trimmed.Substring(0, $index).Trim()
        $value = $trimmed.Substring($index + 1).Trim()
        if ($value.Length -ge 2 -and $value.StartsWith('"') -and $value.EndsWith('"')) {
            $value = $value.Substring(1, $value.Length - 2)
        }
        $values[$key] = $value
    }
    return $values
}

function Write-DotEnv {
    param([string]$Path, [System.Collections.IDictionary]$Values)
    $orderedKeys = @(
        "OMNIBOOK_SECRET_FILES",
        "OMNIBOOK_IMAGE",
        "OMNIBOOK_JWT_ISSUER",
        "OMNIBOOK_JWT_AUDIENCE",
        "OMNIBOOK_ALLOWED_HOSTS",
        "OMNIBOOK_CORS_ORIGINS",
        "OMNIBOOK_ENABLE_DOCS",
        "OMNIBOOK_BIND_ADDRESS",
        "OMNIBOOK_HTTPS_PORT",
        "OMNIBOOK_TENANT_NAME",
        "OMNIBOOK_TENANT_TIMEZONE",
        "OMNIBOOK_TENANT_INDUSTRY",
        "OMNIBOOK_BOT_ADMIN_USERNAME",
        "OMNIBOOK_BOT_ADMIN_PASSWORD",
        "OMNIBOOK_BOT_USERNAME",
        "OMNIBOOK_BOT_PASSWORD",
        "OMNIBOOK_BOT_TENANT_ID",
        "TELEGRAM_BOT_TOKEN",
        "TELEGRAM_ALLOWED_USER_IDS"
    )
    $lines = New-Object System.Collections.Generic.List[string]
    $lines.Add("# Generated local OmniBook + Telegram bot configuration. Keep private.")
    $written = @{}
    foreach ($key in $orderedKeys) {
        if ($Values.Contains($key)) {
            $lines.Add("$key=$($Values[$key])")
            $written[$key] = $true
        }
    }
    foreach ($key in $Values.Keys) {
        if (-not $written.ContainsKey($key)) {
            $lines.Add("$key=$($Values[$key])")
        }
    }
    [System.IO.File]::WriteAllLines($Path, $lines, (New-Object System.Text.UTF8Encoding($false)))
}

function New-SecretString {
    return ([guid]::NewGuid().ToString("N") + [guid]::NewGuid().ToString("N")).Substring(0, 32)
}

function Invoke-Compose {
    param([Parameter(Mandatory = $true)][string[]]$CommandArgs)
    $previousPreference = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        & docker compose @ComposeFiles @CommandArgs
        $exitCode = $LASTEXITCODE
    } finally {
        $ErrorActionPreference = $previousPreference
    }
    if ($exitCode -ne 0) {
        throw "docker compose $($CommandArgs -join ' ') failed with exit code $exitCode"
    }
}

Write-Host "== OmniBook Engine + Telegram Bot (experimental sample) ==" -ForegroundColor Cyan
Write-Host "Folder: $Root"
Write-Host "Reminder: this is a small experimental sample, not a production deployment." -ForegroundColor Yellow

# 1. Verify Docker
if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
    throw "Docker was not found. Install Docker Desktop first."
}
$previousPreference = $ErrorActionPreference
$ErrorActionPreference = "Continue"
try {
    & docker compose version *> $null
    $composeOk = ($LASTEXITCODE -eq 0)
    & docker info *> $null
    $dockerOk = ($LASTEXITCODE -eq 0)
} finally {
    $ErrorActionPreference = $previousPreference
}
if (-not $composeOk) { throw "Docker Compose v2.24.4 or newer is required." }
if (-not $dockerOk) { throw "Docker Desktop is not running. Start Docker Desktop and try again." }

# 2. Prepare .env values
$values = Read-DotEnv -Path $EnvPath
$defaults = [ordered]@{
    OMNIBOOK_SECRET_FILES        = "./secrets"
    OMNIBOOK_JWT_ISSUER          = "https://localhost"
    OMNIBOOK_JWT_AUDIENCE        = "omnibook-engine"
    OMNIBOOK_ALLOWED_HOSTS       = '["localhost"]'
    OMNIBOOK_CORS_ORIGINS        = "[]"
    OMNIBOOK_ENABLE_DOCS         = "1"
    OMNIBOOK_BIND_ADDRESS        = "127.0.0.1"
    OMNIBOOK_HTTPS_PORT          = "8443"
    OMNIBOOK_TENANT_NAME         = "OmniBook Demo"
    OMNIBOOK_TENANT_TIMEZONE     = "Asia/Tehran"
    OMNIBOOK_TENANT_INDUSTRY     = "general"
    OMNIBOOK_BOT_ADMIN_USERNAME  = "first_admin"
    OMNIBOOK_BOT_USERNAME        = "bot_service"
    OMNIBOOK_BOT_TENANT_ID       = "1"
}
foreach ($key in $defaults.Keys) {
    if (-not $values.Contains($key) -or [string]::IsNullOrWhiteSpace($values[$key])) {
        $values[$key] = $defaults[$key]
    }
}
if (-not $values.Contains("OMNIBOOK_BOT_ADMIN_PASSWORD") -or [string]::IsNullOrWhiteSpace($values["OMNIBOOK_BOT_ADMIN_PASSWORD"])) {
    $values["OMNIBOOK_BOT_ADMIN_PASSWORD"] = New-SecretString
}
if (-not $values.Contains("OMNIBOOK_BOT_PASSWORD") -or [string]::IsNullOrWhiteSpace($values["OMNIBOOK_BOT_PASSWORD"])) {
    $values["OMNIBOOK_BOT_PASSWORD"] = New-SecretString
}

# 3. Telegram token (parameter, environment, saved .env, or interactive prompt)
$token = $BotToken.Trim()
if (-not $token) { $token = [string]$env:TELEGRAM_BOT_TOKEN }
if (-not $token -and $values.Contains("TELEGRAM_BOT_TOKEN")) { $token = [string]$values["TELEGRAM_BOT_TOKEN"] }
$tokenRegex = '^\d{5,}:[A-Za-z0-9_-]{20,}$'
while (-not $token -or $token -notmatch $tokenRegex) {
    if ($token) { Write-Host "The token format looks invalid. It should look like 123456789:AA..." -ForegroundColor Yellow }
    $token = (Read-Host "Paste your Telegram bot token from @BotFather").Trim()
}
$values["TELEGRAM_BOT_TOKEN"] = $token
Write-DotEnv -Path $EnvPath -Values $values
Write-Host "Configuration saved to .env"

# Writable directory for the bot's non-sensitive language preferences.
$BotDataDir = Join-Path $Root "bot-data"
if (-not (Test-Path -LiteralPath $BotDataDir)) {
    New-Item -ItemType Directory -Path $BotDataDir | Out-Null
}

# 4. Build local Engine image from engine/ (no Docker Hub publication needed)
Write-Host "Building local OmniBook Engine image from engine/ source..." -ForegroundColor Cyan
$previousPreference = $ErrorActionPreference
$ErrorActionPreference = "Continue"
try {
    & docker build -t omnibook-engine:local ./engine
    $buildExit = $LASTEXITCODE
} finally {
    $ErrorActionPreference = $previousPreference
}
if ($buildExit -ne 0) { throw "Docker image build failed." }

# 5. Generate disposable local secrets and certificates if needed
$secretFiles = @(
    "db_password", "runtime_password", "migration_password",
    "runtime_url", "migration_url",
    "ca_cert", "db_cert", "db_key",
    "jwt_private", "jwt_public",
    "proxy_cert", "proxy_key"
)
$missing = @($secretFiles | Where-Object { -not (Test-Path -LiteralPath (Join-Path $SecretDir $_)) })
if ($missing.Count -gt 0) {
    if (Test-Path -LiteralPath $SecretDir) {
        $existing = @(Get-ChildItem -LiteralPath $SecretDir -Force)
        if ($existing.Count -gt 0) {
            throw "The secrets folder exists but is incomplete. Remove '$SecretDir' and run again."
        }
    } else {
        New-Item -ItemType Directory -Path $SecretDir | Out-Null
    }
    Write-Host "Generating disposable development secrets and 14-day certificates..." -ForegroundColor Cyan
    $secretVolume = ($SecretDir -replace '\\', '/')
    $previousPreference = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        & docker run --rm -v "${secretVolume}:/secrets" omnibook-engine:local omnibook create-dev-secrets /secrets --env-secret-dir /secrets
        $secretExit = $LASTEXITCODE
    } finally {
        $ErrorActionPreference = $previousPreference
    }
    if ($secretExit -ne 0) { throw "Secret generation failed." }
}
foreach ($file in $secretFiles) {
    if (-not (Test-Path -LiteralPath (Join-Path $SecretDir $file))) {
        throw "Missing secret file: $file"
    }
}

# 6. Start database, migrations, API and TLS proxy
Write-Host "Starting PostgreSQL, migrations, API and proxy..." -ForegroundColor Cyan
Invoke-Compose -CommandArgs @("up", "-d", "--wait", "db", "migrate", "api", "proxy")

# 7. Run idempotent demo seed (tenant, admin, bot account, catalog, schedule)
Write-Host "Seeding demo tenant, bot service account and catalog..." -ForegroundColor Cyan
$previousPreference = $ErrorActionPreference
$ErrorActionPreference = "Continue"
try {
    $seedOutput = & docker compose @ComposeFiles run --rm -T --no-deps seed 2>&1
    $seedExit = $LASTEXITCODE
} finally {
    $ErrorActionPreference = $previousPreference
}
foreach ($line in $seedOutput) { Write-Host $line }
if ($seedExit -ne 0) { throw "Demo seed failed with exit code $seedExit." }
$tenantMarker = $seedOutput | Where-Object { "$_" -match '^TENANT_ID=(\d+)$' } | Select-Object -Last 1
if ($tenantMarker -and "$tenantMarker" -match 'TENANT_ID=(\d+)') {
    $tenantId = $Matches[1]
    if ($values["OMNIBOOK_BOT_TENANT_ID"] -ne $tenantId) {
        $values["OMNIBOOK_BOT_TENANT_ID"] = $tenantId
        Write-DotEnv -Path $EnvPath -Values $values
    }
}

# 8. Start the long-polling bot
Write-Host "Starting Telegram bot..." -ForegroundColor Cyan
Invoke-Compose -CommandArgs @("up", "-d", "--wait", "bot")

Write-Host ""
Write-Host "=== READY ===" -ForegroundColor Green
Write-Host "Open Telegram and send /start to your bot."
Write-Host "API docs: https://localhost:8443/docs (trust secrets\ca_cert or accept the local warning)"
Write-Host "Admin login : $($values['OMNIBOOK_BOT_ADMIN_USERNAME']) / $($values['OMNIBOOK_BOT_ADMIN_PASSWORD'])"
Write-Host "Bot account : $($values['OMNIBOOK_BOT_USERNAME']) / $($values['OMNIBOOK_BOT_PASSWORD'])"
Write-Host "Tenant ID   : $($values['OMNIBOOK_BOT_TENANT_ID'])"
Write-Host "Logs        : docker compose -f compose.yaml -f telegram-bot.compose.yaml logs -f bot"
Write-Host "Stop        : run Stop-Bot.cmd"
Write-Host ""
Invoke-Compose -CommandArgs @("ps")
