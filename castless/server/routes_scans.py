"""/api/scans"""
from __future__ import annotations

import json

import numpy as np
import zipfile
from pathlib import Path

from typing import Literal

from fastapi import APIRouter, HTTPException, Query, UploadFile
from fastapi.responses import Response

from castless.core import types as T
from castless.core.scanio import read_json, write_json
from castless.core.wire import pack_cmesh


MAX_UPLOAD = 2 * 1024 ** 3  # 2 GB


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

    parts_cache: dict[str, tuple[object, object]] = {}  # scan_id -> (context it was built from, ArmParts)

    def parts_of(scan_id: str):
        from castless.geometry.underside import arm_parts

        folder_or_404(scan_id)
        try:
            ctx = state.context(scan_id)
        except Exception as e:  # noqa: BLE001
            raise HTTPException(409, f"scan not processed: {e}")
        hit = parts_cache.get(scan_id)
        if hit is not None and hit[0] is ctx:
            return hit[1]
        p = arm_parts(ctx.skin_arm, ctx.table_y)
        if len(parts_cache) >= 8:
            parts_cache.pop(next(iter(parts_cache)))
        parts_cache[scan_id] = (ctx, p)
        return p

    @r.get("/scans/{scan_id}/parts.cmesh")
    def parts(scan_id: str, part: Literal["top", "bottom", "total", "estimated"] = Query("total")):
        """The scanned skin plus the estimated underside, cut to the top, the bottom or the whole arm."""
        from castless.geometry.underside import select

        V, F, est = select(parts_of(scan_id), part)
        return Response(pack_cmesh(V, F, {"estimated": est}, kind="skin", id=f"{scan_id}_{part}"),
                        media_type="application/octet-stream")

    @r.get("/scans/{scan_id}/video")
    def video(scan_id: str, max_frames: int = Query(240, ge=10, le=600), raw: bool = Query(False)):
        """The recording's colour frames with each frame's camera pose in ArmFrame (mm), so the
        splint can be drawn onto the real video. Camera axes are ARKit's: x right, y up, z back.
        ``raw``: the recording as uploaded, before any scan (poses stay in the world frame)."""
        from castless.core.scanio import ScanReader, frames_root

        folder = folder_or_404(scan_id)
        ctx = None
        if not raw:
            try:
                ctx = state.context(scan_id)
            except Exception as e:  # noqa: BLE001
                raise HTTPException(409, f"scan not processed: {e}")
        reader = ScanReader(folder)
        rgb_dir = frames_root(folder) / "frames/rgb"
        have = [i for i in range(len(reader)) if (rgb_dir / f"{i:06d}.jpg").exists()]
        if not have:
            raise HTTPException(404, "this recording has no colour video")
        step = max(1, int(np.ceil(len(have) / max_frames)))
        pick = have[::step]
        T_arm_world = np.eye(4) if ctx is None else np.linalg.inv(np.asarray(ctx.T_world_arm, float))  # world mm -> arm mm
        frames = []
        for i in pick:
            T = np.array(reader.T_wc[i], float)
            T[:3, 3] *= 1000.0  # metres -> mm
            frames.append({"i": int(i), "T": (T_arm_world @ T).reshape(-1).round(5).tolist()})
        # a smooth loop: the frames are already thinned to <= max_frames, play them at 15 fps
        return {"wh": list(reader.meta.rgb_wh), "K": np.asarray(reader.meta.K_rgb).tolist(),
                "fps": 15.0, "frames": frames}

    @r.get("/scans/{scan_id}/rgb/{i}.jpg")
    def rgb_frame(scan_id: str, i: int):
        from fastapi.responses import FileResponse

        from castless.core.scanio import frames_root

        if i < 0 or i > 100_000:
            raise HTTPException(404, "no such frame")
        p = frames_root(folder_or_404(scan_id)) / f"frames/rgb/{i:06d}.jpg"
        if not p.exists():
            raise HTTPException(404, "no such frame")
        return FileResponse(p, media_type="image/jpeg", headers={"Cache-Control": "max-age=3600"})

    @r.get("/scans/{scan_id}/quality")
    def quality(scan_id: str):
        """Plain scan-quality checks, each with a fix (sides covered, length, distance, hand, thumb)."""
        from castless.geometry.quality import scan_quality

        folder_or_404(scan_id)
        try:
            ctx = state.context(scan_id)
        except Exception as e:  # noqa: BLE001
            raise HTTPException(409, f"scan not processed: {e}")
        return {"checks": scan_quality(ctx)}

    @r.get("/scans/{scan_id}/underside")
    def underside(scan_id: str):
        p = parts_of(scan_id)
        return {"estimated_pct": p.estimated_pct, "estimated_area_cm2": p.estimated_area_cm2,
                "scanned": p.estimated_pct < 15.0}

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

    @r.get("/scans/{scan_id}/marker_strokes.json")
    def marker_strokes(scan_id: str):
        from fastapi.responses import FileResponse

        p = folder_or_404(scan_id) / "derived/marker_strokes.json"
        if not p.exists():
            raise HTTPException(404, "no marker strokes")
        return FileResponse(p, media_type="application/json")

    @r.post("/sessions/{sid}/scans/import")
    async def import_scan(sid: str, file: UploadFile, label: str = "A", as_recording: bool = False):
        """Import a Record3D .r3d export as a new scan, then process it like a live one.

        ``as_recording`` (the phone upload page): keep it as a recording instead. A first scan (A)
        becomes the one "Start scan" replays; a rescan (B) is picked up by the next rescan."""
        import tempfile

        from castless.capture.sources.r3d_import import import_r3d
        from castless.core.scanio import new_id, scan_dir

        sess = state.ensure_session()
        if sid != sess.id:
            raise HTTPException(409, "not the active session")
        if label not in ("A", "B"):
            raise HTTPException(422, "label must be A or B")
        fname = (file.filename or "").lower()
        if not fname.endswith((".r3d", ".zip")):
            raise HTTPException(415, "send a Record3D .r3d or a Stray Scanner .zip export")
        scan_id = new_id("scan")
        folder = scan_dir(sid, scan_id, state.root)
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td) / ("upload.zip" if fname.endswith(".zip") else "upload.r3d")
            size = 0
            with open(tmp, "wb") as fh:
                while chunk := await file.read(1 << 20):
                    size += len(chunk)
                    if size > MAX_UPLOAD:
                        raise HTTPException(413, "file too large")
                    fh.write(chunk)
            from starlette.concurrency import run_in_threadpool

            def guarded():
                with state.heavy:
                    if fname.endswith(".zip"):
                        from castless.capture.sources.stray_import import import_stray

                        import_stray(tmp, folder, scan_id, label)
                    else:
                        import_r3d(tmp, folder, scan_id, label)

            try:
                await run_in_threadpool(guarded)
            except Exception as e:  # noqa: BLE001  (anything malformed: remove the half-written scan)
                import shutil

                shutil.rmtree(folder, ignore_errors=True)
                raise HTTPException(422, f"could not read the export: {type(e).__name__}: {e}"[:300])
        if as_recording:
            name = f"{sid}/{scan_id}"
            if label == "A":
                state.recording = name
            state.hub.send(state.hello())
            return {"scan_id": scan_id, "recording": name}

        from castless.server.live import ScanEntry

        entry = ScanEntry(scan_id, folder, label, state="processing")
        state.scans[scan_id] = entry

        def run():
            from castless.capture.fusion import fuse_source
            from castless.capture.sources.replay import ReplaySource

            fusion = fuse_source(ReplaySource(folder, speed=0, load_rgb=False))
            state.finish_scan(entry, fusion)

        state.jobs.submit(run, on_error=lambda err: state.job_error(entry, err))
        return {"scan_id": scan_id}

    @r.post("/stamp/calibrate")
    def calibrate(body: dict):
        """Three taps on one known point (a landmark name, or ``target_mm`` in ArmFrame) -> tap offset."""
        from castless.capture.stamp import calibrate as fit
        from castless.core import xform

        ref = state.reference_scan()
        if ref is None:
            raise HTTPException(409, "scan first")
        taps = state.recent_taps[-3:]
        if len(taps) < 3:
            raise HTTPException(409, f"need 3 taps, have {len(taps)}")
        ctx = state.context(ref)
        if "landmark" in body:
            if body["landmark"] not in T.LANDMARK_NAMES:
                raise HTTPException(422, "unknown landmark")
            target = np.array(getattr(ctx.landmarks.pts_mm, body["landmark"]), float)
        else:
            target = np.array(body.get("target_mm", []), float)
            if target.shape != (3,):
                raise HTTPException(422, "target_mm must be [x, y, z]")
        target_w = xform.apply(ctx.T_world_arm, target[None])[0] / 1000.0
        o, rms = fit(taps, target_w)
        state.stamp_offset = o
        return {"offset_cam_m": o.tolist(), "rms_mm": round(rms * 1000, 2)}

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
        with state.heavy:  # one heavy REST job at a time
            res, _ = finalize_design(ctx, body.params, design_dir(sid, did, state.root), did)
        state.last_design[scan_id] = did
        return {"design_id": did, "validation": res.validation.model_dump(mode="json", by_alias=True),
                "metrics": res.metrics.model_dump(mode="json")}

    _ = json
    return r
