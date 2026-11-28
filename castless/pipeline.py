"""High-level pipeline: process_scan, preview_design, finalize_design (compare in slice 6).

Cache layers (plan section 6):
  L0 per scan       skin, landmarks, ArmFrame, profile        ScanContext (process_scan)
  L1 per (scan,res) signed distance band grid                  ScanContext.grid(res)
  L2 per param set  design layers (relief, vents, name, ...)   ScanContext.layers(...)  (slice 8)
  L3                LRU of 8 finished meshes by param hash     ScanContext.meshes
"""
from __future__ import annotations

import json
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

import numpy as np
import trimesh

from castless import config
from castless.core import xform
from castless.core.cache import LRU, param_hash
from castless.core.scanio import ScanReader, write_json
from castless.core.types import ArmFrame, DesignMetrics, DesignParams, Landmarks, ValidationReport
from castless.geometry import landmarks as lmmod
from castless.geometry.export import metrics as mesh_metrics
from castless.geometry.export import write_mesh_files
from castless.geometry.grid import Grid, build_grid
from castless.geometry.landmarks import Profile
from castless.geometry.shell import DesignLayers, ShellInputs, build_shell, mcp_plane
from castless.geometry.skin import build_skin, load_skin
from castless.geometry.validate import validate

Emit = Callable[[str, str, Optional[float]], None]


def _noop(step: str, state: str, ms: float | None = None) -> None:
    pass


class Timer:
    def __init__(self, emit: Emit, step: str):
        self.emit, self.step = emit, step

    def __enter__(self):
        self.t0 = time.perf_counter()
        self.emit(self.step, "start", None)
        return self

    def __exit__(self, et, ev, tb):
        ms = (time.perf_counter() - self.t0) * 1000
        self.emit(self.step, "fail" if et else "done", round(ms, 1))
        return False


@dataclass
class DesignResult:
    mesh: trimesh.Trimesh
    validation: ValidationReport
    metrics: DesignMetrics
    attrs: dict
    params_hash: str
    quality: str
    ms: float = 0.0


@dataclass
class ScanContext:
    folder: Path
    scan_id: str
    landmarks: Landmarks
    arm: ArmFrame
    prof: Profile
    table_y: float
    skin_arm: trimesh.Trimesh
    handedness: str = "right"
    thumb_r: float = 10.0
    grids: dict = field(default_factory=dict)
    meshes: LRU = field(default_factory=lambda: LRU(config.MESH_LRU))
    l2: LRU = field(default_factory=lambda: LRU(32))
    lock: threading.RLock = field(default_factory=threading.RLock)

    @property
    def T_world_arm(self) -> np.ndarray:
        return np.array(self.arm.T_world_arm)

    @property
    def lm(self) -> dict[str, np.ndarray]:
        return lmmod.landmarks_array(self.landmarks)

    def z_range(self) -> tuple[float, float]:
        lm = self.lm
        z_mcp = min(lm["index_mcp"][2], lm["middle_mcp"][2], lm["pinky_mcp"][2])
        z_min = z_mcp - 42.0  # DistalParams.plane_offset_mm max is 40
        z_max = min(float(self.skin_arm.vertices[:, 2].max()), 262.0)
        return z_min, z_max

    def grid(self, res: float) -> Grid:
        """L1 grid, built once per resolution. The lock spans check-build-store so two threads never
        build the same grid (a duplicate build would blow the regen budget)."""
        key = round(float(res), 3)
        with self.lock:
            if key in self.grids:
                return self.grids[key]
            z0, z1 = self.z_range()
            coarse_res = 3.0
            if key == coarse_res:
                g = build_grid(self.skin_arm, self.prof, coarse_res, z0, z1)
            else:
                g = build_grid(self.skin_arm, self.prof, key, z0, z1, coarse=self.grid(coarse_res))
            self.grids[key] = g
            return g

    def radial(self, P: np.ndarray) -> np.ndarray:
        """Unit vectors from the arm axis (profile centre at each z) to P, in the cross-section plane."""
        z = P[:, 2]
        d = np.column_stack([P[:, 0] - self.prof.at(z, "cx"), P[:, 1] - self.prof.at(z, "cy"), np.zeros(len(P))])
        return d / np.maximum(np.linalg.norm(d, axis=1, keepdims=True), 1e-9)

    def shell_inputs(self) -> ShellInputs:
        prof = self.prof
        return ShellInputs(lm=self.lm, thumb_r=self.thumb_r, handedness=self.handedness,
                           R_of_z=lambda z: np.interp(z, prof.z, prof.R))


# ------------------------------------------------------------------ L0


def _save_l0(ctx: ScanContext) -> None:
    d = ctx.folder / "derived"
    write_json(d / "landmarks.json", ctx.landmarks.model_dump(mode="json"))
    write_json(d / "arm_frame.json", ctx.arm.model_dump(mode="json") | {"table_y_mm": ctx.table_y,
                                                                         "thumb_r_mm": ctx.thumb_r})
    ctx.prof.save(d / "profile.npz")
    ctx.skin_arm.export(d / "skin_arm_mm.ply")


def load_context(folder: Path) -> ScanContext | None:
    d = Path(folder) / "derived"
    need = ["landmarks.json", "arm_frame.json", "profile.npz", "skin_arm_mm.ply"]
    if not all((d / n).exists() for n in need):
        return None
    af = json.loads((d / "arm_frame.json").read_text())
    table_y, thumb_r = af.pop("table_y_mm"), af.pop("thumb_r_mm")
    arm = ArmFrame.model_validate(af)
    return ScanContext(Path(folder), Path(folder).name,
                       Landmarks.model_validate(json.loads((d / "landmarks.json").read_text())), arm,
                       Profile.load(d / "profile.npz"), table_y,
                       trimesh.load(d / "skin_arm_mm.ply", process=False), arm.handedness, thumb_r)


