"""Bound HTTP bodies before parsing and apply response headers centrally."""

import json
import math

from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send


def finite_number(value: str) -> float:
    number = float(value)
    if not math.isfinite(number):
        raise ValueError("Nonfinite JSON number")
    return number


def unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate JSON key")
    return result


def reject_constant(value: str) -> None:
    raise ValueError("Nonfinite JSON constant")


def validate_json(body: bytearray) -> None:
    value = json.loads(
        body,
        parse_constant=reject_constant,
        parse_float=finite_number,
        object_pairs_hook=unique_object,
    )
    pending = [(value, 0)]
    while pending:
        item, depth = pending.pop()
        if depth > 64:
            raise ValueError("JSON nesting limit exceeded")
        if isinstance(item, (dict, list)):
            if isinstance(item, dict):
                for key in item:
                    key.encode("utf8")
            children = item.values() if isinstance(item, dict) else item
            pending.extend((child, depth + 1) for child in children)
        elif isinstance(item, str):
            item.encode("utf8")


class RequestBoundary:
    def __init__(self, app: ASGIApp, max_body_bytes: int):
        self.app = app
        self.limit = max_body_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def safe_send(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers["Cache-Control"] = "no-store"
                headers["X-Content-Type-Options"] = "nosniff"
                headers["X-Frame-Options"] = "DENY"
                headers["Referrer-Policy"] = "no-referrer"
            await send(message)

        async def reject(status: int, code: str) -> None:
            await JSONResponse(
                {"error": {"code": code, "message": code.replace("_", " ")}}, status_code=status
            )(scope, receive, safe_send)

        headers = Headers(scope=scope)
        try:
            length = int(headers.get("content-length", "0"))
            if length < 0:
                raise ValueError
        except ValueError:
            await reject(400, "invalid_content_length")
            return
        if length > self.limit:
            await reject(413, "body_too_large")
            return
        body = bytearray()
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            body.extend(message.get("body", b""))
            if len(body) > self.limit:
                await reject(413, "body_too_large")
                return
            if not message.get("more_body", False):
                break
        if body:
            if (
                headers.get("content-type", "").split(";", 1)[0].strip().lower()
                != "application/json"
            ):
                await reject(415, "json_required")
                return
            try:
                validate_json(body)
            except (ValueError, RecursionError, UnicodeError):
                await reject(400, "invalid_json")
                return
        delivered = False

        async def replay() -> Message:
            nonlocal delivered
            if not delivered:
                delivered = True
                return {"type": "http.request", "body": bytes(body), "more_body": False}
            return await receive()

        await self.app(scope, replay, safe_send)
