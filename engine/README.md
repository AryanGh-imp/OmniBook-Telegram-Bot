<p align="center">
  <img src="docs/assets/logo.png" alt="OmniBook Engine" width="400">
</p>

# OmniBook Engine

<p align="center">
  <strong>A flexible, multi-tenant booking engine built for all kinds of service businesses — from clinics and salons to consulting offices.</strong>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/python-3.12%2B-blue" alt="Python 3.12+">
  <img src="https://img.shields.io/badge/PostgreSQL-17-blue" alt="PostgreSQL 17">
  <img src="https://img.shields.io/badge/tests-346%20passed-brightgreen" alt="Tests 346 passed">
  <img src="https://img.shields.io/badge/license-MIT-green" alt="License MIT">
</p>

OmniBook Engine owns booking rules, persistence, authentication, authorization, migrations and the
HTTP contract. Each business is an isolated tenant with its own calendar, services, forms and
policies. The OmniBook UI is a separate project that talks to this backend through its API.

## Why OmniBook Engine

- **Real tenant isolation:** PostgreSQL row-level security with composite tenant keys keeps every
  business's data separate at the database boundary.
- **Fast at scale:** around **20 ms** per booking at 10,000 appointments and **30 ms** at 25,000,
  after replacing full-tenant checks that took about 85 seconds per booking.
- **Modern session security:** RS256 access tokens, persistent sessions, rotating refresh tokens
  and reuse detection; Argon2id password hashing.
- **Configurable domain:** per-tenant modules, field policies and dynamic forms (JSON Schema
  2020-12), plus timezone- and DST-aware calendars and availability.
- **Verified quality:** **346 tests** including real PostgreSQL integration tests (no mocks),
  plus strict Docker Compose and Nginx TLS deployment with an automated end-to-end checker.

## Quick Start

### Run with Docker Hub (Recommended / Fastest)

This path needs only Docker; no Git clone, Python, uv or manual environment exports are required.
Run these four commands in an empty directory:

```sh
mkdir omnibook-quickstart && cd omnibook-quickstart
docker run --rm --user "$(id -u):$(id -g)" -v "$(pwd):/out" aryangh/omnibook-engine:0.1.0 omnibook init-quickstart /out
docker compose up -d --wait
docker compose run --rm migrate omnibook create-tenant --name "Example Business" --timezone UTC --industry general --admin first_admin
```

PowerShell equivalent:

```powershell
New-Item -ItemType Directory omnibook-quickstart -ErrorAction Stop | Out-Null; Set-Location omnibook-quickstart
$out = (Get-Location).Path -replace '\\', '/'
docker run --rm -v "${out}:/out" aryangh/omnibook-engine:0.1.0 omnibook init-quickstart /out
docker compose up -d --wait
docker compose run --rm migrate omnibook create-tenant --name "Example Business" --timezone UTC --industry general --admin first_admin
```

`omnibook init-quickstart` prepares the completely empty directory for a disposable local trial
only (14-day self-signed certificates, not for production): it copies the deployment templates
(`deploy/`, `scripts/bootstrap_roles.sql`), writes a ready `compose.yaml` for the published image
without source builds, generates disposable credentials, JWT keys and TLS certificates in
`./secrets`, and writes `.env` beside `compose.yaml` with `OMNIBOOK_SECRET_FILES=./secrets`.
Compose loads that `.env` automatically, so neither `--env-file` nor `--no-build` is needed. Pass
`--image <image-ref>` to `init-quickstart` or set `OMNIBOOK_IMAGE` to use another published image.
The command refuses non-empty directories and symlinks without overwriting anything and removes
partially created files on error. It does not print secrets.

Then open Swagger UI at `https://localhost:8443/docs` (API at `https://localhost:8443`, OpenAPI at
`https://localhost:8443/openapi.json`). Trust `omnibook-quickstart/secrets/ca_cert` or accept the
browser warning for local testing only. Stop the stack with `docker compose stop`; follow logs with
`docker compose logs -f api`.

### Build from Source (Local Compose)

For developers who want to change the source or run tests, clone the repository and use the local
toolchain with `uv`:

```sh
git clone https://github.com/AryanGh-imp/OmniBook-Engine "OmniBook Engine"
cd "OmniBook Engine"
uv run --frozen omnibook create-dev-secrets ../omnibook-secrets
docker compose --env-file ../omnibook-secrets/.env up -d --wait
curl --cacert ../omnibook-secrets/ca_cert https://localhost:8443/health/ready
```

For a local Python installation without Docker, see [Development](docs/development.md#local-installation).

## Architecture

```text
OmniBook UI (separate repository)
        │  HTTPS + JSON + Bearer JWT
        ▼
Nginx (TLS, request limits, no access log)
        ▼
FastAPI application
  ├─ request/body/JSON boundaries
  ├─ explicit Pydantic DTOs
  ├─ RS256 access tokens + persistent sessions
  └─ tenant transactions
        ▼
services: bookings, records, availability, roles
        ▼
SQLAlchemy 2.0 + psycopg 3
        ▼
PostgreSQL 17
  ├─ schema, indexes, composite keys, deferred constraints
  ├─ row-level security and restricted group roles
  ├─ append-only history and immutability triggers
  └─ SECURITY DEFINER functions for tenant checks and booking rules
```

UI, invitation delivery, recovery email, payments and production secret management belong to the
UI project or deployment environment.

## Main Configuration

The full settings table is in [HTTP API](docs/api.md#running-the-server); `.env.example` lists all
placeholders.

| Variable | Purpose |
| --- | --- |
| `OMNIBOOK_DATABASE_URL` / `OMNIBOOK_MIGRATION_URL` | Restricted runtime URL / owner-capable migration URL |
| `OMNIBOOK_JWT_*` | Signing key, public keyring, active key ID, issuer and audience |
| `OMNIBOOK_ALLOWED_HOSTS` | JSON list of accepted hostnames |
| `OMNIBOOK_CORS_ORIGINS` | JSON list of HTTPS UI origins |
| `OMNIBOOK_ENABLE_DOCS` | Enable `/docs` and `/openapi.json`; default false |
| `OMNIBOOK_SECRET_FILES` | Compose directory containing file-backed secrets |
| `OMNIBOOK_IMAGE` | Compose image override; defaults to `omnibook-engine:local`, or the published image in generated quickstart files |

Never commit database passwords, private keys, invitation tokens or environment files.

## Documentation

| Document | Contents |
| --- | --- |
| [Architecture](docs/architecture.md) | System boundaries, tenant transactions and data model |
| [HTTP API](docs/api.md) | Routes, authentication, error contract and worked `curl` examples |
| [Development](docs/development.md) | Local installation, configuration, migrations, testing and troubleshooting |
| [Container deployment](docs/deployment.md) | Compose, TLS, secrets, verification and runtime limits |
| [Technology stack](docs/technology-stack.md) | Technology decisions and implementation status |
| [Release and upgrade guide](docs/release.md) | Migrations, backup/restore, Docker Hub publication and checklist |
| [Security policy](SECURITY.md) | Supported versions, scope and private disclosure |
| [Changelog](CHANGELOG.md) | Implemented changes and planned work |

## Security, Contributing and License

Report vulnerabilities privately; see [`SECURITY.md`](SECURITY.md). Contributions follow
[`CONTRIBUTING.md`](CONTRIBUTING.md) and [`CODE_OF_CONDUCT.md`](CODE_OF_CONDUCT.md); keep public
documentation in English, use synthetic data and never commit secrets or generated reports.

OmniBook Engine is licensed under the [MIT License](LICENSE).
