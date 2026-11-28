import numpy as np
import pytest

from tests.fixtures.synthetic_arm import (SyntheticArm, T_world_arm_default, ab, ellipse_perimeter, landmarks_arm,
                                          section_area, slab_volume_ml)


def test_frustum_volume_matches_closed_form():
    # A(z) = pi a(z) b(z) is quadratic in z on the forearm, so Simpson is exact.
    z0, z1 = 20.0, 120.0
    zm = (z0 + z1) / 2
    simpson = (z1 - z0) / 6 * (section_area(z0) + 4 * section_area(zm) + section_area(z1)) / 1000
    assert slab_volume_ml(z0, z1) == pytest.approx(simpson, rel=1e-6)


def test_sleeve_area_is_steiner():
    z, t = 30.0, 3.0
    a, b = ab(z)
    assert section_area(z, t) == pytest.approx(np.pi * a * b + ellipse_perimeter(a, b) * t + np.pi * t * t)


def _section_area(mesh, z):
    sec = mesh.section(plane_origin=[0, 0, z], plane_normal=[0, 0, 1])
    return sec.to_2D()[0].area


def test_mesh_is_watertight_and_sections_match():
    m = SyntheticArm().mesh()
    assert m.is_watertight and m.is_winding_consistent and m.volume > 0
    for z in (20.0, 70.0, 120.0):
        assert _section_area(m, z) == pytest.approx(section_area(z), rel=0.01)


def test_sleeve_mesh_sections():
    m = SyntheticArm(sleeve_t=3.0).mesh()
    assert _section_area(m, 60.0) == pytest.approx(section_area(60.0, 3.0), rel=0.01)


def test_landmarks_left_mirror():
    r, l = landmarks_arm("right"), landmarks_arm("left")
    # right-handed ArmFrame, palm down: radial is -x for a right hand, +x for a left hand
    assert r["radial_styloid"][0] < 0 and l["radial_styloid"][0] > 0
    assert r["thumb_cmc"][0] < 0 and l["thumb_cmc"][0] > 0
    assert set(r) == {"wrist", "thumb_cmc", "thumb_mcp", "thumb_ip", "thumb_tip", "index_mcp", "middle_mcp",
                      "pinky_mcp", "radial_styloid", "ulnar_styloid"}


def test_world_placement_puts_table_at_y0():
    for t in (0.0, 3.0):
        T = T_world_arm_default(sleeve_t=t)
        assert np.isclose(np.linalg.det(T[:3, :3]), 1.0)
        p = T @ np.array([10.0, -20.0 - t, 50.0, 1.0])
        assert p[1] == pytest.approx(0.0, abs=1e-9)
