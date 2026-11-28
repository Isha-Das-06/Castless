"""Canned events and meshes so the frontend can work before the real pipeline exists.

Every message here is built from the pydantic models in ``core/types.py``; the contract
test validates the whole set. Meshes come from the synthetic arm, in ArmFrame mm.
"""
from __future__ import annotations

import asyncio
import functools
import json
import sys
from pathlib import Path

import numpy as np
from fastapi import APIRouter, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import Response
from pydantic import ValidationError

from castless.core import types as T
from castless.core.wire import FLAG_FINAL, mesh_to_glb, pack_cmesh, pack_point_frame

_REPO = Path(__file__).resolve().parents[2]
if str(_REPO) not in sys.path:
    sys.path.insert(0, str(_REPO))

STUB_SID = "stub"
STUB_SCAN = "scanA"
STUB_SCAN_B = "scanB"
STUB_DESIGN = "d_stub"


# ------------------------------------------------------------------ meshes


def _shell_sector(arc_deg=200.0, gap=1.0, thick=2.4, z0=-95.0, z1=150.0, sleeve=0.0):
    """Placeholder shell: a closed sector of the offset forearm/hand loft."""
    from tests.fixtures.synthetic_arm import ab, centre_y

    z = np.arange(z0, z1 + 1e-9, 2.5)
    half = np.radians(arc_deg) / 2
    th = np.linspace(-half, half, 96)  # theta measured from dorsal (+y), +x radial

    def surf(off):
        a, b = ab(z)
        cy = centre_y(z)
        # parametric angle phi with x = a sin(phi), y = b cos(phi) so phi = 0 is dorsal
        phi = th[None, :]
        x = a[:, None] * np.sin(phi)
        y = b[:, None] * np.cos(phi)
        nx, ny = b[:, None] * np.sin(phi), a[:, None] * np.cos(phi)
        nn = np.hypot(nx, ny)
        o = off + sleeve
        return np.stack([x + o * nx / nn, y + o * ny / nn + cy[:, None], np.broadcast_to(z[:, None], x.shape)], -1)

    return grid_solid(surf(gap), surf(gap + thick))


def grid_solid(inner: np.ndarray, outer: np.ndarray):
    """Close two (nz, nt, 3) grids into a watertight solid (inner/outer + 4 rims)."""
    nz, nt, _ = inner.shape
    V = np.vstack([inner.reshape(-1, 3), outer.reshape(-1, 3)])
    off = nz * nt
    idx = np.arange(off).reshape(nz, nt)
    F = []

    def quads(a, b, c, d, flip):
        t1 = np.stack([a, b, c], -1).reshape(-1, 3)
        t2 = np.stack([a, c, d], -1).reshape(-1, 3)
        f = np.vstack([t1, t2])
        return f[:, ::-1] if flip else f

    a, b, c, d = idx[:-1, :-1], idx[1:, :-1], idx[1:, 1:], idx[:-1, 1:]
    F.append(quads(a, b, c, d, False))  # inner faces (point toward the skin)
    F.append(quads(a + off, b + off, c + off, d + off, True))
    # rims: z0, z1, theta0, theta1
    for line, flip in ((idx[0, :], False), (idx[-1, :], True), (idx[:, 0], True), (idx[:, -1], False)):
        a, d = line[:-1], line[1:]
        F.append(quads(a, a + off, d + off, d, flip))
    F = np.vstack(F)
    import trimesh

    m = trimesh.Trimesh(V, F, process=True)
    if m.volume < 0:
        m.invert()
    return np.asarray(m.vertices), np.asarray(m.faces)


@functools.lru_cache(maxsize=None)
def canned_meshes() -> dict[str, bytes]:
    from tests.fixtures.synthetic_arm import SyntheticArm

    out: dict[str, bytes] = {}
    skin = SyntheticArm().mesh()
    V = np.asarray(skin.vertices)
    cov = np.clip((V[:, 1] + 20) / 25.0, 0, 1)  # volar side (on the table) is not seen
    curv = np.exp(-((np.linalg.norm(V[:, :2] - [30, 0], axis=1) ** 2) + V[:, 2] ** 2) / 200.0)
    out["skin"] = pack_cmesh(V, skin.faces, {"coverage": cov, "pressure": curv}, kind="skin", id=STUB_SCAN)
    sleeve = SyntheticArm(sleeve_t=3.0).mesh()
    Vb = np.asarray(sleeve.vertices)
    dist = np.full(len(Vb), 3.0) + 0.1 * np.sin(Vb[:, 2] / 9.0)
    out["heat"] = pack_cmesh(Vb, sleeve.faces, {"dist_mm": dist}, kind="heat", id="c_stub")
    sV, sF = _shell_sector()
    gap = np.full(len(sV), 1.0)
    support = np.clip(1 - np.abs(sV[:, 2] - 40) / 120, 0, 1)
    out["shell"] = pack_cmesh(sV, sF, {"gap_mm": gap, "support": support}, kind="shell", id=STUB_DESIGN)
    fV, fF = _shell_sector(sleeve=0.0, gap=1.0)
    clearance = np.where(fV[:, 2] > 20, -1.5, 1.0)
    out["oldsplint_fit"] = pack_cmesh(fV, fF, {"clearance_mm": clearance}, kind="fit", id="c_stub")
    out["shell_glb"] = mesh_to_glb(sV, sF)
    return out


