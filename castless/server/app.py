"""FastAPI entry point: one origin serves the built frontend, /api, /ws and /ar (decision 1.7).

    python -m castless.server.app --stub      # canned events only
    python -m castless.server.app             # live pipeline
"""
from __future__ import annotations

import argparse
import logging
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from castless import config


def create_app(stub: bool = False, data_root: Path | None = None, mode: str = "replay") -> FastAPI:
    app = FastAPI(title="Castless", version="0.1.0")

    @app.get("/api/health")
    def health():
        return JSONResponse({"ok": True, "mode": "stub" if stub else "live", "v": config.WIRE_VERSION})

    if stub:
        from castless.server.stub import build_router

        app.include_router(build_router())
    else:
        from castless.server.live import State, build_live_router

        state = State(data_root, mode=mode)
        if data_root is None:  # the real server (tests pass their own folder): pick up where it stopped
            try:
                state.restore_last_session()
            except Exception:  # noqa: BLE001  (a bad old session must never stop the server)
                logging.getLogger(__name__).exception("could not restore the last session")
        app.state.castless = state
        app.include_router(build_live_router(state))

    @app.get("/upload")
    def upload_page():
        """Phone page: send a Record3D .r3d over Wi-Fi; it becomes the recording Start scan replays."""
        from fastapi.responses import HTMLResponse

        from castless.server.upload_page import PAGE

        return HTMLResponse(PAGE)

    @app.get("/ar/{did}")
    def ar_page(did: str):
        """Phone AR page (model-viewer). Served from the built frontend; the page reads the id from the path."""
        from fastapi import HTTPException
        from fastapi.responses import FileResponse

        from castless.core.types import is_safe_id

        if not is_safe_id(did):
            raise HTTPException(400, "bad id")
        page = config.FRONTEND_DIST / "ar.html"
        if not page.exists():
            raise HTTPException(503, "frontend not built: cd frontend && npm run build")
        return FileResponse(page, media_type="text/html")

    if config.FRONTEND_DIST.exists():
        landing = config.REPO_ROOT / "landing"
        if landing.is_dir():  # the landing page, with a way into the workstation
            app.mount("/landing", StaticFiles(directory=landing, html=True), name="landing")
        app.mount("/", StaticFiles(directory=config.FRONTEND_DIST, html=True), name="frontend")
    return app


def main() -> None:
    import uvicorn

    ap = argparse.ArgumentParser()
    ap.add_argument("--stub", action="store_true")
    ap.add_argument("--host", default=config.HOST)
    ap.add_argument("--port", type=int, default=config.PORT)
    ap.add_argument("--live", action="store_true", help="capture from Record3D instead of replaying recordings")
    a = ap.parse_args()
    config.BOUND_HOST, config.PORT = a.host, a.port
    uvicorn.run(create_app(stub=a.stub, mode="live" if a.live else "replay"), host=a.host, port=a.port)


if __name__ == "__main__":
    main()
