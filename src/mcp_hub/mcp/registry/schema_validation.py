"""Validates tool arguments against the tool's input schema before any call is sent."""

from typing import Any

from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError

from mcp_hub.core.exceptions import InvalidInputError

MAX_REPORTED_ERRORS = 10
MAX_ARGUMENT_BYTES = 256 * 1024


def _strict(schema: dict[str, Any]) -> dict[str, Any]:
    """Reject unexpected top-level fields unless the schema already decides."""
    if schema.get("type") == "object" and "additionalProperties" not in schema:
        return {**schema, "additionalProperties": False}
    return schema


def validate_arguments(schema: dict[str, Any], arguments: dict[str, Any], *, reject_unknown: bool = True) -> None:
    effective = _strict(schema) if reject_unknown else schema
    try:
        validator = Draft202012Validator(effective)
    except SchemaError as exc:
        raise InvalidInputError("the tool's input schema is invalid") from exc
    errors = sorted(validator.iter_errors(arguments), key=lambda error: list(error.absolute_path))
    if errors:
        raise InvalidInputError(
            "arguments do not match the tool's input schema",
            details={
                "errors": [
                    {"path": "/".join(str(part) for part in error.absolute_path), "message": error.message}
                    for error in errors[:MAX_REPORTED_ERRORS]
                ]
            },
        )


def check_schema(schema: dict[str, Any]) -> bool:
    try:
        Draft202012Validator.check_schema(schema)
    except SchemaError:
        return False
    return True
