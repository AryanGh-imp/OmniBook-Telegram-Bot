# Security policy

OmniBook Engine is a backend for multi-tenant appointment booking. It owns database access,
authentication, authorization, booking rules and the HTTP contract. The OmniBook UI is a separate
repository and must not receive database credentials.

## Supported versions

| Version | Supported |
| --- | --- |
| `0.1.x` | Security fixes are applied to the latest `0.1.x` release candidate |
| Older or unreleased versions | Not supported |

This is a pre-1.0 project. There is no long-term-support branch and no compatibility guarantee
for unpublished revisions. Deployments should track the latest reviewed revision and keep a
verified database backup.

## Reporting a vulnerability

Do not open a public issue containing credentials, customer data, exploit details or a live
service address.

Use GitHub's **private vulnerability reporting** for this repository when it is enabled. If the
private reporting feature is not enabled, contact the repository maintainers through the private
contact method configured by the repository owner. A dedicated security email address is not
published in this file; do not invent or rely on an unverified address.

A useful report includes:

- Affected version, commit or migration revision.
- The deployment shape: local PostgreSQL, Compose, reverse proxy or a described production setup.
- A minimal reproduction or proof of concept.
- The security impact and the trust boundary crossed.
- Sanitized logs or traces. Remove passwords, tokens, private keys, customer records and database
  connection strings.
- Whether the issue is already public and any coordinated-disclosure constraint.

## Private disclosure

Reports are handled privately. Do not publish details until the maintainers and reporter have
agreed on a disclosure plan. The maintainers may request additional information, a safer
reproduction or a patch review. No response-time guarantee is made for this pre-1.0 project;
reports are triaged on a best-effort basis.

## Coordinated disclosure

The maintainers will validate the report, assess severity and prepare a fix or mitigation. A
disclosure date is agreed with the reporter after the impact and available fixes are understood.
If a report affects a deployed service, rotate exposed credentials immediately and preserve
evidence before cleaning up.

## Security scope

In scope:

- Authentication, password hashing, invitation acceptance and operator recovery.
- Access-token validation, refresh rotation, replay detection, logout and session revocation.
- Tenant isolation, membership and role checks, and client-supplied identity rejection.
- PostgreSQL RLS, privileges, `SECURITY DEFINER` functions, search paths, triggers and
  constraints.
- Booking overlap, calendar, DST, snapshot and transaction-integrity failures.
- JSON Schema, field policy, amount, JSON size and request-boundary validation.
- Secret exposure through the API, logs, packages, images or deployment configuration.
- Dependency or supply-chain problems that are exploitable in this project.
- Container, Compose and Nginx configuration that weakens the documented trust boundary.

Out of scope:

- Vulnerabilities in the separate OmniBook UI unless they cross the Engine contract.
- Social engineering, phishing or physical access.
- Issues that require a compromised trusted backend, database administrator, host or secret
  manager and do not cross another boundary.
- Volumetric denial of service against an unprotected network; capacity planning and edge
  protection are deployment responsibilities.
- Missing hardening that is explicitly documented as an organization-specific production
  decision, unless it creates a direct Engine vulnerability.
- Reports containing real customer data or live credentials.

## Trust boundary

The runtime database credential belongs to the trusted backend. PostgreSQL row-level security
uses transaction-local tenant and user settings installed by `transaction()` after
authentication. Anyone who obtains that credential can set those settings, so do not expose it to
browsers, customers or untrusted plugins. `Principal` is an internal authenticated identity, not
a request payload.

Runtime transactions reject privileged or schema-owner connections and verify active tenant
membership. Migration and provisioning commands require a separate owner login. Group roles are
`NOLOGIN`; neither application group should have superuser, role-management or row-security
bypass privileges. Database administrators remain privileged and must be governed operationally.

## Data protections

- Composite tenant keys and foreign keys prevent cross-tenant references. Row-level policies
  restrict reads and writes by membership and role.
- Booking operations coordinate tenant and resource locks. Database checks protect conflicts even
  when row policies hide existing bookings.
- Booking facts are immutable. Status changes, log entries and replacement bookings commit
  together. Logs are append-only with contiguous sequence numbers and nondecreasing event times.
- Published and retired form versions are immutable. Supported fields use per-tenant `REQUIRED`,
  `OPTIONAL` or `DISABLED` policies; optional modules are configurable.
