"""Slice 4: live server over the replay source. Every message validates against the contract."""
import json
import time

import numpy as np
import pytest
from fastapi.testclient import TestClient

from castless.core import types as T
from castless.core.wire import unpack_cmesh, unpack_point_frame


@pytest.fixture(scope="module")
def server(synth_bare, synth_sleeve, data_root, tmp_path_factory):
    from castless.server.app import create_app

    root = tmp_path_factory.mktemp("live")
    # make the synthetic recording visible as a recording of another session in this root
    import shutil

    shutil.copytree(synth_bare.parent.parent, root / "rec")  # holds bare (A) and sleeve (B) scans
    app = create_app(stub=False, data_root=root)
    with TestClient(app) as c:
        yield c, app.state.castless


_POOL = None


def _receive(ws, timeout):
    """ws.receive() with a timeout, so a message that never comes fails the test instead of hanging."""
    global _POOL
    import concurrent.futures as cf

    if _POOL is None:
        _POOL = cf.ThreadPoolExecutor(max_workers=1)
    try:
        return _POOL.submit(ws.receive).result(timeout=timeout)
    except cf.TimeoutError:
        raise AssertionError(f"no message within {timeout:.0f} s")


def recv_until(ws, pred, limit=4000, timeout=120.0):
    """Collect messages until ``pred(msg)``; returns (texts, binaries)."""
    texts, bins = [], []
    t0 = time.time()
    for _ in range(limit):
        m = _receive(ws, max(timeout - (time.time() - t0), 1.0))
        if m.get("text") is not None:
            d = json.loads(m["text"])
            T.parse_server_message(d)  # contract check on every message
            texts.append(d)
            if pred(d):
                return texts, bins
        elif m.get("bytes") is not None:
            bins.append(m["bytes"])
        if time.time() - t0 > timeout:
            break
    raise AssertionError(f"condition not met; last types: {[t['type'] for t in texts[-10:]]}")


