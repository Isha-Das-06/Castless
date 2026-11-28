import json
import struct

import numpy as np
import pytest

from castless.core.wire import (CMESH_MAGIC, mesh_to_glb, pack_cmesh, pack_point_frame, unpack_cmesh,
                                unpack_point_frame)


def test_point_frame_round_trip():
    rng = np.random.default_rng(0)
    xyz = rng.uniform(-150, 250, (20000, 3))
    obs = rng.integers(0, 255, 20000).astype(np.uint8)
    buf = pack_point_frame(3, 77, xyz, obs, flags=1)
    assert len(buf) == 24 + 20000 * 7
    pf = unpack_point_frame(buf)
    assert (pf.scan_no, pf.seq, pf.flags) == (3, 77, 1)
    assert np.abs(pf.xyz_mm - xyz).max() <= 0.5 + 1e-4  # 1 mm quantisation
    assert np.array_equal(pf.obs, obs)


def test_point_frame_empty_and_bad():
    pf = unpack_point_frame(pack_point_frame(0, 0, np.zeros((0, 3))))
    assert pf.xyz_mm.shape == (0, 3)
    with pytest.raises(ValueError):
        unpack_point_frame(b"\x02" + b"\x00" * 30)
    with pytest.raises(ValueError):
        pack_point_frame(0, 0, np.array([[0, 0, 0], [70000, 0, 0]]))


def test_cmesh_round_trip_with_attrs():
    rng = np.random.default_rng(1)
    V = rng.normal(size=(500, 3)).astype(np.float32) * 50
    F = rng.integers(0, 500, (900, 3))
    attrs = {"gap_mm": rng.random(500), "flat_uv": rng.random((500, 2))}
    buf = pack_cmesh(V, F, attrs, kind="shell", id="d1", req_id=12)
    assert buf[:4] == CMESH_MAGIC
    (hlen,) = struct.unpack_from("<I", buf, 4)
    assert (8 + hlen) % 4 == 0
    assert json.loads(buf[8:8 + hlen])["attrs"][1] == {"name": "flat_uv", "dtype": "f32", "comps": 2}
    m = unpack_cmesh(buf)
    assert np.array_equal(m.V, V) and np.array_equal(m.F, F.astype(np.uint32))
    assert np.allclose(m.attrs["gap_mm"], attrs["gap_mm"].astype(np.float32))
    assert m.attrs["flat_uv"].shape == (500, 2)
    assert (m.kind, m.id, m.req_id) == ("shell", "d1", 12)


def test_cmesh_rejects_bad_input():
    with pytest.raises(ValueError):
        pack_cmesh(np.zeros((3, 3)), np.array([[0, 1, 5]]))
    with pytest.raises(ValueError):
        unpack_cmesh(b"XXXX" + b"\x00" * 10)
    good = pack_cmesh(np.zeros((3, 3)), np.array([[0, 1, 2]]))
    with pytest.raises(ValueError):
        unpack_cmesh(good + b"\x00\x00\x00\x00")


def test_glb_is_metres():
    import trimesh

    V = np.array([[0, 0, 0], [100, 0, 0], [0, 100, 0], [0, 0, 100]], float)
    F = np.array([[0, 2, 1], [0, 1, 3], [0, 3, 2], [1, 2, 3]])
    scene = trimesh.load(trimesh.util.wrap_as_stream(mesh_to_glb(V, F)), file_type="glb")
    ext = scene.bounds[1] - scene.bounds[0]
    assert np.allclose(ext, [0.1, 0.1, 0.1], atol=1e-6)


def test_point_frame_drops_non_finite():
    xyz = np.array([[0, 0, 0], [np.nan, 1, 1], [10, 10, 10]], float)
    pf = unpack_point_frame(pack_point_frame(0, 1, xyz, np.array([1, 2, 3], np.uint8)))
    assert pf.xyz_mm.shape == (2, 3) and list(pf.obs) == [1, 3]


def test_golden_wire_fixtures_are_current():
    """The frontend decoders are tested against these files; they must match the Python encoder."""
    from scripts.make_wire_fixtures import OUT, build

    for name, data in build().items():
        assert (OUT / name).read_bytes() == data, f"{name} is stale: run python scripts/make_wire_fixtures.py"


def test_ts_schema_is_current():
    import json as _json

    from scripts.export_schema import ROOT, schema

    on_disk = _json.loads((ROOT / "frontend/src/net/protocol.schema.json").read_text(encoding="utf-8"))
    assert on_disk == schema(), "run python scripts/export_schema.py && (cd frontend && npm run gen:types)"
