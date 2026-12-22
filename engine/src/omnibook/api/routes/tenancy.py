"""Current-tenant settings and dedicated role commands."""

from fastapi import APIRouter, Request, Response

from ... import services
from ...db import models as m
from ...db.session import transaction
from ...domain import RecordNotFoundError
from ..dependencies import Verified, require_admin
from ..schemas.auth import RoleCommand
from ..schemas.tenancy import ConfigPatch, ConfigView, TenantPatch, TenantView
from .records import RecordId

router = APIRouter(tags=["tenancy"])


@router.get("/tenant", response_model=TenantView)
def tenant(request: Request, identity: Verified) -> TenantView:
    with transaction(request.app.state.engine, identity) as session:
        row = session.get(m.Tenants, identity.tenant_id)
        if row is None:
            raise RecordNotFoundError("Tenant missing")
        result = TenantView.model_validate(row)
    return result


@router.patch("/tenant", response_model=TenantView)
def update_tenant(payload: TenantPatch, request: Request, identity: Verified) -> TenantView:
    with transaction(request.app.state.engine, identity) as session:
        require_admin(session, identity)
        result = TenantView.model_validate(
            services.update_record(
                session, m.Tenants, identity.tenant_id, **payload.model_dump(exclude_unset=True)
            )
        )
    return result


@router.get("/config", response_model=ConfigView)
def config(request: Request, identity: Verified) -> ConfigView:
    with transaction(request.app.state.engine, identity) as session:
        row = session.get(m.TenantConfig, identity.tenant_id)
        if row is None:
            raise RecordNotFoundError("Tenant configuration missing")
        result = ConfigView.model_validate(row)
    return result


@router.patch("/config", response_model=ConfigView)
def update_config(payload: ConfigPatch, request: Request, identity: Verified) -> ConfigView:
    with transaction(request.app.state.engine, identity) as session:
        require_admin(session, identity)
        result = ConfigView.model_validate(
            services.update_record(
                session,
                m.TenantConfig,
                identity.tenant_id,
                **payload.model_dump(exclude_unset=True),
            )
        )
    return result


@router.post("/memberships/{identifier}/roles", status_code=204)
def assign_role(
    identifier: RecordId, payload: RoleCommand, request: Request, identity: Verified
) -> Response:
    with transaction(request.app.state.engine, identity) as session:
        require_admin(session, identity)
        services.assign_role(session, identifier, payload.role_code)
    return Response(status_code=204)


@router.delete("/memberships/{identifier}/roles/{role_code}", status_code=204)
def revoke_role(
    identifier: RecordId, role_code: str, request: Request, identity: Verified
) -> Response:
    with transaction(request.app.state.engine, identity) as session:
        require_admin(session, identity)
        services.revoke_role(session, identifier, role_code)
    return Response(status_code=204)
