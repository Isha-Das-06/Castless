"""Mesh exports (STL / 3MF / GLB / cmesh) and the print estimate."""
from __future__ import annotations

from pathlib import Path

import numpy as np
import trimesh

from castless import config
from castless.core.types import DesignMetrics, SlicerEstimate
from castless.core.wire import mesh_to_glb, pack_cmesh


def metrics(mesh: trimesh.Trimesh, min_wall_mm: float, vents: int = 0) -> DesignMetrics:
    vol_cm3 = float(abs(mesh.volume) / 1000.0)
    return DesignMetrics(volume_cm3=round(vol_cm3, 2), grams=round(vol_cm3 * config.PLA_DENSITY_G_CM3, 1),
                         vents=vents, min_wall_mm=round(min_wall_mm, 2))


def print_estimate(mesh: trimesh.Trimesh, layer_mm: float = 0.2) -> SlicerEstimate:
    """Without PrusaSlicer: solid PLA at a fixed volumetric rate. Flagged ``estimated``."""
    vol = float(abs(mesh.volume))
    height = float(mesh.extents.max())  # printed standing on its proximal end is worst case
    layers = int(np.ceil(min(mesh.extents) / layer_mm))
    minutes = vol / config.PRINT_RATE_MM3_PER_MIN + layers * 0.15
    _ = height
    return SlicerEstimate(print_min=round(minutes, 1), grams=round(vol / 1000 * config.PLA_DENSITY_G_CM3, 1),
                          layers=layers, estimated=True)


def write_mesh_files(folder: Path, mesh: trimesh.Trimesh, attrs: dict | None = None, design_id: str = "",
                     formats=("stl", "3mf", "glb", "cmesh")) -> dict[str, Path]:
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    out = {}
    if "stl" in formats:
        out["stl"] = folder / "shell.stl"
        mesh.export(out["stl"])
    if "3mf" in formats:
        try:
            out["3mf"] = folder / "shell.3mf"
            mesh.export(out["3mf"])
        except Exception:  # optional dependency missing
            out.pop("3mf", None)
    if "glb" in formats:
        out["glb"] = folder / "shell.glb"
        out["glb"].write_bytes(mesh_to_glb(mesh.vertices, mesh.faces, max_faces=config.GLB_MAX_TRIANGLES))
    if "cmesh" in formats:
        out["cmesh"] = folder / "shell.cmesh"
        out["cmesh"].write_bytes(pack_cmesh(mesh.vertices, mesh.faces, attrs or {}, kind="shell", id=design_id))
    return out


# ------------------------------------------------------------------ flat pattern files

MM_TO_PT = 72.0 / 25.4
SCALE_SQUARE_MM = 50.0
RULER_MM = 100.0


def _page_for(w_mm: float, h_mm: float) -> tuple[str, tuple[float, float]]:
    from reportlab.lib.pagesizes import A3, A4

    for name, (pw, ph) in (("A4", A4), ("A3", A3)):
        if w_mm + 30 <= pw / MM_TO_PT and h_mm + 95 <= ph / MM_TO_PT:
            return name, (pw, ph)
    return "custom", ((w_mm + 40) * MM_TO_PT, (h_mm + 110) * MM_TO_PT)


