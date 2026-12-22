# HTTP API

OmniBook Engine provides a versioned JSON API under `/v1`. The contract in [openapi.json](openapi.json) is generated from the application routes and explicit Pydantic DTOs. The separate OmniBook UI integrates through this contract.

## Running the server

Install the locked development environment with `uv sync --frozen --extra dev`. Configure the settings described below, then run:

```sh
uv run --frozen uvicorn omnibook.api:create_app --factory --host 127.0.0.1 --port 8000 --no-proxy-headers --no-access-log
```

`create_app(settings, engine=engine)` supports trusted programmatic configuration and test injection. Importing the package does not create a database connection. Settings are read at factory invocation. Environment `.env` files are not loaded automatically.

| Setting | Meaning |
| --- | --- |
| `OMNIBOOK_DATABASE_URL` | Restricted runtime SQLAlchemy connection URL |
| `OMNIBOOK_SECRETS_DIR` | Optional directory containing `omnibook_database_url` instead of the URL environment variable |
| `OMNIBOOK_JWT_PRIVATE_KEY_FILE` | PEM RSA signing key, at least 2048 bits |
| `OMNIBOOK_JWT_PUBLIC_KEY_FILES` | JSON object mapping key IDs to PEM public-key files, at most eight keys |
| `OMNIBOOK_JWT_ACTIVE_KID` | Signing key ID; its public key must match the private key |
| `OMNIBOOK_JWT_ISSUER`, `OMNIBOOK_JWT_AUDIENCE` | Required issuer and audience identifiers |
| `OMNIBOOK_ALLOWED_HOSTS` | Required JSON list of explicit accepted hostnames |
| `OMNIBOOK_CORS_ORIGINS` | Optional JSON list of HTTPS UI origins; loopback HTTP is allowed for development |
| `OMNIBOOK_ACCESS_TOKEN_SECONDS` | Access lifetime, 60–900 seconds; default 600 |
| `OMNIBOOK_SESSION_SECONDS` | Fixed session lifetime, 3600–2592000 seconds; default 604800 (7 days) |
| `OMNIBOOK_INVITATION_SECONDS` | Invitation lifetime, 900–604800 seconds; default 86400 (24 hours) |
| `OMNIBOOK_ENABLE_DOCS` | Enables `/docs` and `/openapi.json`; default false |
| `OMNIBOOK_MAX_BODY_BYTES` | JSON body limit; default 300000 bytes |
| `OMNIBOOK_ALLOW_LOCAL_INSECURE` | Development exception for loopback PostgreSQL only |

Database TLS uses `sslmode=verify-full` and a trusted CA. Connection establishment is limited to ten seconds per PostgreSQL host. Do not place database URLs, private keys or passwords in source control. When both an environment URL and a runtime secret file are supplied, the explicit environment setting takes precedence.

## Authentication and authorization

`POST /v1/auth/token` accepts a JSON object containing `tenant_id`, `username` and `password`, then returns `access_token`, `token_type: bearer`, `expires_in` and an opaque `refresh_token`. Send the access token only as `Authorization: Bearer <access_token>`. Passwords and tokens must be omitted from application, proxy and client logs.

The API verifies an explicit RS256 algorithm, known local `kid`, `typ: at+jwt`, signature, issuer, audience, expiration, issuance time, not-before time, subject, tenant ID, token use and unique token ID. Tokens carry identity rather than authorization decisions. Every protected operation starts a tenant transaction and rechecks active database membership, user and tenant status. `/v1/auth/me` returns the current identity and roles from the database.

Keep old public keys during rotation until their issued access tokens expire. Reload or restart workers after changing the keyring. Removing a key invalidates its tokens. Deactivating a business, membership or account prevents subsequent protected operations; removing a role changes authorization immediately. Access tokens must also match an unexpired, unrevoked database session.

### Invitations and account ownership

Only business administrators can issue invitations through `POST /v1/auth/invitations`, with `username` and one or more of `ADMIN`, `RECEPTIONIST`, `PROVIDER` and `CUSTOMER`. The response includes an opaque `token` once; subsequent listings omit the token and its digest. Administrators can list and revoke invitations within their business. There is no public registration endpoint.

Deliver the invitation privately using your application's delivery channel. `POST /v1/auth/invitations/accept` accepts `token` and `password`. For a new username it creates the global account, business membership, assigned roles and initial session atomically. For an existing global account, the password must prove ownership of that account; acceptance never changes its password. Invitations are single-use, expire and become unusable if the issuing administrator loses permission. A failed acceptance rolls back onboarding.

The first administrator is provisioned by the owner-only `create-tenant` command. Usernames are normalized and global across businesses. Linking or unlinking a customer or provider profile requires an administrator, including on profile creation. Unchanged links are allowed in ordinary profile patches. Invitation acceptance does not create those domain profiles. Membership account identity is immutable; deactivate a membership through its status instead of deleting it. New memberships require invitation acceptance; the legacy membership POST is deprecated and returns an explicit 422 error.

### Session renewal and password changes

