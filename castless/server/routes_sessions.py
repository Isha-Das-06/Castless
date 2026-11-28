"""/api/sessions"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException

from castless.core import types as T
from castless.core.scanio import read_json, session_dir


def router(state) -> APIRouter:
    r = APIRouter(prefix="/api")

    @r.post("/sessions")
    def create(body: T.CreateSessionBody):
        return state.new_session(body.label, body.handedness).model_dump(mode="json")

    @r.get("/sessions/current")
    def current():
        return state.ensure_session().model_dump(mode="json")

    @r.get("/sessions/{sid}")
    def get(sid: str):
        if not T.is_safe_id(sid):
            raise HTTPException(400, "bad id")
        d = session_dir(sid, state.root)
        if not (d / "session.json").exists():
            raise HTTPException(404, "no such session")
        info = read_json(d / "session.json")
        scans = []
        for m in sorted(d.glob("scans/*/meta.json")):
            meta = read_json(m)
            scans.append({"id": meta["id"], "label": meta.get("label"), "source": meta["source"],
                          "display_time": meta.get("display_time") or meta["created_utc"],
                          "ready": (m.parent / "derived/landmarks.json").exists()})
        designs = sorted(p.name for p in d.glob("designs/*") if p.is_dir())
        return {**info, "scans": scans, "designs": designs}

    @r.post("/sessions/{sid}/use")
    def use(sid: str):
        if not T.is_safe_id(sid) or not (session_dir(sid, state.root) / "session.json").exists():
            raise HTTPException(404, "no such session")
        return state.use_session(sid).model_dump(mode="json")

    @r.post("/sessions/{sid}/scans/start")
    def start(sid: str, body: T.StartScanBody):
        sess = state.ensure_session()
        if sid != sess.id:
            raise HTTPException(409, "not the active session")
        try:
            scan_id = state.start_scan(body.label, body.source, body.replay_of, body.speed)
        except (RuntimeError, ValueError) as e:
            raise HTTPException(409, str(e))
        return {"scan_id": scan_id}

    @r.get("/recordings")
    def recordings():
        return {"recordings": state.recordings(), "mode": state.mode}

    return r
