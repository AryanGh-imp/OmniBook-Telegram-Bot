# Development

## Requirements

- Python 3.12 or later (the repository pins 3.12.16 with mise).
- PostgreSQL 17.
- uv 0.13.4 or later.
- mise is recommended for the pinned local toolchain.
- Docker and Docker Compose 2.24.4 or later for the container path.
- Git.

Local installation and Docker are separate paths. The local path uses your own PostgreSQL and API
process; the Docker path builds the pinned image and starts PostgreSQL, migrations, the API and
Nginx together. See [container deployment](deployment.md) for the container path.

## Local installation

Run the remaining commands from the repository root.

### 1. Clone and enter the repository

```sh
git clone https://github.com/AryanGh-imp/OmniBook-Engine "OmniBook Engine"
cd "OmniBook Engine"
```

### 2. Install the toolchain

With mise:

```sh
mise trust mise.toml
mise install python uv
mise exec -- uv sync --frozen --extra dev
```

If Python and uv are already installed, `uv sync --frozen --extra dev` is enough. The project
environment is `.venv`; do not commit it.

On Windows PowerShell, if a shell function consumes the bare `--` separator, use
`mise.exe exec -- uv ...` or `mise exec "--" uv ...`.

### 3. Prepare PostgreSQL

Create a database as a PostgreSQL administrator:

```sh
createdb -U postgres omnibook
psql -U postgres -d omnibook -f scripts/bootstrap_roles.sql
```

`bootstrap_roles.sql` creates two `NOLOGIN` group roles:

- `omnibook_owner` owns the schema and is used only by the migration login.
- `omnibook_app` receives runtime permissions and is used only by the runtime login.

Create two separate login roles and grant the matching groups. Replace the placeholder
passwords with generated values and keep them outside source control:

```sh
psql -U postgres -d omnibook -c "CREATE ROLE omnibook_migration_login LOGIN PASSWORD '<generated-password>';"
psql -U postgres -d omnibook -c "CREATE ROLE omnibook_runtime_login LOGIN PASSWORD '<generated-password>';"
psql -U postgres -d omnibook -c "GRANT omnibook_owner TO omnibook_migration_login;"
psql -U postgres -d omnibook -c "GRANT omnibook_app TO omnibook_runtime_login;"
psql -U postgres -d omnibook -c "GRANT CONNECT ON DATABASE omnibook TO omnibook_owner, omnibook_app;"
```

The migration login must be able to `SET ROLE omnibook_owner`. The runtime login must not own
the schema, be a superuser, create roles/databases, bypass RLS or join `omnibook_owner`.

Remote connections require `sslmode=verify-full` and a trusted CA. Loopback connections can use
`OMNIBOOK_ALLOW_LOCAL_INSECURE=1` for disposable development only.

### 4. Generate local JWT keys

Choose a private directory outside version control and generate a matching RSA key pair:

```sh
uv run --frozen python scripts/create_jwt_keys.py ../omnibook-secrets
```

The script refuses to overwrite existing files and prints only the created paths. Keep the
private key private. For production, use your secret manager and key-rotation procedure.

### 5. Configure the environment

The program does **not** load `.env` files automatically. Export the variables in the process
that runs the CLI or API. `.env.example` lists the complete set with safe placeholders.

```sh
export OMNIBOOK_DATABASE_URL='postgresql+psycopg://omnibook_runtime_login:<password>@127.0.0.1:5432/omnibook'
export OMNIBOOK_MIGRATION_URL='postgresql+psycopg://omnibook_migration_login:<password>@127.0.0.1:5432/omnibook'
export OMNIBOOK_ALLOW_LOCAL_INSECURE=1

export OMNIBOOK_JWT_PRIVATE_KEY_FILE='/absolute/path/omnibook-secrets/private.pem'
export OMNIBOOK_JWT_PUBLIC_KEY_FILES='{"local":"/absolute/path/omnibook-secrets/public.pem"}'
export OMNIBOOK_JWT_ACTIVE_KID='local'
export OMNIBOOK_JWT_ISSUER='http://127.0.0.1:8000'
export OMNIBOOK_JWT_AUDIENCE='omnibook-engine'
export OMNIBOOK_ALLOWED_HOSTS='["127.0.0.1","localhost"]'
export OMNIBOOK_CORS_ORIGINS='[]'
export OMNIBOOK_ENABLE_DOCS=1
```

