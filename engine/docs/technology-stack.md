# Technology stack

This document is the authoritative technology decision for OmniBook Engine. It supersedes conflicting technology recommendations in earlier planning material.

## Repository scope

These selections apply to **OmniBook Engine**, the backend repository. The user interface is developed separately as **OmniBook** and integrates through the Engine HTTP API. The UI framework is selected in that project. Backend domain rules, data access, migrations, authentication and RBAC stay in Engine; the OpenAPI contract defines the integration boundary. See [architecture](architecture.md#project-boundaries).

| Area | Selected technologies | Responsibilities |
| --- | --- | --- |
| Backend | Python, FastAPI, Pydantic | Application services, HTTP endpoints, request and response validation |
| Database | PostgreSQL, SQLAlchemy 2.x, Alembic | Persistent storage, ORM and SQLAlchemy statements, versioned schema changes |
| Development | mise, uv, Hatchling, Ruff, mypy, Pytest, HTTPX | Runtime version selection, environment and dependency management, package builds, linting and formatting, static typing, tests, HTTP integration tests |
| Security | Argon2id, JWT, RBAC | Password hashing, signed access tokens, role-based authorization |
| Deployment | Docker, Docker Compose, GitHub Actions, Nginx | Container images, service orchestration, automated checks and delivery, reverse proxy |

## Implementation status

The current package implements SQLAlchemy persistence, Alembic migrations, booking services, Argon2id password hashing, database RBAC, FastAPI routes, Pydantic DTOs, RS256 access-token issuance/verification and HTTPX integration tests. mise pins the local Python and uv toolchain; uv provides the committed dependency lock; Hatchling builds the package. Ruff and mypy verify the source.

Docker/Compose definitions, PostgreSQL TLS setup, Nginx configuration and a GitHub Actions verification workflow are provided. An isolated deployment checker exercises the image build, migrations, HTTPS booking workflow and backup restoration. These tools do not imply that a release has been published, remote CI has run or a production environment has been deployed. See [API](api.md) and [deployment](deployment.md) for configuration and scope. Accounts join businesses through administrator-issued invitations. Persistent sessions support rotating refresh tokens, replay detection, logout and global password changes; operator recovery uses a separate owner command.

SQLAlchemy uses psycopg 3 as its PostgreSQL driver. Direct driver APIs are not part of the application architecture. Database-native constraints, policies and functions remain versioned Alembic assets.

## Security integration

The API validates JWT signature, an explicit RS256 algorithm, required claims, expiry, issuer and audience before establishing a principal. Role and tenant authorization remains server-controlled and must reflect active membership. JWT is a token format; it does not replace RBAC or the database trust boundary. Keys remain in external files; the configured keyring supports verification-key rotation, and active membership is checked for each operation.

Nginx proxies requests to FastAPI; the database and migration credentials must remain private to their respective services. Deployment configuration must use external secrets rather than committed credentials.
