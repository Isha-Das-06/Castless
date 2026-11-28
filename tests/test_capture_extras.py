"""Slice 9: tap detection + calibration, sticker and marker detection, .r3d import, card scale."""
import json

import numpy as np
import pytest

from castless.capture.stamp import TapDetector, calibrate
from tests.fixtures.synthetic_taps import look_down, sweep_stream, tap_stream

OFFSET = np.array([0.03, -0.07, 0.0])


def flat_skin(point=np.array([0.0, 0.0, -0.4]), normal=np.array([0.0, 1.0, 0.0])):
    """Skin query for a plane through ``point`` (enough for the detector's distance gate)."""

    def q(tip):
        d = (tip - point) @ normal
        return tip - d * normal, normal, float(abs(d))

    return q


def run(det, t, poses):
    return [ev for tk, T in zip(t, poses) if (ev := det.feed(tk, T)) is not None]


def test_tap_fires_within_60ms():
    target = np.array([0.0, 0.0, -0.4])
    t, poses, t_contact = tap_stream(target, [0, 1, 0], OFFSET)
    det = TapDetector(offset_cam_m=OFFSET, skin_query=flat_skin())
    evs = run(det, t, poses)
    assert len(evs) == 1
    assert 0 <= evs[0].t - t_contact <= 0.060
    assert np.linalg.norm(evs[0].snap_world_m - target) < 0.003


def test_no_false_positives_on_a_20s_sweep():
    t, poses = sweep_stream(20.0)
    # no skin gate: motion alone must not look like a tap
    assert run(TapDetector(offset_cam_m=OFFSET), t, poses) == []
    # and with the skin right there
    assert run(TapDetector(offset_cam_m=OFFSET, skin_query=flat_skin(np.array([0, 0.2, -0.4]))), t, poses) == []


def test_tap_away_from_skin_is_ignored():
    t, poses, _ = tap_stream(np.array([0.0, 0.1, -0.4]), [0, 1, 0], OFFSET)  # stops 10 cm above the skin
    assert run(TapDetector(offset_cam_m=OFFSET, skin_query=flat_skin()), t, poses) == []


def test_calibrate_recovers_offset_from_three_taps():
    target = np.array([0.05, 0.02, -0.38])
    Ts = []
    for n in ([0, 1, 0], [0.4, 1, 0.1], [-0.3, 1, -0.4]):
        R = look_down(np.array(n, float))
        T = np.eye(4)
        T[:3, :3], T[:3, 3] = R, target - R @ OFFSET
        Ts.append(T)
    o, rms = calibrate(Ts, target)
    assert np.linalg.norm(o - OFFSET) < 1e-3 and rms < 1e-3


# ------------------------------------------------------------------ colours on the arm

STICKER_TRUTH = [  # ArmFrame mm on the dorsal surface, colour
    ((0.0, None, 60.0), (20, 200, 90), "green"),
    ((14.0, None, 100.0), (215, 20, 200), "magenta"),
    ((-12.0, None, 140.0), (25, 70, 235), "blue"),
]


def dorsal_point(x, z, sleeve=0.0):
    from tests.fixtures.synthetic_arm import ab, centre_y

    a, b = ab(z)
    y = centre_y(z) + b * np.sqrt(max(1 - (x / a) ** 2, 0)) + sleeve
    return np.array([x, y, z])


@pytest.fixture(scope="module")
def colour_scan(data_root):
    from scripts.make_synthetic_scan import make_scan

    stickers = [(dorsal_point(p[0], p[2]), rgb, 7.0) for p, rgb, _ in STICKER_TRUTH]
    # marker: a dark line along the radial side of the forearm, z 30..110 mm, x = 18 mm
    stickers += [(dorsal_point(18.0, z), (30, 30, 35), 1.6) for z in np.arange(30, 110, 1.0)]
    return make_scan("t", "colour", sleeve=0.0, root=data_root, label="A", stickers=stickers, n_frames=60, seed=3)


