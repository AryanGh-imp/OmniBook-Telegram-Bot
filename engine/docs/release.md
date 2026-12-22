# Release and upgrade guide

This document prepares a release; it does not publish one. Creating a tag, a GitHub release, a
package on a registry or a production deployment requires explicit owner approval.

## Current release candidate

| Item | Value |
| --- | --- |
| Package and API version | `0.1.0` |
| Migration head | `0005` |
| Supported Python | 3.12 and 3.13 |
| Database | PostgreSQL 17 |
| License | MIT |

`0.1.0` is the proposed first public pre-1.0 release. Do not change the version without an
explicit compatibility decision. The package name `omnibook-engine` was not present on PyPI
when the pre-release audit checked it; recheck immediately before any publication.

## Release notes (draft)

OmniBook Engine is a tenant-aware booking backend with PostgreSQL row-level security, composite
tenant keys, configurable fields and forms, calendar-based availability, atomic booking history,
Argon2id passwords, RS256 access tokens, rotating refresh credentials and administrator-issued
invitations.

The release candidate includes:

- SQLAlchemy 2.0 models and Alembic migrations `0001` through `0005`.
- FastAPI/Pydantic HTTP API under `/v1`.
- Persistent, revocable sessions with refresh rotation and replay detection.
- Invitation-only account onboarding and operator password recovery.
- PostgreSQL access boundaries, append-only appointment history and deferred constraints.
- Docker Compose deployment with PostgreSQL TLS, a one-shot migration service, a non-root API
  and a non-root Nginx TLS proxy.
- HTTPX/PostgreSQL integration tests, Ruff, mypy, package builds and OpenAPI parity checks.

## Migration notes

Migrations are forward-only. Applied revision assets are immutable; automatic destructive
downgrade is intentionally unsupported.

| Revision | Effect |
| --- | --- |
| `0001` | Initial schema, constraints, RLS, triggers, functions and base roles |
| `0002` | Invitations, persistent sessions and consumed refresh tokens; existing clients must log in again because earlier access tokens have no session record |
| `0003` | Invitation-only membership creation, administrator-only profile links, permanent session revocation on deactivation and the provider booking projection |
| `0004` | Runtime tenant access also requires the business itself to be active |
| `0005` | Deferred invariant checks validate changed rows and indexed lookups instead of scanning all tenant history on every write |

Upgrade from an older deployment:

1. Stop API workers or place the service in maintenance mode.
2. Preserve a database backup and verify that it can be restored into a separate database.
3. Run the migration service with the dedicated migration login:
   `uv run --frozen omnibook migrate`, or `docker compose run --rm migrate`.
4. Start API workers on the same release.
5. Verify `/health/ready`, authentication, a tenant-scoped read and a booking lifecycle.
6. Keep the old image and backup available until the upgrade is accepted.

Revision `0002` invalidates stateless tokens issued before the upgrade. Revision `0003` revokes
sessions already associated with inactive identities or businesses. Revision `0004` makes an
inactive business unusable through a runtime transaction even if an old principal is still in
memory. Reactivation requires a fresh login; it does not restore revoked credentials. Revision
`0005` preserves every invariant while replacing the deferred full-tenant scan with row-scoped,
index-backed checks and two query indexes; it does not rewrite existing data.

## Backup and restore

Use PostgreSQL's custom format for an application backup:

```sh
pg_dump --format=custom --file=omnibook.dump omnibook
```

Restore into a new database and verify authentication, catalog data, appointments, audit events,
sessions and invitations before switching traffic:

```sh
createdb --template=template0 omnibook_restore_check
pg_restore --exit-on-error --dbname=omnibook_restore_check omnibook.dump
```

A database dump does not include cluster-level login roles, passwords, certificates, server
configuration or secret-manager material. Recreate those separately for a new PostgreSQL
instance. Encrypt backups, restrict access and test restoration regularly.

## Recovery and rollback

If an upgrade fails:

- The migration transaction rolls back and leaves the previous revision state.
- Restore the verified pre-upgrade backup if data or schema recovery is required.
- Deploy the image that matches the restored revision.
- Rotate any credential that may have been exposed during the incident.

Do not edit an applied migration or manually rewrite history in production. Add a reviewed
forward migration for a permanent correction.

## Docker upgrade

For an existing Compose deployment:

1. Preserve and verify the database volume backup.
2. Pull or build the approved image.
3. Run the migration service and wait for successful completion.
4. Recreate the API and proxy together.
5. Check `/health/ready` through the trusted CA and exercise login and a booking read.

```sh
docker compose build
docker compose run --rm migrate
docker compose up -d --wait
curl --cacert "$OMNIBOOK_SECRETS_DIR/ca_cert" https://localhost:8443/health/ready
```

The development secret generator creates disposable 14-day certificates. Use organization-owned
TLS certificates, a real secret manager and a tested renewal process for production.

## Docker Hub publication

