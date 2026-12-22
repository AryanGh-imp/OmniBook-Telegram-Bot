# Changelog

## Unreleased

### Added

- Add the `omnibook create-dev-secrets` CLI command for Docker-only local trial setup, with atomic non-overwriting file creation, empty bind-mount directory support, `--env-secret-dir` and a compatibility wrapper in `scripts/create_development_secrets.py`.
- Add the `omnibook init-quickstart` CLI command for a zero-clone Docker-only local trial: it copies packaged deployment templates, renders `compose.yaml` without source builds from a published image, writes disposable secrets and 14-day self-signed certificates in `./secrets`, and writes `.env` beside `compose.yaml` with `OMNIBOOK_SECRET_FILES=./secrets`; it rejects non-empty directories and symlinks atomically. The container image now includes the quickstart templates read-only for its nonroot user.
- Document a four-command Docker-only Docker Hub quick start with no `git clone`, Python or uv, keep the source build path for contributors and extend the deployment checker with a real zero-clone quickstart run.

### Changed

- Scope deferred invariant checks to changed rows and indexed lookups (migration `0005`), preserving overlap, history, calendar, policy and membership constraints without full-tenant scans on writes.
- Refresh the container base image digest and apply available OS package fixes during the image build, without changing the runtime user or container settings.
- Add scoped-invariant regression tests and a 10,000-appointment booking/reschedule latency check.

### Fixed

- Forward the real client address from Nginx and restrict Uvicorn proxy-header trust to the fixed internal proxy address, giving each client an independent authentication rate budget and ignoring forged headers from untrusted senders.
- Reject customer/provider contact ownership reassignment in PATCH and service updates, and validate both previous and new owners in the deferred SQL invariant.
- Re-enable test triggers in `finally` during large-tenant seeding so failed tests cannot leave the schema without triggers.
- Create local JWT key directories with private permissions and write key files atomically with explicit private/public modes.
- Require invitation acceptance for membership creation, preserve account ownership, and enforce administrator permission for profile account-link changes.
- Revoke sessions permanently on business, membership or account deactivation, including inactive records during migration `0003`.
- Apply bounded standard-field validation before profile changes and provider bookings; roll back rejected contact and address commands locally.
- Reject invalid JSON Unicode, malformed CORS ports and datetime inputs for calendar dates; align reason limits and OpenAPI error envelopes with runtime behavior.
- Require an active business for every runtime transaction and reject datetime query values for availability dates.

### Packaging

- Include the MIT license, authors, keywords and classifiers in package metadata and distribution artifacts.
- Document the local JWT key generator and verify a clean wheel installation.

### Documentation

- Rewrite the README around local setup, configuration, API examples, Docker deployment, testing and troubleshooting.
- Add the security policy, Contributor Covenant code of conduct, release and upgrade guide, issue templates and pull-request checklist.
- Document migration `0004` and the active-business runtime boundary.

### Development

- Pin the local mise Python and uv toolchain and preserve the selected Python version in the CI matrix.
- Add `.editorconfig`, Dependabot configuration and a non-overwriting local JWT key generator.

Migration `0003`, `0004` and `0005` are forward-only. The legacy membership POST remains available as a deprecated operation returning 422 with an invitation requirement. Package version remains `0.1.0`.

## 0.2.0 (planned)

### Medium

- Bound PostgreSQL regular-expression and JSON evaluation work for configurable fields and form validation so complex patterns or documents cannot consume unbounded database CPU.
- Use `CREATE INDEX CONCURRENTLY` in future migrations that add indexes to large tables, so upgrades avoid holding long write-blocking locks.
