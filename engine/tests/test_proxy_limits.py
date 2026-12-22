"""Proxy-header trust and per-client authentication rate-limit regressions."""

import contextlib
import socket
import threading
import time
import uuid
from pathlib import Path

import httpx
import uvicorn
from test_api import api_settings as api_settings

from omnibook.api import create_app


def _free_port() -> int:
    with socket.socket() as candidate:
        candidate.bind(("127.0.0.1", 0))
        return candidate.getsockname()[1]


@contextlib.contextmanager
def running_uvicorn(app, *, forwarded_allow_ips: str):
    port = _free_port()
    config = uvicorn.Config(
        app,
        host="127.0.0.1",
        port=port,
        proxy_headers=True,
        forwarded_allow_ips=forwarded_allow_ips,
        access_log=False,
        log_level="warning",
    )
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    try:
        deadline = time.monotonic() + 10
        while not server.started:
            if not thread.is_alive() or time.monotonic() > deadline:
                raise RuntimeError("uvicorn test server did not start")
            time.sleep(0.02)
        yield f"http://127.0.0.1:{port}"
    finally:
        server.should_exit = True
        thread.join(timeout=10)


def _refresh_token() -> str:
    token = (uuid.uuid4().hex + uuid.uuid4().hex)[:51]
    assert len(token) == 51
    return token


def _refresh(client: httpx.Client, forwarded_for: str) -> httpx.Response:
    return client.post(
        "/v1/auth/refresh",
        json={"refresh_token": _refresh_token()},
        headers={"X-Forwarded-For": forwarded_for},
    )


def test_trusted_proxy_headers_give_clients_independent_peer_quotas(db, api_settings):
    app = create_app(api_settings, engine=db["engine"])
    with running_uvicorn(app, forwarded_allow_ips="127.0.0.1") as base_url:
        with httpx.Client(base_url=base_url, timeout=10, headers={"Host": "testserver"}) as client:
            first = [_refresh(client, "203.0.113.10").status_code for _ in range(30)]
            assert first == [401] * 30
            assert _refresh(client, "203.0.113.10").status_code == 429
            assert _refresh(client, "203.0.113.11").status_code == 401


def test_untrusted_sender_cannot_spoof_forwarded_header(db, api_settings):
    app = create_app(api_settings, engine=db["engine"])
    with running_uvicorn(app, forwarded_allow_ips="10.0.0.0/8") as base_url:
        with httpx.Client(base_url=base_url, timeout=10, headers={"Host": "testserver"}) as client:
            statuses = [
                _refresh(client, f"198.51.100.{index + 1}").status_code for index in range(31)
            ]
            assert statuses[:30] == [401] * 30
            assert statuses[30] == 429


def test_container_proxy_configuration_rewrites_and_restricts_headers():
    root = Path(__file__).resolve().parents[1]
    nginx = (root / "deploy/nginx/nginx.conf").read_text(encoding="utf8")
    dockerfile = (root / "Dockerfile").read_text(encoding="utf8")
    compose = (root / "compose.yaml").read_text(encoding="utf8")
    assert "proxy_set_header X-Forwarded-For $remote_addr;" in nginx
    assert '"--proxy-headers"' in dockerfile
    assert "FORWARDED_ALLOW_IPS=127.0.0.1" in dockerfile
    assert "--forwarded-allow-ips" not in dockerfile
    assert "--no-proxy-headers" not in dockerfile
    assert "FORWARDED_ALLOW_IPS: 10.213.250.10" in compose
    assert "ipv4_address: 10.213.250.10" in compose
    assert "subnet: 10.213.250.0/24" in compose
    assert "OMNIBOOK_IMAGE:-omnibook-engine:local" in compose
    assert "image: ${OMNIBOOK_IMAGE:-omnibook-engine:local}" in compose
