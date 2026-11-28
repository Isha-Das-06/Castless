"""/api/designs and /api/previews"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, Response

from castless.core import types as T
from castless.core.scanio import read_json

MEDIA = {
    "cmesh": "application/octet-stream",
    "glb": "model/gltf-binary",
    "stl": "model/stl",
    "3mf": "model/3mf",
    "pdf": "application/pdf",
    "dxf": "image/vnd.dxf",
    "svg": "image/svg+xml",
    "json": "application/json",
}
ALLOWED = {("shell", e) for e in ("cmesh", "glb", "stl", "3mf")} | {("pattern", e) for e in ("pdf", "dxf", "svg", "json")}


def router(state) -> APIRouter:
    r = APIRouter(prefix="/api")

    def folder_or_404(did: str):
        try:
            return state.design_folder(did)
        except KeyError:
            raise HTTPException(404, "no such design")

    @r.get("/previews/{key}.cmesh")
    def preview(key: str):
        if not T.is_safe_id(key):
            raise HTTPException(400, "bad key")
        data = state.previews.get(key)
        if data is None:
            raise HTTPException(404, "preview expired")
        return Response(data, media_type=MEDIA["cmesh"])

    @r.get("/designs/{did}")
    def get(did: str):
        f = folder_or_404(did)
        out = {"id": did}
        for name in ("params", "validation", "metrics", "source"):
            p = f / f"{name}.json"
            out[name] = read_json(p) if p.exists() else None
        out["files"] = sorted(p.name for p in f.iterdir() if p.is_file())
        return out

    @r.get("/designs/{did}/print_estimate")
    def estimate(did: str):
        import trimesh

        from castless.geometry.export import print_estimate

        f = folder_or_404(did)
        if not (f / "shell.stl").exists():
            raise HTTPException(404, "no shell")
        return print_estimate(trimesh.load(f / "shell.stl")).model_dump(mode="json")

    @r.get("/designs/{did}/{name}.{ext}")
    def file(did: str, name: str, ext: str):
        if (name, ext) not in ALLOWED:
            raise HTTPException(404, "unknown file")
        f = folder_or_404(did) / f"{name}.{ext}"
        if not f.exists():
            raise HTTPException(404, "not generated")
        return FileResponse(f, media_type=MEDIA[ext], filename=f"castless_{did}_{name}.{ext}")

    return r
