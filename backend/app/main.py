import logging
from contextlib import asynccontextmanager

import redis
from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from psycopg import OperationalError

from app.api import (
    activity,
    analysis,
    governance,
    insight,
    investigations,
    me,
    opportunities,
    projects,
    reviews,
    sources,
)
from app.api import settings as settings_api
from app.core.config import settings
from app.core.limits import BodyLimit
from app.db.session import pool


@asynccontextmanager
async def lifespan(_: FastAPI):
    pool.open()
    yield
    pool.close()


# The interactive documentation is a development aid; a hosted API does not publish it.
docs = {} if settings.local else {"docs_url": None, "redoc_url": None, "openapi_url": None}
app = FastAPI(title="Friction Atlas API", lifespan=lifespan, **docs)
app.add_middleware(BodyLimit)  # added first, so CORS wraps it and the browser can read a 413
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
)


# Responses carry people's words: nothing between here and the reader may keep or reinterpret them.
@app.middleware("http")
async def private_responses(request: Request, call_next):
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


for module in (
    me,
    projects,
    sources,
    analysis,
    investigations,
    reviews,
    governance,
    settings_api,
    insight,
    opportunities,
    activity,
):
    app.include_router(module.router)


# Also covers psycopg_pool.PoolTimeout. Handled inside CORS, so the browser can read it.
@app.exception_handler(OperationalError)
def database_unavailable(_: Request, exc: OperationalError):
    logging.getLogger(__name__).error("database unavailable", exc_info=exc)
    return JSONResponse({"detail": "database_unavailable"}, status_code=503)


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/health/ready")
def ready(response: Response):
    """For the operator's monitoring. Says which dependency is down, and nothing else."""
    state = {"database": "ok", "queue": "ok"}
    try:
        with pool.connection() as conn:
            conn.execute("select 1")
    except OperationalError:
        state["database"] = "unavailable"
    try:
        with redis.Redis.from_url(settings.redis_url, socket_connect_timeout=2) as queue:
            queue.ping()
    except redis.RedisError:
        state["queue"] = "unavailable"
    if "unavailable" in state.values():
        response.status_code = 503
    return state
