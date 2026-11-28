"""Slice 8: vents, relief, name emboss, stickers, support map, pressure proxy, L2 cache."""
import time

import numpy as np
import pytest

from castless.core.types import DesignParams
from castless.geometry.validate import n_components, wall_thickness_samples


@pytest.fixture(scope="module")
def ctx(synth_bare):
    from castless.pipeline import process_scan

    return process_scan(synth_bare, warm_res=1.0)


def design(ctx, **kw):
    from castless.pipeline import preview_design

    return preview_design(ctx, DesignParams(**kw), "draft")


STICKERS = [
    {"id": "s1", "design": "star", "pos_mm": (-20.0, 22.0, 60.0), "normal": (0.0, 1.0, 0.0), "size_mm": 22},
    {"id": "s2", "design": "heart", "pos_mm": (10.0, 25.0, 100.0), "normal": (0.0, 1.0, 0.0), "size_mm": 20,
     "mode": "cutout"},
]


@pytest.mark.parametrize("kw", [
    {},
    {"vents": {"pattern": "honeycomb"}},
    {"vents": {"pattern": "stars"}},
    {"vents": {"pattern": "scales"}},
    {"vents": {"airflow": 0.95}},
    {"name": {"text": "MAYA"}},
    {"stickers": STICKERS},
])
def test_designed_shells_are_printable(ctx, kw):
    r = design(ctx, **kw)
    m = r.mesh
    assert m.is_watertight and n_components(m) == 1
    assert r.validation.pass_, [c for c in r.validation.checks if not c.pass_]
    w = wall_thickness_samples(m, 4000, radial=ctx.radial)
    assert np.median(w) == pytest.approx(2.4, abs=0.15)


def test_vents_follow_airflow_and_pattern(ctx):
    closed = design(ctx, vents={"on": False})
    lo, hi = design(ctx, vents={"airflow": 0.1}), design(ctx, vents={"airflow": 0.95})
    assert closed.metrics.vents == 0
    assert hi.metrics.volume_cm3 < lo.metrics.volume_cm3 < closed.metrics.volume_cm3
    honey = design(ctx, vents={"pattern": "honeycomb"})
    assert honey.metrics.vents > 0 and honey.metrics.volume_cm3 != lo.metrics.volume_cm3


def test_support_keeps_edges_wrist_and_relief_solid(ctx):
    from castless.geometry.design2d import _trim_mask, domain
    from castless.geometry.vents import vent_image

    p = DesignParams()
    G = ctx.grid(1.0)
    dom = domain(ctx, G)
    design(ctx)  # fills the L2 cache
    sup = next(v for k, v in ctx.l2._d.items() if k.startswith("sup_"))
    hole, n = vent_image(dom.Z, dom.S, sup, p.vents)
    assert n > 10
    inside = _trim_mask(ctx, p, dom)
    from scipy.ndimage import distance_transform_edt

    edge = distance_transform_edt(inside) * 0.5
    assert (hole[(edge > 0) & (edge < 6)] <= 0).all()  # no vent within 6 mm of a trim edge
    assert (hole[np.abs(dom.Z) < 14] <= 0).all()  # wrist band
    assert (hole[sup > 0.8] <= 0).all()


def test_relief_lifts_the_inner_surface_over_the_styloid(ctx):
    from castless.geometry.grid import signed_distance

    flat = design(ctx, relief={"on": False}, vents={"on": False})
    bumped = design(ctx, relief={"on": True, "height_mm": 2.5}, vents={"on": False})
    styloid = ctx.lm["radial_styloid"] if ctx.lm["thumb_cmc"][0] > 0 else ctx.lm["ulnar_styloid"]

    def gap_near(mesh):
        V = np.asarray(mesh.vertices)
        near = np.linalg.norm(V - styloid, axis=1) < 6
        d = signed_distance(ctx.skin_arm, V[near])
        return d[d < 3].min()

    assert gap_near(bumped.mesh) > gap_near(flat.mesh) + 1.5


def test_pressure_proxy_drops_with_relief(ctx):
    from castless.geometry.relief import skin_pressure

    before = skin_pressure(ctx, DesignParams(), with_relief=False)
    after = skin_pressure(ctx, DesignParams(), with_relief=True)
    assert after.shape == before.shape and (after <= before + 1e-6).all()
    assert after.sum() < before.sum()


def test_name_and_stickers_change_volume(ctx):
    base = design(ctx)
    named = design(ctx, name={"text": "MAYA", "depth_mm": 1.5})
    assert named.metrics.volume_cm3 > base.metrics.volume_cm3
    emb = design(ctx, stickers=[STICKERS[0]])
    cut = design(ctx, stickers=[{**STICKERS[0], "mode": "cutout", "pos_mm": (-20.0, 22.0, 40.0)}])
    assert emb.metrics.volume_cm3 > base.metrics.volume_cm3 * 0.99
    assert cut.metrics.volume_cm3 != emb.metrics.volume_cm3


def test_sticker_shapes():
    from castless.geometry.design2d import STICKER_SHAPES, shape_sdf

    q = np.stack(np.meshgrid(np.linspace(-15, 15, 61), np.linspace(-15, 15, 61)), -1)
    for s in STICKER_SHAPES:
        d = shape_sdf(s, q, 10.0)
        assert (d < 0).sum() > 100 and d[30, 30] < 0 and d[0, 0] > 0, s


def test_l2_cache_makes_thickness_cheap(ctx):
    from castless.pipeline import preview_design

    preview_design(ctx, DesignParams(thickness_mm=2.45), "draft")  # warm vents for these params
    t0 = time.perf_counter()
    preview_design(ctx, DesignParams(thickness_mm=2.55), "draft")
    dt = time.perf_counter() - t0
    print(f"\nregen with vents (cached L2) {dt:.3f} s")
    assert dt < 2.0
