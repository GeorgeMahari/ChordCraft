"""FastAPI application factory."""

from __future__ import annotations

import logging
import threading
from contextlib import asynccontextmanager
from collections.abc import AsyncIterator

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api.routes import arrangements, audio, auth, chords, community, songs, system, worker
from app.audio import queue
from app.core.config import PROJECT_ROOT, get_settings, load_branding
from app.core.errors import register_error_handlers
from app.core.origin import OriginGuardMiddleware
from app.core.security import BodySizeLimitMiddleware, CSRFMiddleware
from app.db.session import session_factory

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
FRONTEND_DIST = PROJECT_ROOT / "frontend" / "dist"


UPKEEP_SECONDS = 30
logger = logging.getLogger("chordcraft")


def _upkeep(stop: threading.Event) -> None:
    """Requeue jobs of vanished workers, expire old ones, drop expired sessions (audio/queue.py)."""
    while not stop.wait(UPKEEP_SECONDS):
        try:
            with session_factory()() as db:
                queue.reap(db)
        except Exception:  # the database may be briefly unreachable; try again next time
            logger.exception("Queue upkeep failed")


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    get_settings().ensure_dirs()
    # The analysis queue survives restarts: nothing is reset here.
    stop = threading.Event()
    thread = threading.Thread(target=_upkeep, args=(stop,), name="queue-upkeep", daemon=True)
    thread.start()
    yield
    stop.set()


class NoStoreApiMiddleware:
    """API answers are personal (sessions, drafts): no browser or proxy may cache them."""

    def __init__(self, app):  # type: ignore[no-untyped-def]
        self.app = app

    async def __call__(self, scope, receive, send):  # type: ignore[no-untyped-def]
        if scope["type"] != "http" or not scope["path"].startswith("/api/"):
            await self.app(scope, receive, send)
            return

        async def send_no_store(message):  # type: ignore[no-untyped-def]
            if message["type"] == "http.response.start":
                headers = [(k, v) for k, v in message.get("headers", []) if k.lower() != b"cache-control"]
                message = {**message, "headers": [*headers, (b"cache-control", b"no-store")]}
            await send(message)

        await self.app(scope, receive, send_no_store)


def create_app(*, run_lifespan: bool = True) -> FastAPI:
    settings = get_settings()
    if settings.is_production and not settings.origin_secret:
        raise RuntimeError("CHORDCRAFT_ORIGIN_SECRET is required in production (see docs/DEPLOYMENT.md).")
    branding = load_branding()
    app = FastAPI(
        title=f"{branding['name']} API",
        version=system.APP_VERSION,
        description=branding.get("description", ""),
        lifespan=lifespan if run_lifespan else None,
        # The interactive API documentation is for development only.
        docs_url=None if settings.is_production else "/api/docs",
        redoc_url=None,
        openapi_url=None if settings.is_production else "/api/openapi.json",
    )
    register_error_handlers(app)
    app.add_middleware(CSRFMiddleware)
    app.add_middleware(BodySizeLimitMiddleware)
    if settings.cors_origin_list:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origin_list,
            allow_credentials=True,
            allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
            allow_headers=["Content-Type", "X-CSRF-Token"],
        )
    app.add_middleware(NoStoreApiMiddleware)
    # Added last, so it runs first: unknown callers are turned away before anything else.
    app.add_middleware(OriginGuardMiddleware, secret=settings.origin_secret)
    for module in (auth, songs, arrangements, chords, community, audio, system, worker):
        app.include_router(module.router)

    @app.get("/api/health", tags=["system"])
    def health() -> dict[str, str]:
        return {"status": "ok"}

    # Serve the built frontend (single-process mode, also suitable for a desktop wrapper).
    if FRONTEND_DIST.is_dir():
        app.mount("/assets", StaticFiles(directory=FRONTEND_DIST / "assets"), name="assets")

        @app.get("/{full_path:path}", include_in_schema=False)
        def spa(full_path: str) -> FileResponse:
            if full_path.startswith("api/"):
                raise StarletteHTTPException(404, "Endpoint inexistent.")
            candidate = (FRONTEND_DIST / full_path).resolve()
            if full_path and FRONTEND_DIST.resolve() in candidate.parents and candidate.is_file():
                return FileResponse(candidate)
            return FileResponse(FRONTEND_DIST / "index.html")

    return app


app = create_app()
