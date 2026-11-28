"""Contract test: every stub response validates against core/types.py."""
import json
import typing

import numpy as np
import pytest
from fastapi.testclient import TestClient

from castless.core import types as T
from castless.core.wire import unpack_cmesh, unpack_point_frame
from castless.server.app import create_app
from castless.server.stub import canned_messages


@pytest.fixture(scope="module")
def client():
    return TestClient(create_app(stub=True))


def _union_types(annotated) -> set[str]:
    union = typing.get_args(annotated)[0]
    return {cls.model_fields["type"].default for cls in typing.get_args(union)}


def test_every_canned_message_validates_and_covers_all_types():
    seen = set()
    for m in canned_messages():
        d = T.dump(m)
        again = T.parse_server_message(json.dumps(d))
        assert T.dump(again) == d
        seen.add(d["type"])
    assert seen == _union_types(T.ServerMessage)


def test_messages_endpoint_and_meshes(client):
    msgs = client.get("/api/stub/messages").json()
    for d in msgs:
        T.parse_server_message(d)
    urls = {d[k] for d in msgs for k in ("skin_url", "mesh_url", "heat_url", "oldsplint_fit_url") if k in d}
    assert len(urls) == 4
    for url in urls:
        r = client.get(url)
        assert r.status_code == 200, url
        m = unpack_cmesh(r.content)
        assert m.V.shape[0] > 100 and np.isfinite(m.V).all()
    assert client.get("/api/stub/shell.glb").content[:4] == b"glTF"
    assert client.get("/api/stub/nope.cmesh").status_code == 404


def test_stub_shell_is_watertight():
    import trimesh

    from castless.server.stub import canned_meshes

    m = unpack_cmesh(canned_meshes()["shell"])
    tm = trimesh.Trimesh(m.V, m.F)
    assert tm.is_watertight and tm.volume > 0


def test_ws_flow_validates(client):
    with client.websocket_connect("/ws") as ws:
        assert T.parse_server_message(ws.receive_text()).type == "hello"
        cmd = T.DesignPreviewCmd(req_id=5, scan_id="scanA", params=T.DesignParams())
        ws.send_text(json.dumps(T.dump(cmd)))
        got = [T.parse_server_message(ws.receive_text()) for _ in range(2)]
        ready = got[-1]
        assert ready.type == "design.ready" and ready.req_id == 5 and ready.validation.pass_ is True
        ws.send_text(json.dumps(T.dump(T.ScanStartCmd(label="A"))))
        assert T.parse_server_message(ws.receive_text()).type == "scan.status"
        assert unpack_point_frame(ws.receive_bytes()).xyz_mm.shape[0] > 0
        ws.send_text('{"type":"nonsense"}')
        for _ in range(12):
            msg = ws.receive()
            if msg.get("text") and json.loads(msg["text"])["type"] == "error":
                break
        else:
            pytest.fail("no error for a bad command")


def test_design_params_defaults_match_plan():
    p = T.DesignParams()
    assert (p.res_mm, p.gap_mm, p.thickness_mm, p.arc_deg) == (1.0, 1.0, 2.4, 200)
    # the plan had +10 (past the knuckles); a real scan showed that covers the back of the hand as a
    # plate: the splint now ends 12 mm before the MCP heads, like a wrist splint
    assert p.distal.plane_offset_mm == -12 and p.proximal_len_mm == 150
    assert p.straps.count == 2 and p.vents.min_strut_mm == 2.5
    with pytest.raises(Exception):
        T.DesignParams(thickness_mm=50)


def test_unsafe_ids_rejected():
    from castless.core.scanio import scan_dir

    with pytest.raises(ValueError):
        scan_dir("../etc", "x")
    with pytest.raises(Exception):
        T.CompareBody(ref="../a", new="b")


def test_schema_exports():
    from scripts.export_schema import schema

    defs = schema()["$defs"]
    for name in ("DesignParams", "DesignReadyMsg", "ValidationReport", "Comparison", "Landmarks"):
        assert name in defs
    assert "pass" in defs["ValidationReport"]["properties"]


def test_safe_id_edge_cases():
    assert T.is_safe_id("scan_01-a")
    for bad in ("a\n", "CON", "nul", "../x", "", "a b", "x" * 65):
        assert not T.is_safe_id(bad), bad
