from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse


class AppError(Exception):
    status_code = 400
    code = "bad_request"

    def __init__(self, message: str = "Bad request"):
        self.message = message


class BadRequestError(AppError):
    status_code, code = 400, "bad_request"

    def __init__(self, message: str = "Bad request"):
        super().__init__(message)


class NotFoundError(AppError):
    status_code, code = 404, "not_found"

    def __init__(self, message: str = "Not found"):
        super().__init__(message)


class UnauthorizedError(AppError):
    status_code, code = 401, "unauthorized"

    def __init__(self, message: str = "Authentication required"):
        super().__init__(message)


class ForbiddenError(AppError):
    status_code, code = 403, "forbidden"

    def __init__(self, message: str = "You do not have permission"):
        super().__init__(message)


class ConflictError(AppError):
    status_code, code = 409, "conflict"

    def __init__(self, message: str = "Conflict"):
        super().__init__(message)


class TooManyRequestsError(AppError):
    status_code, code = 429, "rate_limited"

    def __init__(self, message: str = "Too many requests. Please wait and try again."):
        super().__init__(message)


class ServiceUnavailableError(AppError):
    status_code, code = 503, "service_unavailable"

    def __init__(self, message: str = "Service temporarily unavailable"):
        super().__init__(message)


import logging

logger = logging.getLogger("app.errors")


def register_exception_handlers(app: FastAPI) -> None:
    def _cors_headers(request: Request) -> dict:
        origin = request.headers.get("origin")
        if origin:
            return {
                "Access-Control-Allow-Origin": origin,
                "Access-Control-Allow-Credentials": "true",
                "Access-Control-Allow-Methods": "*",
                "Access-Control-Allow-Headers": "*",
            }
        return {}

    @app.exception_handler(AppError)
    async def _handle(request: Request, exc: AppError):
        return JSONResponse(
            status_code=exc.status_code,
            content={"error": {"code": exc.code, "message": exc.message}},
            headers=_cors_headers(request),
        )

    @app.exception_handler(Exception)
    async def _handle_generic(request: Request, exc: Exception):
        logger.exception("Unhandled server error at %s: %s", request.url.path, exc)
        return JSONResponse(
            status_code=500,
            content={"error": {"code": "internal_error", "message": "An internal server error occurred."}},
            headers=_cors_headers(request),
        )