`POST /v1/auth/refresh` accepts `{refresh_token}` and returns a new token pair. Each renewal consumes the previous refresh token and invalidates its previous access token immediately. The session's maximum expiry does not slide. Deactivating a business, global account or membership permanently revokes its affected sessions. Reactivation requires a fresh login and does not revive access or refresh credentials. Reusing a consumed refresh token revokes that session family, including its latest access and refresh tokens; other sessions remain valid. Serialize renewal requests in clients and replace both tokens together. A concurrent duplicate renewal or retry after a lost response can revoke the session and require a fresh login.

`GET /v1/auth/sessions` lists the caller's sessions in the current business. `DELETE /v1/auth/sessions/{identifier}` revokes one, `POST /v1/auth/logout` revokes the current session, and `POST /v1/auth/logout-all` revokes the caller's sessions in the current business. Invitation and session lists use UUID `after` pagination and return arrays, with `limit` from 1 to 100. Raw refresh credentials are stored only as SHA-256 digests; consumed digests remain associated with the session for replay detection.

`POST /v1/auth/password` requires `current_password` and `new_password` (12–256 characters). A successful change revokes the account's sessions across all businesses and requires login again. A business administrator cannot reset another global account's password. Operator recovery uses the owner-only CLI `omnibook reset-password --username <username>`, prompts for the replacement password and revokes all sessions. The operator must verify account ownership through an appropriate recovery process before running it.

Use HTTPS and keep browser refresh credentials out of URLs and logs. A UI that stores credentials in cookies must provide its own cookie and CSRF controls. Invitation delivery and automated recovery messaging are outside the Engine's HTTP contract.

Database row policies enforce object and tenant access. The API selects resource classes on the server and accepts only explicit editable fields. Clients cannot submit tenant context, database credentials, password hashes, booking snapshots, log actors or generated record IDs.

## Routes

| Paths | Operations |
| --- | --- |
| `/health/live`, `/health/ready` | Process liveness; core/session schema access and restricted database-role readiness |
| `/v1/auth/token`, `/v1/auth/me` | Login; current authenticated identity |
| `/v1/auth/refresh` | Rotate refresh and access credentials |
| `/v1/auth/invitations`, `/v1/auth/invitations/{identifier}` | Administrator-only issue, list and revoke |
| `/v1/auth/invitations/accept` | Accept a single-use invitation |
| `/v1/auth/sessions`, `/v1/auth/sessions/{identifier}` | List and revoke the caller's business sessions |
| `/v1/auth/logout`, `/v1/auth/logout-all` | Revoke current or all current-business sessions |
| `/v1/auth/password` | Change the caller's global password and revoke all sessions |
| `/v1/appointments` | List, get and create bookings |
| `/v1/appointments/{id}/status` | Validated status transition |
| `/v1/appointments/{id}/reschedule` | Atomic cancellation and replacement booking |
| `/v1/appointments/{id}/events` | Read ordered booking history, bounded by `after` sequence and `limit` |
| `/v1/availability` | Available ISO instants for a resource/service pair and tenant civil date |
| `/v1/categories`, `/v1/services`, `/v1/resource-services` | Tenant catalog CRUD |
| `/v1/resources` | Atomic resource creation, read, update and deletion when unused |
| `/v1/providers` | Read and update authorized provider profiles; create staff profiles with their resources |
| `/v1/customers`, `/v1/customer-phones`, `/v1/customer-addresses`, `/v1/provider-phones` | Authorized profile and contact CRUD |
| `/v1/weekly-schedules`, `/v1/schedule-breaks`, `/v1/schedule-exceptions` | Calendar CRUD, subject to protected-booking constraints |
| `/v1/form-definitions`, `/v1/form-schemas`, `/v1/field-policies` | Form families, versioned definitions and field policy CRUD |
| `/v1/memberships` | Administrator-only membership read and update; the deprecated POST returns 422 and requires invitation acceptance |
| `/v1/memberships/{id}/roles` | Administrator-only role assignment; DELETE includes the role code in the path |
| `/v1/tenant`, `/v1/config` | Read current tenant settings; administrator-only patches |

Record collections return `{items, next_cursor}`. Use `limit` (1–100, default 50) and `after` for numeric keyset pagination. Form families use `after_key` and their textual `schema_key`. New family keys use letters, digits, underscores, dots or hyphens, starting with a letter. A null cursor marks the end. Concurrent changes can affect later pages; pagination is not a database snapshot.

JSON IDs must be positive bigint integers; boolean, floating and string IDs are rejected. Numeric path IDs require canonical positive decimal text. Monetary inputs are exact decimal strings with at most two fractional digits; monetary outputs are strings. Booking instants require offsets. Schedule weekday numbers follow the domain calendar: Saturday=0, Sunday=1, Monday=2, Tuesday=3, Wednesday=4, Thursday=5, Friday=6. Schedule times are civil clock values without offsets; dates and calendar interpretation use the tenant's IANA zone. JSON must have unique object keys, finite numbers, bounded bodies and bounded nesting. Form and custom-data validation also applies the domain limits.

Calendar dates use YYYY-MM-DD and reject datetime strings. Booking and schedule-exception reasons accept at most 2048 characters. Invalid JSON Unicode, duplicate keys and nonfinite numbers are rejected before model validation.

