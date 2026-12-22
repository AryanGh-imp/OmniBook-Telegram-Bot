"""Short-lived RS256 access tokens with an explicit local verification keyring."""

import re
import time
import uuid
from pathlib import Path

import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from ..db.session import Principal, valid_identity
from .settings import Settings


def _key_bytes(path: Path) -> bytes:
    if path.stat().st_size > 65536:
        raise ValueError("JWT key file is too large")
    return path.read_bytes()


class TokenManager:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.public_keys: dict[str, rsa.RSAPublicKey] = {}
        if not 1 <= len(settings.jwt_public_key_files) <= 8:
            raise ValueError("Configure between one and eight JWT verification keys")
        for kid, path in settings.jwt_public_key_files.items():
            if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", kid):
                raise ValueError("Invalid JWT key identifier")
            key = serialization.load_pem_public_key(_key_bytes(path))
            if not isinstance(key, rsa.RSAPublicKey) or key.key_size < 2048:
                raise ValueError("JWT requires RSA keys of at least 2048 bits")
            self.public_keys[kid] = key
        private = serialization.load_pem_private_key(
            _key_bytes(settings.jwt_private_key_file), password=None
        )
        if not isinstance(private, rsa.RSAPrivateKey) or private.key_size < 2048:
            raise ValueError("JWT requires an RSA private key of at least 2048 bits")
        public = self.public_keys.get(settings.jwt_active_kid)
        if public is None or private.public_key().public_numbers() != public.public_numbers():
            raise ValueError("Active JWT private/public keys do not match")
        self.private_key = private

    def issue(self, principal: Principal, *, identifier: uuid.UUID | None = None) -> str:
        now = int(time.time())
        return jwt.encode(
            {
                "sub": str(principal.user_id),
                "tenant_id": principal.tenant_id,
                "iss": self.settings.jwt_issuer,
                "aud": self.settings.jwt_audience,
                "iat": now,
                "nbf": now,
                "exp": now + self.settings.access_token_seconds,
                "jti": str(identifier or uuid.uuid4()),
                "token_use": "access",
            },
            self.private_key,
            algorithm="RS256",
            headers={"kid": self.settings.jwt_active_kid, "typ": "at+jwt"},
        )

    def verify(self, token: str) -> Principal:
        return self.verify_details(token)[0]

    def verify_details(self, token: str) -> tuple[Principal, uuid.UUID]:
        try:
            if len(token) > 8192:
                raise ValueError
            header = jwt.get_unverified_header(token)
            kid = header.get("kid")
            if (
                header.get("alg") != "RS256"
                or header.get("typ") != "at+jwt"
                or not isinstance(kid, str)
                or kid not in self.public_keys
                or "crit" in header
            ):
                raise ValueError
            claims = jwt.decode(
                token,
                self.public_keys[kid],
                algorithms=["RS256"],
                issuer=self.settings.jwt_issuer,
                audience=self.settings.jwt_audience,
                options={
                    "require": [
                        "sub",
                        "tenant_id",
                        "iss",
                        "aud",
                        "iat",
                        "nbf",
                        "exp",
                        "jti",
                        "token_use",
                    ],
                    "strict_aud": True,
                },
            )
            if any(type(claims[k]) is not int for k in ("iat", "nbf", "exp")):
                raise ValueError
            if (
                claims["token_use"] != "access"
                or claims["nbf"] != claims["iat"]
                or not 0 < claims["exp"] - claims["iat"] <= self.settings.access_token_seconds
            ):
                raise ValueError
            subject = claims["sub"]
            if not isinstance(subject, str) or not re.fullmatch(r"[1-9][0-9]{0,18}", subject):
                raise ValueError
            if not valid_identity(claims["tenant_id"]) or not valid_identity(int(subject)):
                raise ValueError
            if not isinstance(claims["jti"], str) or str(uuid.UUID(claims["jti"])) != claims["jti"]:
                raise ValueError
            return Principal(claims["tenant_id"], int(subject)), uuid.UUID(claims["jti"])
        except (jwt.InvalidTokenError, ValueError, TypeError, KeyError):
            raise PermissionError("Invalid access token") from None
