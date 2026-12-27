import logging
import time
from typing import Annotated

from fastapi import FastAPI, Header, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from sqlalchemy import text

from app import push
from app.api import errors
from app.api.routes import SessionDep, SettingsDep, router
from app.config import get_settings

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
log = logging.getLogger("terpspace.request")

settings = get_settings()
app = FastAPI(
    title="TerpSpace API",
    version="0.1.0",
    # Everything sits under /api/ so the website and API can share one address.
    # The docs page runs a script from a CDN, so it isn't served next to the live website.
    docs_url=None if settings.vercel else "/api/docs",
    redoc_url=None,
    openapi_url="/api/openapi.json",
    description="Classrooms at the University of Maryland, College Park that are scheduled to be "
    "free. Independent student project, not affiliated with the university. A free interval means "
    "no class is listed; it does not mean the room is empty, unlocked or open to you.",
)
errors.install(app)
app.include_router(router)
app.add_middleware(GZipMiddleware, minimum_size=1000)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_methods=["GET", "POST", "PUT", "DELETE"],
    allow_headers=["X-Visitor-Id"],
)


SECURITY_HEADERS = {
    "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'",
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
}


@app.middleware("http")
async def guard_and_log(request: Request, call_next):
    started = time.perf_counter()
    # PostgreSQL can't store a null character, so no valid request has one.
    if b"%00" in request.scope["query_string"] or "\0" in request.scope["path"]:
        response = errors.respond(422, "invalid_request", "Some parameters are not valid.")
    else:
        response = await call_next(request)
    if request.url.path != app.docs_url:
        response.headers.update(SECURITY_HEADERS)
    # The query string is left out because it can hold a location.
    log.info(
        "method=%s path=%r status=%d ms=%.1f",
        request.method,
        request.url.path,
        response.status_code,
        (time.perf_counter() - started) * 1000,
    )
    return response


@app.get("/api/health")
def health(
    session: SessionDep, settings: SettingsDep, authorization: Annotated[str, Header()] = ""
) -> dict[str, str]:
    """Whether the API runs. See /api/v1/metadata for data freshness.

    Only the site owner's secret also checks the database, so visitors can't keep it awake.
    """
    if not push.authorized(authorization, settings.cron_secret):
        return {"status": "ok"}
    session.execute(text("SELECT 1"))
    return {"status": "ok", "database": "ok"}
