from __future__ import annotations

import logging
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

logger = logging.getLogger("taskaty")


class ApiError(Exception):
    """An error that maps directly onto the documented error envelope."""

    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        fields: list[dict[str, str]] | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.fields = fields or []


def error_body(code: str, message: str, fields: list[dict[str, str]] | None = None) -> dict[str, Any]:
    body: dict[str, Any] = {"code": code, "message": message}
    if fields:
        body["fields"] = fields
    return {"error": body}


_STATUS_CODES = {
    400: "validation_error",
    401: "unauthorized",
    403: "forbidden",
    404: "not_found",
    405: "not_found",
    409: "conflict",
    413: "payload_too_large",
    422: "validation_error",
}


def _clean_expected(expected: Any) -> str:
    text = str(expected)
    text = text.replace("'", "")
    text = text.replace(" or ", ", ")
    return text


def _message_for(error: dict[str, Any]) -> str:
    error_type = error.get("type", "")
    message = str(error.get("msg", "is invalid"))
    ctx = error.get("ctx") or {}

    if error_type == "enum":
        return f"must be one of: {_clean_expected(ctx.get('expected', ''))}"
    if error_type == "missing":
        return "is required"
    if error_type == "extra_forbidden":
        return "is not an accepted field"
    if error_type == "string_too_short":
        return f"must be at least {ctx.get('min_length')} characters"
    if error_type == "string_too_long":
        return f"must be at most {ctx.get('max_length')} characters"
    if error_type == "greater_than":
        return f"must be greater than {ctx.get('gt')}"
    if error_type == "greater_than_equal":
        return f"must be at least {ctx.get('ge')}"
    if error_type == "less_than":
        return f"must be less than {ctx.get('lt')}"
    if error_type == "less_than_equal":
        return f"must be at most {ctx.get('le')}"
    if error_type in {"int_parsing", "float_parsing", "decimal_parsing", "int_type", "float_type"}:
        return "must be a number"
    if error_type in {"string_type", "string_unicode"}:
        return "must be a string"
    if error_type == "bool_parsing":
        return "must be true or false"
    if error_type in {"datetime_parsing", "date_parsing", "datetime_type", "date_type"}:
        return "must be an ISO-8601 date"
    if error_type == "uuid_parsing":
        return "must be a valid identifier"
    if error_type == "list_type":
        return "must be a list"
    if error_type == "value_error":
        return message.removeprefix("Value error, ")
    return message


def _field_errors(exc: RequestValidationError) -> list[dict[str, str]]:
    fields: list[dict[str, str]] = []
    for error in exc.errors():
        location = [
            str(part)
            for part in error.get("loc", ())
            if part not in {"body", "query", "path", "header", "cookie"}
        ]
        field = ".".join(location) if location else "request"
        fields.append({"field": field, "message": _message_for(error)})
    if not fields:
        fields.append({"field": "request", "message": "Request validation failed"})
    return fields


def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def _api_error(_request: Request, exc: ApiError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content=error_body(exc.code, exc.message, exc.fields),
        )

    @app.exception_handler(RequestValidationError)
    async def _validation_error(_request: Request, exc: RequestValidationError) -> JSONResponse:
        return JSONResponse(
            status_code=400,
            content=error_body("validation_error", "Request validation failed", _field_errors(exc)),
        )

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(_request: Request, exc: StarletteHTTPException) -> JSONResponse:
        code = _STATUS_CODES.get(exc.status_code, "internal_error")
        message = str(exc.detail) if exc.detail else "The request could not be completed"
        return JSONResponse(status_code=exc.status_code, content=error_body(code, message))

    @app.exception_handler(Exception)
    async def _unhandled(_request: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled error while serving a request", exc_info=exc)
        return JSONResponse(
            status_code=500,
            content=error_body("internal_error", "An unexpected error occurred"),
        )