Publishing an image is a release action and requires the same explicit owner approval as a tag or
package release. Authenticate to Docker Hub first, then build and push the approved release tags
(`0.1.0` and `latest`) from the final commit.

Multi-architecture build (Linux amd64 and arm64) using Buildx:

```sh
export DOCKERHUB_USER=aryangh
docker buildx build \
  --platform linux/amd64,linux/arm64 \
  --tag "$DOCKERHUB_USER/omnibook-engine:0.1.0" \
  --tag "$DOCKERHUB_USER/omnibook-engine:latest" \
  --push .
```

Single-architecture build (for example amd64 only):

```sh
docker buildx build \
  --platform linux/amd64 \
  --tag "$DOCKERHUB_USER/omnibook-engine:0.1.0" \
  --tag "$DOCKERHUB_USER/omnibook-engine:latest" \
  --push .
```

Alternatively, use the classic builder and push the tags separately:

```sh
docker build \
  --tag "$DOCKERHUB_USER/omnibook-engine:0.1.0" \
  --tag "$DOCKERHUB_USER/omnibook-engine:latest" .
docker push "$DOCKERHUB_USER/omnibook-engine:0.1.0"
docker push "$DOCKERHUB_USER/omnibook-engine:latest"
```

After publication, verify the image digest and run the published image without rebuilding. The
published image can prepare a disposable local trial deployment entirely by itself; only Docker is
needed, with no repository clone, Git, Python or uv. Run these four commands in an empty directory:

```sh
mkdir omnibook-quickstart && cd omnibook-quickstart
docker run --rm --user "$(id -u):$(id -g)" -v "$(pwd):/out" "$DOCKERHUB_USER/omnibook-engine:0.1.0" omnibook init-quickstart /out --image "$DOCKERHUB_USER/omnibook-engine:0.1.0"
docker compose up -d --wait
docker compose run --rm migrate omnibook create-tenant --name "Example Business" --timezone UTC --industry general --admin first_admin
```

PowerShell equivalent:

```powershell
$env:DOCKERHUB_USER = 'aryangh'
New-Item -ItemType Directory omnibook-quickstart -ErrorAction Stop | Out-Null; Set-Location omnibook-quickstart
$out = (Get-Location).Path -replace '\\', '/'
docker run --rm -v "${out}:/out" "$env:DOCKERHUB_USER/omnibook-engine:0.1.0" omnibook init-quickstart /out --image "$env:DOCKERHUB_USER/omnibook-engine:0.1.0"
docker compose up -d --wait
docker compose run --rm migrate omnibook create-tenant --name "Example Business" --timezone UTC --industry general --admin first_admin
```

`init-quickstart` requires a completely empty directory, copies the deployment templates, generates
disposable secrets and 14-day self-signed certificates in `./secrets`, writes `compose.yaml`
without source builds and writes `.env` beside it with `OMNIBOOK_SECRET_FILES=./secrets`. It refuses
non-empty directories and symlinks without overwriting anything. The generated `.env` enables
`/docs` for disposable local development; open Swagger UI at `https://localhost:8443/docs` and
trust `omnibook-quickstart/secrets/ca_cert`. Keep docs disabled for production deployments and
replace the generated certificates and credentials with managed production values. Use the pinned
`0.1.0` tag for reproducible deployments; `latest` is a convenience tag and must point to the same
approved digest. The repository-checkout `create-dev-secrets` flow remains available for source
development with `uv` and `--env-file`.

## Breaking and compatibility notes

This is the first public release, so there is no previously published API compatibility promise.
Within the candidate:

- The legacy `POST /v1/memberships` operation is deprecated and returns `422`; use invitation
  acceptance.
- Access tokens require a matching persistent session. Clients written for a stateless token
  must log in again after `0002`.
- Refresh credentials are single-use. Clients must serialize refresh and replace the access and
  refresh pair atomically.
- The UI must obtain availability dates as exact `YYYY-MM-DD` values and booking instants with an
  explicit offset.

## Publication checklist

Do not publish until every item is confirmed:

- [ ] The final commit has passed the complete PostgreSQL/HTTPX suite without skips.
- [ ] GitHub Actions has run successfully on the final commit, if a remote is configured.
- [ ] Container/OS CVE scanning has completed with an approved tool and account.
- [ ] The package name and version have been rechecked on the target registry.
- [ ] Wheel and sdist have been installed into a clean environment and the CLI verified.
- [ ] OpenAPI export matches `docs/openapi.json`.
- [ ] README commands have been exercised on a fresh environment.
- [ ] The UI has been checked against the session, refresh and booking contract.
- [ ] Production domain, DNS, CA, secret manager, backup retention, monitoring and rate-limit
      decisions are recorded.
- [ ] A migration and rollback rehearsal has been completed on a production-like database.
- [ ] The owner has approved the tag, release notes and deployment window.

No tag, release or external deployment is created by this repository's checks.
