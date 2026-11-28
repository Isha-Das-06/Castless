"""FastAPI entry point: one origin serves the built frontend, /api, /ws and /ar (decision 1.7).

    python -m castless.server.app --stub      # canned events only
    python -m castless.server.app             # live pipeline
"""
from __future__ import annotations

import argparse

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from castless import config


def create_app(stub: bool = False) -> FastAPI:
    app = FastAPI(title="Castless", version="0.1.0")

    @app.get("/api/health")
    def health():
        return JSONResponse({"ok": True, "mode": "stub" if stub else "live", "v": config.WIRE_VERSION})

    if stub:
        from castless.server.stub import build_router

        app.include_router(build_router())
    else:
        try:
            from castless.server.live import build_live_router  # added in slice 4
        except ModuleNotFoundError as e:
            if e.name != "castless.server.live":
                raise
            from castless.server.stub import build_router as build_live_router
        app.include_router(build_live_router())

    if config.FRONTEND_DIST.exists():
        app.mount("/", StaticFiles(directory=config.FRONTEND_DIST, html=True), name="frontend")
    return app


def main() -> None:
    import uvicorn

    ap = argparse.ArgumentParser()
    ap.add_argument("--stub", action="store_true")
    ap.add_argument("--host", default=config.HOST)
    ap.add_argument("--port", type=int, default=config.PORT)
    a = ap.parse_args()
    uvicorn.run(create_app(stub=a.stub), host=a.host, port=a.port)


if __name__ == "__main__":
    main()
