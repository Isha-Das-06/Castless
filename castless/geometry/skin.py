"""Fused TSDF surface -> clean skin mesh (world mm), saved under derived/."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import trimesh

from castless.capture.fusion import Fusion, TablePlane, fuse_source


def clean_skin(mesh: trimesh.Trimesh, table: TablePlane | None, clear_mm: float = 2.0,
               smooth_iters: int = 5) -> trimesh.Trimesh:
    if mesh.is_empty:
        return mesh
    m = mesh.copy()
    if table is not None and table.d < 100:  # a real plane (the fallback is 1 km below)
        h = (m.vertices / 1000.0) @ table.n + table.d
        keep_v = h * 1000.0 >= clear_mm
        m.update_faces(keep_v[m.faces].all(axis=1))
        m.remove_unreferenced_vertices()
    parts = m.split(only_watertight=False)
    if len(parts) > 1:
        m = max(parts, key=lambda p: p.area)
    if smooth_iters:
        trimesh.smoothing.filter_taubin(m, lamb=0.5, nu=-0.53, iterations=smooth_iters)
    m.fix_normals()
    return m


def save_skin(scan_folder: Path, skin: trimesh.Trimesh, table: TablePlane | None) -> None:
    d = Path(scan_folder) / "derived"
    d.mkdir(exist_ok=True)
    skin.export(d / "skin_world_mm.ply")
    if table is not None:
        (d / "table_plane.json").write_text(json.dumps(table.to_json(), indent=2))


def load_skin(scan_folder: Path) -> tuple[trimesh.Trimesh, TablePlane | None]:
    d = Path(scan_folder) / "derived"
    skin = trimesh.load(d / "skin_world_mm.ply", process=False)
    tp = d / "table_plane.json"
    table = TablePlane.from_json(json.loads(tp.read_text())) if tp.exists() else None
    return skin, table


def build_skin(scan_folder: Path, fusion: Fusion | None = None, on_frame=None, save: bool = True):
    """Fuse a recorded scan folder (replay) and return (skin_world_mm, table, fusion)."""
    from castless.capture.sources.replay import ReplaySource

    if fusion is None:
        src = ReplaySource(scan_folder, speed=0, load_rgb=False)
        fusion = fuse_source(src, on_frame=on_frame)
    skin = clean_skin(fusion.extract_mesh_mm(), fusion.table)
    if save:
        save_skin(scan_folder, skin, fusion.table)
    return skin, fusion.table, fusion
