# Container deployment

The repository provides a pinned Python runtime image, PostgreSQL 17, a one-shot migration service, the API and an unprivileged Nginx TLS proxy. `uv.lock` controls Python dependencies; container base images are pinned by digest. Review and update those pins as patches are released.

## External configuration

Supply a private directory through `OMNIBOOK_SECRET_FILES`. It must contain:

- `db_password`, `runtime_password`, `migration_password`: separate database login secrets.
- `runtime_url`, `migration_url`: SQLAlchemy URLs targeting `db/omnibook`, with `sslmode=verify-full&sslrootcert=/run/secrets/ca_cert`.
- `ca_cert`, `db_cert`, `db_key`: a trusted CA and PostgreSQL certificate/key; the certificate must include DNS SAN `db`.
- `jwt_private`, `jwt_public`: matching RSA signing and verification keys.
- `proxy_cert`, `proxy_key`: certificate/key for the actual HTTPS domain.

The runtime login is `omnibook_runtime_login` and receives only `omnibook_app`. The migration login is `omnibook_migration_login` and receives only `omnibook_owner`. The API never mounts migration or database-administrator credentials. The database port is not published, and its network is internal. The proxy can reach the API through a separate gateway network.

Compose file-backed secrets are individual read-only mounts. Ensure the files are readable by their designated container accounts while restricting host directory access. File-backed Compose secrets do not provide an encrypted secret manager. Use your deployment platform's secret storage for production and keep all real credentials outside the repository.

Set the nonsecret values `OMNIBOOK_JWT_ISSUER`, `OMNIBOOK_JWT_AUDIENCE` and `OMNIBOOK_ALLOWED_HOSTS` (JSON list). Set `OMNIBOOK_CORS_ORIGINS` only for known UI origins. Compose also passes `OMNIBOOK_ACCESS_TOKEN_SECONDS`, `OMNIBOOK_SESSION_SECONDS` and `OMNIBOOK_INVITATION_SECONDS`, with the defaults documented in the API settings. `OMNIBOOK_ENABLE_DOCS` defaults to `0`; enable it only for disposable local development. The default bind is loopback port 8443; explicitly set `OMNIBOOK_BIND_ADDRESS` and `OMNIBOOK_HTTPS_PORT` when planning external ingress. The development secret generator writes these nonsecret values and `OMNIBOOK_SECRET_FILES` into a ready `.env` file. With `create-dev-secrets`, pass it with `docker compose --env-file <private-directory>/.env ...` instead of exporting variables manually. With `init-quickstart`, `.env` is written beside `compose.yaml` and references `./secrets`, so Compose loads it automatically without `--env-file` or `--no-build`.

```sh
docker compose config --quiet
docker compose build
docker compose up -d --wait
```

The database initializes restricted group and login roles only on a new volume. The migration service must exit successfully before the API starts. API readiness verifies access to the deployed schema and rejects privileged runtime credentials. The proxy waits for API readiness. Changing initial password files does not rotate database passwords in an existing volume; rotate them through controlled database administration and update the connection secrets together.

## Disposable local development

### Docker-only quickstart (no repository clone)

On a machine with only Docker and Docker Compose 2.24.4 or later, run these four commands in an
empty directory:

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

`omnibook init-quickstart <output-dir> [--image <image-ref>]` prepares a new or existing completely
empty directory for a disposable local trial (14-day self-signed certificates, not for production).
It copies `deploy/postgres/*`, `deploy/nginx/nginx.conf` and `scripts/bootstrap_roles.sql` from the
image into the directory, renders `compose.yaml` from the repository template without `build: .`
for `api` and `migrate` using `${OMNIBOOK_IMAGE:-<image-ref>}`, generates disposable credentials,
JWT keys and TLS certificates in `<output-dir>/secrets`, and writes `.env` directly beside
`compose.yaml` with `OMNIBOOK_SECRET_FILES=./secrets`. Compose loads that `.env` automatically, so
neither `--env-file` nor `--no-build` is needed. The default image reference is
`aryangh/omnibook-engine:0.1.0`; pass `--image` or set `OMNIBOOK_IMAGE` to use another image.

The command refuses non-empty directories (including directories containing `.git` or previous
files) and symbolic links without overwriting anything. Files are created atomically with
`O_CREAT|O_EXCL|O_NOFOLLOW`, partial output is removed on error, and initialization does not depend
on `/etc/passwd`, `Path.home()` or `getpass.getuser()`, so `--user "$(id -u):$(id -g)"` works in a
Linux container. It does not print secrets. The private directory protects host access; files are
readable for individual unprivileged container secret mounts. On Windows, restrict the directory
ACL.