def process_scan(folder: Path, handedness: str | None = None, emit: Emit = _noop, force: bool = False,
                 manual: dict | None = None, warm_res: float | None = config.DRAFT_RES_MM) -> ScanContext:
    """Skin -> landmarks -> ArmFrame -> L1 grid. Everything lands in derived/."""
    folder = Path(folder)
    if not force and manual is None:
        ctx = load_context(folder)
        if ctx is not None:
            if warm_res:
                ctx.grid(warm_res)
            return ctx
    if handedness is None:
        sess = folder.parent.parent / "session.json"
        handedness = json.loads(sess.read_text()).get("handedness", "right") if sess.exists() else "right"
    with Timer(emit, "fuse"):
        if not force and (folder / "derived/skin_world_mm.ply").exists():
            skin_w, table = load_skin(folder)
        else:
            skin_w, table, _ = build_skin(folder)
        if skin_w.is_empty:
            raise RuntimeError("E_LOW_COVERAGE: fusion produced no skin")
        if table is None:
            raise RuntimeError("E_LOW_COVERAGE: no table plane found; rest the arm on a flat table")
    with Timer(emit, "landmarks"):
        landmarks, arm, prof, table_y = lmmod.locate(folder, skin_w, table, handedness, manual=manual)
        T = np.array(arm.T_world_arm)
        skin_arm = trimesh.Trimesh(xform.apply(xform.inv(T), skin_w.vertices), skin_w.faces, process=False)
        lm = lmmod.landmarks_array(landmarks)
        ctx = ScanContext(folder, folder.name, landmarks, arm, prof, table_y, skin_arm, arm.handedness,
                          lmmod.thumb_radius(np.asarray(skin_arm.vertices), lm))
        _save_l0(ctx)
    if warm_res:
        ctx.grid(warm_res)
    return ctx


# ------------------------------------------------------------------ designs


def design_layers(ctx: ScanContext, G: Grid, p: DesignParams) -> DesignLayers:
    """L2 hook; relief, vents, name and stickers arrive in slice 8."""
    try:
        from castless.geometry import design2d
    except ImportError:
        return DesignLayers()
    return design2d.layers(ctx, G, p)


def preview_design(ctx: ScanContext, p: DesignParams, quality: str = "draft", emit: Emit = _noop) -> DesignResult:
    res = p.res_mm if quality == "draft" else config.FINAL_RES_MM
    key = param_hash({"p": p, "q": quality, "res": res})
    hit = ctx.meshes.get(key)
    if hit is not None:
        return hit
    t0 = time.perf_counter()
    G = ctx.grid(res)
    with Timer(emit, "shell"):
        L = design_layers(ctx, G, p)
        out = build_shell(G, p, ctx.shell_inputs(), L)
    with Timer(emit, "validate"):
        mesh, rep = validate(out.mesh, p.thickness_mm, out.islands_removed,
                             wall_samples=1500 if quality == "draft" else 6000, radial=ctx.radial)
    # gap_mm = splint-to-skin gap under each vertex: inner vertices sit at d = gap (+ relief),
    # outer ones one wall further out, so subtract the wall there
    d = G.sample_d(mesh.vertices)
    outer = d > p.gap_mm + p.thickness_mm / 2
    gap = np.where(outer, d - p.thickness_mm, d).astype(np.float32)
    support = L.info.get("support_fn")
    attrs = {"gap_mm": gap,
             "support": (support(mesh.vertices) if support else np.zeros(len(mesh.vertices))).astype(np.float32)}
    result = DesignResult(mesh, rep, mesh_metrics(mesh, rep.min_wall_mm, L.info.get("vents", 0)), attrs, key,
                          quality, (time.perf_counter() - t0) * 1000)
    ctx.meshes.put(key, result)
    return result


def finalize_design(ctx: ScanContext, p: DesignParams, out_dir: Path, design_id: str,
                    emit: Emit = _noop) -> tuple[DesignResult, dict[str, Path]]:
    r = preview_design(ctx, p, "final", emit)
    with Timer(emit, "export"):
        files = write_mesh_files(out_dir, r.mesh, r.attrs, design_id)
        write_json(Path(out_dir) / "params.json", p.model_dump(mode="json"))
        write_json(Path(out_dir) / "validation.json", r.validation.model_dump(mode="json", by_alias=True))
        write_json(Path(out_dir) / "metrics.json", r.metrics.model_dump(mode="json"))
        write_json(Path(out_dir) / "source.json", {"scan_folder": str(ctx.folder), "scan_id": ctx.scan_id})
    return r, files


def mcp_plane_z(ctx: ScanContext, p: DesignParams) -> float:
    p0, _ = mcp_plane(ctx.lm, p.distal.plane_offset_mm)
    return float(p0[2])


def wrist_circ_mm(ctx: ScanContext) -> float:
    """Wrist circumference (ellipse from the profile at z = 0)."""
    a, b = ctx.prof.at(0.0, "a"), ctx.prof.at(0.0, "b")
    return float(2 * np.pi * ctx.prof.at(0.0, "R")) if a > 0 and b > 0 else 0.0


def reader(folder: Path) -> ScanReader:
    return ScanReader(folder)
