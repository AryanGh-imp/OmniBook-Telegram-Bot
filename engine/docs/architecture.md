# Architecture

## Project boundaries

OmniBook is developed as two separate projects and repositories:

| Project | Scope | Ownership |
| --- | --- | --- |
| OmniBook Engine | Backend, developed in this repository | Booking rules, PostgreSQL data, SQLAlchemy models, Alembic migrations, FastAPI endpoints, Pydantic contracts, authentication and RBAC |
| OmniBook | User interface, developed in a separate repository | Screens, navigation, forms, presentation, localization and HTTP communication with Engine |

OmniBook communicates with Engine through its HTTP API. Engine owns the OpenAPI contract and performs authoritative validation and authorization. UI validation improves the user experience; backend rules remain enforced for every request. Database credentials and database access belong to Engine.

The projects can release independently. Breaking HTTP contract changes require a new API version and a coordinated compatibility window. Engine includes HTTPX integration tests; the UI should check its integration against the exported contract. Frontend framework and repository setup are decided in the OmniBook project.

Engine supplies the HTTP API, authentication, persistence and domain services. UI implementation remains in its separate repository.

## Persistence

SQLAlchemy models map the business entities. Alembic owns schema evolution, including PostgreSQL constraints, policies, triggers and functions. The initial revision packages frozen SQL assets because these features are not fully represented by ORM metadata. Python callers use SQLAlchemy engines, sessions and statements.

Global users can hold memberships in multiple tenants. Tenant-scoped entities use composite keys containing `tenant_id`, so related records cannot silently cross the tenant boundary. Membership roles govern administration, reception, provider activity and customer access.

## Business configuration

Each tenant configures terminology, branding, booking policy and optional modules. Field policies independently mark supported customer, provider and service attributes as required, optional or disabled. A field that is useful to one industry is not automatically required for another.

A resource represents staff or a business calendar. A staff resource has exactly one provider with the same tenant and identifier; a business calendar has none. `ResourceServices` connects resources to services and is the booking target. Forms have a scope, version and publication state, with optional service-specific selection.

## Booking lifecycle

The services layer validates permissions, configuration, field rules, forms and availability inside a tenant transaction. Booking copies duration, buffer, amount and currency into immutable historical facts. PostgreSQL derives the end and occupied-until timestamps from these facts.

Tenant coordination precedes resource and booking locks. Database checks enforce overlap and calendar rules against relevant rows, including rows hidden from the caller. A booking and its initial log commit atomically. Status changes append the next log; rescheduling links a replacement booking and preserves the original history. Cancellation and replacement run inside a savepoint, so catching a failed reschedule within the surrounding transaction leaves the original booking and its log intact. Staff resource and provider creation also share a savepoint, preventing a failed profile from leaving an incomplete resource.

Services refresh mapped state after obtaining the tenant write lock so earlier reads cannot supply stale booking prices or configuration. Reschedule authorization uses ownership of the original resource; holding a provider role elsewhere does not change a customer's cancellation authority.

Weekly schedules, breaks and dated exceptions combine into availability. Schedules may span midnight, and adjacent intervals may provide continuous coverage. Local rules use the tenant's IANA time zone; instants use time-zone-aware PostgreSQL types. Calendar edits cannot invalidate protected future bookings.

`WeeklySchedules.weekday` uses Saturday = 0, Sunday = 1, Monday = 2, Tuesday = 3, Wednesday = 4, Thursday = 5, Friday = 6. Convert a Python date with `(day.weekday() + 2) % 7`.

## Service inputs

Principals require positive PostgreSQL bigint tenant and user identifiers; boolean and fractional values are rejected. Authentication rejects an invalid tenant identifier before querying the database. Invalid username types and password hashes produce controlled validation or authentication failures. Malformed connection URLs raise a generic configuration error without exposing credentials.

Booking requires a timezone-aware `datetime`. Availability requires a `date` without a time and an integer step of 1 through 120 minutes. Updating `Tenants` or `TenantConfig` requires the requested identifier to match the current principal. Membership role changes use `assign_role` and `revoke_role`; generic updates are rejected.

## Modules