def test_full_replay_scan_to_design(server):
    c, state = server
    assert "rec/bare" in state.recordings()
    with c.websocket_connect("/ws") as ws:
        hello = json.loads(ws.receive_text())
        assert hello["type"] == "hello" and hello["mode"] == "replay"
        ws.send_text(json.dumps({"v": 1, "type": "session.mode", "mode": "replay", "recording": "rec/bare"}))
        recv_until(ws, lambda d: d["type"] == "hello")
        state.speed = 0  # replay as fast as possible in the test
        ws.send_text(json.dumps({"v": 1, "type": "scan.start", "label": "A"}))
        texts, bins = recv_until(ws, lambda d: d["type"] == "design.ready")
        types = [t["type"] for t in texts]
        for needed in ("scan.status", "scan.coverage", "pipeline.step", "scan.done", "landmarks"):
            assert needed in types, needed
        states = [t["state"] for t in texts if t["type"] == "scan.status"]
        assert states[0] == "streaming" and "processing" in states and "ready" in states
        steps = {(t["step"], t["state"]) for t in texts if t["type"] == "pipeline.step"}
        assert {("fuse", "done"), ("landmarks", "done"), ("shell", "done"), ("validate", "done")} <= steps
        assert len(bins) >= 2
        pf = unpack_point_frame(bins[-1])
        assert pf.xyz_mm.shape[0] > 1000
        done = next(t for t in texts if t["type"] == "scan.done")
        assert done["wrist_circ_mm"] == pytest.approx(158.7, abs=6)
        ready = texts[-1]
        assert ready["validation"]["pass"] is True
        mesh = unpack_cmesh(c.get(ready["mesh_url"]).content)
        assert mesh.V.shape[0] > 10000 and "gap_mm" in mesh.attrs
        skin = unpack_cmesh(c.get(done["skin_url"] + "?attrs=coverage,pressure").content)
        assert {"coverage", "pressure"} <= set(skin.attrs)
        scan_id = done["scan_id"]

        # Scan step: top / bottom / whole arm, the hidden palm side estimated (arm flat on the table)
        bottom = unpack_cmesh(c.get(f"/api/scans/{scan_id}/parts.cmesh?part=bottom").content)
        top = unpack_cmesh(c.get(f"/api/scans/{scan_id}/parts.cmesh?part=top").content)
        assert bottom.attrs["estimated"].max() == 1 and top.attrs["estimated"].max() == 0
        # the recording with a camera pose per frame, for drawing the splint onto the video
        vid = c.get(f"/api/scans/{scan_id}/video").json()
        assert len(vid["frames"]) > 10 and len(vid["frames"][0]["T"]) == 16 and len(vid["K"]) == 3
        assert c.get(f"/api/scans/{scan_id}/rgb/{vid['frames'][0]['i']}.jpg").content[:2] == b"\xff\xd8"
        assert c.get(f"/api/scans/{scan_id}/rgb/99999.jpg").status_code == 404
        q = {ch["id"]: ch for ch in c.get(f"/api/scans/{scan_id}/quality").json()["checks"]}
        assert {"sides", "length"} <= set(q) and all(ch["tip"] for ch in q.values())
        under = c.get(f"/api/scans/{scan_id}/underside").json()
        assert under["estimated_pct"] > 15 and under["scanned"] is False
        assert c.get(f"/api/scans/{scan_id}/parts.cmesh?part=sideways").status_code == 422

        # slider drag: many drafts, latest wins; the last one is always answered
        for i in range(1, 8):
            p = T.DesignParams(thickness_mm=2.0 + 0.1 * i)
            ws.send_text(json.dumps(T.dump(T.DesignPreviewCmd(req_id=100 + i, scan_id=scan_id, params=p))))
        texts, _ = recv_until(ws, lambda d: d["type"] == "design.ready" and d["req_id"] == 107)
        answered = [t["req_id"] for t in texts if t["type"] == "design.ready"]
        assert answered[-1] == 107 and len(answered) < 7
        assert answered == sorted(answered)

        # release: final quality writes a design folder with downloads
        ws.send_text(json.dumps(T.dump(T.DesignPreviewCmd(req_id=200, scan_id=scan_id, quality="final",
                                                          params=T.DesignParams()))))
        texts, _ = recv_until(ws, lambda d: d["type"] == "design.ready" and d["req_id"] == 200, timeout=300)
        fin = texts[-1]
        assert fin["quality"] == "final" and fin["design_id"]
        did = fin["design_id"]
        r = c.get(f"/api/designs/{did}")
        assert r.status_code == 200 and r.json()["validation"]["pass"] is True
        assert c.get(fin["stl_url"]).status_code == 200
        assert c.get(fin["glb_url"]).content[:4] == b"glTF"
        assert c.get(f"/api/designs/{did}/print_estimate").json()["estimated"] is True

        # a reloaded page numbers its requests from 1 again: its drafts must still be answered
        ws.send_text(json.dumps(T.dump(T.DesignPreviewCmd(req_id=1, scan_id=scan_id,
                                                          params=T.DesignParams(thickness_mm=3.5)))))
        texts, _ = recv_until(ws, lambda d: d["type"] == "design.ready" and d["req_id"] == 1)
        assert texts[-1]["validation"]["median_wall_mm"] > 3.0

    # REST views of the same session
    sid = state.session.id
    s = c.get(f"/api/sessions/{sid}").json()
    assert s["scans"][0]["id"] == scan_id and s["scans"][0]["ready"] and did in s["designs"]
    summ = c.get(f"/api/scans/{scan_id}").json()
    assert summ["landmarks"]["source"] == "synthetic"
    # ws_log.jsonl replays the whole conversation, and every logged message validates
    log = (state.root / sid / "ws_log.jsonl").read_text().splitlines()
    entries = [json.loads(line) for line in log]
    msgs = [e["msg"] for e in entries if "msg" in e]
    bins = [e["bin"] for e in entries if "bin" in e]
    for m in msgs:
        T.parse_server_message(m)
    assert [m["seq"] for m in msgs] == sorted(m["seq"] for m in msgs)
    assert bins and (state.root / sid / bins[0]).exists()
    assert all(e["t"] >= 0 for e in entries)


