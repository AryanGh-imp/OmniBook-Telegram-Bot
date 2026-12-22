# Security Notes

> **Experimental sample only.** Data security and stability are not guaranteed. This sample is
> intended to demonstrate the Engine-to-Telegram integration pattern and is not ready for
> industrial deployment at practical scale.

## Scope

This document describes the security posture of the code in this sample (`bot/`, launchers and
Compose files). OmniBook Engine has its own security model in the main repository:
[Engine SECURITY.md](https://github.com/AryanGh-imp/OmniBook-Engine/blob/main/SECURITY.md) and
[Engine architecture](https://github.com/AryanGh-imp/OmniBook-Engine/blob/main/docs/architecture.md)
(links are currently private; the main repository will be published later).

## Implemented sample controls

### Chat and access controls

- **Private chats only:** messages and callbacks from groups, supergroups and channels are rejected.
  A group chat ID is shared by all members, so group access would expose chat-scoped bookings.
- **Optional allowlist:** `TELEGRAM_ALLOWED_USER_IDS` restricts the bot to selected Telegram user
  IDs. When empty, the demo is a public booking bot, acceptable only for synthetic demo data.
- **Per-chat rate limiting:** an in-memory sliding window (default 30 actions per 60 seconds)
  limits spam and accidental loops.
- **Ownership checks:** viewing history and cancelling an appointment require the appointment to
  belong to the chat's customer. Callbacks verify that the selected service/resource pair is active
  and consistent.
- **No phone-based account takeover:** the bot never searches customers by submitted phone number.
  Each private chat maps only to a customer with `membership_code = TG-CHAT-<chat_id>`.

### Input and output handling

- Dates are normalized (Persian/Arabic digits and `/` or `.` separators) and validated with strict
  `YYYY-MM-DD` parsing.
- Phone numbers are restricted to `+?` followed by 5–20 digits; names are required and limited to
  100 characters.
- Callback data is parsed defensively; malformed values are rejected safely.
- Every dynamic value inserted into Telegram HTML messages is escaped with `html.escape`.
- Long histories are summarized to the most recent entries.

### Conversation state and credentials

- In-memory booking state is bounded (`MAX_CHAT_STATE`), expires after 30 minutes of inactivity and
  is not persisted. Customer lookup works after restart because it is recovered from Engine by
  membership code.
- The only local bot file is `bot-data/settings.json`, which stores non-sensitive language
  preferences (`chat_id` → `en`/`fa`). It contains no tokens, phone numbers or customer mapping;
  the folder is ignored by `.gitignore` and the UI defaults to English.
- `.env`, `secrets/`, `bot-data/`, keys, certificates, dumps and caches are ignored by `.gitignore`
  and are not part of the repository.
- Compose runs the bot with a read-only root filesystem, dropped capabilities,
  `no-new-privileges`, tmpfs `/tmp` and a 256 MB memory limit.
- The bot does not mount database, JWT or migration secrets; only the one-shot seed container
  mounts migration access.
- The bot ignores environment proxy variables when calling Telegram so the token is not sent
  through an unrelated proxy.
- Logging records only status codes/error classes, not tokens, message contents or phone numbers.

## Known limitations

These are acceptable only for a small educational demo and must be addressed before any real use:

1. **No phone/identity verification (OTP):** the bot cannot prove the user owns the submitted phone
   number. Returning customers or staff linking need a verified onboarding flow.
2. **Public demo by default:** without `TELEGRAM_ALLOWED_USER_IDS`, anyone who finds the bot can
   use it and create appointments.
3. **In-memory state and rate limits:** they reset on restart and are not shared across multiple
   bot replicas.
4. **Long polling only:** production Telegram bots usually prefer signed webhooks behind a hardened
   HTTPS endpoint.
5. **Disposable local secrets:** generated passwords/certificates, loopback HTTPS and
   `OMNIBOOK_ENABLE_DOCS=1` are for local demos only.
6. **Synthetic seed data:** the seed script must not run in production.
7. **Telegram stores message history:** avoid sending sensitive data beyond what the workflow needs.
8. **No production guarantee:** security, durability and data stability of this sample are not
   guaranteed.

## Secret handling checklist before publishing

- [ ] `.env` is not present in the repository or any commit history.
- [ ] `secrets/`, `bot-data/` and any database dumps or certificates are not present.
- [ ] `TELEGRAM_ALLOWED_USER_IDS` is configured if the bot should be private.
- [ ] The BotFather token was revoked and replaced if it was ever shared or copied anywhere.
- [ ] Local demo credentials are not reused anywhere else.
- [ ] `git status --ignored` confirms generated files remain ignored.

## Reporting security issues

See [`../SECURITY.md`](../SECURITY.md). Do not open a public issue containing a real token,
password, customer data or exploitable details.
