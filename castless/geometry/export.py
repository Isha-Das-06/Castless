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