- `auth`: username normalization, password hashing and membership-aware authentication.
- `db.models`: topic-based SQLAlchemy mappings with one shared registry and metadata.
- `db.session`: verified tenant transactions and write coordination.
- `domain`: field, amount and form validation.
- `services`: booking, status, calendar and record operations.
- `migration`: Alembic upgrades using a SQLAlchemy connection.
- `provisioning` and `cli`: administrative tenant and account setup.
- `api.sessions` and `api.invitations`: persistent HTTP sessions and administrator-controlled onboarding.

The initial schema does not offer an automatic destructive downgrade. Use a reviewed forward migration or restore a verified backup when persistent booking history must be recovered.

## Model organization

`omnibook.db.models` exports all 26 mapped classes and `Base`. Existing imports such as `from omnibook.db import models as m` remain supported. Importing the package, including a direct import of `models.base`, registers every table before Alembic or a session uses the metadata.

| Module | Mappings |
| --- | --- |
| `tenancy` | Tenants, TenantConfig |
| `identity` | Users, Roles, TenantMemberships, MembershipRoles |
| `authentication` | Invitations, AuthSessions, ConsumedRefreshTokens |
| `catalog` | ServiceCategories, Services, BookingResources, ResourceServices |
| `customers` | Customers, CustomerPhones, CustomerAddresses |
| `providers` | Providers, ProviderPhones |
| `forms` | FormDefinitions, FormSchemas, FieldPolicies |
| `calendar` | WeeklySchedules, ScheduleBreaks, ScheduleExceptions |
| `appointments` | Appointments, AppointmentLogs |

`base.py` defines the shared SQLAlchemy registry. `_shared.py` provides the existing sequence-backed primary keys, composite tenant keys and deferred restrictive foreign keys. Business checks, relationships and query indexes remain beside their respective mappings. Cross-module relationship targets use registry names; imports needed only for type checking stay under `TYPE_CHECKING` to avoid runtime import cycles.


## HTTP and service modules

`api/` separates settings, token validation, request boundaries, explicit topic DTOs and route groups. Fixed CRUD route registration shares transaction and response handling without accepting resource classes from clients. Booking, identity and role routes use dedicated commands. Every handler finishes its transaction before returning success.

`services/` groups record operations, bookings, role commands and availability, with explicit public exports. Shared record access validates positive bigint IDs and applies tenant context. Availability builds valid civil-time candidates, excludes DST gaps and ambiguous folds, and performs one batched PostgreSQL query through the owner-controlled availability function. Database policies and constraints remain the final authority.

## Account lifecycle

Global accounts join a business through an administrator-issued invitation. New-account creation, membership, roles, invitation consumption and the initial session commit together. Existing-account acceptance proves the current password without replacing it. Native functions recheck invitation validity and credential snapshots after locking, preventing stale password proof from establishing a session during recovery.

Persistent sessions bind a business and account to a current access-token identifier and a hashed opaque refresh credential. Renewal locks the session, records the consumed digest and replaces both credentials atomically. Replay revocation commits before an authentication error is returned. Session expiry is fixed at creation. Logout is business-scoped; password change and operator recovery revoke sessions for the global account across businesses.

Migration `0003` restricts membership creation to invitation acceptance, requires administrator permission for profile account-link changes and permanently revokes sessions on deactivation. It also revokes sessions already associated with inactive accounts, businesses or memberships. It preserves domain data and active sessions. Migration `0004` extends the runtime tenant check so an inactive business cannot read or write through a service transaction. Applied migration assets remain immutable; upgrades require a forward migration or a verified restore rather than an automatic downgrade. Migration `0005` keeps the same invariants but scopes deferred validation to the changed rows and indexed lookups, so booking and rescheduling no longer rescan the tenant's full appointment and profile history on every write.

Standard profile and service inputs use bounded application field validation before mutation. Contact and address commands validate the resulting collection inside a savepoint. Required fields may be completed within the same transaction; PostgreSQL enforces their final state at commit. Booking also checks required provider fields for STAFF resources. A tenant- and booking-authorized native function projects only the required provider values to the trusted backend for validation, including when RLS hides the profile from the booking customer. Profile row policies and HTTP responses do not expose those private values. PostgreSQL regular expressions and Python patterns can differ at edge cases; application validation adds the bounded Python checks to supported API and service operations.

Migration `0002` adds authentication state while preserving the initial revision's SQL assets and existing domain data. The new session check requires clients with previously issued stateless access tokens to log in again after the upgrade. Public registration, invitation delivery and automated recovery messaging are outside the backend contract.
