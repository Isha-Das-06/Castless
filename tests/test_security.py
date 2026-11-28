"""Regression tests for the server security review (LAN denial of service, cross-site access, path escapes)."""
import io
import json
import zipfile

import numpy as np
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from castless.core import types as T


def test_request_bounds():
    with pytest.raises(ValidationError):
        T.DesignParams(relief={"extra_pts": [(0.0, 0.0, 0.0)] * 13})
    with pytest.raises(ValidationError):
        T.parse_client_message({"type": "sticker.place", "id": "../x", "design": "star",
                                "pos_mm": [0, 0, 0], "normal": [0, 1, 0]})
    with pytest.raises(ValidationError):
        T.parse_client_message({"type": "sticker.place", "id": "s1", "design": "star",
                                "pos_mm": [0, 0, 0], "normal": [0, 1, 0], "scale": 1e9})
    with pytest.raises(ValidationError):
        T.parse_client_message({"type": "sticker.arm", "sticker_id": "s1", "design": "x" * 1000})


def test_sticker_list_is_capped(tmp_path):
    from castless.server.live import State

    st = State(tmp_path)
    for i in range(40):
        st.on_sticker_place(T.StickerPlaceCmd(id=f"s{i}", design="star", pos_mm=(0, 0, 0), normal=(0, 1, 0)))
    assert len(st.stickers) == State.MAX_STICKERS and st.stickers[-1].id == "s39"


def _r3d(meta: dict, depth: bytes | None = None) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("metadata", json.dumps(meta))
        if depth is not None:
            z.writestr("rgbd/0.depth", depth)
    return buf.getvalue()


def test_r3d_rejects_bombs(tmp_path):
    import liblzfse

    from castless.capture.sources.r3d_import import import_r3d

    base = {"w": 640, "h": 480, "dw": 256, "dh": 192, "K": np.eye(3).reshape(-1).tolist(),
            "poses": [[0, 0, 0, 1, 0, 0, 0]], "fps": 30}
    cases = {
        "huge_dims": _r3d({**base, "dw": 100000, "dh": 100000}),
        "wrong_depth_size": _r3d(base, liblzfse.compress(b"\x00" * 1000)),
        "bad_pose": _r3d({**base, "poses": [[1, 2]]}, liblzfse.compress(b"\x00" * (4 * 256 * 192))),
    }
    for name, data in cases.items():
        p = tmp_path / f"{name}.r3d"
        p.write_bytes(data)
        with pytest.raises(ValueError):
            import_r3d(p, tmp_path / name, "x")


def test_link_json_cannot_escape_the_data_root(tmp_path):
    from castless.core.scanio import frames_root, write_json

    outside = tmp_path / "elsewhere"
    outside.mkdir()
    (outside / "meta.json").write_text("{}")
    scan = tmp_path / "root" / "s1" / "scans" / "scan1"
    scan.mkdir(parents=True)
    write_json(scan / "link.json", {"frames_from": str(outside)})
    assert frames_root(scan) == scan  # ignored
    inside = tmp_path / "root" / "rec" / "scans" / "bare"
    inside.mkdir(parents=True)
    (inside / "meta.json").write_text("{}")
    write_json(scan / "link.json", {"frames_from": str(inside)})
    assert frames_root(scan) == inside.resolve()


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    from castless.server.app import create_app

    with TestClient(create_app(stub=False, data_root=tmp_path_factory.mktemp("sec"))) as c:
        yield c


def test_cross_site_websocket_is_refused(client):
    from starlette.websockets import WebSocketDisconnect

    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/ws", headers={"origin": "http://evil.example"}) as ws:
            ws.receive_text()
    with client.websocket_connect("/ws", headers={"origin": "http://testserver"}) as ws:
        assert json.loads(ws.receive_text())["type"] == "hello"


def test_wifi_password_needs_a_localhost_host_header(client, monkeypatch):
    monkeypatch.setenv("CASTLESS_WIFI_SSID", "cast")
    monkeypatch.setenv("CASTLESS_WIFI_PASS", "secret")
    assert client.get("/api/net").json()["wifi"]["password"] == "secret"
    rebound = client.get("/api/net", headers={"host": "evil.example:8000"}).json()
    assert rebound["wifi"]["password"] == "" and rebound["wifi"]["ssid"] == "cast"


def test_bad_upload_leaves_nothing_behind(client, tmp_path):
    sid = client.get("/api/sessions/current").json()["id"]
    r = client.post(f"/api/sessions/{sid}/scans/import",
                    files={"file": ("x.r3d", _r3d({"w": 1, "h": 1, "dw": 10**6, "dh": 10**6, "K": [], "poses": []}),
                                    "application/octet-stream")})
    assert r.status_code == 422
    s = client.get(f"/api/sessions/{sid}").json()
    assert s["scans"] == []


def test_sticker_clear_and_undo(tmp_path):
    """Clear and undo reach the server, so phone-stamped stickers stop coming back into the splint."""
    from castless.server.live import State

    st = State(tmp_path)
    for i in range(3):
        st.on_sticker_place(T.StickerPlaceCmd(id=f"s{i}", design="star", pos_mm=(0, 0, 0), normal=(0, 1, 0),
                                              source="phone"))
    st.on_sticker_clear(["s2"])  # undo the newest
    assert [s.id for s in st.stickers] == ["s0", "s1"]
    cmd = T.parse_client_message({"type": "sticker.clear"})
    assert isinstance(cmd, T.StickerClearCmd) and cmd.ids is None
    st.on_sticker_clear(cmd.ids)
    assert st.stickers == []
    with pytest.raises(ValidationError):
        T.parse_client_message({"type": "sticker.clear", "ids": ["../x"]})
