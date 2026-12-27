import ipaddress
from collections.abc import Awaitable, Callable

import httpx2
import pytest
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import PlainTextResponse
from starlette.routing import Route

from mcp_hub.core.exceptions import UnsafeTargetError
from mcp_hub.domain.servers.models import ServerConfiguration, Transport
from mcp_hub.mcp.transports.factory import TransportClientFactory
from mcp_hub.security.ssrf import egress
from mcp_hub.security.ssrf.egress import EgressPolicy, GuardedNetworkBackend, IPAddress, guarded_transport
from tests.support.servers import LOCALHOST, free_port, serve

# A reserved name that never resolves through real DNS, so a successful request proves the
# transport dialled the address the policy resolved and checked.
ROUTED_HOST = "mcp.hub.test"
PUBLIC_ADDRESS = "93.184.215.14"
METADATA_ADDRESS = "169.254.169.254"
PRIVATE_ADDRESS = "10.0.0.5"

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


def _resolves_to(*addresses: str) -> Callable[[str, int], Awaitable[list[IPAddress]]]:
    async def lookup(host: str, port: int) -> list[IPAddress]:
        return [ipaddress.ip_address(address) for address in addresses]

    return lookup


async def _answer_ok(request: Request) -> PlainTextResponse:
    return PlainTextResponse("ok")


ANSWERING_APP = Starlette(routes=[Route("/{path:path}", _answer_ok)])


@pytest.mark.parametrize(
    "addresses",
    [(LOCALHOST,), (METADATA_ADDRESS,), (PUBLIC_ADDRESS, PRIVATE_ADDRESS)],
    ids=["loopback", "metadata", "one-private-among-many"],
)
async def test_transport_refuses_a_name_that_resolves_inside(
    addresses: tuple[str, ...], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(egress, "_lookup", _resolves_to(*addresses))
    async with httpx2.AsyncClient(transport=guarded_transport(EgressPolicy())) as client:
        with pytest.raises(UnsafeTargetError):
            await client.get(f"https://{ROUTED_HOST}/mcp")


async def test_transport_refuses_metadata_even_for_a_trusted_host(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(egress, "_lookup", _resolves_to(METADATA_ADDRESS))
    policy = EgressPolicy(allow_insecure_http=True, trusted_hosts=[ROUTED_HOST])
    async with httpx2.AsyncClient(transport=guarded_transport(policy)) as client:
        with pytest.raises(UnsafeTargetError):
            await client.get(f"http://{ROUTED_HOST}/latest/meta-data")


async def test_proxy_from_the_environment_cannot_route_around_the_check(monkeypatch: pytest.MonkeyPatch) -> None:
    """An answering proxy is set in the environment; the request must still meet the egress check."""
    monkeypatch.setattr(egress, "_lookup", _resolves_to(LOCALHOST))
    async with serve(ANSWERING_APP, free_port()) as proxy_url:
        for variable in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"):
            monkeypatch.setenv(variable, proxy_url)
        async with httpx2.AsyncClient(transport=guarded_transport(EgressPolicy())) as client:
            with pytest.raises(UnsafeTargetError):
                await client.get(f"http://{ROUTED_HOST}/mcp")


async def test_transport_dials_the_address_it_checked(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(egress, "_lookup", _resolves_to(LOCALHOST))
    policy = EgressPolicy(allow_insecure_http=True, trusted_hosts=[ROUTED_HOST])
    port = free_port()
    async with serve(ANSWERING_APP, port), httpx2.AsyncClient(transport=guarded_transport(policy)) as client:
        response = await client.get(f"http://{ROUTED_HOST}:{port}/mcp")
    assert response.status_code == 200
    assert response.text == "ok"
