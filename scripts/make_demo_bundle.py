"""Build the frontend demo bundle (panic tier X, and cold entry for every step).

Runs the whole demo once in-process on synthetic recordings (scan A bare, final splint, outputs,
rescan with a 3 mm sleeve, compare, timeline), then copies the session's ws_log.jsonl, its point-frame
binaries and every file a message points at into ``frontend/public/demo/<name>/``, rewriting the URLs
to bundle-relative file names. Rebuild the frontend afterwards (npm run build) so dist/ carries it.

    python scripts/make_demo_bundle.py [--name default] [--from-session data/sessions/<sid>]

With ``--from-session`` an existing recorded session is bundled instead (e.g. a real golden run),
using a live server at --server for the file fetches.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

URL_KEYS = ("skin_url", "mesh_url", "glb_url", "stl_url", "heat_url", "oldsplint_fit_url", "morph_url",
            "pattern_svg_url", "pdf_url", "dxf_url", "strokes_url")
SIBLINGS = {"pattern.svg": ["pattern.cmesh", "pattern.json"], "shell.stl": ["shell.3mf"]}


def flat_name(url: str) -> str:
    path = url.split("?")[0]
    path = re.sub(r"^/api/", "", path)
    return re.sub(r"[^A-Za-z0-9_.-]", "_", path)


def drive_demo(client, state, recv_until) -> str:
    """Scripted run of the demo through the WebSocket. Returns the session id."""
    from castless.core import types as T

    with client.websocket_connect("/ws") as ws:
        json.loads(ws.receive_text())
        ws.send_text(json.dumps({"v": 1, "type": "session.mode", "mode": "replay", "recording": "rec/bare"}))
        state.speed = 0
        ws.send_text(json.dumps({"v": 1, "type": "scan.start", "label": "A"}))
        recv_until(ws, lambda d: d["type"] == "design.ready")
        scan_a = state.reference_scan()
        ws.send_text(json.dumps(T.dump(T.DesignPreviewCmd(req_id=10, scan_id=scan_a, quality="final",
                                                          params=T.DesignParams()))))
        texts = recv_until(ws, lambda d: d["type"] == "design.ready" and d["req_id"] == 10)
        did = texts[-1]["design_id"]
        ws.send_text(json.dumps({"v": 1, "type": "outputs.request", "design_id": did}))
        recv_until(ws, lambda d: d["type"] == "outputs.ready")
        ws.send_text(json.dumps({"v": 1, "type": "rescan.start"}))
        recv_until(ws, lambda d: d["type"] == "timeline")
        recv_until(ws, lambda d: d["type"] == "design.ready")
    return state.session.id


def _recv_until_factory():
    def recv_until(ws, pred, limit=6000):
        out = []
        for _ in range(limit):
            m = ws.receive()
            if m.get("text") is not None:
                d = json.loads(m["text"])
                out.append(d)
                if pred(d):
                    return out
        raise RuntimeError("demo run did not reach the expected message")

    return recv_until


def bundle(session_dir: Path, out: Path, get, bin_every: int = 2) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    lines = (session_dir / "ws_log.jsonl").read_text(encoding="utf-8").splitlines()
    fetched: dict[str, str] = {}
    kept, nbin, size = [], 0, 0

    def fetch(url: str) -> str | None:
        nonlocal size
        if url in fetched:
            return fetched[url]
        query = "?attrs=coverage,pressure" if url.endswith("skin.cmesh") else ""
        data = get(url + query)
        if data is None:
            return None
        name = flat_name(url)
        (out / name).write_bytes(data)
        size += len(data)
        fetched[url] = name
        for suffix, sibs in SIBLINGS.items():
            if url.endswith(suffix):
                for sib in sibs:
                    s_url = url[: -len(suffix)] + sib
                    s_data = get(s_url)
                    if s_data is not None:
                        (out / flat_name(s_url)).write_bytes(s_data)
                        size += len(s_data)
        return name

    for line in lines:
        e = json.loads(line)
        if "bin" in e:
            nbin += 1
            if nbin % bin_every:
                continue
            src = session_dir / e["bin"]
            if src.exists():
                dst = out / e["bin"]
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(src, dst)
                size += src.stat().st_size
            kept.append(e)
            continue
        msg = e["msg"]
        for k in URL_KEYS:
            if isinstance(msg.get(k), str) and msg[k].startswith("/api/"):
                name = fetch(msg[k])
                if name:
                    msg[k] = name
        kept.append({"t": e["t"], "msg": msg})
    (out / "ws_log.jsonl").write_text("\n".join(json.dumps(e) for e in kept) + "\n", encoding="utf-8")
    return {"messages": len(kept), "files": len(fetched), "bytes": size}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--name", default="default")
    ap.add_argument("--from-session", type=Path, default=None)
    ap.add_argument("--server", default="http://127.0.0.1:8000")
    a = ap.parse_args()
    out = ROOT / "frontend/public/demo" / a.name
    if out.exists():
        shutil.rmtree(out)
    if a.from_session:
        import urllib.request

        def get(url):
            try:
                with urllib.request.urlopen(a.server + url) as r:
                    return r.read()
            except Exception:
                return None

        info = bundle(a.from_session, out, get)
    else:
        from fastapi.testclient import TestClient

        from castless.server.app import create_app
        from scripts.make_synthetic_scan import make_scan

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            make_scan("rec", "bare", sleeve=0.0, root=root, label="A")
            make_scan("rec", "sleeve", sleeve=3.0, root=root, label="B", yaw_deg=27.0, seed=1)
            app = create_app(stub=False, data_root=root)
            with TestClient(app) as c:
                state = app.state.castless
                sid = drive_demo(c, state, _recv_until_factory())

                def get(url):
                    r = c.get(url)
                    return r.content if r.status_code == 200 else None

                info = bundle(root / sid, out, get)
    print(f"{out}: {info['messages']} entries, {info['files']} files, {info['bytes'] / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
