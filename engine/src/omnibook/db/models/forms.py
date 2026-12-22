"""SQLAlchemy mappings for forms."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ._shared import deferred_foreign_key, sequence_id, tenant_key
from .base import Base

if TYPE_CHECKING:
    from .catalog import Services
    from .tenancy import Tenants


class FormDefinitions(Base):
    __tablename__ = "FormDefinitions"
    __table_args__ = (
        deferred_foreign_key(["tenant_id"], ["omnibook.Tenants.id"], name="fk_formdefinitions_1"),
        deferred_foreign_key(
            ["tenant_id", "service_id"],
            ["omnibook.Services.tenant_id", "omnibook.Services.id"],
            name="fk_formdefinitions_2",
        ),
        CheckConstraint(
            "target_scope IN ('CUSTOMER', 'PROVIDER', 'APPOINTMENT')", name="ck_formdefinitions_1"
        ),
        CheckConstraint(
            "service_id IS NULL OR target_scope = 'APPOINTMENT'", name="ck_formdefinitions_2"
        ),
        CheckConstraint("tenant_id IS NULL OR tenant_id > 0", name="ck_formdefinitions_3"),
        CheckConstraint("service_id IS NULL OR service_id > 0", name="ck_formdefinitions_4"),
        CheckConstraint(
            "schema_key IS NULL OR (length(btrim(schema_key)) > 0 AND length(schema_key) <= 2048)",
            name="ck_formdefinitions_5",
        ),
        CheckConstraint(
            "target_scope IS NULL OR (length(btrim(target_scope)) > 0 AND length(target_scope) <= 2048)",
            name="ck_formdefinitions_6",
        ),
        {"schema": "omnibook"},
    )
    tenant_id: Mapped[int] = tenant_key()
    schema_key: Mapped[str] = mapped_column(
        Text, primary_key=True, autoincrement=False, nullable=False
    )
    target_scope: Mapped[str] = mapped_column(Text, nullable=False)
    service_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    tenant: Mapped["Tenants"] = relationship(
        "Tenants", foreign_keys="[FormDefinitions.tenant_id]", viewonly=True, lazy="raise"
    )
    service: Mapped["Services | None"] = relationship(
        "Services",
        foreign_keys="[FormDefinitions.tenant_id, FormDefinitions.service_id]",
        viewonly=True,
        lazy="raise",
    )


class FormSchemas(Base):
    __tablename__ = "FormSchemas"
    __table_args__ = (
        UniqueConstraint("tenant_id", "schema_key", "version", name="uq_formschemas_1"),
        deferred_foreign_key(["tenant_id"], ["omnibook.Tenants.id"], name="fk_formschemas_1"),
        deferred_foreign_key(
            ["tenant_id", "schema_key"],
            ["omnibook.FormDefinitions.tenant_id", "omnibook.FormDefinitions.schema_key"],
            name="fk_formschemas_2",
        ),
        CheckConstraint("version > 0", name="ck_formschemas_1"),
        CheckConstraint("status IN ('DRAFT', 'PUBLISHED', 'RETIRED')", name="ck_formschemas_2"),
        CheckConstraint("tenant_id IS NULL OR tenant_id > 0", name="ck_formschemas_3"),
        CheckConstraint("id IS NULL OR id > 0", name="ck_formschemas_4"),
        CheckConstraint(
            "schema_key IS NULL OR (length(btrim(schema_key)) > 0 AND length(schema_key) <= 2048)",
            name="ck_formschemas_5",
        ),
        CheckConstraint(
            "jsonb_typeof(definition) = 'object' AND octet_length(definition::text) <= 262144",
            name="ck_formschemas_6",
        ),
        CheckConstraint(
            "status IS NULL OR (length(btrim(status)) > 0 AND length(status) <= 2048)",
            name="ck_formschemas_7",
        ),
        {"schema": "omnibook"},
    )
    tenant_id: Mapped[int] = tenant_key()
    id: Mapped[int] = sequence_id("formschemas_id_seq")
    schema_key: Mapped[str] = mapped_column(Text, nullable=False)
    version: Mapped[int] = mapped_column(BigInteger, nullable=False)
    definition: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'DRAFT'"))
    tenant: Mapped["Tenants"] = relationship(
        "Tenants", foreign_keys="[FormSchemas.tenant_id]", viewonly=True, lazy="raise"
    )
    form_family: Mapped["FormDefinitions"] = relationship(
        "FormDefinitions",
        foreign_keys="[FormSchemas.tenant_id, FormSchemas.schema_key]",
        viewonly=True,
        lazy="raise",
    )


class FieldPolicies(Base):
    __tablename__ = "FieldPolicies"
    __table_args__ = (
        UniqueConstraint("tenant_id", "target_scope", "field_key", name="uq_fieldpolicies_1"),
        deferred_foreign_key(["tenant_id"], ["omnibook.Tenants.id"], name="fk_fieldpolicies_1"),
        CheckConstraint("mode IN ('DISABLED', 'OPTIONAL', 'REQUIRED')", name="ck_fieldpolicies_1"),
        CheckConstraint(
            "target_scope IN ('CUSTOMER', 'PROVIDER', 'SERVICE', 'APPOINTMENT')",
            name="ck_fieldpolicies_2",
        ),
        CheckConstraint("tenant_id IS NULL OR tenant_id > 0", name="ck_fieldpolicies_3"),
        CheckConstraint("id IS NULL OR id > 0", name="ck_fieldpolicies_4"),
        CheckConstraint(
            "target_scope IS NULL OR (length(btrim(target_scope)) > 0 AND length(target_scope) <= 2048)",
            name="ck_fieldpolicies_5",
        ),
        CheckConstraint(
            "field_key IS NULL OR (length(btrim(field_key)) > 0 AND length(field_key) <= 2048)",
            name="ck_fieldpolicies_6",
        ),
        CheckConstraint(
            "mode IS NULL OR (length(btrim(mode)) > 0 AND length(mode) <= 2048)",
            name="ck_fieldpolicies_7",
        ),
        CheckConstraint(
            "jsonb_typeof(validation_rules) = 'object' AND octet_length(validation_rules::text) <= 262144",
            name="ck_fieldpolicies_8",
        ),
        {"schema": "omnibook"},
    )
    tenant_id: Mapped[int] = tenant_key()
    id: Mapped[int] = sequence_id("fieldpolicies_id_seq")
    target_scope: Mapped[str] = mapped_column(Text, nullable=False)
    field_key: Mapped[str] = mapped_column(Text, nullable=False)
    mode: Mapped[str] = mapped_column(Text, nullable=False)
    validation_rules: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    tenant: Mapped["Tenants"] = relationship(
        "Tenants", foreign_keys="[FieldPolicies.tenant_id]", viewonly=True, lazy="raise"
    )
