"""Traduction homogène des erreurs en réponses HTTP : {"error": {"code", "message", "details"}}."""

import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError

from app.domain import errors as e

logger = logging.getLogger("essivivi.api")

_STATUS: dict[type[e.DomainError], int] = {
    e.AuthenticationRequired: 401,
    e.InvalidCredentials: 401,
    e.InvalidToken: 401,
    e.InvalidOtp: 401,
    e.AccountLocked: 423,
    e.AccountPending: 403,
    e.AccountDisabled: 403,
    e.PasswordChangeRequired: 403,
    e.PermissionDenied: 403,
    e.NotFound: 404,
    e.Conflict: 409,
    e.BusinessRuleViolation: 422,
    e.TooManyRequests: 429,
}


def _body(code: str, message: str, details=None) -> dict:
    return {"error": {"code": code, "message": message, "details": details}}


def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(e.DomainError)
    async def domain_error(_: Request, exc: e.DomainError) -> JSONResponse:
        status = _STATUS.get(type(exc), 400)
        headers = {}
        if status == 401:
            headers["WWW-Authenticate"] = "Bearer"
        retry = (exc.details or {}).get("retry_after_seconds")
        if retry is not None:
            headers["Retry-After"] = str(retry)
        return JSONResponse(_body(exc.code, exc.message, exc.details), status_code=status, headers=headers)

    @app.exception_handler(RequestValidationError)
    async def validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
        details = [
            {"field": ".".join(str(p) for p in err["loc"] if p != "body"), "message": err["msg"]}
            for err in exc.errors()
        ]
        return JSONResponse(_body("validation_error", "Données invalides", details), status_code=422)

    @app.exception_handler(IntegrityError)
    async def integrity_error(_: Request, exc: IntegrityError) -> JSONResponse:
        logger.warning("Violation d'intégrité : %s", exc.orig)
        return JSONResponse(_body("conflict", "Conflit avec une donnée existante"), status_code=409)

    @app.exception_handler(Exception)
    async def unhandled(_: Request, exc: Exception) -> JSONResponse:
        logger.exception("Erreur non gérée", exc_info=exc)
        return JSONResponse(_body("internal_error", "Erreur interne du serveur"), status_code=500)
