"""Ponto de entrada da API LIDER (FastAPI)."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.config import Settings, get_settings
from app.db import Database
from app.errors import AppError
from app.routers import analysis, auth, draft, matches, me, teams, training
from app.services.rate_limit import SlidingWindowLimiter
from app.services.riot_client import RiotClient
from app.services.storage_service import LocalLogoStorage
from scripts.migrate import apply_migrations

logger = logging.getLogger("lider.api")


def _format_validation_error(exc: RequestValidationError) -> str:
    errors = exc.errors()
    if not errors:
        return "Dados inválidos na requisição."

    first = errors[0]
    err_type = str(first.get("type", ""))
    msg = str(first.get("msg", ""))
    loc = [str(part) for part in first.get("loc", ()) if part != "body"]
    field_name = loc[-1] if loc else ""

    if msg.startswith("Value error, "):
        return msg.removeprefix("Value error, ")
    if "email" in field_name and ("email" in err_type or "value_error" in err_type):
        return "Informe um e-mail válido."
    if err_type == "missing":
        return f"Campo obrigatório ausente: {field_name}." if field_name else "Dados obrigatórios ausentes."
    if err_type == "json_invalid":
        return "Corpo JSON inválido."
    return msg or "Dados inválidos na requisição."


def create_app(settings_override: Settings | None = None) -> FastAPI:
    settings = settings_override or get_settings()
    logo_storage = LocalLogoStorage(settings.logo_storage_dir, settings.logo_base_url)
    logo_limiter = SlidingWindowLimiter(settings.logo_uploads_per_hour, 3600)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        logging.basicConfig(
            level=getattr(logging, settings.log_level.upper(), logging.INFO),
            format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        )
        applied = await apply_migrations(settings.database_url)
        if applied:
            logger.info("Migracoes SQL aplicadas automaticamente na inicializacao: %s", applied)
        db = Database(settings.database_url)
        await db.connect()
        app.state.settings = settings
        app.state.db = db
        app.state.riot_client = RiotClient(
            mode=settings.riot_mode,
            api_key=settings.riot_api_key,
            timeout_seconds=settings.riot_timeout_seconds,
        )
        app.state.logo_storage = logo_storage
        app.state.logo_limiter = logo_limiter
        try:
            yield
        finally:
            await db.close()

    app = FastAPI(
        title="LÍDER API",
        version="0.4.0",
        description="API REST do launcher analítico de League of Legends (Etapas 2–4: Autenticação, Times e Logos).",
        lifespan=lifespan,
    )

    # Rejeita uploads grandes demais ANTES de o corpo ser lido/parseado,
    # quando o cliente informa o tamanho (Content-Length).
    upload_limit_with_overhead = settings.logo_max_bytes + 64 * 1024

    @app.middleware("http")
    async def reject_oversized_logo(request: Request, call_next):
        if request.method == "POST" and request.url.path.endswith("/logo"):
            raw_length = request.headers.get("content-length")
            if raw_length and raw_length.isdigit() and int(raw_length) > upload_limit_with_overhead:
                limit_mb = settings.logo_max_bytes // (1024 * 1024)
                return JSONResponse(
                    status_code=413,
                    content={"message": f"A imagem excede o limite de {limit_mb} MB."},
                )
        return await call_next(request)

    @app.exception_handler(AppError)
    async def handle_app_error(_request: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(status_code=exc.status_code, content={"message": exc.message})

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        _request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content={"message": _format_validation_error(exc)},
        )

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_exception(
        _request: Request, exc: StarletteHTTPException
    ) -> JSONResponse:
        detail = exc.detail if isinstance(exc.detail, str) else "Requisição inválida."
        if exc.status_code == 404 and detail == "Not Found":
            detail = "Recurso não encontrado."
        elif exc.status_code == 405:
            detail = "Método HTTP não permitido."
        return JSONResponse(status_code=exc.status_code, content={"message": detail})

    @app.exception_handler(Exception)
    async def handle_unexpected_error(_request: Request, exc: Exception) -> JSONResponse:
        logger.exception("Erro inesperado na requisicao: %s", exc)
        return JSONResponse(
            status_code=500,
            content={"message": "Erro interno no servidor."},
        )

    @app.get("/health", tags=["Sistema"])
    async def health(request: Request) -> dict[str, str]:
        await request.app.state.db.fetchval("SELECT 1")
        return {"status": "ok"}

    app.include_router(auth.router)
    app.include_router(me.router)
    app.include_router(teams.router)
    app.include_router(matches.router)
    app.include_router(analysis.router)
    app.include_router(draft.router)
    app.include_router(training.router)

    # Arquivos de logo em desenvolvimento. Em produção, sirva pelo CDN/armazenamento de objetos.
    app.mount("/media", ImmutableStaticFiles(directory=str(logo_storage.root)), name="media")

    return app


class ImmutableStaticFiles(StaticFiles):
    """Nomes de arquivo são aleatórios e nunca mudam de conteúdo: cache longo e imutável."""

    async def get_response(self, path: str, scope):  # type: ignore[override]
        response = await super().get_response(path, scope)
        if response.status_code == 200:
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
            response.headers["X-Content-Type-Options"] = "nosniff"
        return response


app = create_app()