def write_pattern_pdf(path: Path, outlines: list[np.ndarray], title: str = "", compress: bool = True) -> dict:
    """1:1 pattern: 1 mm = 72/25.4 pt. A 50 mm check square and a 100 mm ruler are drawn below."""
    from reportlab.pdfgen import canvas

    pts = np.vstack(outlines)
    lo, hi = pts.min(0), pts.max(0)
    w, h = hi - lo
    page_name, (pw, ph) = _page_for(w, h)
    c = canvas.Canvas(str(path), pagesize=(pw, ph), pageCompression=1 if compress else 0)
    c.setTitle(f"Castless pattern {title}".strip())
    margin = 15 * MM_TO_PT
    ox = (pw - w * MM_TO_PT) / 2 - lo[0] * MM_TO_PT
    oy = ph - margin - h * MM_TO_PT - lo[1] * MM_TO_PT
    c.setLineWidth(0.6)
    for o in outlines:
        p = c.beginPath()
        p.moveTo(ox + o[0, 0] * MM_TO_PT, oy + o[0, 1] * MM_TO_PT)
        for x, y in o[1:]:
            p.lineTo(ox + x * MM_TO_PT, oy + y * MM_TO_PT)
        p.close()
        c.drawPath(p, stroke=1, fill=0)
    sq = SCALE_SQUARE_MM * MM_TO_PT
    x0, y0 = margin, margin + 12 * MM_TO_PT
    c.setLineWidth(0.8)
    c.rect(x0, y0, sq, sq, stroke=1, fill=0)
    c.setFont("Helvetica", 9)
    c.drawString(x0, y0 + sq + 4, "50 mm x 50 mm: measure this square before cutting")
    rx = x0 + sq + 15 * MM_TO_PT
    c.line(rx, y0, rx + RULER_MM * MM_TO_PT, y0)
    for mm in range(0, int(RULER_MM) + 1):
        tick = 4 if mm % 10 == 0 else (2.5 if mm % 5 == 0 else 1.5)
        c.line(rx + mm * MM_TO_PT, y0, rx + mm * MM_TO_PT, y0 + tick * MM_TO_PT)
        if mm % 10 == 0:
            c.drawString(rx + mm * MM_TO_PT - 3, y0 + 6 * MM_TO_PT, str(mm))
    c.setFont("Helvetica-Bold", 11)
    c.drawString(margin, margin, "PRINT AT 100% (actual size, no fit-to-page)")
    c.setFont("Helvetica", 9)
    c.drawRightString(pw - margin, margin, f"Castless {title}  {page_name}")
    c.showPage()
    c.save()
    return {"page": page_name, "square_pt": sq, "width_mm": float(w), "height_mm": float(h)}


def write_pattern_dxf(path: Path, outlines: list[np.ndarray]) -> None:
    import ezdxf

    doc = ezdxf.new("R2010", units=4)  # 4 = millimetres
    doc.header["$INSUNITS"] = 4
    doc.header["$MEASUREMENT"] = 1
    msp = doc.modelspace()
    for i, o in enumerate(outlines):
        msp.add_lwpolyline([(float(x), float(y)) for x, y in o], close=True,
                           dxfattribs={"layer": "OUTLINE" if i == 0 else "CUTOUTS"})
    doc.saveas(str(path))


def write_pattern_svg(path: Path, outlines: list[np.ndarray], distortion_p95_pct: float = 0.0) -> None:
    pts = np.vstack(outlines)
    lo, hi = pts.min(0) - 5, pts.max(0) + 5
    w, h = hi - lo

    def poly(o):
        # flip y: SVG y grows downwards
        return " ".join(f"{x - lo[0]:.2f},{hi[1] - y:.2f}" for x, y in o)

    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{w:.1f}mm" height="{h:.1f}mm" '
             f'viewBox="0 0 {w:.2f} {h:.2f}">',
             f'<title>Castless flat pattern (p95 area distortion {distortion_p95_pct:.1f}%)</title>']
    path_d = " ".join("M " + " L ".join(poly(o).split()) + " Z" for o in outlines)
    parts.append(f'<path d="{path_d}" fill="#EDE8DF" fill-rule="evenodd" stroke="#14171C" stroke-width="0.5"/>')
    parts.append("</svg>")
    Path(path).write_text("\n".join(parts), encoding="utf-8")


def write_pattern_files(folder: Path, fp, design_id: str = "") -> dict:
    """pattern.{pdf,dxf,svg,json,cmesh}; the cmesh carries flat_uv for the unroll morph."""
    import json as _json

    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    info = write_pattern_pdf(folder / "pattern.pdf", fp.outlines, design_id)
    write_pattern_dxf(folder / "pattern.dxf", fp.outlines)
    write_pattern_svg(folder / "pattern.svg", fp.outlines, fp.p95_pct)
    lo, hi = fp.extents
    meta = {"design_id": design_id, "method": fp.method, "distortion_p95_pct": round(fp.p95_pct, 2),
            "warn": fp.p95_pct > 3.0, "extents_mm": [float(hi[0] - lo[0]), float(hi[1] - lo[1])],
            "outlines": [o.round(3).tolist() for o in fp.outlines], "pdf": info}
    (folder / "pattern.json").write_text(_json.dumps(meta), encoding="utf-8")
    dist_v = np.zeros(len(fp.V), np.float32)
    np.add.at(dist_v, fp.F.ravel(), np.repeat(np.abs(fp.distortion), 3))
    cnt = np.bincount(fp.F.ravel(), minlength=len(fp.V)).clip(1)
    (folder / "pattern.cmesh").write_bytes(pack_cmesh(fp.V, fp.F, {"flat_uv": fp.uv.astype(np.float32),
                                                                    "distortion": dist_v / cnt * 100},
                                                      kind="pattern", id=design_id))
    return meta
