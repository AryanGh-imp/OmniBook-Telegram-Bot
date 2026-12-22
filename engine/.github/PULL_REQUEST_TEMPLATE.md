## Summary

Describe the problem and the behavior after this change.

## Validation

- [ ] Tests relevant to this change were run against PostgreSQL.
- [ ] `ruff check src tests scripts` and `ruff format --check src tests scripts` pass.
- [ ] `mypy src` passes.
- [ ] `docs/openapi.json` was regenerated for HTTP contract changes.
- [ ] A new forward Alembic revision was added for schema, function, policy or grant changes.
- [ ] Migration and rollback/recovery implications are documented.

## Security and compatibility

- [ ] The change does not expose credentials, tokens, customer data or internal SQL errors.
- [ ] Tenant isolation and role checks were considered.
- [ ] Public API changes and UI compatibility were reviewed.
- [ ] New tests cover the relevant positive and negative behavior.

## Documentation

- [ ] Public documentation, examples and comments are in English.
- [ ] README or `docs/` was updated when setup, behavior or contracts changed.
- [ ] The changelog was updated for user-visible or security-relevant changes.