- Passwords use Argon2id. SQLAlchemy binds query values; the domain transaction wrapper sanitizes
  database failures and engine parameter logging is disabled.
- Remote connections require certificate and hostname verification. Loopback encryption may be
  disabled explicitly for development only when the URL has an explicit loopback host and no
  host, host-address or service overrides.

## Integration responsibilities

The supplied HTTP layer implements request authentication, persistent session expiry and
revocation, tenant authorization, bounded authentication attempts and password changes.
Integrations must use safe credential storage and logging, output escaping, CSRF protection where
applicable, private invitation delivery and an account-ownership verification process for
operator recovery. Do not return raw database exceptions from administrative commands or custom
integration code.

Protect secrets with a secret manager or restricted environment configuration. Apply database
patches, restrict network access, use encrypted backups and verify restoration. An ORM does not
guarantee application security; these controls and the database trust boundary still apply.

## Validation limits

The application validates supported JSON Schema Draft 2020-12 forms before profile and booking
writes. References must resolve to nonrecursive local JSON Pointers; remote retrieval,
percent-encoded fragments, nested schema identifiers and nested dialect declarations are
unsupported. Native database checks enforce a subset of form and field rules; direct SQL callers
must not assume they perform every application-level JSON Schema check. Use the domain API for
writes.

JSON payloads must be objects with string keys, finite numbers and JSON-compatible values.
Payloads are limited to 256 KiB and 32 nesting levels. Expanded schema traversal is limited to
4,096 steps; response validation is limited to 10,000 keyword evaluations and a 250 ms
cooperative time budget. Patterns are limited to 2,048 characters and use a 50 ms match timeout.
These bounds may reject complex forms even when their serialized size fits the storage limit. Use
patterns compatible with both application and PostgreSQL validation. General text fields are
limited to 2,048 characters and descriptions to 8,192. Monetary amounts use `NUMERIC(18,2)`. A
service duration plus buffer may not exceed 10,080 minutes. Calendar calculations use UTC instants
and IANA time zones; ambiguous or nonexistent local schedule boundaries are rejected.

## HTTP trust boundary

The HTTP API accepts bearer tokens with fixed RS256 validation and an explicit verification-key
allowlist. It checks active database membership for each tenant transaction and obtains roles from
the server. Key material, connection secrets and production origins are externally configured;
docs and CORS are disabled by default. See
[API security behavior](docs/api.md#authentication-and-authorization).

Explicit DTOs prevent mass assignment and omit password hashes and internal actor identities.
Handler-owned transactions commit before HTTP success. JSON bodies, nesting, authentication
attempts and password-hash concurrency are bounded. Error responses omit raw validation inputs,
SQL and internal exception details. The [container perimeter](docs/deployment.md#runtime-and-perimeter)
adds TLS and request limits. Production deployments must plan shared rate limits, key rotation
and backups.

Invitations can be issued only by business administrators and carry single-use, expiring opaque
credentials stored as digests. Adding an existing global account requires its current password
and never resets it. Refresh tokens rotate atomically; reuse revokes the session family. Access
tokens are checked against current session state on every protected request. Password changes and
operator recovery revoke all of the account's business sessions. Migration `0002` introduces this
persistent state: access tokens issued before the upgrade cannot authenticate without a matching
session, so existing clients must log in again. Migration `0004` also requires the business to be
active for runtime tenant access. Migration `0005` preserves the same deferred invariants while
validating only the rows changed by a transaction and indexed lookups.

## Credential and secret handling

- Keep database URLs, private keys and invitation/refresh credentials outside the repository.
- Use file permissions, a secret manager and separate development/staging/production material.
- Never place credentials in URLs, logs, screenshots, issue reports or shell history where it can
  be avoided.
- Rotate a secret immediately if it appears in a commit, package, image, log or report.
- Treat backups and database dumps as sensitive data.

## Security updates

Security-relevant fixes are recorded in [CHANGELOG.md](CHANGELOG.md). When a private reporting
channel and advisory process are configured, published advisories should identify affected
versions, migration implications and the upgrade or mitigation path. Dependency updates follow
the repository's review and lock-file policy; a newer version is not accepted without checking
compatibility and advisory evidence.
