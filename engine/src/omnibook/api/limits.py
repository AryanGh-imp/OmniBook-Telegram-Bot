"""Bounded per-process login throttling and password verification concurrency."""

import hashlib
import threading
import time

from fastapi import HTTPException, Request

from ..auth import username


def client_peer(request: Request) -> str:
    """Return the peer address resolved by the trusted proxy configuration."""
    client = request.client
    return client.host if client else "unknown"


class LoginLimiter:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.entries: dict[str, tuple[float, int]] = {}
        self.hash_slots = threading.BoundedSemaphore(2)

    def check(self, tenant_id: int, login: str, peer: str) -> None:
        try:
            login = username(login)
        except ValueError:
            login = "!invalid!"
        account = hashlib.sha256(f"{tenant_id}:{login}".encode()).hexdigest()
        now = time.monotonic()
        with self.lock:
            self.entries = {k: v for k, v in self.entries.items() if v[0] > now}
            for key, limit in (("account:" + account, 10), ("peer:" + peer, 30)):
                expiry, count = self.entries.get(key, (now + 60, 0))
                if count >= limit or (key not in self.entries and len(self.entries) >= 4096):
                    raise HTTPException(
                        429, "Login rate limit reached", headers={"Retry-After": "60"}
                    )
                self.entries[key] = (expiry, count + 1)
