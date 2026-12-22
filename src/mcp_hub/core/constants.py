"""Named security and integration limits, kept in one place.

Deployment-specific values (URLs, timeouts, rate limits) live in ``Settings``.
The values here are fixed by the platform's design and change only by a code
review.
"""

from dataclasses import dataclass

from mcp_hub.domain.tools.models import PermissionLevel


@dataclass(frozen=True)
class EgressRules:
    metadata_addresses: frozenset[str]
    blocked_hostnames: frozenset[str]
    blocked_hostname_suffixes: tuple[str, ...]


@dataclass(frozen=True)
class RedactionRules:
    sensitive_key_pattern: str
    secret_value_patterns: tuple[str, ...]
    max_depth: int


@dataclass(frozen=True)
class PostgresLimits:
    default_row_limit: int
    max_row_limit: int
    statement_timeout_ms: int
    max_query_length: int
    forbidden_functions: frozenset[str]


@dataclass(frozen=True)
class GitHubSettings:
    max_page_size: int
    default_page_size: int
    name_pattern: str
    request_timeout_seconds: float
    api_version: str
    status_messages: dict[str, str]


EGRESS = EgressRules(
    metadata_addresses=frozenset({"169.254.169.254", "169.254.170.2", "100.100.100.200", "fd00:ec2::254"}),
    blocked_hostnames=frozenset({"localhost", "metadata", "metadata.google.internal", "instance-data"}),
    blocked_hostname_suffixes=(".localhost", ".internal", ".local"),
)

REDACTION = RedactionRules(
    sensitive_key_pattern=(
        r"(pass(word|wd)?|secret|token|api[_-]?key|authorization|cookie|credential|private[_-]?key|session)"
    ),
    secret_value_patterns=(
        r"\bBearer\s+[A-Za-z0-9\-._~+/]+=*",
        r"\bgh[pousr]_[A-Za-z0-9]{20,}\b",
        r"\bgithub_pat_[A-Za-z0-9_]{20,}\b",
        r"\beyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\b",
        r"\bAKIA[0-9A-Z]{16}\b",
        r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]+?-----END [A-Z ]*PRIVATE KEY-----",
        r"(?<=://)[^:/\s@]+:[^@\s]+(?=@)",
    ),
    max_depth=12,
)

PERMISSION_SCOPES: dict[PermissionLevel, str] = {
    PermissionLevel.READ_ONLY: "tools:read",
    PermissionLevel.WRITE: "tools:write",
    PermissionLevel.ADMIN: "tools:admin",
}

UNSAFE_TOKEN_ALGORITHMS = frozenset({"none", "HS256", "HS384", "HS512"})

POSTGRES = PostgresLimits(
    default_row_limit=100,
    max_row_limit=1000,
    statement_timeout_ms=5000,
    max_query_length=10_000,
    forbidden_functions=frozenset(
        {
            "pg_sleep", "pg_sleep_for", "pg_sleep_until", "pg_read_file", "pg_read_binary_file",
            "pg_ls_dir", "pg_stat_file", "lo_import", "lo_export", "lo_get", "dblink", "dblink_exec",
            "set_config", "current_setting", "pg_terminate_backend", "pg_cancel_backend",
            "pg_reload_conf", "pg_advisory_lock", "pg_advisory_xact_lock", "query_to_xml",
            "query_to_json", "txid_current",
        }
    ),
)  # fmt: skip

GITHUB = GitHubSettings(
    max_page_size=50,
    default_page_size=20,
    name_pattern=r"^[A-Za-z0-9_.-]{1,100}$",
    request_timeout_seconds=10.0,
    api_version="2022-11-28",
    status_messages={
        "401": "GitHub rejected the integration's credentials",
        "404": "not found, or not visible to the integration's credentials",
        "422": "GitHub rejected the request as invalid",
        "rate_limited": "GitHub rate limit reached; try again later",
        "other": "GitHub returned an unexpected status",
    },
)

MAX_STORED_OUTPUT_BYTES = 64 * 1024
