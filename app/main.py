from contextlib import asynccontextmanager
from datetime import UTC, datetime
import logging
from time import monotonic
from typing import AsyncGenerator

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from redis import Redis
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.api.v1.router import api_router
from app.api.dependencias import ParametrosComunsDep, ParametrosSaudeDep
from app.core.config import settings
from app.db.session import engine

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    app.state.started_at = monotonic()
    app.state.cache = Redis.from_url(
        settings.redis_url,
        decode_responses=True,
        socket_connect_timeout=1,
        socket_timeout=1,
        health_check_interval=30,
    )
    try:
        yield
    finally:
        app.state.cache.close()


app = FastAPI(
    title="Cadastro e validação de segurados",
    version="1.0.0",
    lifespan=lifespan,
)


class HealthResponse(BaseModel):
    status: str
    versao_api: str | None = None
    uptime_segundos: float | None = None
    data_hora_servidor: datetime | None = None
    status_banco: str | None = None


@app.exception_handler(SQLAlchemyError)
async def database_error_handler(
    _request: Request, exc: SQLAlchemyError
) -> JSONResponse:
    logger.error(
        "Database request failed for %s %s",
        _request.method,
        _request.url.path,
        exc_info=(type(exc), exc, exc.__traceback__),
    )
    return JSONResponse(
        status_code=500,
        content={"detail": "Erro interno ao acessar o banco de dados"},
    )


app.include_router(api_router, prefix="/api/v1")


def _health_response(detalhado: bool, verificar_banco: bool) -> HealthResponse:
    resposta = HealthResponse(status="ok")
    if verificar_banco:
        try:
            with engine.connect() as connection:
                connection.execute(text("SELECT 1")).scalar_one()
        except SQLAlchemyError as exc:
            logger.exception("Database health check failed")
            raise HTTPException(
                status_code=503,
                detail="Banco de dados indisponível",
            ) from exc
        resposta.status_banco = "ok"

    if detalhado:
        resposta.versao_api = app.version
        resposta.uptime_segundos = max(0.0, monotonic() - app.state.started_at)
        resposta.data_hora_servidor = datetime.now(UTC)
    return resposta


@app.get(
    "/health",
    tags=["saúde"],
    response_model=HealthResponse,
    response_model_exclude_none=True,
)
def health(
    comuns: ParametrosComunsDep,
    saude: ParametrosSaudeDep,
) -> HealthResponse:
    return _health_response(comuns.detalhado, saude.verificar_banco)


@app.get(
    "/saude",
    tags=["saúde"],
    response_model=HealthResponse,
    response_model_exclude_none=True,
)
def saude(
    comuns: ParametrosComunsDep,
    verificacao: ParametrosSaudeDep,
) -> HealthResponse:
    return _health_response(comuns.detalhado, verificacao.verificar_banco)
