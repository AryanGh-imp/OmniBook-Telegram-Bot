# Security Policy

> **Experimental sample only.** This repository is a small demo of connecting OmniBook Engine to
> Telegram. It is not production-ready and may not be suitable for industrial deployment at
> practical scale. Data security and stability are **not guaranteed**.

## Scope

Security issues in this sample's bot code (`bot/`), launchers, Compose configuration and
documentation are in scope. OmniBook Engine is a separate project with its own policy in
[Engine SECURITY.md](https://github.com/AryanGh-imp/OmniBook-Engine/blob/main/SECURITY.md)
(currently private; the main repository will be made public later). The snapshot in `engine/`
carries its own copy of that policy.

## Reporting a vulnerability

Please report vulnerabilities privately to the repository owner (for example, through GitHub's
private vulnerability reporting / Security Advisories) rather than opening a public issue. Include:

- A short description of the issue and affected files/versions
- Steps to reproduce or proof of concept
- Impact and any suggested mitigation
- Whether any real secret or personal data could be exposed

Do not include real Telegram bot tokens, passwords, database URLs, certificates, private keys or
customer data in reports or public issues. Redact sensitive values.

## Secret exposure response

If a bot token, `.env`, database password, JWT key or other secret is accidentally published:

1. Revoke/rotate it immediately at its source:
   - Telegram bot token: use `/revoke` in BotFather and issue a new token.
   - Database/JWT/TLS secrets: regenerate them and restart the stack or deployment.
2. Remove the file from the current tree and, if committed or pushed, purge it from Git history and
   any forks/caches/artifacts. Deleting the file in a later commit is not enough.
3. Review logs/usage for unauthorized access.
4. Document the incident and prevention steps.

## Supported versions

This is a demonstration repository with no formal release support window. Use the latest commit on
the default branch. The Engine snapshot identifies its version in `engine/CHANGELOG.md` and
`engine/pyproject.toml`.

## Security documentation

- [`docs/security.md`](docs/security.md) — sample controls, limitations and secret handling
- [`docs/telegram-integration.md`](docs/telegram-integration.md) — production integration guidance
- [Engine security policy](https://github.com/AryanGh-imp/OmniBook-Engine/blob/main/SECURITY.md) —
  upstream OmniBook Engine policy (currently private)