Then open Swagger UI at `https://localhost:8443/docs` (API at `https://localhost:8443`, OpenAPI at
`https://localhost:8443/openapi.json`) and trust `<output-dir>/secrets/ca_cert`, or accept the
browser warning for local testing only. Do not disable certificate verification. Stop local
services with `docker compose stop`; follow logs with `docker compose logs -f api`. Preserve the
database volume when it contains useful data, and maintain verified PostgreSQL backups and test
restoration before production deployment.

### Repository-based local secrets (`create-dev-secrets`)

Choose a new directory under an existing private parent, outside version control, and set
`PRIVATE_DIRECTORY` to that path:

```sh
export PRIVATE_DIRECTORY=../omnibook-secrets
uv run --frozen omnibook create-dev-secrets "$PRIVATE_DIRECTORY"
```

The same command is available inside the container image, so a Docker-only setup with a repository
checkout can run
`docker run --rm --user "$(id -u):$(id -g)" -v "$(pwd)/$PRIVATE_DIRECTORY:/secrets" <image> omnibook create-dev-secrets /secrets --env-secret-dir "$(pwd)/$PRIVATE_DIRECTORY"`
after creating the empty directory with `mkdir -p "$PRIVATE_DIRECTORY"`. The compatibility script
`scripts/create_development_secrets.py` remains a wrapper around the same implementation.
`--env-secret-dir` selects the host path written to `OMNIBOOK_SECRET_FILES` in `.env`; it defaults
to the output directory. This command creates only the credential/certificate files and `.env`; it
does not copy deployment files or render `compose.yaml`.

This creates separate random credentials and 14-day certificates for `db` and loopback HTTPS, with a disposable CA, and writes a ready-to-use `.env` file beside them. The command accepts a new directory or an existing empty directory (for example a Docker bind-mount target). It refuses non-empty directories, existing target files and symbolic links without overwriting anything, and removes partially created files on error. It does not print secrets. The private directory protects host access; files are readable for individual unprivileged container secret mounts. On Windows, restrict the directory ACL. These certificates and credentials are for disposable development only.

The generated `.env` supplies `OMNIBOOK_SECRET_FILES` and the local Compose settings, including `OMNIBOOK_ENABLE_DOCS=1`, so no manual exports are needed. Use `localhost` in the allowed-host list and connect to `https://localhost:8443`, trusting the generated `ca_cert`. Do not disable certificate verification. Provision the first tenant using the migration service's CLI, which prompts for application passwords:

```sh
docker compose --env-file "$PRIVATE_DIRECTORY/.env" up -d --wait
docker compose --env-file "$PRIVATE_DIRECTORY/.env" run --rm migrate omnibook create-tenant --name "Example Business" --timezone UTC --industry general --admin first_admin
curl --cacert "$PRIVATE_DIRECTORY/ca_cert" https://localhost:8443/health/ready
```

With the generated `.env`, the API is at `https://localhost:8443` and Swagger UI is at `https://localhost:8443/docs`. Stop local services with `docker compose --env-file "$PRIVATE_DIRECTORY/.env" stop`; follow logs with `docker compose --env-file "$PRIVATE_DIRECTORY/.env" logs -f api`.

## Repeatable deployment verification

Use a local Docker engine and Docker Compose 2.24.4 or later. Supply a new output directory under an existing private parent:

```sh
uv run --frozen python scripts/check_deployment.py "$PRIVATE_PARENT/deployment-check"
```

The checker builds the current Dockerfile, then generates disposable credentials and certificates by running the built image's `omnibook create-dev-secrets` command through `docker run --rm`. It starts a unique Compose project with a new database volume and `--no-build`. It first applies revision `0001`, provisions a business and a catalog record, then upgrades to the current schema and verifies those credentials, settings and catalog data through the runtime login. It publishes no ports by default. A client in the proxy's network namespace validates the HTTPS certificate and exercises login, resource/service setup, availability, booking, overlap rejection, confirmation, cancellation and audit history. It also exercises administrator invitations, acceptance, role denial, single use, logout, refresh rotation/replay and password changes. Additional checks cover the nonroot runtime account, database TLS, restricted database permissions and absence of migration credentials in the API container.

