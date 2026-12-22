"""One error shape for every failure. Stack traces and secrets never leave the process."""

import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from mcp_hub.core.exceptions import ErrorCategory, HubError
from mcp_hub.security.redaction import redact

logger = logging.getLogger(__name__)


def _body(category: str, message: str, details: dict[str, object] | None = None) -> dict[str, object]:
    return {"error": {"category": category, "message": message, "details": redact(details or {})}}


async def _hub_error(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, HubError)
    return JSONResponse(_body(exc.category.value, exc.message, exc.details), status_code=exc.status_code)


async def _invalid_request(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, RequestValidationError)
    errors = [{"location": list(error["loc"]), "message": error["msg"]} for error in exc.errors()]
    body = _body(ErrorCategory.VALIDATION.value, "request is invalid", {"errors": errors})
    return JSONResponse(body, status_code=422)


async def _unexpected(_: Request, exc: Exception) -> JSONResponse:
    logger.exception("unhandled error", exc_info=exc)
    return JSONResponse(_body(ErrorCategory.INTERNAL.value, "internal error"), status_code=500)


def install_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(HubError, _hub_error)
    app.add_exception_handler(RequestValidationError, _invalid_request)
    app.add_exception_handler(Exception, _unexpected)
