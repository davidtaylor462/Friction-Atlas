import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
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


app = FastAPI(title="Friction Atlas API", lifespan=lifespan)
app.add_middleware(BodyLimit)  # added first, so CORS wraps it and the browser can read a 413
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
)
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