The same isolated PostgreSQL instance produces a custom-format `pg_dump` backup and restores it into a new database. Authentication and tenant-scoped queries run through the runtime login in the restored database; booking snapshots, audit events, the administrator's session state and invitation state must match the original. This checks the application's schema and data restoration, including database functions, policies and grants. Production restoration to a new PostgreSQL instance also requires separately managed login/group roles, credentials, certificates and server configuration; database dumps do not include those cluster-level settings.

The checker always attempts to stop its services and verifies that no project containers remain running. It preserves logs, the backup and stopped volumes for inspection. The output directory contains disposable secrets and must remain private. It refuses to reuse an existing output directory. These checks create synthetic data and do not use an existing application's database.

In addition to the repository Compose checks, the checker exercises the zero-clone quickstart flow in a new temporary completely empty directory outside the repository. It runs the built image's `omnibook init-quickstart /out --image <image>` through `docker run --rm`, then runs `docker compose up -d --wait` in that directory without `--env-file` or `--no-build`, creates a tenant with `omnibook create-tenant`, and verifies `/health/ready` over loopback HTTPS using the generated CA. It stops that Compose project and verifies that no containers remain running.

To verify a published loopback HTTPS endpoint as well, choose a free port:

```sh
uv run --frozen python scripts/check_deployment.py "$PRIVATE_PARENT/host-check" --https-port 18443
```

`--context` selects an explicit local Docker context when needed. The host check trusts the generated CA and retains certificate verification. A host connection failure is reported separately from successful checks inside the container network.

## Runtime and perimeter

The API uses a nonroot user, a read-only root filesystem, dropped capabilities, a bounded connection pool, concurrency and process limits, and graceful shutdown. It uses one worker by default. Nginx runs without root, applies TLS, body/header/time limits, IP request/connection limits, and HSTS. Login uses a 5-request/minute IP budget with a burst of 5; refresh, invitation acceptance and password changes share a 10-request/minute IP budget with a burst of 10. Application authentication limits also apply. Access logs are disabled to avoid storing tokens and query data. Nginx does not retry state-changing requests upstream. The proxy and API share a dedicated `gateway` bridge subnet (`10.213.250.0/24`) with the proxy fixed at `10.213.250.10`; Nginx overwrites `X-Forwarded-For` with `$remote_addr` and the API runs Uvicorn with `--proxy-headers` and `FORWARDED_ALLOW_IPS=10.213.250.10` (the image default is `127.0.0.1`), so client-IP rate limits work per real client while direct callers outside that trusted proxy cannot forge the header. If another proxy, load balancer or CDN is placed in front, or the gateway subnet is changed, update both the proxy address and the forwarded-allow-ips value deliberately; do not use wildcard trust and keep the API port unpublished.

Before upgrading an existing deployment, preserve and verify a backup, run the migration service and restart API workers together. Revision `0003` preserves domain data and active sessions, revokes existing sessions tied to inactive identities or businesses, and prevents generic membership creation or account reassignment. Revision `0004` makes an active business part of the runtime tenant check, so an inactive business cannot continue through a service transaction even if a worker still holds an older principal. Revision `0005` replaces the deferred full-tenant invariant scan with row-scoped, index-backed checks and adds two query indexes without rewriting existing rows; schedule the migration window according to table size. Review clients that use the deprecated membership POST and migrate them to invitation acceptance. Reactivating an identity requires a fresh login. Revision `0002` preserves domain data but requires clients to log in again because earlier access tokens lack persistent session records. Set `OMNIBOOK_SESSION_SECONDS` and `OMNIBOOK_INVITATION_SECONDS` through API configuration if the defaults do not fit the deployment; see the bounds in [API settings](api.md#running-the-server).

Review worker capacity, aggregate login budgets, distributed throttling, key rotation, monitoring, backup storage, production certificate renewal, UI origins and the deployment domain before exposing the service. The repository does not select those organization-specific policies automatically. See the [release and upgrade guide](release.md) for backup, recovery and publication conditions.

## Continuous verification

`.github/workflows/checks.yml` defines locked installation, Ruff, mypy, complete PostgreSQL/HTTPX tests with coverage, package builds and OpenAPI parity on Python 3.12 and 3.13. Its PostgreSQL trust authentication is confined to the disposable loopback CI service. `scripts/run_ci_tests.py` checks the CI environment and dedicated database name and fails if any test is skipped. A separate deployment job builds and exercises Compose, HTTPS and backup restoration with disposable TLS credentials. Only selected diagnostic logs are uploaded; credentials, certificates and database dumps are excluded from artifacts. The workflow does not publish packages or deploy services to an external environment.