def test_bad_inputs_are_rejected(server):
    c, _ = server
    assert c.get("/api/scans/..%2Fx").status_code in (404, 400)
    assert c.get("/api/scans/nope").status_code == 404
    assert c.get("/api/designs/nope/shell.stl").status_code == 404
    assert c.get("/api/designs/nope/secret.txt").status_code == 404
    assert c.get("/api/previews/nope.cmesh").status_code == 404
    with c.websocket_connect("/ws") as ws:
        json.loads(ws.receive_text())
        ws.send_text("{not json")
        texts, _ = recv_until(ws, lambda d: d["type"] == "error")
        ws.send_text(json.dumps({"v": 1, "type": "session.mode", "mode": "replay", "recording": "../../etc"}))
        texts, _ = recv_until(ws, lambda d: d["type"] == "error")
        assert texts[-1]["code"] == "E_BAD_REQUEST"
        ws.send_bytes(b"\x00\x01")
        recv_until(ws, lambda d: d["type"] == "error")


def test_manual_landmarks_endpoint(server):
    c, state = server
    scan_id = next(iter(state.scans))
    lm = c.get(f"/api/scans/{scan_id}").json()["landmarks"]["pts_mm"]
    body = {k: lm[k] for k in ("wrist", "thumb_cmc", "thumb_tip", "middle_mcp")}
    r = c.put(f"/api/scans/{scan_id}/landmarks", json=body)
    assert r.status_code == 200 and r.json()["source"] == "manual"
    assert c.put(f"/api/scans/{scan_id}/landmarks", json={"wrist": [0, 0, 0]}).status_code == 422
    assert c.put(f"/api/scans/{scan_id}/landmarks", json={"bogus": [0, 0, 0]}).status_code == 422


def test_latest_wins_worker_coalesces():
    from castless.server.jobs import LatestWinsWorker

    seen = []

    def slow(x):
        time.sleep(0.05)
        seen.append(x)

    w = LatestWinsWorker(slow)
    for i in range(20):
        w.submit(i)
    assert w.idle(5)
    assert seen[-1] == 19 and len(seen) < 20 and seen == sorted(seen)
    w.stop()


def test_reconnect_gets_a_state_snapshot(server):
    c, state = server
    with c.websocket_connect("/ws") as ws:
        hello = json.loads(ws.receive_text())
        assert hello["type"] == "hello"
        got = []
        want = {"scan.done", "landmarks", "design.ready"}
        for _ in range(20):
            d = json.loads(ws.receive_text())
            T.parse_server_message(d)
            got.append(d["type"])
            if want <= set(got):
                break
        assert want <= set(got)


def test_rescan_compares_and_regenerates(server):
    """Scan A (bare) then rescan (the sleeve recording is picked by its B label): compare + new splint."""
    c, state = server
    with c.websocket_connect("/ws") as ws:
        json.loads(ws.receive_text())
        ws.send_text(json.dumps({"v": 1, "type": "session.mode", "mode": "replay", "recording": "rec/bare"}))
        state.speed = 0
        if state.reference_scan() is None:
            ws.send_text(json.dumps({"v": 1, "type": "scan.start", "label": "A"}))
            recv_until(ws, lambda d: d["type"] == "design.ready" and d.get("quality") == "draft")
        ws.send_text(json.dumps({"v": 1, "type": "rescan.start"}))
        texts, _ = recv_until(ws, lambda d: d["type"] == "compare.result", timeout=300)
        comp = texts[-1]
        assert comp["median_radial_mm"] == pytest.approx(3.0, abs=0.3)
        assert comp["delta_ml"] == pytest.approx(57.0, rel=0.05)
        assert comp["interference_pct"] > 60 and not comp["align_warning"]
        heat = unpack_cmesh(c.get(comp["heat_url"]).content)
        assert "dist_mm" in heat.attrs and np.median(heat.attrs["dist_mm"]) == pytest.approx(3.0, abs=0.5)
        fit = unpack_cmesh(c.get(comp["oldsplint_fit_url"]).content)
        assert (fit.attrs["clearance_mm"] < 0).mean() > 0.3
        recv_until(ws, lambda d: d["type"] == "design.ready" and d.get("quality") == "draft")
        assert c.get(f"/api/compare/{comp['cid']}").json()["to"] == comp["to"]
        link = json.loads((state.scan_folder(comp["to"]) / "link.json").read_text())
        assert link["frames_from"].replace("\\", "/").endswith("rec/scans/sleeve")


