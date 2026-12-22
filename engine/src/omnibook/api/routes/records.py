"""Fixed, server-selected CRUD routes reuse validated domain commands and RLS."""

import re
from typing import Annotated, Any

from fastapi import APIRouter, Path, Query, Request, Response
from pydantic import BaseModel, BeforeValidator
from sqlalchemy import inspect, select

from ... import services
from ...db import models as m
from ...db.session import transaction
from ..dependencies import Verified, require_admin


def decimal_identifier(value: object) -> object:
    if not isinstance(value, str) or not re.fullmatch(r"[1-9][0-9]{0,18}", value):
        raise ValueError("Positive decimal integer identifier required")
    return int(value)


RecordId = Annotated[int, BeforeValidator(decimal_identifier), Path(gt=0, lt=2**63)]
TextKey = Annotated[str, Path(min_length=1, max_length=2048)]


def record_router(
    path: str,
    model: type[m.Base],
    create_schema: type[BaseModel] | None,
    patch_schema: type[BaseModel] | None,
    view: type[BaseModel],
    *,
    allow_delete: bool = True,
    admin_only: bool = False,
) -> APIRouter:
    router = APIRouter(prefix="/" + path, tags=[path])
    table = inspect(model).local_table
    key = table.c.schema_key if model is m.FormDefinitions else table.c.id

    def listing(
        request: Request,
        identity: Verified,
        limit: Annotated[int, Query(ge=1, le=100)] = 50,
        after: Annotated[int, Query(ge=0, lt=2**63)] = 0,
        after_key: Annotated[str, Query(max_length=2048)] = "",
    ) -> dict:
        with transaction(request.app.state.engine, identity) as session:
            if admin_only:
                require_admin(session, identity)
            cursor = after_key if model is m.FormDefinitions else after
            rows = list(
                session.scalars(
                    select(model)
                    .where(
                        table.c.tenant_id == identity.tenant_id,
                        key > cursor,
                    )
                    .order_by(key)
                    .limit(limit + 1)
                )
            )
            items = [view.model_validate(row) for row in rows[:limit]]
            next_cursor = getattr(rows[limit - 1], key.key) if len(rows) > limit else None
        return {"items": items, "next_cursor": next_cursor}

    def retrieve(identifier, request: Request, identity: Verified) -> BaseModel:
        with transaction(request.app.state.engine, identity) as session:
            if admin_only:
                require_admin(session, identity)
            result = view.model_validate(services.get_record(session, model, identifier))
        return result

    def create(payload: BaseModel, request: Request, identity: Verified) -> BaseModel:
        with transaction(request.app.state.engine, identity) as session:
            if admin_only:
                require_admin(session, identity)
            result = view.model_validate(
                services.create_record(session, model, **payload.model_dump())
            )
        return result

    def update(identifier, payload: BaseModel, request: Request, identity: Verified) -> BaseModel:
        with transaction(request.app.state.engine, identity) as session:
            if admin_only:
                require_admin(session, identity)
            result = view.model_validate(
                services.update_record(
                    session, model, identifier, **payload.model_dump(exclude_unset=True)
                )
            )
        return result

    def delete(identifier, request: Request, identity: Verified) -> Response:
        with transaction(request.app.state.engine, identity) as session:
            if admin_only:
                require_admin(session, identity)
            services.delete_record(session, model, identifier)
        return Response(status_code=204)

    # Materialize annotations for FastAPI while keeping models fixed by server code.
    from pydantic import create_model

    fields: dict[str, Any] = {
        "items": (list.__class_getitem__(view), ...),
        "next_cursor": (int | str | None, None),
    }
    page = create_model(view.__name__ + "Page", **fields)
    router.add_api_route("", listing, methods=["GET"], response_model=page, name=path + "_list")
    for endpoint in (retrieve, update, delete):
        endpoint.__annotations__["identifier"] = TextKey if model is m.FormDefinitions else RecordId
    router.add_api_route(
        "/{identifier}", retrieve, methods=["GET"], response_model=view, name=path + "_get"
    )
    if create_schema:
        create.__annotations__["payload"] = create_schema
        router.add_api_route(
            "",
            create,
            methods=["POST"],
            status_code=201,
            response_model=view,
            name=path + "_create",
            deprecated=model is m.TenantMemberships,
        )
    if patch_schema:
        update.__annotations__["payload"] = patch_schema
        router.add_api_route(
            "/{identifier}", update, methods=["PATCH"], response_model=view, name=path + "_update"
        )
    if allow_delete:
        router.add_api_route(
            "/{identifier}", delete, methods=["DELETE"], status_code=204, name=path + "_delete"
        )
    return router
