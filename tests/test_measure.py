"""Slice 6: slab volume, sleeve swelling, ICP that does not absorb the swelling, old-splint clearance."""
import numpy as np
import pytest
import trimesh

from castless.core import xform
from castless.geometry.measure import compare_skins, slab_volume_ml, splint_clearance
from castless.geometry.register import yaw
from tests.conftest import gt_T
from tests.fixtures.synthetic_arm import slab_volume_ml as truth_ml


@pytest.fixture(scope="module")
def ctx_a(synth_bare):
    from castless.pipeline import process_scan

    return process_scan(synth_bare, warm_res=None)


@pytest.fixture(scope="module")
def ctx_b(synth_sleeve):
    from castless.pipeline import process_scan

    return process_scan(synth_sleeve, warm_res=None)


def true_rel(a, b):
    """Truth for new->ref: both synthetic arms share one bone frame."""
    return xform.inv(a.T_world_arm) @ gt_T(a.folder) @ xform.inv(gt_T(b.folder)) @ b.T_world_arm


def test_slab_volume_noise_free(ctx_a):
    v = slab_volume_ml(ctx_a.skin_arm, ctx_a.table_y)
    assert v == pytest.approx(truth_ml(), rel=0.01)


def test_slab_volume_with_depth_noise(synth_noisy):
    from castless.pipeline import process_scan

    c = process_scan(synth_noisy, warm_res=None)
    v = slab_volume_ml(c.skin_arm, c.table_y)
    assert v == pytest.approx(truth_ml(), rel=0.02)


def test_slab_volume_closed_sections_are_exact():
    """A closed (propped-up) section is used as is: analytic mesh, no completion needed."""
    from tests.fixtures.synthetic_arm import SyntheticArm

    m = SyntheticArm().mesh()
    assert slab_volume_ml(m, -20.0) == pytest.approx(truth_ml(), rel=0.005)


def test_sleeve_3mm(ctx_a, ctx_b):
    r = compare_skins(ctx_a.skin_arm, ctx_a.table_y, ctx_a.lm, ctx_b.skin_arm, ctx_b.table_y, ctx_b.lm)
    assert r.median_radial_mm == pytest.approx(3.0, abs=0.3)
    truth_delta = truth_ml(t=3.0) - truth_ml()
    assert (r.vol_new_ml - r.vol_ref_ml) == pytest.approx(truth_delta, rel=0.05)
    assert not r.align_warning and r.rmse < 1.0 and r.fitness > 0.9
    assert len(r.circ_profile) > 10 and all(c_new > c_ref for _, c_ref, c_new in r.circ_profile)


def test_icp_recovers_5deg_10mm_with_sleeve(ctx_a, ctx_b):
    P = xform.make(yaw(5.0), [6.0, 0.0, 8.0])  # 5 deg, 10 mm
    moved = trimesh.Trimesh(xform.apply(P, ctx_b.skin_arm.vertices), ctx_b.skin_arm.faces, process=False)
    r = compare_skins(ctx_a.skin_arm, ctx_a.table_y, ctx_a.lm, moved, ctx_b.table_y, {}, T_init=np.eye(4))
    E = xform.inv(true_rel(ctx_a, ctx_b)) @ r.T_new_to_ref @ P
    assert xform.angle_deg(E[:3, :3]) < 0.5
    assert np.linalg.norm(E[:3, 3]) < 0.5
    assert r.median_radial_mm == pytest.approx(3.0, abs=0.3)  # the swelling was not absorbed


def test_rigid_only_icp_would_absorb_swelling(ctx_a, ctx_b):
    """Negative control for the design choice: without the offset unknown the fit slides away."""
    from castless.geometry.register import _sample, icp_offset

    tgt, n = _sample(ctx_a.skin_arm, -50, 180, 40000)
    src, _ = _sample(ctx_b.skin_arm, -30, 160, 8000, seed=1)
    T_rigid, *_ = icp_offset(src, tgt, n, true_rel(ctx_a, ctx_b), solve_offset=False)
    T_off, s, *_ = icp_offset(src, tgt, n, true_rel(ctx_a, ctx_b), solve_offset=True)
    drift = lambda T: np.linalg.norm((xform.inv(true_rel(ctx_a, ctx_b)) @ T)[:3, 3])  # noqa: E731
    assert drift(T_off) < 0.5 < drift(T_rigid)
    assert s == pytest.approx(3.0, abs=0.4)


def test_old_splint_no_longer_fits(ctx_a, ctx_b):
    from castless.core.types import DesignParams
    from castless.pipeline import preview_design

    r = compare_skins(ctx_a.skin_arm, ctx_a.table_y, ctx_a.lm, ctx_b.skin_arm, ctx_b.table_y, ctx_b.lm)
    shell = preview_design(ctx_a, DesignParams(), "draft").mesh
    new_in_ref = trimesh.Trimesh(r.V_new_in_ref, r.F_new, process=False)
    clearance, pct = splint_clearance(shell, ctx_a.skin_arm, new_in_ref, 1.0, 2.4)
    assert pct > 60  # 3 mm of swelling against a 1 mm gap
    assert np.median(clearance[clearance < 1.2]) == pytest.approx(-2.0, abs=0.4)