# ---------------------------------------------------------------- messages


def _validation(passed=True) -> T.ValidationReport:
    return T.ValidationReport(
        watertight=True, manifold=True, islands_removed=0, min_wall_mm=2.4, thin_area_pct=0.0,
        overhang_cm2=0.0, repaired=[], **{"pass": passed},
        checks=[T.Check(name="watertight", **{"pass": True}, value=1),
                T.Check(name="min_wall_mm", **{"pass": True}, value=2.4)],
    )


def canned_messages(base: str = "/api/stub") -> list[T.BaseModel]:
    from tests.fixtures.synthetic_arm import landmarks_arm

    lm = T.LandmarkPoints(**{k: tuple(v) for k, v in landmarks_arm().items()})
    return [
        T.HelloMsg(mode="replay", recordings=["synthetic"]),
        T.ScanStatusMsg(scan_id=STUB_SCAN, label="A", state="streaming", fps=10, frames=40),
        T.ScanCoverageMsg(scan_id=STUB_SCAN, pct=72.0,
                          regions=T.CoverageRegions(thumb=40, wrist=85, forearm=90),
                          prompt="Tilt the phone to see the thumb side", focus_region="thumb"),
        T.ScanStatusMsg(scan_id=STUB_SCAN, label="A", state="processing", fps=0, frames=72),
        T.PipelineStepMsg(job_id="j1", step="fuse", state="start"),
        T.PipelineStepMsg(job_id="j1", step="fuse", state="done", ms=820),
        T.ScanDoneMsg(scan_id=STUB_SCAN, skin_url=f"{base}/skin.cmesh", wrist_circ_mm=158.7),
        T.PipelineStepMsg(job_id="j1", step="landmarks", state="done", ms=310),
        T.LandmarksMsg(scan_id=STUB_SCAN, pts_mm=lm, forearm_axis=(0.0, 0.0, 1.0)),
        T.PipelineStepMsg(job_id="j1", step="shell", state="done", ms=640),
        T.PipelineStepMsg(job_id="j1", step="validate", state="done", ms=90),
        T.DesignReadyMsg(req_id=1, quality="final", design_id=STUB_DESIGN, mesh_url=f"{base}/shell.cmesh",
                         glb_url=f"{base}/shell.glb", stl_url=None, validation=_validation(),
                         metrics=T.DesignMetrics(volume_cm3=38.5, grams=47.7, vents=0, min_wall_mm=2.4)),
        T.CompareResultMsg(cid="c_stub", **{"from": STUB_SCAN}, to=STUB_SCAN_B,
                           T_new_to_ref=np.eye(4).tolist(), icp_rmse_mm=0.6, fitness=0.93,
                           vol_ref_ml=248.0, vol_new_ml=305.0, delta_ml=57.0, mean_radial_mm=3.0,
                           median_radial_mm=3.0, max_mm=3.4, circ_profile=[(20.0, 158.0, 176.9)],
                           interference_pct=61.0, heat_url=f"{base}/heat.cmesh",
                           oldsplint_fit_url=f"{base}/oldsplint_fit.cmesh"),
        T.TimelineMsg(points=[T.TimelinePoint(scan_id=STUB_SCAN, t="2026-11-28T10:00:00Z", vol_ml=248.0),
                              T.TimelinePoint(scan_id=STUB_SCAN_B, t="2026-11-29T10:00:00Z", vol_ml=305.0),
                              T.TimelinePoint(scan_id="sim3", t="2026-11-30T10:00:00Z", vol_ml=290.0,
                                              simulated=True)],
                      morph_url=None, trend=T.Trend(ml_per_day=-15.0, threshold_ml=30.0, refit_in_days=9.0)),
        T.StampEventMsg(sticker_id="st1", design="star", pos_mm=(10.0, 20.0, 60.0), normal=(0.0, 1.0, 0.0),
                        snap_dist_mm=4.2),
        T.StickersDetectedMsg(items=[T.DetectedSticker(design="green", pos_mm=(0.0, 21.0, 50.0),
                                                       normal=(0.0, 1.0, 0.0))]),
        T.OutputsReadyMsg(design_id=STUB_DESIGN, pattern_svg_url=f"{base}/pattern.svg", pdf_url=f"{base}/pattern.pdf",
                          dxf_url=f"{base}/pattern.dxf", distortion_p95_pct=1.4,
                          slicer=T.SlicerEstimate(print_min=96, grams=47.7, layers=120)),
        T.JobProgressMsg(job_id="j2", pct=55, label="final mesh"),
        T.ErrorMsg(code="E_LOW_COVERAGE", message="Thumb side not covered", recoverable=True,
                   hint="Sweep the phone over the thumb"),
    ]


