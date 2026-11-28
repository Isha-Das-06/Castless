"""/api/scans"""
from __future__ import annotations

import json

import numpy as np
from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import Response

from castless.core import types as T
from castless.core.scanio import read_json, write_json
from castless.core.wire import pack_cmesh


def router(state) -> APIRouter:
    r = APIRouter(prefix="/api")

    def folder_or_404(scan_id: str):
        try:
            return state.scan_folder(scan_id)
        except KeyError:
            raise HTTPException(404, "no such scan")

    @r.post("/scans/{scan_id}/stop")
    def stop(scan_id: str):
        folder_or_404(scan_id)
        state.stop_scan()
        return {"ok": True}

    @r.get("/scans/{scan_id}")
    def summary(scan_id: str):
        folder = folder_or_404(scan_id)
        meta = read_json(folder / "meta.json")
        d = folder / "derived"
        lm = read_json(d / "landmarks.json") if (d / "landmarks.json").exists() else None
        entry = state.scans.get(scan_id)
        return {"meta": meta, "landmarks": lm, "state": entry.state if entry else ("ready" if lm else "unknown"),
                "coverage": entry.coverage if entry else None, "warnings": entry.warnings if entry else [],
                "design_id": state.last_design.get(scan_id)}

    @r.get("/scans/{scan_id}/skin.cmesh")
    def skin(scan_id: str, attrs: str = Query("coverage")):
        folder = folder_or_404(scan_id)
        try:
            ctx = state.context(scan_id)
        except Exception as e:  # noqa: BLE001
            raise HTTPException(409, f"scan not processed: {e}")
        V, F = np.asarray(ctx.skin_arm.vertices), np.asarray(ctx.skin_arm.faces)
        out = {}
        wanted = {a for a in attrs.split(",") if a}
        if "coverage" in wanted:
            p = folder / "derived/coverage.npy"
            cov = np.load(p) if p.exists() else np.ones(len(V), np.float32)
            out["coverage"] = cov if len(cov) == len(V) else np.ones(len(V), np.float32)
        if "pressure" in wanted:
            from castless.geometry.relief import skin_pressure

            params = state.last_params.get(scan_id)
            out["pressure"] = skin_pressure(ctx, params, with_relief=True)  # comfort "after"
            out["pressure_before"] = skin_pressure(ctx, params, with_relief=False)
        return Response(pack_cmesh(V, F, out, kind="skin", id=scan_id), media_type="application/octet-stream")

    @r.put("/scans/{scan_id}/landmarks")
    def put_landmarks(scan_id: str, body: dict):
        """Manual override: any subset of landmark names -> [x, y, z] in this scan's ArmFrame (mm)."""
        folder = folder_or_404(scan_id)
        pts = body.get("pts_mm", body)
        clean = {}
        for k, v in pts.items():
            if k not in T.LANDMARK_NAMES or not isinstance(v, (list, tuple)) or len(v) != 3:
                raise HTTPException(422, f"bad landmark {k}")
            clean[k] = [float(c) for c in v]
        if not {"wrist", "thumb_cmc", "middle_mcp"} <= set(clean):
            raise HTTPException(422, "need at least wrist, thumb_cmc and middle_mcp")
        from castless.geometry.landmarks import manual_to_world
        from castless.pipeline import process_scan

        state.context(scan_id)  # the clicks are in this scan's current ArmFrame
        world = manual_to_world(folder, clean)
        try:
            ctx = process_scan(folder, manual=world)
        except Exception as e:  # noqa: BLE001
            raise HTTPException(422, f"could not apply landmarks: {e}")
        write_json(folder / "derived/landmarks_manual.json", {"world_mm": world, "arm_mm_at_entry": clean})
        state.contexts[scan_id] = ctx
        state.hub.send(T.LandmarksMsg(scan_id=scan_id, pts_mm=ctx.landmarks.pts_mm, forearm_axis=(0.0, 0.0, 1.0)))
        return ctx.landmarks.model_dump(mode="json")

    @r.patch("/scans/{scan_id}")
    def patch(scan_id: str, body: T.DisplayTimeBody):
        folder = folder_or_404(scan_id)
        meta = read_json(folder / "meta.json")
        meta["display_time"] = body.display_time
        write_json(folder / "meta.json", meta)
        return meta

    @r.post("/scans/{scan_id}/designs")
    def create_design(scan_id: str, body: T.CreateDesignBody):
        folder_or_404(scan_id)
        from castless.core.scanio import design_dir, new_id
        from castless.pipeline import finalize_design

        ctx = state.context(scan_id)
        did = new_id("d")
        sid = ctx.folder.parent.parent.name
        res, _ = finalize_design(ctx, body.params, design_dir(sid, did, state.root), did)
        state.last_design[scan_id] = did
        return {"design_id": did, "validation": res.validation.model_dump(mode="json", by_alias=True),
                "metrics": res.metrics.model_dump(mode="json")}

    _ = json
    return r