def test_outputs_and_timeline(server):
    c, state = server
    with c.websocket_connect("/ws") as ws:
        json.loads(ws.receive_text())
        state.speed = 0
        if state.reference_scan() is None:
            ws.send_text(json.dumps({"v": 1, "type": "session.mode", "mode": "replay", "recording": "rec/bare"}))
            ws.send_text(json.dumps({"v": 1, "type": "scan.start", "label": "A"}))
            recv_until(ws, lambda d: d["type"] == "design.ready")
        scan_id = state.reference_scan()
        ws.send_text(json.dumps(T.dump(T.DesignPreviewCmd(req_id=900, scan_id=scan_id, quality="final",
                                                          params=T.DesignParams()))))
        texts, _ = recv_until(ws, lambda d: d["type"] == "design.ready" and d["req_id"] == 900, timeout=300)
        did = texts[-1]["design_id"]
        ws.send_text(json.dumps({"v": 1, "type": "outputs.request", "design_id": did}))
        texts, _ = recv_until(ws, lambda d: d["type"] == "outputs.ready", timeout=300)
        out = texts[-1]
        assert any(t["type"] == "job.progress" for t in texts)
        assert out["distortion_p95_pct"] < 3 and out["slicer"]["estimated"] is True and out["slicer"]["grams"] > 10
        assert c.get(out["pdf_url"]).content[:4] == b"%PDF"
        assert b"<svg" in c.get(out["pattern_svg_url"]).content
        assert c.get(out["dxf_url"]).status_code == 200
        assert c.get(f"/api/designs/{did}/pattern.cmesh").status_code == 200
    tl = c.get(f"/api/sessions/{state.session.id}/timeline").json()
    T.parse_server_message(tl)
    assert len([p for p in tl["points"] if not p["simulated"]]) >= 1
    net = c.get("/api/net").json()
    assert "ips" in net and "wifi" in net


def test_stamp_from_recorded_pose_stream(server):
    """Replay mode: a stamp_poses.npz next to the reference recording drives the tap detector."""
    from castless.core import xform
    from castless.core.scanio import frames_root
    from tests.fixtures.synthetic_taps import tap_stream

    c, state = server
    with c.websocket_connect("/ws") as ws:
        json.loads(ws.receive_text())
        state.speed = 0
        if state.reference_scan() is None:
            ws.send_text(json.dumps({"v": 1, "type": "session.mode", "mode": "replay", "recording": "rec/bare"}))
            ws.send_text(json.dumps({"v": 1, "type": "scan.start", "label": "A"}))
            recv_until(ws, lambda d: d["type"] == "design.ready")
        ref = state.reference_scan()
        ctx = state.context(ref)
        # a point on the dorsal skin, in world metres, and the skin normal there
        V = np.asarray(ctx.skin_arm.vertices)
        i = int(np.argmax(V[:, 1] - 0.5 * np.abs(V[:, 2] - 70)))
        target_arm = V[i]
        n_arm = np.asarray(ctx.skin_arm.vertex_normals)[i]
        target_w = xform.apply(ctx.T_world_arm, target_arm[None])[0] / 1000
        n_w = xform.apply_dir(ctx.T_world_arm, n_arm[None])[0]
        t, poses, _ = tap_stream(target_w, n_w, (0.03, -0.07, 0.0))
        np.savez(frames_root(state.scan_folder(ref)) / "stamp_poses.npz", t=t, T_wc=poses)
        state.stamp_offset = np.array([0.03, -0.07, 0.0])
        ws.send_text(json.dumps({"v": 1, "type": "sticker.arm", "sticker_id": "st9", "design": "star"}))
        texts, _ = recv_until(ws, lambda d: d["type"] == "stamp.event", timeout=60)
        ev = texts[-1]
        assert ev["sticker_id"] == "st9" and ev["design"] == "star"
        assert np.linalg.norm(np.array(ev["pos_mm"]) - target_arm) < 5.0
        assert ev["snap_dist_mm"] < 5.0
    # calibration from three taps on the same point
    state.recent_taps = state.recent_taps[-1:] * 3
    r = c.post("/api/stamp/calibrate", json={"target_mm": target_arm.tolist()})
    assert r.status_code == 200 and r.json()["rms_mm"] < 5


