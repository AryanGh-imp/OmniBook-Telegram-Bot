"""Password hashing and tenant-aware authentication for trusted backend callers."""

import re
import secrets
import unicodedata

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from sqlalchemy import Engine, text

from .db.session import Principal, valid_identity

_hasher = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=2, hash_len=32, salt_len=16)
_dummy_hash = _hasher.hash(secrets.token_urlsafe(32))


def username(value: str) -> str:
    if not isinstance(value, str):
        raise ValueError("Invalid username")
    result = unicodedata.normalize("NFKC", value).strip().casefold()
    if not re.fullmatch(r"[a-z0-9][a-z0-9_.@+\-]{2,127}", result):
        raise ValueError("Invalid username")
    return result


def hash_password(password: str) -> str:
    if not isinstance(password, str) or not 12 <= len(password) <= 256:
        raise ValueError("Password length must be 12..256 characters")
    return _hasher.hash(password)


def verify_password(encoded: str, password: str) -> bool:
    if not isinstance(encoded, str) or not isinstance(password, str) or len(password) > 256:
        return False
    try:
        return _hasher.verify(encoded, password)
    except (VerificationError, InvalidHashError):
        return False


def check_login(connection, login: str, password: str) -> tuple[int, str]:
    """Verify credentials and return their snapshot for atomic session creation."""
    try:
        normalized = username(login)
    except ValueError:
        normalized = "!invalid!"
    record = (
        connection.execute(
            text("SELECT * FROM omnibook.lookup_login(:login)"), {"login": normalized}
        )
        .mappings()
        .first()
    )
    valid = verify_password(record["password_hash"] if record else _dummy_hash, password)
    if not record or not valid or record["status"] != "ACTIVE":
        raise PermissionError("Invalid credentials or membership")
    return record["id"], record["password_hash"]


def authenticate(engine: Engine, tenant_id: int, login: str, password: str) -> Principal:
    if not valid_identity(tenant_id):
        raise PermissionError("Invalid credentials or membership")
    with engine.connect() as connection:
        identifier, _ = check_login(connection, login, password)
        allowed = connection.execute(
            text(
                "SELECT omnibook.has_role(:t,:u,ARRAY['ADMIN','RECEPTIONIST','PROVIDER','CUSTOMER'])"
            ),
            {"t": tenant_id, "u": identifier},
        ).scalar_one()
        if not allowed:
            raise PermissionError("Invalid credentials or membership")
        return Principal(tenant_id, identifier)
