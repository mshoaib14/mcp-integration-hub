import pytest

from mcp_hub.core.exceptions import InvalidInputError
from mcp_hub.mcp.registry.schema_validation import validate_arguments

SCHEMA = {
    "type": "object",
    "properties": {
        "owner": {"type": "string"},
        "state": {"type": "string", "enum": ["open", "closed"]},
        "filters": {"type": "object", "properties": {"limit": {"type": "integer"}}, "required": ["limit"]},
    },
    "required": ["owner"],
}


def test_valid_arguments_pass() -> None:
    validate_arguments(SCHEMA, {"owner": "acme", "state": "open", "filters": {"limit": 3}})


@pytest.mark.parametrize(
    "arguments",
    [
        {},
        {"owner": 5},
        {"owner": "acme", "state": "merged"},
        {"owner": "acme", "filters": {}},
        {"owner": "acme", "unexpected": True},
    ],
    ids=["missing-required", "wrong-type", "bad-enum", "bad-nested", "unknown-field"],
)
def test_invalid_arguments_are_rejected(arguments: dict[str, object]) -> None:
    with pytest.raises(InvalidInputError) as error:
        validate_arguments(SCHEMA, arguments)
    assert error.value.details["errors"]


def test_unknown_fields_allowed_when_configured() -> None:
    validate_arguments(SCHEMA, {"owner": "acme", "extra": 1}, reject_unknown=False)
