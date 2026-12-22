"""Explicit runtime settings; key material and connection secrets stay external."""

from pathlib import Path
from typing import Self
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="OMNIBOOK_", extra="forbid", hide_input_in_errors=True
    )

    database_url: SecretStr
    allow_local_insecure: bool = False
    jwt_private_key_file: Path
    jwt_public_key_files: dict[str, Path]
    jwt_active_kid: str
    jwt_issuer: str = Field(min_length=1, max_length=256)
    jwt_audience: str = Field(min_length=1, max_length=256)
    access_token_seconds: int = Field(default=600, ge=60, le=900)
    session_seconds: int = Field(default=604800, ge=3600, le=2592000)
    invitation_seconds: int = Field(default=86400, ge=900, le=604800)
    allowed_hosts: list[str] = Field(min_length=1)
    cors_origins: list[str] = Field(default_factory=list)
    enable_docs: bool = False
    max_body_bytes: int = Field(default=300_000, ge=1024, le=1_048_576)

    @model_validator(mode="after")
    def validate_network(self) -> Self:
        if any(not h or any(c in h for c in "/*:@ ") for h in self.allowed_hosts):
            raise ValueError("Allowed hosts must be explicit hostnames or IP addresses")
        for origin in self.cors_origins:
            if any(c.isspace() or ord(c) < 32 or ord(c) == 127 for c in origin):
                raise ValueError("CORS origins must not contain whitespace or control characters")
            parsed = urlsplit(origin)
            if parsed.port is not None and not 1 <= parsed.port <= 65535:
                raise ValueError("CORS ports must be between 1 and 65535")
            local = parsed.hostname in ("localhost", "127.0.0.1", "::1")
            if (parsed.scheme != "https" and not (local and parsed.scheme == "http")) or (
                not parsed.hostname
                or parsed.username
                or parsed.password
                or parsed.path
                or parsed.query
                or parsed.fragment
            ):
                raise ValueError("CORS origins require HTTPS or loopback HTTP, without paths")
        return self
