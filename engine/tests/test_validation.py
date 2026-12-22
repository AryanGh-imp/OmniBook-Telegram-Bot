"""Boundary validation for database connections and configurable form schemas."""

import pytest

from omnibook.db.session import make_engine
from omnibook.domain import DomainError, json_object, validate_response, validate_schema


@pytest.mark.parametrize(
    "query",
    [
        "host=db.example.invalid",
        "hostaddr=192.0.2.1",
        "service=remote_connection",
        "host=127.0.0.1&host=db.example.invalid",
    ],
)
def test_local_opt_out_cannot_hide_remote_connection_options(query):
    with pytest.raises(ValueError):
        make_engine(
            "postgresql+psycopg://u:p@127.0.0.1/example?" + query, allow_local_insecure=True
        )


@pytest.mark.parametrize(
    "definition",
    [
        {"$ref": "#/$defs/missing"},
        {"$defs": {"loop": {"$ref": "#/$defs/loop"}}, "$ref": "#/$defs/loop"},
        {"$defs": {"a": {"$ref": "#/$defs/b"}, "b": {"$ref": "#/$defs/a"}}, "$ref": "#/$defs/a"},
        {"type": "object", "$ref": "#/type"},
    ],
)
def test_unresolved_or_recursive_schema_is_rejected_at_definition_time(definition):
    with pytest.raises(DomainError):
        validate_schema(definition)


def test_local_schema_reference_with_pointer_escapes_is_supported():
    validate_schema({"$defs": {"a/b~c": {"type": "string"}}, "$ref": "#/$defs/a~1b~0c"})


@pytest.mark.parametrize(
    "payload",
    [{"x": float("nan")}, {"x": float("inf")}, {1: "value"}, {"x": object()}, {"x": "x" * 262144}],
)
def test_json_boundary_rejects_invalid_or_oversized_payload(payload):
    with pytest.raises(DomainError):
        json_object(payload)


def test_expanded_schema_reference_graph_has_a_complexity_limit():
    definitions = {"level0": {"type": "string"}}
    for level in range(1, 16):
        reference = {"$ref": f"#/$defs/level{level - 1}"}
        definitions[f"level{level}"] = {"allOf": [reference, dict(reference)]}
    with pytest.raises(DomainError, match="complex"):
        validate_schema({"$defs": definitions, "$ref": "#/$defs/level15"})


def test_form_validation_has_an_evaluation_budget():
    with pytest.raises(DomainError, match="limit"):
        validate_response({"type": "array", "items": {"type": "integer"}}, list(range(10001)))


def test_expensive_pattern_is_stopped_by_timeout():
    with pytest.raises(DomainError, match="time limit"):
        validate_response({"type": "string", "pattern": "(a|aa)+$"}, "a" * 64 + "!")


def test_local_definition_validation_does_not_require_network():
    validate_response(
        {
            "$id": "https://schemas.example.invalid/form",
            "$defs": {"word": {"type": "string"}},
            "type": "object",
            "properties": {"value": {"$ref": "#/$defs/word"}},
        },
        {"value": "valid"},
    )