def test_import_r3d_over_http(server, synth_bare, tmp_path):
    from castless.capture.sources.r3d_import import write_r3d
    from castless.core.scanio import ScanReader

    c, state = server
    write_r3d(tmp_path / "arm.r3d", ScanReader(synth_bare), every=2)
    sid = state.ensure_session().id
    with c.websocket_connect("/ws") as ws:
        json.loads(ws.receive_text())
        with open(tmp_path / "arm.r3d", "rb") as fh:
            r = c.post(f"/api/sessions/{sid}/scans/import", files={"file": ("arm.r3d", fh, "application/octet-stream")})
        assert r.status_code == 200, r.text
        scan_id = r.json()["scan_id"]
        # the synthetic export has no ground truth and MediaPipe cannot see a hand in a shaded mesh,
        # so processing must stop with a clear E_NO_HAND (manual landmarks are the way on)
        texts, _ = recv_until(ws, lambda d: (d["type"] == "scan.done" and d["scan_id"] == scan_id)
                              or (d["type"] == "error" and d["code"] == "E_NO_HAND"), timeout=300)
        assert texts[-1]["type"] == "scan.done" or "landmarks" in (texts[-1].get("hint") or "")
        assert (state.scan_folder(scan_id) / "derived/skin_world_mm.ply").exists()
    assert c.post(f"/api/sessions/{sid}/scans/import",
                  files={"file": ("x.txt", b"hello", "text/plain")}).status_code == 415


def test_phone_upload_becomes_the_replayed_recording(server, synth_bare, tmp_path):
    """No cable: the phone page sends a Record3D export over Wi-Fi; Start scan then replays it."""
    from castless.capture.sources.r3d_import import write_r3d
    from castless.core.scanio import ScanReader

    c, state = server
    page = c.get("/upload")
    assert page.status_code == 200 and "Send a scan to the laptop" in page.text and "Stray Scanner" in page.text
    # the free Stray Scanner .zip goes the same way
    from castless.capture.sources.stray_import import write_stray

    write_stray(tmp_path / "stray.zip", ScanReader(synth_bare), every=4)
    sid0 = state.ensure_session().id
    with open(tmp_path / "stray.zip", "rb") as fh:
        rz = c.post(f"/api/sessions/{sid0}/scans/import?as_recording=true&label=B",
                    files={"file": ("stray.zip", fh, "application/zip")})
    assert rz.status_code == 200, rz.text
    write_r3d(tmp_path / "phone.r3d", ScanReader(synth_bare), every=3)
    sid = state.ensure_session().id
    before = state.recording
    try:
        with c.websocket_connect("/ws") as ws:
            json.loads(ws.receive_text())
            with open(tmp_path / "phone.r3d", "rb") as fh:
                r = c.post(f"/api/sessions/{sid}/scans/import?as_recording=true&label=A",
                           files={"file": ("phone.r3d", fh, "application/octet-stream")})
            assert r.status_code == 200, r.text
            name = r.json()["recording"]
            texts, _ = recv_until(ws, lambda d: d["type"] == "hello" and d.get("recording") == name)
            assert name in texts[-1]["recordings"]
            assert state.pick_recording("A") == name
            # a real (phone) arm is rescanned only with a phone recording, never the synthetic sleeve
            assert state.pick_recording("B") == rz.json()["recording"]
            # not processed as a scan of its own: it waits to be replayed
            assert not any(d["type"] == "scan.status" and d["scan_id"] == r.json()["scan_id"] for d in texts)
            ws.send_text(json.dumps({"type": "scan.start", "label": "A"}))
            texts, _ = recv_until(ws, lambda d: d["type"] == "scan.status" and d["state"] == "streaming")
        assert len(ScanReader(state.resolve_recording(name))) > 0
    finally:
        state.stop_scan()
        if state.capture is not None:
            state.capture.t.join(60)
        t0 = time.time()
        while not state.jobs.idle() and time.time() - t0 < 300:  # let the short scan finish processing
            time.sleep(0.5)
        state.recording = before
