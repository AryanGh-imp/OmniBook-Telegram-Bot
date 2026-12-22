# Telegram Integration Guide for the Main Project

This page summarizes how the main OmniBook Engine project can adopt the same pattern. The code in
[`bot/`](../bot/) is a working reference implementation for this experimental sample.

> Experimental sample only. It may not be suitable for industrial deployment at practical scale,
> and data security and stability are not guaranteed.

## Integration principles

1. **Keep Telegram outside the domain core.** The bot is an adapter that calls the versioned HTTP
   API. It does not import Engine modules, open database sessions or replicate booking rules.
2. **Use a dedicated service account.** Create one tenant-scoped account for the bot with only the
   permissions it needs. In this demo the account receives `RECEPTIONIST`.
3. **Provision through the normal flow.** The seed uses Engine provisioning and the invitation flow;
   it does not insert authentication rows manually or share the admin password with the running bot.
4. **Keep secrets outside Git and user-visible paths.** The token comes from the deployment
   environment or a secret manager. `.env` and `secrets/` are local-demo conveniences only.
5. **Do not publish the Engine API.** The bot reaches the API over a private network with a verified
   TLS certificate or an isolated internal Compose network.

## API usage

The bot only calls the Engine `/v1` HTTP API: login (`POST /v1/auth/token`), services and
resource-service links, availability, customers and customer phones, appointments and status
transitions, and appointment history. The authoritative HTTP contract, schemas, error envelope and
authentication details are documented in the main repository:

- [HTTP API documentation](https://github.com/AryanGh-imp/OmniBook-Engine/blob/main/docs/api.md)
- [OpenAPI specification](https://github.com/AryanGh-imp/OmniBook-Engine/blob/main/docs/openapi.json)
- [Engine repository](https://github.com/AryanGh-imp/OmniBook-Engine)

The sample uses chat-scoped customer identity (`membership_code = TG-CHAT-<chat_id>`), a restricted
`RECEPTIONIST` account created through an invitation, and short-lived Bearer access tokens held in
memory by the bot.

## Long polling vs webhook

This sample uses **long polling** (`getUpdates`) because it works locally without a public HTTPS
domain. For a real Telegram deployment, **webhook** mode is usually preferable:

1. Expose a public HTTPS endpoint to a webhook-capable bot service.
2. Register it with `setWebhook` and a strong `secret_token`.
3. Verify `X-Telegram-Bot-Api-Secret-Token` on every request.
4. Apply body size limits, timeouts and rate limits at proxy and application layers.
5. Store conversation state in a shared store if more than one replica runs.
6. Process updates idempotently using Telegram update/message IDs.

## Production hardening checklist

This sample is a demonstration, not a production deployment. Before using the pattern for real:

- Store the Telegram token, bot password and Engine secrets in a secret manager or Docker secrets;
  rotate regularly and never commit them.
- Restrict access to known Telegram user IDs or a verified onboarding flow.
- Verify returning customers' phone ownership (OTP) or link Telegram identities through staff;
  never treat an unverified phone number as an identity assertion.
- Keep bot-side, API and proxy rate limits; add abuse monitoring and per-user booking quotas.
- Log structured error categories and request IDs without tokens, phone numbers or message contents.
- Move wizard state, rate-limit counters and per-chat language preferences to a shared TTL store
  (for example Redis) for multi-instance or crash-resilient deployments. The sample bot supports an
  English (default) and Persian UI; the first `/start` asks for a language and `/settings` changes
  it later, persisted locally in `bot-data/settings.json`.
- Set `OMNIBOOK_ENABLE_DOCS=0`, replace self-signed certificates, and disable the seed and
  development secret generator.
- Keep the bot account least-privileged (`RECEPTIONIST`, not admin/owner).
- Revoke and rotate the BotFather token immediately if it leaks; deleting `.env` does not
  invalidate an issued token.

## Reusing this reference in the main project

1. Copy `bot/bot.py` into the main deployment (or a separate bot service/repository).
2. Configure `ENGINE_URL`, `ENGINE_HOST_HEADER`, `ENGINE_CA_CERT`, tenant ID and the restricted
   service account credentials via environment/secrets.
3. Run the bot as a non-root, read-only container with dropped capabilities and bounded memory,
   similar to `telegram-bot.compose.yaml`.
4. Add it to the same private network as the API, or route through a private authenticated gateway.
5. Keep the bot's `/v1` contract tests and Engine integration tests in CI.

Engine source, migrations and full documentation stay in the
[main repository](https://github.com/AryanGh-imp/OmniBook-Engine) (currently private; will be made
public later).
