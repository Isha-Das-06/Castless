"""Stray Scanner (free iOS LiDAR app) zip import: the no-payment way to get a phone scan in."""
import io
import zipfile

import numpy as np
import pytest

from castless.capture.sources.stray_import import import_stray, write_stray
from castless.core.scanio import ScanReader


def test_stray_zip_round_trip(synth_bare, tmp_path):
    src = ScanReader(synth_bare)
    zp = tmp_path / "arm.zip"
    write_stray(zp, src, every=1, fps=30.0)
    meta = import_stray(zp, tmp_path / "scan", "scan_stray1", "A")
    got = ScanReader(tmp_path / "scan")
    assert meta.source == "stray" and meta.label == "A" and len(got) == len(src)
    for i in (0, len(src) // 2, len(src) - 1):
        a, b = src.frame(i), got.frame(i)
        assert np.array_equal(a.depth_mm, b.depth_mm)  # depth is lossless
        assert np.allclose(a.T_wc, b.T_wc, atol=1e-5)  # pose survives the quaternion round trip
        assert b.rgb is not None and b.rgb.shape[:2] == (meta.rgb_wh[1], meta.rgb_wh[0])
        assert abs(float(a.rgb.mean()) - float(b.rgb.mean())) < 12  # video is lossy, but it is this frame
    assert np.allclose(np.array(meta.K_rgb), np.array(src.meta.K_rgb), atol=1e-3)  # already <= 960 wide


def test_sixty_fps_is_halved(synth_bare, tmp_path):
    src = ScanReader(synth_bare)
    zp = tmp_path / "arm60.zip"
    write_stray(zp, src, every=1, fps=60.0)
    meta = import_stray(zp, tmp_path / "scan", "scan_stray2")
    assert len(ScanReader(tmp_path / "scan")) == (len(src) + 1) // 2 and meta.fps == pytest.approx(30.0, rel=0.05)


def test_not_a_stray_export_is_refused(tmp_path):
    bad = tmp_path / "x.zip"
    with zipfile.ZipFile(bad, "w") as z:
        z.writestr("photo.jpg", b"jpg")
    with pytest.raises(ValueError, match="Stray Scanner"):
        import_stray(bad, tmp_path / "s", "scan_bad")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:  # right files, broken depth
        z.writestr("r/odometry.csv", "timestamp, frame, x, y, z, qx, qy, qz, qw\n0, 0, 0, 0, 0, 0, 0, 0, 1\n")
        z.writestr("r/camera_matrix.csv", "1,0,0\n0,1,0\n0,0,1\n")
        z.writestr("r/depth/000000.png", b"not a png")
    (tmp_path / "y.zip").write_bytes(buf.getvalue())
    with pytest.raises(ValueError):
        import_stray(tmp_path / "y.zip", tmp_path / "s2", "scan_bad2")
