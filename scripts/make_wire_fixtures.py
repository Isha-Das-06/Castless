"""Write deterministic wire fixtures for the frontend decoders (frontend/tests/wire.test.ts).

    python scripts/make_wire_fixtures.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from castless.core.types import DesignParams  # noqa: E402
from castless.core.wire import pack_cmesh, pack_point_frame  # noqa: E402

OUT = ROOT / "tests/golden/wire"


def build() -> dict[str, bytes]:
    rng = np.random.default_rng(42)
    V = (rng.normal(size=(257, 3)) * 40).astype(np.float32)
    F = rng.integers(0, 257, (300, 3)).astype(np.uint32)
    gap = rng.random(257).astype(np.float32) * 3
    uv = rng.random((257, 2)).astype(np.float32)
    cm = pack_cmesh(V, F, {"gap_mm": gap, "flat_uv": uv}, kind="shell", id="d_fixture", req_id=42)
    xyz = rng.uniform(-150, 250, (1000, 3))
    obs = rng.integers(0, 9, 1000).astype(np.uint8)
    pf = pack_point_frame(1, 77, xyz, obs, flags=2)
    q = np.round(xyz - np.round(xyz.mean(0))) + np.round(xyz.mean(0))
    expected = {
        "cmesh": {"nv": 257, "nf": 300, "kind": "shell", "id": "d_fixture", "req_id": 42,
                  "V0": V[0].tolist(), "Vlast": V[-1].tolist(), "F0": F[0].tolist(),
                  "gap_sum": float(gap.astype(np.float64).sum()), "uv5": uv[5].tolist()},
        "pf": {"count": 1000, "seq": 77, "scan_no": 1, "flags": 2, "xyz0": q[0].tolist(), "xyz999": q[999].tolist(),
               "obs_sum": int(obs.sum())},
        "default_params": DesignParams().model_dump(mode="json"),
    }
    return {"sample.cmesh": cm, "sample.pf": pf, "expected.json": json.dumps(expected, indent=1).encode()}


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for name, data in build().items():
        (OUT / name).write_bytes(data)
    print(OUT)


if __name__ == "__main__":
    main()
