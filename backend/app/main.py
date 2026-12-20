"""FastAPI application factory."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from collections.abc import AsyncIterator

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api.routes import arrangements, audio, auth, chords, community, songs, system
from app.audio import jobs
from app.core.config import PROJECT_ROOT, get_settings, load_branding
from app.core.errors import register_error_handlers
from app.core.security import BodySizeLimitMiddleware, CSRFMiddleware

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
FRONTEND_DIST = PROJECT_ROOT / "frontend" / "dist"


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    settings.ensure_dirs()
    # Only disposable temporary audio is removed at startup — never user data.
    jobs.cleanup_stale(settings.tmp_dir)
    yield
    jobs.shutdown()


def create_app(*, run_lifespan: bool = True) -> FastAPI:
    settings = get_settings()
    branding = load_branding()
    app = FastAPI(
        title=f"{branding['name']} API",
        version=system.APP_VERSION,
        description=branding.get("description", ""),
        lifespan=lifespan if run_lifespan else None,
        docs_url="/api/docs",
        redoc_url=None,
        openapi_url="/api/openapi.json",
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
    for module in (auth, songs, arrangements, chords, community, audio, system):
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
