"""RFC 7807 ``application/problem+json`` error responses. Bodies never contain stack traces or
file-system paths; details are logged server-side under the request id."""

from __future__ import annotations

import logging
from http import HTTPStatus

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from satim.api.deps import DbMissing

log = logging.getLogger("satim.api")
PROBLEM_JSON = "application/problem+json"


def problem(request: Request, status: int, detail: str, **extra: object) -> JSONResponse:
    body = {
        "type": "about:blank",
        "title": HTTPStatus(status).phrase,
        "status": status,
        "detail": detail,
        "request_id": getattr(request.state, "request_id", None),
        **extra,
    }
    return JSONResponse(jsonable_encoder(body), status_code=status, media_type=PROBLEM_JSON)


async def _db_missing(request: Request, exc: DbMissing) -> JSONResponse:
    return problem(
        request, 503, "The analytics database is not built yet. Run `make pipeline` first."
    )


async def _validation(request: Request, exc: RequestValidationError) -> JSONResponse:
    errors = [
        {"loc": list(e.get("loc", ())), "msg": e.get("msg", ""), "type": e.get("type", "")}
        for e in exc.errors()
    ]
    return problem(request, 422, "The request parameters are invalid.", errors=errors)


async def _http(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    detail = exc.detail if isinstance(exc.detail, str) else HTTPStatus(exc.status_code).phrase
    return problem(request, exc.status_code, detail)


async def _unexpected(request: Request, exc: Exception) -> JSONResponse:
    log.exception("unhandled error (request_id=%s)", getattr(request.state, "request_id", None))
    return problem(request, 500, "Unexpected server error. Quote the request id when reporting it.")


def install_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(DbMissing, _db_missing)
    app.add_exception_handler(RequestValidationError, _validation)
    app.add_exception_handler(StarletteHTTPException, _http)
    app.add_exception_handler(Exception, _unexpected)
