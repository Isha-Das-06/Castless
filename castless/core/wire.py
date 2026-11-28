"""Binary wire formats (plan section 5.3). Everything is little-endian.

Point frame (WebSocket binary)::

    u8 type=1 | u8 flags | u16 scan_no | u32 seq | u32 count | f32[3] origin_mm
    | int16[count*3] xyz mm relative to origin | u8[count] observation count

Mesh (``.cmesh``, served over HTTP)::

    "CMSH" | u32 header_len | JSON header | pad4 | f32 V[nv*3] | u32 F[nf*3] | attrs...

``header_len`` counts the JSON bytes *including* trailing-space padding, so the
binary payload always starts on a 4-byte boundary (8 + header_len is a multiple of 4).
Attributes follow in the order listed in the header, each ``f32[nv*comps]``.
"""
from __future__ import annotations

import io
import json
import struct
from dataclasses import dataclass, field

import numpy as np

CMESH_MAGIC = b"CMSH"
POINT_FRAME_TYPE = 1
POINT_FRAME_HEADER = struct.Struct("<BBHII3f")  # 24 bytes
FLAG_LIVE = 0x01
FLAG_FINAL = 0x02


# ------------------------------------------------------------------ point frame


@dataclass
class PointFrame:
    scan_no: int
    seq: int
    origin_mm: np.ndarray  # (3,) float32
    xyz_mm: np.ndarray  # (N,3) float32 absolute mm (after decode)
    obs: np.ndarray  # (N,) uint8
    flags: int = 0


def pack_point_frame(
    scan_no: int, seq: int, xyz_mm: np.ndarray, obs: np.ndarray | None = None, flags: int = 0
) -> bytes:
    xyz = np.asarray(xyz_mm, dtype=np.float64).reshape(-1, 3)
    n = xyz.shape[0]
    if obs is None:
        obs = np.ones(n, np.uint8)
    obs = np.clip(np.asarray(obs).reshape(-1), 0, 255).astype(np.uint8)
    if obs.shape[0] != n:
        raise ValueError("obs length must match point count")
    ok = np.isfinite(xyz).all(axis=1)
    if not ok.all():
        xyz, obs = xyz[ok], obs[ok]
        n = xyz.shape[0]
    origin = xyz.mean(axis=0) if n else np.zeros(3)
    origin = np.round(origin).astype(np.float32)
    rel = np.round(xyz - origin)
    if n and np.abs(rel).max() > 32767:
        raise ValueError("point cloud extent exceeds int16 mm range")
    rel16 = rel.astype("<i2")
    head = POINT_FRAME_HEADER.pack(
        POINT_FRAME_TYPE, flags & 0xFF, scan_no & 0xFFFF, seq & 0xFFFFFFFF, n, *origin.tolist()
    )
    return head + rel16.tobytes() + obs.tobytes()


def unpack_point_frame(buf: bytes) -> PointFrame:
    if len(buf) < POINT_FRAME_HEADER.size:
        raise ValueError("point frame too short")
    t, flags, scan_no, seq, n, ox, oy, oz = POINT_FRAME_HEADER.unpack_from(buf, 0)
    if t != POINT_FRAME_TYPE:
        raise ValueError(f"not a point frame (type={t})")
    need = POINT_FRAME_HEADER.size + n * 6 + n
    if len(buf) != need:
        raise ValueError(f"point frame length {len(buf)} != expected {need}")
    off = POINT_FRAME_HEADER.size
    rel = np.frombuffer(buf, dtype="<i2", count=n * 3, offset=off).reshape(n, 3)
    obs = np.frombuffer(buf, dtype=np.uint8, count=n, offset=off + n * 6).copy()
    origin = np.array([ox, oy, oz], np.float32)
    return PointFrame(scan_no, seq, origin, rel.astype(np.float32) + origin, obs, flags)


# ------------------------------------------------------------------------ cmesh


@dataclass
class CMesh:
    V: np.ndarray  # (nv,3) float32 mm ArmFrame
    F: np.ndarray  # (nf,3) uint32
    attrs: dict[str, np.ndarray] = field(default_factory=dict)  # (nv,) or (nv,comps)
    kind: str = "mesh"
    id: str = ""
    req_id: int | None = None


