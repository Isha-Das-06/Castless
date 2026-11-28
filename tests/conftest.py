"""Shared fixtures. Synthetic scans are generated once per test session."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


@pytest.fixture(scope="session")
def data_root(tmp_path_factory) -> Path:
    return tmp_path_factory.mktemp("sessions")


@pytest.fixture(scope="session")
def synth_bare(data_root) -> Path:
    from scripts.make_synthetic_scan import make_scan

    return make_scan("t", "bare", sleeve=0.0, noise=0.0, root=data_root, label="A")


@pytest.fixture(scope="session")
def synth_sleeve(data_root) -> Path:
    from scripts.make_synthetic_scan import make_scan

    return make_scan("t", "sleeve", sleeve=3.0, noise=0.0, root=data_root, label="B", yaw_deg=27.0, seed=1)


@pytest.fixture(scope="session")
def synth_noisy(data_root) -> Path:
    from scripts.make_synthetic_scan import make_scan

    return make_scan("t", "noisy", sleeve=0.0, noise=1.0, root=data_root, label="A", yaw_deg=12.0, seed=2)


def gt_T(folder: Path):
    import json

    import numpy as np

    return np.array(json.loads((folder / "synthetic_gt.json").read_text())["T_world_arm_mm"])
