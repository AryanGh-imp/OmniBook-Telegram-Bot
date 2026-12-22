"""Explicit forms input, patch and response contracts."""

from typing import Annotated, Literal

from pydantic import Field

from .common import DTO, Identifier, JsonObject, PatchDTO, Text


class FormDefinitionCreate(DTO):
    schema_key: Annotated[str, Field(pattern=r"^[A-Za-z][A-Za-z0-9_.-]{0,127}$")]
    target_scope: Literal["CUSTOMER", "PROVIDER", "APPOINTMENT"]
    service_id: Identifier | None = None


class FormDefinitionPatch(PatchDTO):
    target_scope: Literal["CUSTOMER", "PROVIDER", "APPOINTMENT"] | None = None
    service_id: Identifier | None = None
    nonnullable = frozenset(["target_scope"])


class FormDefinitionView(DTO):
    schema_key: Text
    target_scope: Literal["CUSTOMER", "PROVIDER", "APPOINTMENT"]
    service_id: Identifier | None


class FormSchemaCreate(DTO):
    schema_key: Text
    version: Identifier
    definition: JsonObject
    status: Literal["DRAFT", "PUBLISHED", "RETIRED"] = "DRAFT"


class FormSchemaPatch(PatchDTO):
    schema_key: Text | None = None
    version: Identifier | None = None
    definition: JsonObject | None = None
    status: Literal["DRAFT", "PUBLISHED", "RETIRED"] | None = None
    nonnullable = frozenset(["schema_key", "version", "definition", "status"])


class FormSchemaView(DTO):
    id: Identifier
    schema_key: Text
    version: Identifier
    definition: JsonObject
    status: Literal["DRAFT", "PUBLISHED", "RETIRED"]


class FieldPolicyCreate(DTO):
    target_scope: Literal["CUSTOMER", "PROVIDER", "SERVICE", "APPOINTMENT"]
    field_key: Text
    mode: Literal["DISABLED", "OPTIONAL", "REQUIRED"]
    validation_rules: JsonObject = Field(default_factory=dict)


class FieldPolicyPatch(PatchDTO):
    target_scope: Literal["CUSTOMER", "PROVIDER", "SERVICE", "APPOINTMENT"] | None = None
    field_key: Text | None = None
    mode: Literal["DISABLED", "OPTIONAL", "REQUIRED"] | None = None
    validation_rules: JsonObject | None = None
    nonnullable = frozenset(["target_scope", "field_key", "mode", "validation_rules"])


class FieldPolicyView(DTO):
    id: Identifier
    target_scope: Literal["CUSTOMER", "PROVIDER", "SERVICE", "APPOINTMENT"]
    field_key: Text
    mode: Literal["DISABLED", "OPTIONAL", "REQUIRED"]
    validation_rules: JsonObject