def pack_cmesh(
    V: np.ndarray,
    F: np.ndarray,
    attrs: dict[str, np.ndarray] | None = None,
    kind: str = "mesh",
    id: str = "",
    req_id: int | None = None,
) -> bytes:
    V = np.ascontiguousarray(V, dtype="<f4").reshape(-1, 3)
    F = np.ascontiguousarray(F, dtype="<u4").reshape(-1, 3)
    nv, nf = V.shape[0], F.shape[0]
    if nf and int(F.max()) >= nv:
        raise ValueError("face index out of range")
    attr_meta, attr_blobs = [], []
    for name, a in (attrs or {}).items():
        a = np.ascontiguousarray(a, dtype="<f4")
        comps = 1 if a.ndim == 1 else a.shape[1]
        if a.shape[0] != nv:
            raise ValueError(f"attr {name} has {a.shape[0]} rows, expected {nv}")
        attr_meta.append({"name": name, "dtype": "f32", "comps": int(comps)})
        attr_blobs.append(a.reshape(-1).tobytes())
    header = {"kind": kind, "id": id, "req_id": req_id, "nv": nv, "nf": nf, "attrs": attr_meta}
    hj = json.dumps(header, separators=(",", ":")).encode()
    pad = (-(8 + len(hj))) % 4
    hj += b" " * pad
    out = io.BytesIO()
    out.write(CMESH_MAGIC)
    out.write(struct.pack("<I", len(hj)))
    out.write(hj)
    out.write(V.tobytes())
    out.write(F.tobytes())
    for b in attr_blobs:
        out.write(b)
    return out.getvalue()


def unpack_cmesh(buf: bytes) -> CMesh:
    if buf[:4] != CMESH_MAGIC:
        raise ValueError("bad cmesh magic")
    (hlen,) = struct.unpack_from("<I", buf, 4)
    header = json.loads(buf[8 : 8 + hlen].decode())
    off = 8 + hlen
    if off % 4:
        raise ValueError("cmesh payload not 4-byte aligned")
    nv, nf = int(header["nv"]), int(header["nf"])
    V = np.frombuffer(buf, "<f4", nv * 3, off).reshape(nv, 3).copy()
    off += nv * 12
    F = np.frombuffer(buf, "<u4", nf * 3, off).reshape(nf, 3).copy()
    off += nf * 12
    attrs = {}
    for a in header.get("attrs", []):
        c = int(a["comps"])
        arr = np.frombuffer(buf, "<f4", nv * c, off).copy()
        off += nv * c * 4
        attrs[a["name"]] = arr if c == 1 else arr.reshape(nv, c)
    if off != len(buf):
        raise ValueError(f"cmesh trailing bytes: parsed {off} of {len(buf)}")
    return CMesh(V, F, attrs, header.get("kind", "mesh"), header.get("id", ""), header.get("req_id"))


# -------------------------------------------------------------------------- GLB


def decimate(V: np.ndarray, F: np.ndarray, max_faces: int) -> tuple[np.ndarray, np.ndarray]:
    """Quadric decimation with Open3D (no extra native dependency)."""
    import open3d as o3d

    m = o3d.geometry.TriangleMesh(o3d.utility.Vector3dVector(np.asarray(V, float)),
                                  o3d.utility.Vector3iVector(np.asarray(F, np.int32)))
    m = m.simplify_quadric_decimation(int(max_faces))
    return np.asarray(m.vertices), np.asarray(m.triangles)


def mesh_to_glb(V_mm: np.ndarray, F: np.ndarray, color=(237, 232, 223, 255), max_faces: int | None = None) -> bytes:
    """GLB in metres, Y-up. ArmFrame +y is dorsal (table normal) so it already is Y-up."""
    import trimesh

    V, F = np.asarray(V_mm, float) * 0.001, np.asarray(F)
    if max_faces and len(F) > max_faces:
        V, F = decimate(V, F, max_faces)
    m = trimesh.Trimesh(V, F, process=False)
    m.visual = trimesh.visual.ColorVisuals(m, face_colors=np.tile(color, (len(m.faces), 1)))
    return m.export(file_type="glb")
