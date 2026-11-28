"""The 2D design layer (decision 1.3): features drawn as images in unwrapped arm space.

Rows are z (along the forearm), columns are s = theta * R(z) (arc length, theta = 0 dorsal), at
0.5 mm. A bilinear lookup at each active voxel's (z, s) lifts an image onto the voxel grid, so a
feature becomes a radial prism through the wall. Images are cached per parameter subset (L2), so a
slider only rebuilds what it touches.

Images: trim mask -> support map (edges, straps, wrist band, relief, name, stickers) -> vents;
name text and sticker shapes as signed distance fields (embossed or cut through).
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from scipy.ndimage import distance_transform_edt, map_coordinates

from castless import config
from castless.core.cache import param_hash
from castless.core.types import DesignParams, Sticker
from castless.geometry.landmarks import radial_sign
from castless.geometry.relief import relief_centres, relief_field
from castless.geometry.shell import DesignLayers, mcp_plane, slot_centres
from castless.geometry.vents import vent_image

RES = config.DESIGN_IMG_RES_MM
FONT = config.ASSETS_DIR / "fonts" / "AtkinsonHyperlegibleNext-Bold.woff"
STICKER_SHAPES = ("star", "heart", "circle", "bolt", "flower", "paw")


@dataclass
class Domain:
    z0: float
    s0: float
    nz: int
    ns: int
    Z: np.ndarray  # (nz, ns) pixel-centre z
    S: np.ndarray  # (nz, ns) pixel-centre s

    def lookup(self, img: np.ndarray, z: np.ndarray, s: np.ndarray, order: int = 1) -> np.ndarray:
        q = np.vstack([(np.asarray(z) - self.z0) / RES, (np.asarray(s) - self.s0) / RES])
        return map_coordinates(img, q, order=order, mode="nearest")


def domain(ctx, G) -> Domain:
    key = f"dom_{G.res}"
    d = ctx.l2.get(key)
    if d is None:
        z0, z1 = float(G.z.min()), float(G.z.max())
        smax = float(np.abs(G.s).max()) + 2
        zs = np.arange(z0, z1 + RES, RES)
        ss = np.arange(-smax, smax + RES, RES)
        Z, S = np.meshgrid(zs, ss, indexing="ij")
        d = Domain(z0, -smax, len(zs), len(ss), Z, S)
        ctx.l2.put(key, d)
    return d


def arm_points(ctx, Z: np.ndarray, S: np.ndarray) -> np.ndarray:
    """Approximate skin points for (z, s) pixels (ellipse of the profile)."""
    prof = ctx.prof
    R = prof.at(Z, "R")
    phi = S / np.maximum(R, 1.0)
    x = prof.at(Z, "cx") + prof.at(Z, "a") * np.sin(phi)
    y = prof.at(Z, "cy") + prof.at(Z, "b") * np.cos(phi)
    return np.stack([x, y, Z], -1)


def _trim_mask(ctx, p: DesignParams, dom: Domain) -> np.ndarray:
    prof = ctx.prof
    R = prof.at(dom.Z, "R")
    half = np.radians(p.arc_deg) / 2
    inside = (np.abs(dom.S) <= half * R) & (dom.Z <= p.proximal_len_mm)
    P = arm_points(ctx, dom.Z, dom.S)
    p0, n = mcp_plane(ctx.lm, p.distal.plane_offset_mm)
    inside &= ((P - p0) @ n) <= 0
    if p.thumb.mode == "cutout":
        a, b = ctx.lm["thumb_cmc"], ctx.lm["thumb_ip"]
        ab = b - a
        t = np.clip(((P - a) @ ab) / (ab @ ab), 0, 1)
        dist = np.linalg.norm(P - (a + t[..., None] * ab), axis=-1)
        inside &= dist > ctx.thumb_r + p.thumb.clearance_mm
    if p.straps.count > 0:
        s_edge = half * R - 7.0 - p.straps.slot_w_mm / 2
        for zc in slot_centres(p, float(p0[2]), p.proximal_len_mm):
            inz = np.abs(dom.Z - zc) < p.straps.slot_len_mm / 2
            for sgn in (-1, 1):
                inside &= ~(inz & (np.abs(dom.S - sgn * s_edge) < p.straps.slot_w_mm / 2))
    return inside


def _sdf(mask: np.ndarray) -> np.ndarray:
    """Signed distance in mm, negative inside the mask."""
    if not mask.any():
        return np.full(mask.shape, 1e3, np.float32)
    out = distance_transform_edt(~mask) * RES
    inn = distance_transform_edt(mask) * RES
    return (out - inn).astype(np.float32)


# ------------------------------------------------------------------ name


def _name_mask(ctx, p: DesignParams, dom: Domain) -> np.ndarray | None:
    text = p.name.text.strip()
    if not text:
        return None
    from PIL import Image, ImageDraw, ImageFont

    px_h = max(int(round(p.name.height_mm / RES)), 8)
    try:
        font = ImageFont.truetype(str(FONT), px_h)
    except OSError:
        font = ImageFont.load_default()
    l, t, r, b = font.getbbox(text)
    img = Image.new("L", (r - l + 4, b - t + 4), 0)
    ImageDraw.Draw(img).text((2 - l, 2 - t), text, fill=255, font=font)
    glyph = np.asarray(img) > 127  # rows: text height, cols: text length
    # text runs along z (wrist -> elbow), letters stand up across s
    glyph = glyph.T[:, ::-1]
    gz, gs = glyph.shape
    prof = ctx.prof
    z_c = 0.55 * p.proximal_len_mm
    R = float(prof.at(z_c, "R"))
    half = np.radians(p.arc_deg) / 2
    rs = radial_sign(ctx.lm, ctx.handedness)
    if p.name.side == "dorsal":
        s_c = 0.0
    else:
        side = rs if p.name.side == "radial" else -rs
        s_c = side * (half * R - 10.0 - p.name.height_mm / 2)
        if side < 0:
            glyph = glyph[::-1, ::-1]  # keep it readable from that side
    iz0 = int(round((z_c - dom.z0) / RES)) - gz // 2
    is0 = int(round((s_c - dom.s0) / RES)) - gs // 2
    mask = np.zeros((dom.nz, dom.ns), bool)
    z_lo, s_lo = max(iz0, 0), max(is0, 0)
    z_hi, s_hi = min(iz0 + gz, dom.nz), min(is0 + gs, dom.ns)
    if z_hi <= z_lo or s_hi <= s_lo:
        return None
    mask[z_lo:z_hi, s_lo:s_hi] = glyph[z_lo - iz0:z_hi - iz0, s_lo - is0:s_hi - is0]
    return mask


# ------------------------------------------------------------------ stickers


def sticker_zs(ctx, st: Sticker) -> tuple[float, float]:
    prof = ctx.prof
    x, y, z = st.pos_mm
    th = np.arctan2(x - prof.at(z, "cx"), y - prof.at(z, "cy"))
    return float(z), float(th * prof.at(z, "R"))


def shape_sdf(design: str, q: np.ndarray, r: float) -> np.ndarray:
    """Signed distance (mm) of a sticker shape of radius r centred at the origin of q (..., 2)."""
    x, y = q[..., 0], q[..., 1]
    rad = np.hypot(x, y)
    ang = np.arctan2(y, x)
    if design == "circle":
        return rad - r
    if design == "star":
        k = np.pi / 5
        m = np.abs(((ang + np.pi / 2) % (2 * k)) - k) / k
        return rad - r * (1 - 0.55 * m)
    if design == "heart":
        t = ang + np.pi / 2
        rr = r * 0.62 * (1.4 - np.abs(np.sin(t)) * 0.35 + 0.35 * np.cos(t))
        return rad - rr
    if design == "flower":
        return rad - r * (0.72 + 0.28 * np.cos(6 * ang))
    if design == "bolt":
        return np.maximum(np.abs(x * 0.9 + y * 0.45) - r * 0.28, np.abs(y) - r)
    if design == "paw":
        pad = np.hypot(x, y + 0.25 * r) - 0.5 * r
        toes = [np.hypot(x - dx * r, y - 0.55 * r) - 0.2 * r for dx in (-0.45, -0.15, 0.15, 0.45)]
        return np.minimum.reduce([pad] + toes)
    return rad - r


def _sticker_sdfs(ctx, stickers: list[Sticker], dom: Domain) -> tuple[np.ndarray | None, np.ndarray | None]:
    emb, cut = None, None
    for st in stickers:
        zc, sc = sticker_zs(ctx, st)
        c, s_ = np.cos(np.radians(st.rot_deg)), np.sin(np.radians(st.rot_deg))
        dz, ds = dom.Z - zc, dom.S - sc
        q = np.stack([c * ds + s_ * dz, -s_ * ds + c * dz], -1)
        d = shape_sdf(st.design if st.design in STICKER_SHAPES else "star", q, st.size_mm / 2).astype(np.float32)
        if st.mode == "cutout":
            cut = d if cut is None else np.minimum(cut, d)
        else:
            emb = d if emb is None else np.minimum(emb, d)
    return emb, cut


def _marker_strokes(ctx) -> list[np.ndarray]:
    p = Path(ctx.folder) / "derived" / "marker_strokes.json"
    if not p.exists():
        return []
    return [np.array(s, float) for s in json.loads(p.read_text()).get("strokes_zs", []) if len(s) >= 2]


# ------------------------------------------------------------------ assemble


def layers(ctx, G, p: DesignParams) -> DesignLayers:
    dom = domain(ctx, G)
    trim_keys = {k: getattr(p, k).model_dump() if hasattr(getattr(p, k), "model_dump") else getattr(p, k)
                 for k in ("arc_deg", "distal", "proximal_len_mm", "thumb", "straps")}
    k_relief = param_hash({"r": p.relief, "res": G.res})
    k_feat = param_hash({"name": p.name, "st": [s.model_dump() for s in p.stickers], "res": G.res})
    k_support = param_hash({"t": trim_keys, "r": p.relief, "f": k_feat, "res": G.res})
    k_vents = param_hash({"v": p.vents, "s": k_support})

    def cached(key, make):
        v = ctx.l2.get(key)
        if v is None:
            v = make()
            ctx.l2.put(key, v)
        return v

    centres = cached(f"rc_{param_hash(p.relief)}", lambda: relief_centres(ctx, p.relief) if p.relief.on else [])
    relief_v = cached(f"rv_{k_relief}", lambda: relief_field(G.P, centres, p.relief))
    name_mask = cached(f"nm_{param_hash(p.name)}_{G.res}", lambda: _name_mask(ctx, p, dom))
    emb_st, cut_st = cached(f"st_{k_feat}", lambda: _sticker_sdfs(ctx, p.stickers, dom))

    def make_support():
        inside = _trim_mask(ctx, p, dom)
        edge = distance_transform_edt(inside) * RES
        sup = np.clip(1 - (edge - 5.0) / 8.0, 0, 1)  # solid 5 mm rim, then fading over 8 mm
        sup = np.maximum(sup, np.clip(1 - (np.abs(dom.Z) - 15) / 5, 0, 1))  # wrist band
        if centres:
            rel = relief_field(arm_points(ctx, dom.Z, dom.S).reshape(-1, 3), centres, p.relief).reshape(dom.Z.shape)
            sup = np.maximum(sup, (rel > 0.3).astype(float))
        for m in (name_mask, None if emb_st is None else emb_st < 3.0, None if cut_st is None else cut_st < 3.0):
            if m is not None:
                grown = distance_transform_edt(~m) * RES < 3.0
                sup = np.maximum(sup, grown.astype(float))
        sup[~inside] = 1.0
        return sup.astype(np.float32)

    support = cached(f"sup_{k_support}", make_support)
    hole_img, n_cells = cached(f"vent_{k_vents}", lambda: vent_image(dom.Z, dom.S, support, p.vents,
                                                                      _marker_strokes(ctx)))

    cut = dom.lookup(hole_img, G.z, G.s) if p.vents.on else None
    if cut_st is not None:
        c2 = -dom.lookup(cut_st, G.z, G.s)
        cut = c2 if cut is None else np.maximum(cut, c2)
    emboss = None
    outer = p.gap_mm + relief_v + p.thickness_mm
    feats = []
    if name_mask is not None:
        feats.append((cached(f"ns_{param_hash(p.name)}_{G.res}", lambda: _sdf(name_mask)), p.name.depth_mm))
    if emb_st is not None:
        feats.append((emb_st, 1.0))
    for sdf_img, depth in feats:
        ds = dom.lookup(sdf_img, G.z, G.s)
        e = np.maximum(np.maximum(G.dA - (outer + depth), (outer - 0.4) - G.dA), ds)
        emboss = e if emboss is None else np.minimum(emboss, e)

    def support_fn(V: np.ndarray) -> np.ndarray:
        prof = ctx.prof
        z = V[:, 2]
        th = np.arctan2(V[:, 0] - prof.at(z, "cx"), V[:, 1] - prof.at(z, "cy"))
        return dom.lookup(support, z, th * prof.at(z, "R"))

    return DesignLayers(relief=relief_v if p.relief.on else None, emboss=emboss, cut=cut,
                        info={"vents": n_cells, "support_fn": support_fn})
