"""Metric scale from an ID-1 card (85.60 x 53.98 mm) seen in a reconstruction without true scale (VGGT).

Give the card's four 3D corners in order around the card (any consistent winding). The scale factor
maps the reconstruction to millimetres; the aspect-ratio error tells you if the corners are wrong.
"""
from __future__ import annotations

import numpy as np

from castless import config


def card_scale(corners: np.ndarray) -> tuple[float, float]:
    """Returns (scale to mm, aspect error fraction)."""
    c = np.asarray(corners, float).reshape(4, 3)
    sides = np.linalg.norm(np.roll(c, -1, axis=0) - c, axis=1)
    long_ = (sides[0] + sides[2]) / 2
    short = (sides[1] + sides[3]) / 2
    if long_ < short:
        long_, short = short, long_
    s_long = config.CARD_W_MM / long_
    s_short = config.CARD_H_MM / short
    scale = (s_long + s_short) / 2
    aspect_err = abs((long_ / short) / (config.CARD_W_MM / config.CARD_H_MM) - 1)
    return float(scale), float(aspect_err)
