from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from jarvis.presentation.api.v1.router import router as v1_router


def _resolve_nothing_ui_dir() -> Path | None:
    """Locate the Nothing Intelligence static PWA folder in local or Docker layouts."""
    candidates = [
        Path(__file__).resolve().parents[4] / "frontend" / "nothing-intelligence",
        Path("/app/frontend/nothing-intelligence"),
    ]
    for path in candidates:
        if path.is_dir() and (path / "index.html").is_file():
            return path
    return None


def create_app() -> FastAPI:
    app = FastAPI(
        title="Project JARVIS · Nothing Intelligence Backend",
        version="0.2.0",
        description="Clean Architecture API for Kairos voice sessions, Cloud-to-Mac Relay, and Nothing Intelligence.",
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def no_cache_pwa_shell(request, call_next):
        response = await call_next(request)
        if request.url.path in {"/", "/index.html", "/styles.css", "/app.js", "/manifest.json"}:
            response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
            response.headers["Pragma"] = "no-cache"
            response.headers["Expires"] = "0"
        return response

    app.include_router(v1_router)

    ui_dir = _resolve_nothing_ui_dir()
    if ui_dir is not None:
        app.mount("/", StaticFiles(directory=str(ui_dir), html=True), name="nothing-intelligence")

    return app


app = create_app()
