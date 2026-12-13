import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from app.application.context import current_ip
from app.application.ports import OtpSender
from app.container import Container, build_container
from app.core.config import Settings, get_settings
from app.presentation.api.errors import register_error_handlers
from app.presentation.api.v1.router import api_router


def create_app(settings: Settings | None = None, otp_sender: OtpSender | None = None) -> FastAPI:
    settings = settings or get_settings()
    logging.basicConfig(level=logging.INFO)
    container: Container = build_container(settings, otp_sender)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        yield
        await container.engine.dispose()

    app = FastAPI(
        title=settings.app_name, version="1.0.0", lifespan=lifespan,
        docs_url=None if settings.is_production else "/docs",
        redoc_url=None if settings.is_production else "/redoc",
        openapi_url=None if settings.is_production else "/openapi.json",
    )
    app.state.container = container

    if settings.cors_origins:
        app.add_middleware(
            CORSMiddleware, allow_origins=settings.cors_origins, allow_credentials=False,
            allow_methods=["GET", "POST", "PATCH", "DELETE"], allow_headers=["Authorization", "Content-Type"],
        )

    @app.middleware("http")
    async def request_context(request: Request, call_next):
        token = current_ip.set(request.client.host if request.client else None)
        try:
            response = await call_next(request)
        finally:
            current_ip.reset(token)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Cache-Control"] = "no-store"
        response.headers["Referrer-Policy"] = "no-referrer"
        return response

    register_error_handlers(app)
    app.include_router(api_router, prefix=settings.api_prefix)

    @app.get("/health", tags=["Santé"])
    async def health():
        return {"status": "ok"}

    @app.get("/health/ready", tags=["Santé"])
    async def ready():
        async with container.engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        return {"status": "ready"}

    return app


def app_factory() -> FastAPI:  # uvicorn app.main:app_factory --factory
    return create_app()
