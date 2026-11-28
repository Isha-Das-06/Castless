"""Import a Record3D ``.r3d`` export into a scan folder (risk-table fallback: record on the phone, import).

An .r3d is a zip: ``metadata`` (JSON: w, h, dw, dh, K (3x3, column-major, RGB), poses [qx,qy,qz,qw,px,py,pz]
camera-to-world in ARKit convention, fps) and ``rgbd/{i}.jpg``, ``rgbd/{i}.depth`` (LZFSE-compressed
float32 metres, dh x dw) and optionally ``rgbd/{i}.conf`` (LZFSE uint8).

Hardware note: verified against files this module writes itself (tests); check one real export.
"""
from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path

import cv2
import numpy as np

from castless.capture.sources.record3d_live import quat_to_T
from castless.core.scanio import ScanWriter, utc_now
from castless.core.types import ScanMeta

MAX_FRAMES = 5000
MAX_MEMBER_BYTES = 2 * 1024 * 1024  # a 256x192 float depth frame is ~200 KB raw
MAX_META_BYTES = 1024 * 1024
MAX_DEPTH_PX = 1_000_000
MAX_RGB_PX = 10_000_000


def _lzfse():
    try:
        import liblzfse
    except ImportError as e:  # pragma: no cover
        raise RuntimeError("pyliblzfse is required to read .r3d depth (pip install pyliblzfse)") from e
    return liblzfse


def import_r3d(r3d_path: Path, folder: Path, scan_id: str, label: str | None = None) -> ScanMeta:
    lz = _lzfse()
    with zipfile.ZipFile(r3d_path) as z:
        names = set(z.namelist())
        if "metadata" not in names:
            raise ValueError("not a Record3D export: no metadata")
        if z.getinfo("metadata").file_size > MAX_META_BYTES:
            raise ValueError("metadata is too large")
        meta = json.loads(z.read("metadata"))
        w, h, dw, dh = int(meta["w"]), int(meta["h"]), int(meta["dw"]), int(meta["dh"])
        if not (0 < dw * dh <= MAX_DEPTH_PX and 0 < w * h <= MAX_RGB_PX and min(w, h, dw, dh) > 0):
            raise ValueError("implausible image sizes in metadata")
        K = np.array(meta["K"], float).reshape(3, 3).T  # stored column-major
        poses = meta.get("poses", [])
        n = min(len(poses), MAX_FRAMES)
        fps = float(meta.get("fps", 30))
        sm = ScanMeta(id=scan_id, created_utc=utc_now(), source="r3d", depth_wh=(dw, dh), rgb_wh=(w, h),
                      K_rgb=K.tolist(), frame_count=0, fps=fps, device="record3d-export", label=label)
        wr = ScanWriter(folder, sm)
        try:
            return _frames(z, names, lz, wr, poses, n, fps, dw, dh)
        except BaseException:
            wr.close()
            raise


def _frames(z, names, lz, wr, poses, n, fps, dw, dh) -> ScanMeta:
    """Read every frame into the writer; the caller closes it on failure."""
    for i in range(n):
        dname, cname, iname = f"rgbd/{i}.depth", f"rgbd/{i}.conf", f"rgbd/{i}.jpg"
        if dname not in names:
            continue
        for nm in (dname, cname, iname):
            if nm in names and z.getinfo(nm).file_size > MAX_MEMBER_BYTES:
                raise ValueError(f"{nm} is too large")
        raw = lz.decompress(z.read(dname))
        if len(raw) != 4 * dw * dh:
            raise ValueError(f"{dname}: {len(raw)} bytes, expected {4 * dw * dh}")
        depth = np.frombuffer(raw, np.float32).reshape(dh, dw)
        depth_mm = np.nan_to_num(depth * 1000.0, nan=0.0).clip(0, 65535).astype(np.uint16)
        conf = np.full((dh, dw), 2, np.uint8)
        if cname in names:
            rc = lz.decompress(z.read(cname))
            if len(rc) != dw * dh:
                raise ValueError(f"{cname}: wrong size")
            conf = np.frombuffer(rc, np.uint8).reshape(dh, dw)
        rgb = None
        if iname in names:
            jpg = z.read(iname)
            from PIL import Image

            with Image.open(io.BytesIO(jpg)) as im:  # header only: refuse huge images before decoding
                if im.width * im.height > MAX_RGB_PX:
                    raise ValueError(f"{iname}: image too large")
            bgr = cv2.imdecode(np.frombuffer(jpg, np.uint8), cv2.IMREAD_COLOR)
            rgb = None if bgr is None else cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
        if len(poses[i]) != 7:
            raise ValueError(f"pose {i} must have 7 numbers")
        T = quat_to_T(*map(float, poses[i]))
        wr.add_frame(i / fps, T, rgb, depth_mm, conf)
        wr.add_pose(i / fps, T)
    return wr.close()


def write_r3d(path: Path, reader, every: int = 1) -> None:
    """Write a scan folder as an .r3d (used by tests and to hand recordings around)."""
    from scipy.spatial.transform import Rotation

    lz = _lzfse()
    m = reader.meta
    poses = []
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_STORED) as z:
        k = 0
        for i in range(0, len(reader), every):
            f = reader.frame(i)
            q = Rotation.from_matrix(f.T_wc[:3, :3]).as_quat()
            poses.append([*q.tolist(), *f.T_wc[:3, 3].tolist()])
            z.writestr(f"rgbd/{k}.depth", lz.compress((f.depth_mm.astype(np.float32) / 1000.0).tobytes()))
            z.writestr(f"rgbd/{k}.conf", lz.compress(f.conf.astype(np.uint8).tobytes()))
            ok, jpg = cv2.imencode(".jpg", cv2.cvtColor(f.rgb, cv2.COLOR_RGB2BGR))
            z.writestr(f"rgbd/{k}.jpg", jpg.tobytes())
            k += 1
        md = {"w": m.rgb_wh[0], "h": m.rgb_wh[1], "dw": m.depth_wh[0], "dh": m.depth_wh[1],
              "K": np.array(m.K_rgb).T.reshape(-1).tolist(), "poses": poses, "fps": m.fps / every}
        z.writestr("metadata", json.dumps(md))
    Path(path).write_bytes(buf.getvalue())