PATCH requests reject protected and unknown fields, empty changes and null values for required fields. Nullable fields can be cleared explicitly. Customer phone/address and provider phone rows cannot change their owning profile through PATCH; create a new contact row and delete the old one instead. Referenced records and history cannot be deleted in ways that violate native constraints. Appointment history is append-only; use dedicated booking commands.

## Example requests

All protected routes require `Authorization: Bearer <access_token>`. Replace `<token>` and numeric IDs with values returned by earlier calls. For local Compose, use `https://localhost:8443` and pass `--cacert "$PRIVATE_DIRECTORY/ca_cert"`; the examples below use the local Uvicorn address.

### Authenticate

```sh
curl -s http://127.0.0.1:8000/v1/auth/token \
  -H 'Content-Type: application/json' \
  -d '{"tenant_id":1,"username":"first_admin","password":"<application-password>"}'
```

The response contains `access_token`, `token_type`, `expires_in` and `refresh_token`. Store the refresh token only in a secure client store; never put credentials in URLs or logs.

### Provision a minimal catalog

```sh
curl -s http://127.0.0.1:8000/v1/services \
  -H "Authorization: Bearer <token>" -H 'Content-Type: application/json' \
  -d '{"title":"Consultation","duration_minutes":30,"buffer_time_minutes":10,"base_price":"50.00","currency":"USD"}'

curl -s http://127.0.0.1:8000/v1/resources \
  -H "Authorization: Bearer <token>" -H 'Content-Type: application/json' \
  -d '{"name":"Office Calendar","kind":"BUSINESS_CALENDAR"}'

curl -s http://127.0.0.1:8000/v1/resource-services \
  -H "Authorization: Bearer <token>" -H 'Content-Type: application/json' \
  -d '{"resource_id":<resource-id>,"service_id":<service-id>}'

curl -s http://127.0.0.1:8000/v1/customers \
  -H "Authorization: Bearer <token>" -H 'Content-Type: application/json' \
  -d '{"membership_code":"DEMO-001"}'

curl -s http://127.0.0.1:8000/v1/weekly-schedules \
  -H "Authorization: Bearer <token>" -H 'Content-Type: application/json' \
  -d '{"resource_id":<resource-id>,"weekday":2,"start_time":"09:00:00","end_time":"12:00:00","valid_from":"2035-01-01"}'
```

Weekday follows the domain calendar: Saturday=0, Sunday=1, Monday=2, Tuesday=3, Wednesday=4, Thursday=5, Friday=6.

### Availability

```sh
curl -s 'http://127.0.0.1:8000/v1/availability?resource_service_id=<pair-id>&day=2035-01-08&step_minutes=30' \
  -H "Authorization: Bearer <token>"
```

Dates use exactly `YYYY-MM-DD`; booking instants use ISO 8601 with an offset.

### Create a booking

```sh
curl -s http://127.0.0.1:8000/v1/appointments \
  -H "Authorization: Bearer <token>" -H 'Content-Type: application/json' \
  -d '{"customer_id":<customer-id>,"resource_service_id":<pair-id>,"start_at":"2035-01-08T10:00:00+00:00"}'
```

The first status is `PENDING`. Status changes use `POST /v1/appointments/{id}/status`; replacement bookings use `POST /v1/appointments/{id}/reschedule`.

## Transactions and errors

Handlers own their transaction contexts, validate response DTOs while the session is open and finish the commit before returning success. A deferred constraint failure therefore returns an error and rolls back the command. Rescheduling and staff-resource/profile creation remain atomic.

| HTTP status | Meaning |
| --- | --- |
| 400 / 413 / 415 | Invalid JSON or host; oversized body; unsupported body format |
| 401 / 403 | Invalid or missing authentication; denied operation or inactive membership |
| 404 | Missing or RLS-hidden record |
| 409 | Database constraint rejected the change, including deferred constraints |
| 422 | Request or domain validation failed |
| 429 | Authentication or perimeter capacity/rate limit reached |
| 503 | Database unavailable, lock/statement timeout or retryable transaction failure |
| 500 | Unexpected server failure |

Domain, authentication and request-validation errors use `{error: {code, message}}`; request validation may include field paths and error types. Error responses exclude raw request values, secrets, SQL and internal exception details. Host/protocol and proxy-generated rejections may use the middleware or Nginx response format. Errors and API responses carry `Cache-Control: no-store`.

The per-process authentication limiter bounds account or credential attempts, peer attempts, memory and Argon2 verification concurrency across login, invitation acceptance, renewal and password changes. In the supplied container, Nginx overwrites `X-Forwarded-For` with `$remote_addr` and Uvicorn trusts proxy headers only from the proxy's fixed internal gateway address (`10.213.250.10`), so authentication peer limits use the real client address and callers outside that trust boundary cannot spoof it. If another proxy or CDN is placed in front, update the trust configuration deliberately and keep the API port unpublished. Multiple workers or replicas require a shared production limiter and capacity planning.

Regenerate the contract after route or DTO changes:

```sh
uv run --frozen python scripts/export_openapi.py --output docs/openapi.json
```