PowerShell equivalent:

```powershell
$env:OMNIBOOK_DATABASE_URL = 'postgresql+psycopg://omnibook_runtime_login:<password>@127.0.0.1:5432/omnibook'
$env:OMNIBOOK_MIGRATION_URL = 'postgresql+psycopg://omnibook_migration_login:<password>@127.0.0.1:5432/omnibook'
$env:OMNIBOOK_ALLOW_LOCAL_INSECURE = '1'
$env:OMNIBOOK_JWT_PRIVATE_KEY_FILE = 'C:\path\to\omnibook-secrets\private.pem'
$env:OMNIBOOK_JWT_PUBLIC_KEY_FILES = '{"local":"C:\\path\\to\\omnibook-secrets\\public.pem"}'
$env:OMNIBOOK_JWT_ACTIVE_KID = 'local'
$env:OMNIBOOK_JWT_ISSUER = 'http://127.0.0.1:8000'
$env:OMNIBOOK_JWT_AUDIENCE = 'omnibook-engine'
$env:OMNIBOOK_ALLOWED_HOSTS = '["127.0.0.1","localhost"]'
$env:OMNIBOOK_ENABLE_DOCS = '1'
```

### 6. Apply migrations

```sh
uv run --frozen omnibook migrate
```

Migrations are forward-only. A failed command rolls back its transaction; restoring a reviewed
backup or writing a new forward migration is the recovery path. Applied revisions are immutable.

### 7. Create the first business and administrator

```sh
uv run --frozen omnibook create-tenant \
  --name "Example Business" \
  --timezone UTC \
  --industry general \
  --admin first_admin
```

The command prompts for the application password and prints the tenant ID. New tenants start
with optional modules disabled. Additional administrators can be added with:

```sh
uv run --frozen omnibook create-admin --tenant-id <tenant-id> --username second_admin
```

Operator recovery of a global account is available through:

```sh
uv run --frozen omnibook reset-password --username <username>
```

Recovery revokes all of that account's sessions across businesses. Verify account ownership
through an appropriate process before running it.

### 8. Start the API

```sh
uv run --frozen uvicorn omnibook.api:create_app \
  --factory --host 127.0.0.1 --port 8000 \
  --no-proxy-headers --no-access-log
```

`create_app(settings, engine=...)` also supports trusted programmatic configuration and test
injection. Importing the package does not open a database connection.

### 9. Verify readiness

```sh
curl http://127.0.0.1:8000/health/live
curl http://127.0.0.1:8000/health/ready
```

`/health/live` checks the process. `/health/ready` checks core/session schema access and rejects
a privileged or schema-owner runtime role.

### 10. Explore the API

With `OMNIBOOK_ENABLE_DOCS=1`, open:

- `http://127.0.0.1:8000/docs`
- `http://127.0.0.1:8000/openapi.json`

