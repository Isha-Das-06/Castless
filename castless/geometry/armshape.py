"""Typical forearm proportions, for cross-sections whose sides the phone did not see.

A forearm resting on a table touches it, so the section's height is known: table to the top of the
scan. Its width is not, when only the top cap was scanned: the cap is narrower than the arm. The
width is then estimated from the cap's curvature (the ellipse through the cap with that height), held
to the range real forearms have. Forearm and wrist sections are wider than they are deep, roughly
0.55-0.95 depth/width from wrist to elbow (0.72 is used when the cap says nothing). These are broad
anthropometric ranges, not a model of one person: the estimate is labelled "estimated" in the UI.

Only for the forearm and wrist (z >= 0 in ArmFrame): the hand is far flatter.
"""
from __future__ import annotations

import numpy as np

DEPTH_WIDTH_MIN, DEPTH_WIDTH_MAX = 0.55, 0.95
DEPTH_WIDTH_TYPICAL = 0.72
SIDES_SEEN_FRAC = 0.4  # sides count as seen if the scan reaches the lower 40 % of the section height


def sides_seen(ys: np.ndarray, table_y: float) -> bool:
    top = float(np.percentile(ys, 99))
    return float(ys.min()) - table_y <= SIDES_SEEN_FRAC * max(top - table_y, 1e-6)


def section_ellipse(xs: np.ndarray, ys: np.ndarray, table_y: float) -> tuple[float, float, float, float, bool]:
    """(cx, cy, a, b, estimated) for a forearm section resting on the table.

    ``b`` (half height) comes from the table contact; ``a`` (half width) from the visible extent, or,
    when the sides were not seen, from the cap's curvature within typical forearm proportions."""
    top = float(np.percentile(ys, 99))
    b = max((top - table_y) / 2.0, 1.0)
    cy = table_y + b
    x_lo, x_hi = np.percentile(xs, [1, 99])
    cx = float((x_lo + x_hi) / 2)
    a_span = float((x_hi - x_lo) / 2)
    if sides_seen(ys, table_y):
        return cx, cy, a_span, b, False
    t = (ys - cy) / b
    room = 1.0 - t * t
    ok = room > 0.15  # points near the very top say nothing about the width
    if ok.sum() >= 6:
        a_est = float(np.median(np.abs(xs[ok] - cx) / np.sqrt(room[ok])))
    else:
        a_est = b / DEPTH_WIDTH_TYPICAL
    a = float(np.clip(a_est, b / DEPTH_WIDTH_MAX, b / DEPTH_WIDTH_MIN))
    return cx, cy, max(a, a_span), b, True
