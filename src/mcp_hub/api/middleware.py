"""Correlation ids: accepted from the caller when well formed, otherwise generated."""

import re
import uuid
from collections.abc import Awaitable, Callable

from fastapi import Request, Response

from mcp_hub.core.logging import correlation_id_var

CORRELATION_HEADER = "X-Correlation-ID"
_VALID_CORRELATION_ID = re.compile(r"^[A-Za-z0-9._-]{8,64}$")


async def correlation_id_middleware(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
    incoming = request.headers.get(CORRELATION_HEADER, "")
    correlation_id = incoming if _VALID_CORRELATION_ID.match(incoming) else uuid.uuid4().hex
    token = correlation_id_var.set(correlation_id)
    try:
        response = await call_next(request)
    finally:
        correlation_id_var.reset(token)
    response.headers[CORRELATION_HEADER] = correlation_id
    return response
