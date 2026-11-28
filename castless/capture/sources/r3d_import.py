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
MAX_MEMBER_BYTES = 64 * 1024 * 1024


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
        meta = json.loads(z.read("metadata"))
        w, h, dw, dh = int(meta["w"]), int(meta["h"]), int(meta["dw"]), int(meta["dh"])
        K = np.array(meta["K"], float).reshape(3, 3).T  # stored column-major
        poses = meta.get("poses", [])
        n = min(len(poses), MAX_FRAMES)
        fps = float(meta.get("fps", 30))
        sm = ScanMeta(id=scan_id, created_utc=utc_now(), source="r3d", depth_wh=(dw, dh), rgb_wh=(w, h),
                      K_rgb=K.tolist(), frame_count=0, fps=fps, device="record3d-export", label=label)
        wr = ScanWriter(folder, sm)
        for i in range(n):
            dname, cname, iname = f"rgbd/{i}.depth", f"rgbd/{i}.conf", f"rgbd/{i}.jpg"
            if dname not in names:
                continue
            for nm in (dname, cname, iname):
                if nm in names and z.getinfo(nm).file_size > MAX_MEMBER_BYTES:
                    raise ValueError(f"{nm} is too large")
            depth = np.frombuffer(lz.decompress(z.read(dname)), np.float32).reshape(dh, dw)
            depth_mm = np.nan_to_num(depth * 1000.0, nan=0.0).clip(0, 65535).astype(np.uint16)
            conf = (np.frombuffer(lz.decompress(z.read(cname)), np.uint8).reshape(dh, dw)
                    if cname in names else np.full((dh, dw), 2, np.uint8))
            rgb = None
            if iname in names:
                bgr = cv2.imdecode(np.frombuffer(z.read(iname), np.uint8), cv2.IMREAD_COLOR)
                rgb = None if bgr is None else cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
            T = quat_to_T(*poses[i])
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
