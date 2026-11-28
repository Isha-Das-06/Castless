"""/api/sessions/{sid}/compare and /api/compare/{cid}"""
from __future__ import annotations

import json

import numpy as np
import trimesh
from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from castless.core import types as T
from castless.core.scanio import new_id, session_dir, write_json
from castless.core.wire import pack_cmesh


def run_compare(state, ref_id: str, new_id_: str) -> T.CompareResultMsg:
    """Register + measure scan ``new`` against ``ref``; persist heat and old-splint meshes."""
    from castless.geometry.measure import compare_skins, splint_clearance
    from castless.pipeline import preview_design

    from concurrent.futures import ThreadPoolExecutor

    a, b = state.context(ref_id), state.context(new_id_)
    params = state.last_params.get(ref_id, T.DesignParams())
    # the old splint (usually cached) builds alongside the registration: same results, less waiting
    with ThreadPoolExecutor(1) as ex:
        old_f = ex.submit(lambda: preview_design(a, params, "draft").mesh)
        r = compare_skins(a.skin_arm, a.table_y, a.lm, b.skin_arm, b.table_y, b.lm)
        old = old_f.result()
    sid = a.folder.parent.parent.name
    cid = new_id("c")
    folder = session_dir(sid, state.root) / "compares" / cid
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "heat.cmesh").write_bytes(pack_cmesh(r.V_new_in_ref, r.F_new, {"dist_mm": r.dist_mm}, kind="heat", id=cid))
    from castless.geometry.timeline import morph_deltas

    delta = morph_deltas(a.skin_arm, trimesh.Trimesh(r.V_new_in_ref, r.F_new, process=False))
    (folder / "morph.cmesh").write_bytes(pack_cmesh(a.skin_arm.vertices, a.skin_arm.faces, {"delta": delta},
                                                    kind="morph", id=cid))
    new_in_ref = trimesh.Trimesh(r.V_new_in_ref, r.F_new, process=False)
    clearance, pct = splint_clearance(old, a.skin_arm, new_in_ref, params.gap_mm, params.thickness_mm)
    (folder / "oldsplint_fit.cmesh").write_bytes(
        pack_cmesh(old.vertices, old.faces, {"clearance_mm": clearance}, kind="fit", id=cid))
    comp = T.Comparison(T_new_to_ref=r.T_new_to_ref.tolist(), icp_rmse_mm=round(r.rmse, 3), fitness=round(r.fitness, 3),
                        vol_ref_ml=round(r.vol_ref_ml, 1), vol_new_ml=round(r.vol_new_ml, 1),
                        delta_ml=round(r.vol_new_ml - r.vol_ref_ml, 1), mean_radial_mm=round(r.mean_radial_mm, 2),
                        median_radial_mm=round(r.median_radial_mm, 2), max_mm=round(r.max_mm, 2),
                        circ_profile=[(round(z, 1), round(c0, 1), round(c1, 1)) for z, c0, c1 in r.circ_profile],
                        interference_pct=round(pct, 1), align_warning=r.align_warning)
    write_json(folder / "comparison.json", {"cid": cid, "from": ref_id, "to": new_id_, **comp.model_dump(mode="json")})
    if r.align_warning:
        state.hub.send(T.ErrorMsg(code="E_ALIGN_POOR", message="Rescan alignment is uncertain; using landmarks only",
                                  recoverable=True, hint="Rescan with the same arm position"))
    return T.CompareResultMsg(cid=cid, **{"from": ref_id}, to=new_id_, heat_url=f"/api/compare/{cid}/heat.cmesh",
                              oldsplint_fit_url=f"/api/compare/{cid}/oldsplint_fit.cmesh", **comp.model_dump())


def router(state) -> APIRouter:
    r = APIRouter(prefix="/api")

    def compare_dir(cid: str):
        if not T.is_safe_id(cid):
            raise HTTPException(400, "bad id")
        hits = list(state.root.glob(f"*/compares/{cid}"))
        if not hits:
            raise HTTPException(404, "no such comparison")
        return hits[0]

    @r.post("/sessions/{sid}/compare")
    def compare(sid: str, body: T.CompareBody):
        try:
            state.scan_folder(body.ref)
            state.scan_folder(body.new)
        except KeyError:
            raise HTTPException(404, "no such scan")
        with state.heavy:
            msg = run_compare(state, body.ref, body.new)
        state.hub.send(msg)
        return T.dump(msg)

    @r.get("/sessions/{sid}/timeline")
    def timeline(sid: str):
        return T.dump(state.timeline_msg())

    @r.get("/sessions/{sid}/morph.cmesh")
    def morph(sid: str, to: str = ""):
        if not T.is_safe_id(sid):
            raise HTTPException(400, "bad id")
        comps = sorted((session_dir(sid, state.root) / "compares").glob("*/comparison.json"))
        for p in reversed(comps):
            d = json.loads(p.read_text())
            if not to or d["to"] == to:
                return FileResponse(p.parent / "morph.cmesh", media_type="application/octet-stream")
        raise HTTPException(404, "no comparison yet")

    @r.get("/compare/{cid}")
    def get(cid: str):
        return json.loads((compare_dir(cid) / "comparison.json").read_text())

    @r.get("/compare/{cid}/{name}.cmesh")
    def mesh(cid: str, name: str):
        if name not in ("heat", "oldsplint_fit", "morph"):
            raise HTTPException(404, "unknown mesh")
        f = compare_dir(cid) / f"{name}.cmesh"
        if not f.exists():
            raise HTTPException(404, "not generated")
        return FileResponse(f, media_type="application/octet-stream")

    _ = np
    return r
