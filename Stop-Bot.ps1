$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location -LiteralPath $Root
if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
    throw "Docker was not found."
}
& docker compose -f compose.yaml -f telegram-bot.compose.yaml stop
if ($LASTEXITCODE -ne 0) {
    throw "docker compose stop failed with exit code $LASTEXITCODE"
}
Write-Host "OmniBook Engine and the Telegram bot are stopped. Database data is preserved."
