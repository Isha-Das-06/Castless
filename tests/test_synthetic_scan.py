import json

import numpy as np

from castless.core.scanio import ScanReader, arkit_to_cv
from castless.core.types import ScanMeta


def test_scan_folder_layout(synth_bare):
    for rel in ("meta.json", "frames/index.npz", "poses_hi.npz", "events.jsonl", "derived", "synthetic_gt.json",
                "frames/rgb/000000.jpg", "frames/depth/000000.png", "frames/conf/000000.png"):
        assert (synth_bare / rel).exists(), rel
    meta = ScanMeta.model_validate(json.loads((synth_bare / "meta.json").read_text()))
    assert meta.depth_units == "mm_u16" and meta.pose_conv == "arkit_c2w" and meta.depth_wh == (256, 192)
    r = ScanReader(synth_bare)
    assert len(r) == meta.frame_count == 72
    f = r.frame(10)
    assert f.depth_mm.dtype == np.uint16 and f.depth_mm.shape == (192, 256)
    assert f.rgb.shape == (480, 640, 3)
    assert set(np.unique(f.conf)) <= {0, 1, 2}
    t, _ = r.poses_hi()
    assert np.all(np.diff(t) > 0) and abs(1 / np.median(np.diff(t)) - 60) < 1


def test_depth_backprojects_onto_arm_or_table(synth_bare):
    """Pixels unprojected with K_depth and the ARKit->OpenCV pose land on the arm or the table."""
    import trimesh

    from tests.fixtures.synthetic_arm import SyntheticArm

    r = ScanReader(synth_bare)
    gt = json.loads((synth_bare / "synthetic_gt.json").read_text())
    T_wa = np.array(gt["T_world_arm_mm"])
    arm = SyntheticArm().mesh()
    K = r.K_depth
    f = r.frame(30, load_rgb=False)
    v, u = np.nonzero(f.conf == 2)
    z = f.depth_mm[v, u] / 1000.0
    P_cam = np.stack([(u - K[0, 2]) / K[0, 0] * z, (v - K[1, 2]) / K[1, 1] * z, z], -1)
    T = arkit_to_cv(f.T_wc)
    P_w = P_cam @ T[:3, :3].T + T[:3, 3]
    table = np.abs(P_w[:, 1]) < 0.002
    P_arm = (P_w[~table] * 1000.0 - T_wa[:3, 3]) @ T_wa[:3, :3]
    d = np.abs(trimesh.proximity.signed_distance(arm, P_arm[::7]))
    assert np.median(d) < 0.6 and np.percentile(d, 95) < 1.5
    assert table.mean() > 0.05
