"""FastAPI application factory."""

from __future__ import annotations

import logging
import random
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response
from psycopg.errors import DeadlockDetected
from sqlalchemy.exc import DataError, OperationalError
from sqlalchemy.orm.exc import StaleDataError

from .api import auth, channels, me, people, social, system, telegram
from .clock import Clock, SystemClock
from .config import get_settings
from .errors import AppError
from .web import invite_pages

log = logging.getLogger(__name__)

UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
# Authenticated by bearer token / webhook secret instead of cookies.
ORIGIN_EXEMPT = ("/tasks/", "/telegram/")
BACKEND_PREFIXES = ("/api/", "/i/", "/tasks/", "/telegram/")

SPA_CSP = (
    "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
    "script-src 'self'; connect-src 'self'; manifest-src 'self'; worker-src 'self'; "
    "frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
)


def create_app(clock: Clock | None = None, rng: random.Random | None = None) -> FastAPI:
    settings = get_settings()
    settings.validate_for_production()
    app = FastAPI(
        title="StayClose API",
        version="0.1.0",
        docs_url=None if settings.is_production else "/api/docs",
        redoc_url=None,
        openapi_url=None if settings.is_production else "/api/openapi.json",
    )
    app.state.clock = clock or SystemClock()
    app.state.rng = rng or random.SystemRandom()

    @app.middleware("http")
    async def origin_check(request: Request, call_next):
        """CSRF defence for cookie-authenticated requests: unsafe methods must come from our
        own origin. Works for fetch() and for the invite page's plain HTML forms alike."""
        path = request.url.path
        if request.method in UNSAFE_METHODS and not path.startswith(ORIGIN_EXEMPT):
            origin = request.headers.get("origin")
            if origin is None:
                referer = request.headers.get("referer", "")
                origin = "/".join(referer.split("/")[:3]) if referer else None
            if origin != settings.app_origin:
                return JSONResponse(
                    {"error": {"code": "bad_origin", "message": "Cross-site request blocked."}},
                    status_code=403,
                )
        return await call_next(request)

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response: Response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "same-origin")
        response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        if request.url.path.startswith("/api/"):
            response.headers.setdefault("Cache-Control", "no-store")
        if settings.secure_cookies:
            response.headers.setdefault("Strict-Transport-Security", "max-age=31536000")
        return response

    @app.exception_handler(AppError)
    async def app_error(_: Request, exc: AppError) -> JSONResponse:
        return JSONResponse({"error": {"code": exc.code, "message": exc.message}},
                            status_code=exc.status)

    @app.exception_handler(RequestValidationError)
    async def validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
        first = exc.errors()[0] if exc.errors() else {}
        field = ".".join(str(p) for p in first.get("loc", [])[1:]) or "request"
        return JSONResponse(
            {"error": {"code": "invalid", "message": f"Check {field}: {first.get('msg', 'invalid')}"}},
            status_code=422,
        )

    @app.exception_handler(DataError)
    async def data_error(_: Request, exc: DataError) -> JSONResponse:
        """Something PostgreSQL can't store, such as a NUL character in a text field."""
        log.warning("rejected by the database: %s", type(exc.orig).__name__)  # never the values
        return JSONResponse(
            {"error": {"code": "invalid", "message": "Something in there can't be saved."}},
            status_code=422,
        )

    @app.exception_handler(StaleDataError)
    @app.exception_handler(OperationalError)
    async def clash(_: Request, exc: StaleDataError | OperationalError) -> JSONResponse:
        """Another request removed or locked what this one was changing."""
        if isinstance(exc, OperationalError) and not isinstance(exc.orig, DeadlockDetected):
            raise exc
        log.warning("two requests clashed: %s", type(exc).__name__)
        return JSONResponse(
            {"error": {"code": "clash", "message": "That just changed somewhere else. Please try again."}},
            status_code=409,
        )

    for router in (auth.router, me.router, people.router, social.router, channels.router,
                   system.router, telegram.router, invite_pages.router):
        app.include_router(router)

    # HEAD too: many uptime monitors and load balancers probe with it.
    @app.api_route("/healthz", methods=["GET", "HEAD"], include_in_schema=False)
    def healthz() -> dict:
        return {"ok": True}

    if settings.frontend_dist:
        _mount_spa(app, Path(settings.frontend_dist))
    return app


def _mount_spa(app: FastAPI, dist: Path) -> None:
    """Serve the built PWA (single origin: cookies, push and passkeys all just work)."""
    root = dist.resolve()
    index = root / "index.html"
    if not index.exists():
        log.warning("frontend_dist %s has no index.html; not serving the SPA", dist)
        return

    @app.api_route("/{path:path}", methods=["GET", "HEAD"], include_in_schema=False)
    def spa(path: str) -> Response:
        if ("/" + path).startswith(BACKEND_PREFIXES):
            return JSONResponse({"error": {"code": "not_found", "message": "Not found."}}, 404)
        try:
            candidate = (root / path).resolve()
            found = candidate.is_file() and candidate.is_relative_to(root) and candidate != index
        except (OSError, ValueError):  # a name no file can have: too long, or with a NUL in it
            found = False
        if found:
            headers = {}
            if path.startswith("assets/"):
                headers["Cache-Control"] = "public, max-age=31536000, immutable"
            elif path.startswith("fonts/"):  # stable names, shared with the invite page
                headers["Cache-Control"] = "public, max-age=2592000"
            elif path in ("sw.js", "manifest.webmanifest"):
                headers["Cache-Control"] = "no-cache"
            return FileResponse(candidate, headers=headers)
        if path.startswith(("assets/", "fonts/")):
            # From another version of the app. Answering with the page would get it cached as a script.
            return Response(status_code=404)
        return FileResponse(index, headers={"Content-Security-Policy": SPA_CSP,
                                            "Cache-Control": "no-cache"})


app = create_app()
