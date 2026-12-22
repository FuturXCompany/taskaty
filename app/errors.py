"""The unified error envelope and the exception handlers that produce it."""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException


class ApiError(Exception):
    """An error that maps directly onto the API error envelope."""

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


def error_response(
    status_code: int,
    code: str,
    message: str,
    fields: list[dict[str, str]] | None = None,
) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={"error": {"code": code, "message": message, "fields": fields or []}},
    )


def validation_error(fields: list[dict[str, str]], message: str = "Request validation failed") -> ApiError:
    return ApiError(400, "validation_error", message, fields)


def field_error(field: str, message: str) -> dict[str, str]:
    return {"field": field, "message": message}


_STATUS_CODES = {
    400: "validation_error",
    401: "unauthorized",
    403: "forbidden",
    404: "not_found",
    405: "not_found",
    409: "conflict",
    413: "payload_too_large",
}


def _field_from_error(err: dict[str, Any]) -> dict[str, str]:
    loc = list(err.get("loc", ()))
    if loc and loc[0] in ("body", "query", "path", "header", "cookie"):
        loc = loc[1:]
    field = ".".join(str(part) for part in loc) or "body"
    etype = err.get("type", "")
    ctx = err.get("ctx") or {}

    if etype == "status_not_allowed":
        return field_error("status", err.get("msg", "status is not accepted here"))
    if etype == "capacity_range":
        return field_error(field, err.get("msg", "must be greater than 0 and at most 168"))
    if etype == "missing":
        return field_error(field, "field required")
    if etype in ("enum", "literal_error"):
        expected = str(ctx.get("expected", "")).replace("'", "").replace(" or ", ", ")
        return field_error(field, f"must be one of: {expected}" if expected else "invalid value")
    if etype == "string_too_short":
        return field_error(field, f"must be at least {ctx.get('min_length')} characters")
    if etype == "string_too_long":
        return field_error(field, f"must be at most {ctx.get('max_length')} characters")
    if etype == "extra_forbidden":
        return field_error(field, "unknown field")
    if etype == "greater_than":
        return field_error(field, f"must be greater than {ctx.get('gt')}")
    if etype == "greater_than_equal":
        return field_error(field, f"must be greater than or equal to {ctx.get('ge')}")
    if etype == "less_than_equal":
        return field_error(field, f"must be less than or equal to {ctx.get('le')}")
    if etype in ("int_parsing", "float_parsing", "decimal_parsing"):
        return field_error(field, "must be a number")
    if etype in (
        "datetime_parsing",
        "datetime_from_date_parsing",
        "date_parsing",
        "date_from_datetime_parsing",
    ):
        return field_error(field, "must be a valid ISO-8601 date")
    if etype == "uuid_parsing":
        return field_error(field, "must be a valid UUID")
    if etype == "string_type":
        return field_error(field, "must be a string")
    if etype == "bool_parsing":
        return field_error(field, "must be a boolean")
    if etype == "list_type":
        return field_error(field, "must be a list")
    if etype == "json_invalid":
        return field_error("body", "must be valid JSON")
    return field_error(field, err.get("msg", "invalid value"))


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def _handle_api_error(_request: Request, exc: ApiError) -> JSONResponse:
        return error_response(exc.status_code, exc.code, exc.message, exc.fields)

    @app.exception_handler(RequestValidationError)
    async def _handle_validation(_request: Request, exc: RequestValidationError) -> JSONResponse:
        fields = [_field_from_error(err) for err in exc.errors()]
        return error_response(400, "validation_error", "Request validation failed", fields)

    @app.exception_handler(StarletteHTTPException)
    async def _handle_http(_request: Request, exc: StarletteHTTPException) -> JSONResponse:
        code = _STATUS_CODES.get(exc.status_code, "internal_error")
        detail = exc.detail if isinstance(exc.detail, str) else "Request failed"
        return error_response(exc.status_code, code, detail)

    @app.exception_handler(Exception)
    async def _handle_unexpected(_request: Request, _exc: Exception) -> JSONResponse:
        return error_response(500, "internal_error", "An unexpected error occurred")
