"""One error shape for every failure: {"error": {"code", "message", "details"}}."""

import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError
from starlette.exceptions import HTTPException

from app.availability.snapshot import DatasetUnavailableError
from app.store import StoreError

log = logging.getLogger(__name__)


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str) -> None:
        self.status, self.code, self.message = status, code, message


def respond(status: int, code: str, message: str, details: list | None = None) -> JSONResponse:
    headers = {"Cache-Control": "no-store"}
    if status == 503:
        headers["Retry-After"] = "60"
    if status == 429:
        headers["Retry-After"] = "600"
    return JSONResponse(
        {"error": {"code": code, "message": message, "details": details or []}},
        status_code=status,
        headers=headers,
    )


def install(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    def api_error(_: Request, exc: ApiError) -> JSONResponse:
        return respond(exc.status, exc.code, exc.message)

    @app.exception_handler(HTTPException)
    def http_error(_: Request, exc: HTTPException) -> JSONResponse:
        code = "not_found" if exc.status_code == 404 else "http_error"
        return respond(exc.status_code, code, str(exc.detail))

    @app.exception_handler(RequestValidationError)
    def invalid(_: Request, exc: RequestValidationError) -> JSONResponse:
        details = [
            {"field": str(e["loc"][-1]) if e["loc"] else "", "message": e["msg"]}
            for e in exc.errors()
        ]
        return respond(422, "invalid_request", "Some parameters are not valid.", details)

    @app.exception_handler(DatasetUnavailableError)
    def no_data(_: Request, exc: DatasetUnavailableError) -> JSONResponse:
        log.error("dataset unavailable: %s", exc)
        return respond(
            503,
            "schedule_unavailable",
            "The class schedule hasn't been loaded, so TerpSpace can't tell which rooms are free.",
        )

    @app.exception_handler(StoreError)
    def store_error(_: Request, exc: StoreError) -> JSONResponse:
        return respond(503, "check_ins_unavailable", "Check-ins aren't available right now.")

    @app.exception_handler(SQLAlchemyError)
    def database_error(_: Request, exc: SQLAlchemyError) -> JSONResponse:
        log.error("database error type=%s", type(exc).__name__)
        return respond(
            503, "database_unavailable", "The schedule database can't be reached right now."
        )

    @app.exception_handler(Exception)
    def unexpected(_: Request, exc: Exception) -> JSONResponse:
        log.exception("unexpected error", exc_info=exc)
        return respond(500, "internal_error", "Something went wrong on our side.")
