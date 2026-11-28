"""Shell = SDF band around the skin, trimmed and cut, then masked marching cubes (plan section 9).

field f < 0 is plastic. Terms (all mm, max = intersection, -g = subtract g):
  band   max(off - d, d - (off + thickness))           off = gap (+ relief, slice 8)
  arc    (|theta| - arc/2) * r                          keeps the dorsal arc
  prox   z - proximal_len                               proximal end
  distal plane through the MCP heads, offset distally   distal end
  thumb  -capsule(thumb_cmc -> thumb_ip, r + clearance)
  slots  -box in (z, s) next to each arc edge           strap slots
  design -2D images in (z, s) (vents, name, stickers)   added by design2d / vents (slice 8)
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import trimesh
from scipy import ndimage

from castless.core.types import DesignParams
from castless.geometry.grid import Grid


@dataclass
class ShellInputs:
    """Everything about the scan the shell needs (in ArmFrame mm)."""

    lm: dict[str, np.ndarray]
    thumb_r: float
    handedness: str = "right"
    R_of_z: callable = None  # z -> mean radius


@dataclass
class DesignLayers:
    """L2 extras: per-active-voxel arrays (len M). None = not used."""

    relief: np.ndarray | None = None  # mm added to the gap (lifts the inner surface)
    emboss: np.ndarray | None = None  # sdf of raised features (name / stickers): < 0 inside
    cut: np.ndarray | None = None  # > 0 where material is removed (vents, cutout stickers)
    info: dict = field(default_factory=dict)


def _capsule_sdf(P, a, b, r):
    ab = b - a
    t = np.clip(((P - a) @ ab) / (ab @ ab), 0, 1)
    return np.linalg.norm(P - (a + t[:, None] * ab), axis=1) - r


def mcp_plane(lm: dict[str, np.ndarray], offset: float) -> tuple[np.ndarray, np.ndarray]:
    """Vertical plane through the index and pinky MCPs, normal pointing distal (-z)."""
    a, b = lm["index_mcp"], lm["pinky_mcp"]
    n = np.cross(b - a, [0.0, 1.0, 0.0])
    n /= np.linalg.norm(n)
    if n[2] > 0:
        n = -n
    p0 = (a + b + lm["middle_mcp"]) / 3 + n * offset
    return p0, n


def slot_centres(p: DesignParams, z_lo: float, z_hi: float) -> list[float]:
    c = p.straps.count
    if c <= 0:
        return []
    # one strap near the proximal end, one over the forearm just above the wrist, more spread between
    a, b = max(z_lo + 25, 25.0), z_hi - 20
    if b <= a:
        return [(z_lo + z_hi) / 2]
    return list(np.linspace(b, a, c)) if c > 1 else [(a + b) / 2]


def shell_field(G: Grid, p: DesignParams, S: ShellInputs, L: DesignLayers | None = None) -> np.ndarray:
    """Field at the active voxels (len M)."""
    L = L or DesignLayers()
    from castless import config

    reach = p.gap_mm + p.thickness_mm + (float(L.relief.max()) if L.relief is not None and len(L.relief) else 0.0)
    if reach > config.BAND_MAX_MM - G.res:
        raise ValueError(f"E_BAD_REQUEST: gap + relief + thickness = {reach:.1f} mm exceeds the "
                         f"{config.BAND_MAX_MM - G.res:.1f} mm design band")
    off = p.gap_mm + (L.relief if L.relief is not None else 0.0)
    d = G.dA
    f = np.maximum(off - d, d - (off + p.thickness_mm))
    if L.emboss is not None:
        f = np.minimum(f, L.emboss)
    half = np.radians(p.arc_deg) / 2
    f = np.maximum(f, (np.abs(G.theta) - half) * np.maximum(G.r, 1.0))
    f = np.maximum(f, G.z - p.proximal_len_mm)
    p0, n = mcp_plane(S.lm, p.distal.plane_offset_mm)
    f = np.maximum(f, (G.P - p0) @ n)
    if p.thumb.mode == "cutout":
        # base to just past the tip: stopping at the IP joint left thin loops of splint around the end
        # of the thumb on a real scan (the thumb tip lies proximal of the distal trim)
        a, tip = S.lm["thumb_cmc"], S.lm["thumb_tip"]
        b = tip + 0.25 * (tip - a)
        f = np.maximum(f, -_capsule_sdf(G.P, a, b, max(S.thumb_r + p.thumb.clearance_mm, 13.0)))
        # keep the first web space (thumb to index) open: a real scan left a solid flap bridging it
        if "index_mcp" in S.lm and "thumb_mcp" in S.lm:
            f = np.maximum(f, -_capsule_sdf(G.P, S.lm["thumb_mcp"], S.lm["index_mcp"], 11.0))
        # and nothing beyond the thumb: distal of its base, everything on the far side of the thumb's
        # axis goes (a ragged stub was left wrapping the outside of the thumb)
        if "middle_mcp" in S.lm:
            a2, t2 = np.array([a[0], a[2]]), np.array([tip[0], tip[2]])
            d2 = t2 - a2
            nrm = np.array([-d2[1], d2[0]]) / max(float(np.linalg.norm(d2)), 1e-6)
            mid = np.array([S.lm["middle_mcp"][0], S.lm["middle_mcp"][2]])
            if (mid - a2) @ nrm > 0:
                nrm = -nrm  # point away from the hand
            side = (G.P[:, [0, 2]] - a2) @ nrm
            distal = (a[2] + 5.0) - G.P[:, 2]
            f = np.maximum(f, np.minimum(side, distal))
    # strap slots, a slot_w wide and slot_len long box in (z, s), 7 mm inside each arc edge
    if p.straps.count > 0:
        R = S.R_of_z(G.z)
        s_edge = half * R - 7.0 - p.straps.slot_w_mm / 2
        z_lo = float(p0[2])
        for zc in slot_centres(p, z_lo, p.proximal_len_mm):
            dz = np.abs(G.z - zc) - p.straps.slot_len_mm / 2
            for sgn in (-1, 1):
                ds = np.abs(G.s - sgn * s_edge) - p.straps.slot_w_mm / 2
                box = np.maximum(dz, ds)
                f = np.maximum(f, -box)
    if L.cut is not None:
        f = np.maximum(f, L.cut)
    return f


def remove_islands(vol: np.ndarray, min_frac: float = 0.02) -> tuple[np.ndarray, int]:
    solid = vol < 0
    lab, n = ndimage.label(solid)
    if n <= 1:
        return vol, 0
    sizes = ndimage.sum_labels(solid, lab, index=np.arange(1, n + 1))
    keep = np.zeros(n + 1, bool)
    keep[1:] = sizes >= max(sizes.max() * min_frac, 1)
    drop = solid & ~keep[lab]
    vol = vol.copy()
    vol[drop] = 1.0
    return vol, int((~keep[1:]).sum())


@dataclass
class ShellResult:
    mesh: trimesh.Trimesh
    islands_removed: int
    vol: np.ndarray | None = None


def build_shell(G: Grid, p: DesignParams, S: ShellInputs, L: DesignLayers | None = None,
                keep_vol: bool = False) -> ShellResult:
    from skimage.measure import marching_cubes

    fA = shell_field(G, p, S, L)
    vol = np.ones(G.dims, np.float32)
    vol.ravel()[G.idx] = fA
    vol, islands = remove_islands(vol)
    # pad so the surface always closes
    vol[0, :, :] = vol[-1, :, :] = 1
    vol[:, 0, :] = vol[:, -1, :] = 1
    vol[:, :, 0] = vol[:, :, -1] = 1
    # exact zeros at grid vertices make marching cubes emit degenerate, non-manifold pieces
    vol[vol == 0] = 1e-5
    np.nan_to_num(vol, copy=False, nan=1.0)
    if not (vol < 0).any():
        raise ValueError("E_EMPTY_FIELD: the design removes the whole shell")
    mask = ndimage.binary_dilation(G.active, iterations=2)
    V, F, _, _ = marching_cubes(vol, 0.0, spacing=(G.res,) * 3, mask=mask, allow_degenerate=False)
    V = V + G.origin
    m = trimesh.Trimesh(V, F[:, ::-1], process=True)
    if not m.is_watertight:
        # skimage's marching cubes can leave a few open edges on 1-voxel bridges (slot next to a rim)
        trimesh.repair.fill_holes(m)
    if m.volume < 0:
        m.invert()
    return ShellResult(m, islands, vol if keep_vol else None)
