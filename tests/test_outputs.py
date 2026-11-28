"""Slice 7: flat pattern, 1:1 PDF, DXF, SVG, timeline."""
import re

import numpy as np
import pytest

from castless.core.types import DesignParams
from castless.geometry.export import (MM_TO_PT, write_pattern_dxf, write_pattern_files, write_pattern_pdf,
                                      write_pattern_svg)
from castless.geometry.flatten import flatten_mesh
from castless.geometry.timeline import build_timeline


def cylinder_patch(R=35.0, deg=200.0, L=100.0, nz=51, nt=121):
    th = np.radians(deg)
    Z, T = np.meshgrid(np.linspace(0, L, nz), np.linspace(-th / 2, th / 2, nt), indexing="ij")
    V = np.stack([R * np.sin(T), R * np.cos(T), Z], -1).reshape(-1, 3)
    idx = np.arange(nz * nt).reshape(nz, nt)
    a, b, c, d = idx[:-1, :-1], idx[1:, :-1], idx[1:, 1:], idx[:-1, 1:]
    F = np.vstack([np.stack([a.ravel(), b.ravel(), c.ravel()], -1), np.stack([a.ravel(), c.ravel(), d.ravel()], -1)])
    return V, F, idx, R * th, L


def test_flat_cylinder_patch_width_and_distortion():
    V, F, idx, width, length = cylinder_patch()
    uv, dist, outlines, method = flatten_mesh(V, F)
    w = np.linalg.norm(uv[idx[0, -1]] - uv[idx[0, 0]])
    assert w == pytest.approx(width, rel=0.005)
    assert np.linalg.norm(uv[idx[-1, 0]] - uv[idx[0, 0]]) == pytest.approx(length, rel=0.005)
    assert np.percentile(np.abs(dist), 95) < 0.01
    assert len(outlines) == 1


def test_scipy_lscm_fallback_agrees():
    from castless.geometry.flatten import _far_pair, _rescale, area_distortion, lscm_scipy

    V, F, idx, width, _ = cylinder_patch(nz=21, nt=41)
    uv = _rescale(V, F, lscm_scipy(V, F, _far_pair(V, F)))
    assert np.linalg.norm(uv[idx[0, -1]] - uv[idx[0, 0]]) == pytest.approx(width, rel=0.005)
    assert np.percentile(np.abs(area_distortion(V, F, uv)), 95) < 0.01


def square_outline(mm=60.0):
    return [np.array([[0, 0], [mm, 0], [mm, mm], [0, mm]], float)]


def test_pdf_scale_square_is_141_73pt(tmp_path):
    info = write_pattern_pdf(tmp_path / "p.pdf", square_outline(), "t", compress=False)
    assert info["square_pt"] == pytest.approx(141.73, abs=0.005)
    assert 50 * MM_TO_PT == pytest.approx(141.732, abs=0.001)
    raw = (tmp_path / "p.pdf").read_bytes().decode("latin1")
    assert re.search(r"141\.73\d*\s+141\.73\d*\s+re", raw), "50 mm square not drawn at 141.73 pt"


def test_dxf_bbox_equals_pattern_extents(tmp_path):
    import ezdxf
    from ezdxf import bbox

    outl = [np.array([[3.0, 4.0], [128.5, 4.0], [128.5, 250.25], [3.0, 250.25]]),
            np.array([[20, 20], [30, 20], [30, 24], [20, 24.0]])]
    write_pattern_dxf(tmp_path / "p.dxf", outl)
    doc = ezdxf.readfile(tmp_path / "p.dxf")
    assert doc.header["$INSUNITS"] == 4
    ext = bbox.extents(doc.modelspace())
    assert np.allclose([ext.extmin.x, ext.extmin.y, ext.extmax.x, ext.extmax.y], [3.0, 4.0, 128.5, 250.25], atol=1e-6)


def test_svg_is_in_millimetres(tmp_path):
    write_pattern_svg(tmp_path / "p.svg", square_outline(60))
    head = (tmp_path / "p.svg").read_text()[:200]
    assert 'width="70.0mm"' in head and 'height="70.0mm"' in head


@pytest.fixture(scope="module")
def ctx(synth_bare):
    from castless.pipeline import process_scan

    return process_scan(synth_bare, warm_res=None)


def test_splint_pattern(ctx, tmp_path):
    from castless.core.wire import unpack_cmesh
    from castless.geometry.flatten import flat_pattern

    fp = flat_pattern(ctx, DesignParams())
    assert fp.p95_pct < 3.0
    assert len(fp.outlines) == 1 + 2 * DesignParams().straps.count  # outer edge + strap slots
    lo, hi = fp.extents
    w, h = hi - lo
    assert 100 < w < 200 and 200 < h < 300  # ~200 deg of a forearm, MCP plane to 150 mm
    meta = write_pattern_files(tmp_path, fp, "d1")
    for ext in ("pdf", "dxf", "svg", "json", "cmesh"):
        assert (tmp_path / f"pattern.{ext}").exists()
    m = unpack_cmesh((tmp_path / "pattern.cmesh").read_bytes())
    assert m.attrs["flat_uv"].shape == (len(m.V), 2)
    assert meta["warn"] is False


def test_timeline_with_simulated_points():
    tl = build_timeline([("a", "2026-11-28T10:00:00+00:00", 248.0), ("b", "2026-11-28T10:05:00+00:00", 305.0)])
    assert tl.assumed_daily
    real = [p for p in tl.points if not p["simulated"]]
    sim = [p for p in tl.points if p["simulated"]]
    assert len(real) == 2 and len(sim) == 3
    assert all(248 < p["vol_ml"] < 305 for p in sim) and sim[0]["vol_ml"] > sim[-1]["vol_ml"]
    assert tl.ml_per_day < 0 and tl.refit_in_days is not None and tl.refit_in_days > 0
    tl2 = build_timeline([("a", "2026-11-01T10:00:00Z", 300.0), ("b", "2026-11-04T10:00:00Z", 290.0),
                          ("c", "2026-11-08T10:00:00Z", 280.0)])
    assert not tl2.assumed_daily and not any(p["simulated"] for p in tl2.points)
    assert tl2.ml_per_day == pytest.approx(-20 / 7, rel=0.2)
