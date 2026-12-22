import ipaddress

import pytest

from mcp_hub.core.exceptions import UnsafeTargetError
from mcp_hub.domain.servers.models import ServerConfiguration, Transport
from mcp_hub.mcp.transports.factory import TransportClientFactory
from mcp_hub.security.ssrf.egress import EgressPolicy, GuardedNetworkBackend

UNSAFE_URLS = [
    "http://example.com/mcp",
    "https://169.254.169.254/latest/meta-data",
    "https://[fd00:ec2::254]/",
    "https://10.0.0.5/mcp",
    "https://192.168.1.1/mcp",
    "https://127.0.0.1/mcp",
    "https://[::ffff:127.0.0.1]/mcp",
    "https://localhost/mcp",
    "https://db.internal/mcp",
    "https://user:pass@example.com/mcp",
    "file:///etc/passwd",
    "gopher://example.com",
]


@pytest.mark.parametrize("url", UNSAFE_URLS)
def test_unsafe_urls_are_refused(url: str) -> None:
    with pytest.raises(UnsafeTargetError):
        EgressPolicy().validate_url(url)


def test_public_https_url_is_accepted() -> None:
    assert EgressPolicy().validate_url("https://mcp.example.com/mcp")


def test_trusted_internal_host_is_allowed_but_metadata_never() -> None:
    policy = EgressPolicy(allow_insecure_http=True, trusted_hosts=["mcp-github"])
    assert policy.validate_url("http://mcp-github:8001/mcp")
    with pytest.raises(UnsafeTargetError):
        policy.check_address(ipaddress.ip_address("169.254.169.254"), "mcp-github")


async def test_connect_time_check_blocks_rebinding_to_loopback() -> None:
    """A name that passed registration but now resolves to loopback is refused when dialled."""
    backend = GuardedNetworkBackend(EgressPolicy())
    with pytest.raises(UnsafeTargetError):
        await backend.connect_tcp("localhost", 443)


async def test_unix_sockets_are_refused() -> None:
    with pytest.raises(UnsafeTargetError):
        await GuardedNetworkBackend(EgressPolicy()).connect_unix_socket("/var/run/docker.sock")


def test_stdio_commands_must_be_allowlisted() -> None:
    factory = TransportClientFactory(
        egress_policy=EgressPolicy(), allowed_stdio_commands=["mcp-hub-server"], connect_timeout_seconds=1
    )
    factory.validate(Transport.STDIO, None, ServerConfiguration(stdio_command="mcp-hub-server"))
    with pytest.raises(UnsafeTargetError):
        factory.validate(Transport.STDIO, None, ServerConfiguration(stdio_command="/bin/sh"))