def test_sticker_clusters_within_3mm(colour_scan):
    from castless.capture.stickers import detect_stickers, skin_vertex_colors
    from castless.core import xform
    from castless.core.scanio import ScanReader
    from castless.pipeline import process_scan

    ctx = process_scan(colour_scan, warm_res=None)
    colors = skin_vertex_colors(ScanReader(colour_scan), xform.apply(ctx.T_world_arm, np.asarray(ctx.skin_arm.vertices)))
    found = detect_stickers(ctx.skin_arm, colors)
    gt = json.loads((colour_scan / "synthetic_gt.json").read_text())
    T_true = np.array(gt["T_world_arm_mm"])
    to_est = xform.inv(ctx.T_world_arm) @ T_true  # true ArmFrame -> estimated ArmFrame
    assert {f["color"] for f in found} == {"green", "magenta", "blue"}
    for p, _, name in STICKER_TRUTH:
        truth = xform.apply(to_est, dorsal_point(p[0], p[2])[None])[0]
        best = min((f for f in found if f["color"] == name), key=lambda f: np.linalg.norm(f["pos_mm"] - truth))
        assert np.linalg.norm(best["pos_mm"] - truth) < 3.0, name
    # skin itself is never detected (no extra clusters)
    assert len(found) == 3


def test_marker_line_becomes_a_stroke(colour_scan):
    from castless.capture.stickers import detect_marker_strokes, skin_vertex_colors
    from castless.core import xform
    from castless.core.scanio import ScanReader
    from castless.pipeline import process_scan

    ctx = process_scan(colour_scan, warm_res=None)
    colors = skin_vertex_colors(ScanReader(colour_scan), xform.apply(ctx.T_world_arm, np.asarray(ctx.skin_arm.vertices)))
    strokes = detect_marker_strokes(ctx.skin_arm, colors, ctx.prof)
    assert strokes
    longest = max(strokes, key=lambda s: np.linalg.norm(np.diff(s, axis=0), axis=1).sum())
    length = np.linalg.norm(np.diff(longest, axis=0), axis=1).sum()
    assert length > 60  # drawn 80 mm
    z = longest[:, 0]
    assert z.min() < 40 and z.max() > 100
    assert np.ptp(longest[:, 1]) < 8  # a straight line along z in (z, s)


def test_r3d_round_trip(synth_bare, tmp_path):
    from castless.capture.sources.r3d_import import import_r3d, write_r3d
    from castless.core.scanio import ScanReader

    src = ScanReader(synth_bare)
    write_r3d(tmp_path / "x.r3d", src, every=4)
    meta = import_r3d(tmp_path / "x.r3d", tmp_path / "scan", "imp", "A")
    dst = ScanReader(tmp_path / "scan")
    assert meta.source == "r3d" and len(dst) == len(range(0, len(src), 4))
    assert np.allclose(dst.K_rgb, src.K_rgb)
    for k, i in ((0, 0), (5, 20)):
        a, b = src.frame(i), dst.frame(k)
        assert np.allclose(a.T_wc, b.T_wc, atol=1e-6)
        assert np.abs(a.depth_mm.astype(int) - b.depth_mm.astype(int)).max() <= 1
        assert np.array_equal(a.conf, b.conf)


def test_r3d_rejects_garbage(tmp_path):
    import zipfile

    from castless.capture.sources.r3d_import import import_r3d

    with zipfile.ZipFile(tmp_path / "bad.r3d", "w") as z:
        z.writestr("hello.txt", "x")
    with pytest.raises(ValueError):
        import_r3d(tmp_path / "bad.r3d", tmp_path / "s", "x")


def test_card_scale():
    from castless.capture.card_scale import card_scale

    c = np.array([[0, 0, 0], [85.6, 0, 0], [85.6, 53.98, 0], [0, 53.98, 0]]) * 0.37
    s, err = card_scale(c)
    assert s == pytest.approx(1 / 0.37, rel=1e-3) and err < 1e-6


def test_vggt_is_a_clear_stub(tmp_path):
    from castless.capture.sources.vggt_import import VggtNotAvailable, import_vggt

    with pytest.raises(VggtNotAvailable):
        import_vggt(tmp_path, tmp_path / "s", "x")
