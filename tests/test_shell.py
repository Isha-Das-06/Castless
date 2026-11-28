"""Slice 3: landmarks, ArmFrame, shell, validation, exports, regen benchmark (synthetic scans)."""
import json
import time

import numpy as np
import pytest
import trimesh

from castless.core import xform
from castless.core.types import DesignParams
from castless.geometry.grid import signed_distance
from castless.geometry.validate import n_components, wall_thickness_samples

# the band-shell tests pin the design layer off (vents and relief have their own tests)
_PLAIN = {"vents": {"on": False}, "relief": {"on": False}}


def P(**kw) -> DesignParams:
    return DesignParams(**{**_PLAIN, **kw})


@pytest.fixture(scope="module")
def ctx(synth_bare):
    from castless.pipeline import process_scan

    return process_scan(synth_bare, force=True)


@pytest.fixture(scope="module")
def draft(ctx):
    from castless.pipeline import preview_design

    return preview_design(ctx, P(), "draft")


def test_arm_frame_recovers_truth(ctx, synth_bare):
    gt = json.loads((synth_bare / "synthetic_gt.json").read_text())
    T = np.array(gt["T_world_arm_mm"])
    est = ctx.T_world_arm
    assert xform.angle_deg(est[:3, :3].T @ T[:3, :3]) < 0.5
    assert np.linalg.norm(est[:3, 3] - T[:3, 3]) < 1.5
    assert ctx.table_y == pytest.approx(-20.0, abs=0.5)
    assert ctx.landmarks.source == "synthetic"
    for k, v in gt["landmarks_arm_mm"].items():
        if k in ("wrist", "thumb_cmc", "middle_mcp"):
            assert np.linalg.norm(np.array(getattr(ctx.landmarks.pts_mm, k)) - v) < 2.0, k
    for f in ("landmarks.json", "arm_frame.json", "profile.npz", "skin_arm_mm.ply"):
        assert (synth_bare / "derived" / f).exists()


def test_shell_wall_thickness(draft):
    w = wall_thickness_samples(draft.mesh, 6000)
    assert np.median(w) == pytest.approx(2.4, abs=0.15)


def test_inner_gap(draft, ctx):
    V = np.asarray(draft.mesh.vertices)
    d = signed_distance(ctx.skin_arm, V)  # independent of the grid used to build the shell
    inner = d < 1.0 + 2.4 / 2
    assert np.median(d[inner]) == pytest.approx(1.0, abs=0.15)
    outer = ~inner
    assert np.median(d[outer]) == pytest.approx(3.4, abs=0.15)


def test_mesh_validity(draft):
    m = draft.mesh
    assert m.is_watertight and m.is_winding_consistent and m.volume > 0
    assert n_components(m) == 1
    v = draft.validation
    assert v.pass_ and v.watertight and v.manifold
    assert {c.name for c in v.checks} >= {"watertight", "manifold", "one_part", "min_wall_mm"}


def test_trims_and_cutouts(draft, ctx):
    from castless.geometry.shell import mcp_plane

    p = P()
    V = np.asarray(draft.mesh.vertices)
    assert V[:, 2].max() <= p.proximal_len_mm + 0.6
    p0, n = mcp_plane(ctx.lm, p.distal.plane_offset_mm)
    assert ((V - p0) @ n).max() <= 0.6
    th = np.degrees(np.arctan2(V[:, 0] - ctx.prof.at(V[:, 2], "cx"), V[:, 1] - ctx.prof.at(V[:, 2], "cy")))
    assert np.abs(th).max() <= p.arc_deg / 2 + 3
    lm = ctx.lm
    a, b = lm["thumb_cmc"], lm["thumb_ip"]
    t = np.clip(((V - a) @ (b - a)) / ((b - a) @ (b - a)), 0, 1)
    dist = np.linalg.norm(V - (a + t[:, None] * (b - a)), axis=1)
    assert dist.min() >= ctx.thumb_r + p.thumb.clearance_mm - 0.6


def test_strap_slots_are_through_holes(ctx, draft):
    from castless.pipeline import preview_design

    no_slots = preview_design(ctx, P(straps={"count": 0}), "draft").mesh
    genus = lambda m: (2 - m.euler_number) // 2  # noqa: E731
    assert genus(draft.mesh) - genus(no_slots) == 4  # 2 straps x 2 slots


def test_parameters_change_the_mesh(ctx, draft):
    from castless.pipeline import preview_design

    thick = preview_design(ctx, P(thickness_mm=3.2), "draft")
    assert thick.metrics.volume_cm3 > draft.metrics.volume_cm3 * 1.2
    nothumb = preview_design(ctx, P(thumb={"mode": "none"}), "draft")
    assert nothumb.metrics.volume_cm3 > draft.metrics.volume_cm3


def test_l3_cache_is_instant(ctx, draft):
    from castless.pipeline import preview_design

    t0 = time.perf_counter()
    again = preview_design(ctx, P(), "draft")
    assert again is draft and time.perf_counter() - t0 < 0.05


