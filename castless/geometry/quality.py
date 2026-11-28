"""How good is this scan? Plain checks with a fix for each, shown on the Scan step.

Learned from the first real iPhone scan: only the top of the forearm was seen (no side passes),
~17 % of frames had nothing usable (phone too far or pointing away), the hand appeared in a quarter
of the frames and the thumb tip was never seen.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np


def _read(p: Path):
    try:
        return json.loads(p.read_text())
    except (OSError, ValueError):
        return None


def scan_quality(ctx) -> list[dict]:
    from castless.geometry.armshape import sides_seen
    from castless.geometry.measure import _longest_loop

    d = Path(ctx.folder) / "derived"
    checks: list[dict] = []

    # 1. sides: share of forearm sections (20-120 mm from the wrist) scanned down the sides
    seen, total = 0, 0
    for z in np.arange(20.0, 121.0, 10.0):
        loop = _longest_loop(ctx.skin_arm, float(z))
        if loop is None:
            continue
        total += 1
        if loop[1] or sides_seen(loop[0][:, 1], ctx.table_y):
            seen += 1
    pct = 100.0 * seen / total if total else 0.0
    checks.append({"id": "sides", "label": "Sides of the forearm", "ok": pct >= 60,
                   "value": f"{pct:.0f} % scanned",
                   "tip": "Lower the phone to table height and tilt it about 45° to sweep along each side."})

    # 2. length of forearm captured
    z_max = float(np.asarray(ctx.skin_arm.vertices)[:, 2].max()) if len(ctx.skin_arm.vertices) else 0.0
    checks.append({"id": "length", "label": "Forearm length", "ok": z_max >= 130,
                   "value": f"{z_max / 10:.0f} cm from the wrist",
                   "tip": "Start the sweep just above the elbow."})

    # 3. wasted frames (too far / pointing away)
    st = _read(d / "fusion_stats.json")
    if st and st.get("seen"):
        empty = 100.0 * st.get("rejected_empty", 0) / max(st["seen"], 1)
        checks.append({"id": "distance", "label": "Phone distance", "ok": empty <= 12,
                       "value": f"{empty:.0f} % of frames unusable",
                       "tip": "Keep the phone 25–40 cm from the arm and pointed at it the whole time."})

    # 4. hand and thumb seen
    lm = ctx.landmarks
    if lm.source == "mediapipe":
        checks.append({"id": "hand", "label": "Hand found", "ok": lm.confidence >= 0.5,
                       "value": f"{lm.confidence * 100:.0f} % confident",
                       "tip": "Hold the phone over the back of the hand for a few seconds, fingers together."})
        est = _read(d / "landmarks_estimated.json") or []
        thumb_missing = any(k.startswith("thumb") for k in est)
        checks.append({"id": "thumb", "label": "Thumb seen", "ok": not thumb_missing,
                       "value": "estimated" if thumb_missing else "seen",
                       "tip": "Keep the whole thumb in view, slightly away from the hand."})
    return checks
