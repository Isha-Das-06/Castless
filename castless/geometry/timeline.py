"""Volume history, trend and refit estimate; morph between two scans.

Times come from each scan's ``display_time`` (PATCH /scans/{id}) or its creation time. Scans taken
within the same day (a demo, or synthetic data) are spaced one day apart and the trend is marked
``assumed_daily``. With fewer than three real scans, the curve is extended with points labelled
``simulated`` (swelling resolving exponentially back towards the first scan), drawn dashed in the UI.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

import numpy as np
import trimesh


@dataclass
class TimelineData:
    points: list[dict]  # {scan_id, t, vol_ml, simulated, day}
    ml_per_day: float
    threshold_ml: float
    refit_in_days: float | None
    assumed_daily: bool


def _parse(t: str) -> datetime:
    return datetime.fromisoformat(t.replace("Z", "+00:00"))


def build_timeline(real: list[tuple[str, str, float]], threshold_pct: float = 5.0, tau_days: float = 4.0,
                   n_sim: int = 3) -> TimelineData:
    """``real`` = [(scan_id, iso_time, vol_ml)] in any order."""
    real = sorted(real, key=lambda r: _parse(r[1]))
    if not real:
        return TimelineData([], 0.0, 0.0, None, False)
    t0 = _parse(real[0][1])
    days = np.array([(_parse(t) - t0).total_seconds() / 86400 for _, t, _ in real])
    # all scans on one day (a demo, synthetic data): space them a day apart instead of dividing by minutes
    assumed = len(real) > 1 and days[-1] < 1.0
    if assumed:
        days = np.arange(len(real), dtype=float)
    vols = np.array([v for _, _, v in real])
    pts = [{"scan_id": s, "t": t, "vol_ml": round(float(v), 1), "simulated": False, "day": float(d)}
           for (s, t, v), d in zip(real, days)]
    if len(real) >= 2 and len(real) < 3:
        base, peak, d_peak = vols[0], vols[-1], days[-1]
        for k in range(1, n_sim + 1):
            d = d_peak + k
            v = base + (peak - base) * np.exp(-(d - d_peak) / tau_days)
            pts.append({"scan_id": f"sim{k}", "t": "", "vol_ml": round(float(v), 1), "simulated": True, "day": float(d)})
    dd = np.array([p["day"] for p in pts])
    vv = np.array([p["vol_ml"] for p in pts])
    recent = slice(max(len(pts) - 3, 0), len(pts))
    rate = float(np.polyfit(dd[recent], vv[recent], 1)[0]) if len(pts) >= 2 else 0.0
    ref_vol = float(vols[-1])  # the latest splint was made on the latest real scan
    thr = ref_vol * threshold_pct / 100
    refit = thr / abs(rate) if abs(rate) > 1e-6 else None
    return TimelineData(pts, rate, thr, refit, bool(assumed))


def morph_deltas(base: trimesh.Trimesh, target: trimesh.Trimesh) -> np.ndarray:
    """Per base vertex, the offset to the closest point on ``target`` (both in the same frame)."""
    import open3d as o3d

    sc = o3d.t.geometry.RaycastingScene()
    sc.add_triangles(o3d.core.Tensor(np.asarray(target.vertices, np.float32)),
                     o3d.core.Tensor(np.asarray(target.faces, np.uint32)))
    q = sc.compute_closest_points(o3d.core.Tensor(np.asarray(base.vertices, np.float32)))["points"].numpy()
    d = q - np.asarray(base.vertices)
    d[np.linalg.norm(d, axis=1) > 15] = 0  # no partner (edges of the scanned region)
    return d.astype(np.float32)
