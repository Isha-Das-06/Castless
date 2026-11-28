"""Slice 2: capture -> fusion -> skin, all on synthetic ARKit-convention scans."""
import json

import numpy as np
import pytest

from castless.capture.fusion import Fusion, TablePlane, fit_table
from castless.capture.sources.replay import ReplaySource
from castless.core.scanio import Frame, ScanReader
from castless.core.wire import unpack_point_frame
from tests.fixtures.synthetic_arm import SyntheticArm


def _arm_scene(sleeve=0.0):
    import open3d as o3d

    m = SyntheticArm(sleeve_t=sleeve).mesh()
    sc = o3d.t.geometry.RaycastingScene()
    sc.add_triangles(o3d.core.Tensor(m.vertices.astype(np.float32)), o3d.core.Tensor(m.faces.astype(np.uint32)))
    return sc


def _to_arm(P_world_mm, folder):
    gt = json.loads((folder / "synthetic_gt.json").read_text())
    T = np.array(gt["T_world_arm_mm"])
    return (P_world_mm - T[:3, 3]) @ T[:3, :3]


def _signed(sc, P):
    import open3d as o3d

    return sc.compute_signed_distance(o3d.core.Tensor(P.astype(np.float32))).numpy()


def test_two_frames_fuse_without_mirroring(synth_bare):
    """Two views far apart (ulnar side and radial side of the hand) agree on one surface, with the right chirality."""
    r = ScanReader(synth_bare)
    fu = Fusion(r.K_depth, r.meta.depth_wh, table=TablePlane(np.array([0.0, 1.0, 0.0]), 0.0), integrate_every=1)
    for i in (2, 69):
        fu.add_frame(r.frame(i, load_rgb=False))
    assert fu.stats.integrated == 2
    P = _to_arm(fu.extract_points_mm(weight_threshold=0.5), synth_bare)
    assert len(P) > 3000
    d = np.abs(_signed(_arm_scene(), P))
    assert np.median(d) < 0.8 and np.percentile(d, 90) < 2.0
    # chirality: the thumb is on +x (radial) in ArmFrame; a mirrored fusion would put it on -x
    thumb = (P[:, 2] < -50) & (P[:, 2] > -75)
    assert P[thumb, 0].max() > 50 and P[thumb, 0].min() > -45


def test_mirrored_pose_convention_is_detected(synth_bare):
    """Negative control: skipping the ARKit->OpenCV flip makes the two views disagree."""
    r = ScanReader(synth_bare)
    fu = Fusion(r.K_depth, r.meta.depth_wh, table=TablePlane(np.array([0.0, 1.0, 0.0]), 0.0), integrate_every=1)
    for i in (2, 69):
        f = r.frame(i, load_rgb=False)
        bad = Frame(f.i, f.t, f.T_wc @ np.diag([1.0, -1.0, -1.0, 1.0]), None, f.depth_mm, f.conf)
        fu.add_frame(bad)
    P = fu.extract_points_mm(weight_threshold=0.5)
    if len(P):
        d = np.abs(_signed(_arm_scene(), _to_arm(P, synth_bare)))
        assert np.median(d) > 5.0


def test_table_ransac_finds_gravity_plane(synth_bare):
    from castless.capture.fusion import backproject

    r = ScanReader(synth_bare)
    P = np.vstack([backproject(r.frame(i, False).depth_mm, r.K_depth, r.T_wc[i], stride=2) for i in (0, 20, 40)])
    t = fit_table(P)
    assert t is not None and t.n @ [0, 1, 0] > 0.999 and abs(t.d) < 0.001


def test_jump_filter_rejects_teleport(synth_bare):
    r = ScanReader(synth_bare)
    fu = Fusion(r.K_depth, r.meta.depth_wh, table=TablePlane(np.array([0.0, 1.0, 0.0]), 0.0), integrate_every=1)
    f0, f1 = r.frame(10, False), r.frame(11, False)
    T = f1.T_wc.copy()
    T[:3, 3] += [0.2, 0, 0]  # 20 cm in one frame
    fu.add_frame(f0)
    fu.add_frame(Frame(f1.i, f1.t, T, None, f1.depth_mm, f1.conf))
    assert fu.stats.rejected_jump == 1 and fu.stats.integrated == 1


@pytest.fixture(scope="module")
def bare_skin(synth_bare):
    from castless.geometry.skin import build_skin

    return build_skin(synth_bare)


def test_replay_to_skin_matches_truth(bare_skin, synth_bare):
    skin, table, fusion = bare_skin
    assert fusion.stats.integrated >= 30 and fusion.stats.rejected_jump == 0
    assert (synth_bare / "derived/skin_world_mm.ply").exists()
    assert (synth_bare / "derived/table_plane.json").exists()
    P = _to_arm(np.asarray(skin.vertices), synth_bare)
    d = _signed(_arm_scene(), P)
    assert np.median(np.abs(d)) < 0.5
    assert np.percentile(np.abs(d), 95) < 1.5
    assert abs(d.mean()) < 0.2  # no systematic inflation
    # table removed: nothing within 2 mm of the table plane
    assert P[:, 1].min() > -20.0 + 2.0
    assert len(skin.split(only_watertight=False)) == 1


def test_skin_covers_dorsal_surface(bare_skin, synth_bare):
    import open3d as o3d

    skin, _, _ = bare_skin
    P = _to_arm(np.asarray(skin.vertices), synth_bare)
    sc = o3d.t.geometry.RaycastingScene()
    sc.add_triangles(o3d.core.Tensor(P.astype(np.float32)), o3d.core.Tensor(skin.faces.astype(np.uint32)))
    np.random.seed(1)
    q = SyntheticArm().mesh().sample(20000)
    sel = (q[:, 1] > -10) & (q[:, 2] > -120) & (q[:, 2] < 190)
    dq = sc.compute_distance(o3d.core.Tensor(q[sel].astype(np.float32))).numpy()
    assert (dq < 2.0).mean() > 0.9


def test_point_frame_stream_from_replay(synth_bare):
    src = ReplaySource(synth_bare, speed=0, load_rgb=False)
    fu = Fusion(src.K_depth, src.depth_wh)
    frames = []
    src.start()
    for i, f in enumerate(src.frames()):
        fu.add_frame(f)
        if i in (20, 50):
            frames.append(unpack_point_frame(fu.point_frame(0, i)))
    assert frames[1].xyz_mm.shape[0] > frames[0].xyz_mm.shape[0] > 500
    pf = frames[1]
    assert pf.xyz_mm.shape[0] <= 40000 and pf.obs.max() > 1
    # provisional display frame: y up, origin on the table, so no point below the table
    assert pf.xyz_mm[:, 1].min() > -1.0 and np.abs(np.median(pf.xyz_mm, 0)[[0, 2]]).max() < 60