The committed contract is [`docs/openapi.json`](openapi.json). Docs are disabled by default
outside local development. Worked `curl` examples are in [HTTP API](api.md#example-requests).

## Configuration

The full settings table is in [HTTP API](api.md#running-the-server). The most important
variables are:

| Variable | Required | Purpose |
| --- | --- | --- |
| `OMNIBOOK_DATABASE_URL` | yes | Restricted runtime SQLAlchemy URL |
| `OMNIBOOK_MIGRATION_URL` | CLI only | Owner-capable migration/provisioning URL |
| `OMNIBOOK_MIGRATION_URL_FILE` | container alternative | File containing the migration URL |
| `OMNIBOOK_JWT_PRIVATE_KEY_FILE` | yes | PEM RSA signing key, at least 2048 bits |
| `OMNIBOOK_JWT_PUBLIC_KEY_FILES` | yes | JSON object mapping key IDs to public-key files |
| `OMNIBOOK_JWT_ACTIVE_KID` | yes | Active signing key ID |
| `OMNIBOOK_JWT_ISSUER` / `OMNIBOOK_JWT_AUDIENCE` | yes | Required token issuer and audience |
| `OMNIBOOK_ALLOWED_HOSTS` | yes | JSON list of accepted hostnames |
| `OMNIBOOK_CORS_ORIGINS` | no | JSON list of HTTPS UI origins |
| `OMNIBOOK_ENABLE_DOCS` | no | Enable `/docs` and `/openapi.json`; default false |
| `OMNIBOOK_MAX_BODY_BYTES` | no | JSON body limit; default 300000 |
| `OMNIBOOK_ALLOW_LOCAL_INSECURE` | development only | Permit loopback PostgreSQL without TLS |
| `OMNIBOOK_SECRETS_DIR` | container | Directory containing `omnibook_database_url` |
| `OMNIBOOK_SECRET_FILES` | Compose | Host directory of file-backed Compose secrets |

Never commit database passwords, private keys, invitation tokens or environment files.

## Testing

Integration tests require a dedicated PostgreSQL database whose name starts with
`omnibook_test`. Both URLs must address the same database and use separate migration/runtime
logins. Tests truncate application tables between cases; never point them at production,
staging or a shared development database.

```sh
export OMNIBOOK_TEST_MIGRATION_URL='postgresql+psycopg://omnibook_migration_login:<password>@127.0.0.1:5432/omnibook_test_local'
export OMNIBOOK_TEST_DATABASE_URL='postgresql+psycopg://omnibook_runtime_login:<password>@127.0.0.1:5432/omnibook_test_local'

uv run --frozen pytest -q
uv run --frozen ruff check src tests scripts
uv run --frozen ruff format --check src tests scripts
uv run --frozen mypy src
uv run --frozen python scripts/export_openapi.py --output /tmp/openapi.json
```

Without the two test URLs, PostgreSQL tests are skipped. A skipped run does not validate
database behavior. CI requires every PostgreSQL test to run without skips. Test fixtures use
synthetic records and fresh application passwords.

## Mise toolchain

`mise.toml` pins Python 3.12.16 and uv 0.13.4. `.python-version` keeps direct uv commands on the same interpreter. Activate mise in your shell profile using its documented shell setup, then run these commands from the repository root:

```sh
mise trust mise.toml
mise install python uv
mise exec -- uv sync --frozen --extra dev
mise exec -- uv lock --check
```

Mise installs the language runtime and uv in its configured data directory. uv creates `.venv` beside `pyproject.toml` and installs the locked runtime and development dependencies there. The project disables uv-managed Python downloads so the interpreter comes from the configured toolchain. The optional mise Python environment directive activates the existing `.venv` and leaves creation to uv.

Run checks with `mise exec -- uv run --frozen ...`, or use `uv run --frozen ...` in a shell with mise activation. The Python 3.12/3.13 CI matrix explicitly sets `UV_PYTHON`, ensuring each job tests its selected interpreter instead of the local `.python-version` pin. Hatchling is an isolated build dependency; it does not need to be installed globally.

## IDE setup

Select the project environment interpreter (`.venv/Scripts/python.exe` on Windows or `.venv/bin/python` on Unix). Mark `src` as a source root and `tests` as a test source root. Exclude virtual environments, `Project Reports`, `temp docs` and generated caches or build outputs from indexing. Keep interpreter, package requirement and unresolved reference inspections enabled.

In PowerShell, use `mise.exe exec -- uv ...` if a shell function consumes the bare `--` separator. The equivalent quoted function call is `mise exec "--" uv ...`.

On Windows, use PowerShell 7 for a mise-activated terminal. When mise activates the project environment, disable the IDE's separate virtual-environment activation for that project to avoid duplicate startup commands. Paths containing spaces need PowerShell quoting; manual activation from the repository root is:

```powershell
. '.\.venv\Scripts\Activate.ps1'
```

Service signatures expose SQLAlchemy engine and session types and preserve the mapped result type for generic record operations. Run the static checks above from the repository root before investigating IDE-specific diagnostics.

## Migrations

Use `omnibook migrate` for deployment, or `omnibook.migration.upgrade(engine)` from trusted administration code. Revision state resides in the restricted `omnibook_migrations` schema. Upgrades run inside a SQLAlchemy transaction and take a migration advisory lock.

`alembic.ini` points to the migration environment shipped inside the package. From a source checkout, use Alembic to create a new revision after changing models. Review generated changes and add explicit operations for functions, triggers, row policies and grants. Keep applied revisions immutable.

When adding a mapping, place it in the relevant `src/omnibook/db/models/` module and export it from the package's `__init__.py` so it joins the shared metadata. Moving a mapping between modules or reusing mapping helpers requires no migration when database metadata remains identical. Validate registration in a fresh process and run the PostgreSQL metadata comparison after such changes.

## Packaging

```sh
uv build
```

Hatchling writes a wheel and source distribution to `dist/`. The wheel contains the runtime package, domain contract and migration resources. The source distribution also includes tests, development documentation and the role bootstrap script. Install the wheel into a clean environment and verify its CLI and packaged migrations before release.

HTTPX directly exercises the ASGI application and real PostgreSQL transactions in API integration tests. It is available in the development extra. Follow [the technology stack](technology-stack.md) for API, authentication and deployment decisions.

Security-related dependency minimums apply to the test runner, HTTP client dependencies and migration templating. Mako is used by Alembic to generate revisions; it does not provide a UI for Engine. Keep these constraints when updating dependencies.

## API contracts and CI

Run Ruff on `src tests scripts`. HTTP tests check authentication, live RBAC, object isolation, transactional booking behavior, deferred commit failures, bounded inputs and safe error responses. Regenerate `docs/openapi.json` with `scripts/export_openapi.py` after HTTP contract changes. The export uses ephemeral keys and never connects to a database.

The committed `uv.lock` must match `pyproject.toml`; use `uv lock` after intentional dependency edits and verify a frozen install. Build and verify both distributions. CI requires every PostgreSQL test to run without skips and compares the generated OpenAPI document with the committed contract. See [deployment](deployment.md) for container and verification configuration.

Sequence-backed defaults use `compare_server_defaults` when configuring Alembic autogeneration. It compares sequence identities without calling `nextval`, detects changed allocators and prevents metadata inspection from advancing record IDs. Keep the callback enabled when configuring custom migration contexts.

## Release preparation

Follow the [release and upgrade guide](release.md) before proposing a release. It covers migration notes, backup and restore, recovery, Docker upgrades, Docker Hub publication and the publication checklist. Do not create tags, registry releases or external deployments without explicit owner approval.

## Project structure

```text
src/omnibook/
  auth.py                 password hashing and tenant-aware authentication
  domain.py               field, amount, JSON and form validation
  services/               bookings, records, availability and roles
  api/                    FastAPI factory, settings, tokens, sessions, DTOs and routes
  db/models/              26 SQLAlchemy mappings in topic modules
  db/migrations/          Alembic revisions and native PostgreSQL SQL
  migration.py            transactional migration runner
  provisioning.py         tenant and administrator provisioning
  cli.py                  operational commands
  quickstart.py           Docker-only quickstart deployment initializer
  development_secrets.py  disposable local credentials, certificates and .env
tests/                    PostgreSQL/HTTPX integration and unit tests
scripts/                  deployment checks, OpenAPI export, CI and key generation
docs/                     architecture, API, development, deployment and release notes
deploy/                   Nginx and PostgreSQL TLS configuration
```

`Project Reports/` and `temp docs/` are ignored local material and are not part of the package.

## Troubleshooting

| Symptom | Check |
| --- | --- |
| `Invalid PostgreSQL connection URL` | Use `postgresql+psycopg://...`; remote URLs need `sslmode=verify-full` and a trusted CA. |
| `Runtime must not use a privileged/schema-owner role` | Grant `omnibook_app`, not `omnibook_owner`, to the runtime login. |
| `Inactive or foreign membership` | Verify the tenant, user and membership are active. |
| Migration fails | Run it with the migration login; inspect the transaction error and restore a verified backup if a forward fix is required. |
| `JWT` key errors | Confirm private/public keys match, are RSA keys of at least 2048 bits, and the active key ID exists. |
| `Missing environment variable` | Export the required settings in the same process; the app does not load `.env`. |
| Port already in use | Change `--port` for local runs or `OMNIBOOK_HTTPS_PORT` for Compose. |
| PostgreSQL tests are skipped | Set both `OMNIBOOK_TEST_*` URLs to the same `omnibook_test*` database. |