def stub_point_frames(n: int = 5) -> list[bytes]:
    from tests.fixtures.synthetic_arm import SyntheticArm

    V = np.asarray(SyntheticArm().mesh().vertices)
    rng = np.random.default_rng(1)
    frames = []
    for k in range(1, n + 1):
        sel = rng.random(len(V)) < k / n
        obs = np.minimum(k, 255) * np.ones(sel.sum(), np.uint8)
        frames.append(pack_point_frame(0, k, V[sel], obs, flags=FLAG_FINAL if k == n else 0))
    return frames


# ------------------------------------------------------------------ router


def build_router() -> APIRouter:
    r = APIRouter()
    mesh_names = {"skin", "heat", "shell", "oldsplint_fit"}

    @r.get("/api/stub/messages")
    def messages():
        return [T.dump(m) for m in canned_messages()]

    @r.get("/api/stub/{name}.cmesh")
    def cmesh(name: str):
        if name not in mesh_names:
            raise HTTPException(404, "unknown mesh")
        return Response(canned_meshes()[name], media_type="application/octet-stream")

    @r.get("/api/stub/shell.glb")
    def glb():
        return Response(canned_meshes()["shell_glb"], media_type="model/gltf-binary")

    @r.websocket("/ws")
    async def ws(sock: WebSocket):
        await sock.accept()
        seq = 0
        msgs = canned_messages()

        async def send(m: T.BaseModel):
            nonlocal seq
            seq += 1
            await sock.send_text(json.dumps(T.dump(m.model_copy(update={"seq": seq, "sid": STUB_SID}))))

        def first(cls):
            return next(m for m in msgs if isinstance(m, cls))

        await send(first(T.HelloMsg))
        try:
            while True:
                msg = await sock.receive()
                if msg["type"] == "websocket.disconnect":
                    return
                raw = msg.get("text")
                if raw is None:
                    await send(T.ErrorMsg(code="E_BAD_REQUEST", message="binary frames are not accepted"))
                    continue
                try:
                    cmd = T.parse_client_message(raw)
                except ValidationError as e:
                    await send(T.ErrorMsg(code="E_BAD_REQUEST", message=str(e.errors()[:1]), recoverable=True))
                    continue
                if isinstance(cmd, T.ScanStartCmd):
                    await send(msgs[1])
                    for fr in stub_point_frames():
                        await sock.send_bytes(fr)
                        await asyncio.sleep(0.1)
                    await send(msgs[2])
                elif isinstance(cmd, T.ScanStopCmd):
                    for m in msgs[3:11]:
                        await send(m)
                        await asyncio.sleep(0.05)
                elif isinstance(cmd, T.DesignPreviewCmd):
                    await send(T.PipelineStepMsg(job_id=f"p{cmd.req_id}", step="shell", state="start"))
                    ready = first(T.DesignReadyMsg).model_copy(update={"req_id": cmd.req_id, "quality": cmd.quality})
                    await send(ready)
                elif isinstance(cmd, T.RescanStartCmd):
                    await send(first(T.CompareResultMsg))
                    await send(first(T.TimelineMsg))
                elif isinstance(cmd, T.StickerArmCmd):
                    await send(first(T.StampEventMsg).model_copy(update={"sticker_id": cmd.sticker_id,
                                                                         "design": cmd.design}))
                elif isinstance(cmd, T.OutputsRequestCmd):
                    await send(first(T.OutputsReadyMsg))
                elif isinstance(cmd, T.PingCmd):
                    pass
        except WebSocketDisconnect:
            return

    return r
