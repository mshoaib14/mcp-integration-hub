from mcp_hub.security.redaction import REDACTED, redact, redact_text


def test_sensitive_keys_are_replaced_at_any_depth() -> None:
    value = {"outer": {"api_key": "abc", "items": [{"Authorization": "Bearer x"}]}, "name": "ok"}
    assert redact(value) == {"outer": {"api_key": REDACTED, "items": [{"Authorization": REDACTED}]}, "name": "ok"}


def test_secret_shaped_values_are_replaced_under_innocent_keys() -> None:
    github_token = "ghp_" + "a" * 36
    text = f"token is {github_token} and header Bearer abc.def.ghi"
    cleaned = redact_text(text)
    assert github_token not in cleaned
    assert "abc.def.ghi" not in cleaned


def test_database_url_password_is_removed() -> None:
    assert redact_text("postgresql://reader:s3cret@db:5432/app") == f"postgresql://{REDACTED}@db:5432/app"


def test_private_key_block_is_removed() -> None:
    pem = "-----BEGIN PRIVATE KEY-----\nMIIB\n-----END PRIVATE KEY-----"
    assert redact_text(pem) == REDACTED


def test_deep_structures_are_cut() -> None:
    value: dict[str, object] = {}
    cursor = value
    for _ in range(20):
        cursor["next"] = {}
        cursor = cursor["next"]  # type: ignore[assignment]
    assert REDACTED in str(redact(value))