def test_bench_regen_gate(ctx):
    """Plan target 1.0 s; the gate passes under 2.0 s and logs the number."""
    from castless.pipeline import preview_design

    ts = []
    for th in (2.1, 2.5, 2.9):
        t0 = time.perf_counter()
        preview_design(ctx, DesignParams(thickness_mm=th), "draft")
        ts.append(time.perf_counter() - t0)
    med = float(np.median(ts))
    print(f"\ndraft regen median {med:.3f} s (target 1.0 s)")
    assert med < 2.0


def test_final_export(ctx, tmp_path):
    from castless.pipeline import finalize_design

    r, files = finalize_design(ctx, P(), tmp_path / "d1", "d1")
    assert r.validation.pass_
    for k in ("stl", "3mf", "glb", "cmesh"):
        assert files[k].exists() and files[k].stat().st_size > 1000, k
    stl = trimesh.load(files["stl"])
    assert stl.is_watertight
    glb = trimesh.load(files["glb"])
    assert sum(len(g.faces) for g in glb.geometry.values()) <= 100_000
    assert np.isclose(max(glb.extents), max(stl.extents) / 1000, rtol=0.02)  # metres
    for j in ("params.json", "validation.json", "metrics.json"):
        assert (tmp_path / "d1" / j).exists()


def test_manual_landmark_override(ctx, synth_bare):
    from castless.pipeline import process_scan

    lm = {k: list(map(float, v)) for k, v in ctx.lm.items() if k in ("wrist", "thumb_cmc", "thumb_tip", "middle_mcp")}
    lm["thumb_cmc"][0] += 2.0
    from castless.geometry.landmarks import manual_to_world

    c2 = process_scan(synth_bare, manual=manual_to_world(synth_bare, lm), warm_res=None)
    assert c2.landmarks.source == "manual"
    assert abs(c2.landmarks.pts_mm.thumb_cmc[0] - (ctx.lm["thumb_cmc"][0] + 2.0)) < 1.0
    process_scan(synth_bare, force=True, warm_res=None)  # restore for other tests


def test_coverage_report_on_replay(synth_bare):
    from castless.capture.coverage import coverage_report
    from castless.capture.fusion import Fusion
    from castless.capture.sources.replay import ReplaySource

    src = ReplaySource(synth_bare, load_rgb=False)
    fu = Fusion(src.K_depth, src.depth_wh)
    reports = {}
    src.start()
    for i, f in enumerate(src.frames()):
        fu.add_frame(f)
        if i in (12, 71):
            reports[i] = coverage_report(fu.counts, fu.table.n, fu.table.d * 1000)
    assert reports[71]["pct"] > 90 and min(reports[71]["regions"].values()) > 80
    assert reports[12]["pct"] < reports[71]["pct"] and reports[12]["prompt"] is not None


def test_shell_on_analytic_skin_independent_of_fusion():
    """Same shell maths on the exact synthetic surface (dorsal part only, as a scan would see it)."""
    from castless.geometry.grid import build_grid
    from castless.geometry.landmarks import compute_profile, thumb_radius
    from castless.geometry.shell import ShellInputs, build_shell
    from tests.fixtures.synthetic_arm import SyntheticArm, landmarks_arm

    arm = SyntheticArm().mesh()
    keep = arm.vertices[arm.faces].min(axis=1)[:, 1] > -16
    skin = trimesh.Trimesh(arm.vertices, arm.faces[keep], process=True)
    lm = {k: np.array(v) for k, v in landmarks_arm().items()}
    prof = compute_profile(np.asarray(skin.vertices), -20.0, thumb_z=lm["thumb_cmc"][2])
    G = build_grid(skin, prof, 1.0, -130, 199)
    S = ShellInputs(lm, thumb_radius(np.asarray(skin.vertices), lm), "right", lambda z: np.interp(z, prof.z, prof.R))
    m = build_shell(G, DesignParams(), S).mesh
    assert m.is_watertight
    assert np.median(wall_thickness_samples(m, 4000)) == pytest.approx(2.4, abs=0.15)
    d = signed_distance(skin, np.asarray(m.vertices))
    assert np.median(d[d < 2.2]) == pytest.approx(1.0, abs=0.15)


def test_radial_side_comes_from_the_thumb():
    from castless.geometry.landmarks import radial_sign

    assert radial_sign({"thumb_cmc": np.array([26.0, 0, -20])}, "right") == 1.0  # measured wins
    assert radial_sign({"thumb_cmc": np.array([-26.0, 0, -20])}, "left") == -1.0
    assert radial_sign({}, "right") == -1.0 and radial_sign({}, "left") == 1.0


def test_design_band_overflow_is_an_error(ctx):
    from castless.geometry.shell import DesignLayers, shell_field

    G = ctx.grid(1.0)
    relief = np.full(len(G.idx), 4.0, np.float32)
    with pytest.raises(ValueError, match="design band"):
        shell_field(G, DesignParams(gap_mm=4.0, thickness_mm=5.0), ctx.shell_inputs(), DesignLayers(relief=relief))
