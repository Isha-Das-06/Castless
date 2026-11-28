"""Import a Stray Scanner export (free iOS app, LiDAR) into a scan folder.

A Stray Scanner recording is a folder (zipped on the phone for upload) holding:

    rgb.mp4               colour video (1920x1440 on recent iPhones)
    depth/000000.png      uint16 depth in millimetres (256x192), one per frame
    confidence/000000.png uint8 0/1/2 (optional)
    odometry.csv          timestamp, frame, x, y, z, qx, qy, qz, qw: camera-to-world, OpenCV camera axes
    camera_matrix.csv     3x3 intrinsics of the RGB video

The zip may wrap these in a top folder. Columns are matched by name, so spacing or extra columns
do not matter. Colour is stored at 960 px wide; frames above 40 fps are halved (fusion integrates
every second frame anyway).

Pose convention, checked on a real iPhone export: Stray's camera axes are OpenCV-style (x right,
y down, z forward), unlike Record3D's ARKit ones (y up, z back). Read as ARKit, the frames smear into
stacked copies (table inliers 27 %, a 42 cm tall "arm"); with the flip below they fuse cleanly
(57 %, 7 cm). Scan folders always store ARKit camera-to-world, so the pose is converted on import.
"""
from __future__ import annotations

import csv
import io
import tempfile
import zipfile
from pathlib import Path

import cv2
import numpy as np

from castless.capture.sources.record3d_live import quat_to_T
from castless.core.scanio import ScanWriter, scale_K, utc_now
from castless.core.types import ScanMeta

MAX_FRAMES = 5000
MAX_PNG_BYTES = 2 * 1024 * 1024
MAX_CSV_BYTES = 20 * 1024 * 1024
MAX_DEPTH_PX = 1_000_000
MAX_RGB_PX = 10_000_000
RGB_W = 960
CV_TO_ARKIT = np.diag([1.0, -1.0, -1.0, 1.0])  # T_arkit = T_cv @ F (F is its own inverse)


def _find(names: list[str], leaf: str) -> str | None:
    hits = [n for n in names if n == leaf or n.endswith("/" + leaf)]
    return min(hits, key=len) if hits else None


def _read_small(z: zipfile.ZipFile, name: str, limit: int) -> bytes:
    if z.getinfo(name).file_size > limit:
        raise ValueError(f"{name} is too large")
    return z.read(name)


def _odometry(text: str) -> list[dict[str, float]]:
    rows = list(csv.reader(io.StringIO(text)))
    if len(rows) < 2:
        raise ValueError("odometry.csv has no poses")
    head = [h.strip().lower() for h in rows[0]]
    need = ["timestamp", "frame", "x", "y", "z", "qx", "qy", "qz", "qw"]
    if not set(need) <= set(head):
        raise ValueError(f"odometry.csv needs columns {need}, has {head}")
    idx = {k: head.index(k) for k in need}
    out = []
    for r in rows[1:]:
        if len(r) < len(head):
            continue
        try:
            out.append({k: float(r[i]) for k, i in idx.items()})
        except ValueError:
            continue
    return out


def import_stray(zip_path: Path, folder: Path, scan_id: str, label: str | None = None) -> ScanMeta:
    with zipfile.ZipFile(zip_path) as z:
        names = z.namelist()
        odo, cam, vid = _find(names, "odometry.csv"), _find(names, "camera_matrix.csv"), _find(names, "rgb.mp4")
        if odo is None or cam is None:
            raise ValueError("not a Stray Scanner export: it needs odometry.csv and camera_matrix.csv")
        base = odo[: -len("odometry.csv")]
        poses = _odometry(_read_small(z, odo, MAX_CSV_BYTES).decode("utf-8", "replace"))
        K = np.loadtxt(io.StringIO(_read_small(z, cam, 1 << 16).decode()), delimiter=",").reshape(3, 3)
        poses = [p for p in poses if f"{base}depth/{int(p['frame']):06d}.png" in names]
        if not poses:
            raise ValueError("no depth frames match the poses (depth/000000.png ...)")
        ts = np.array([p["timestamp"] for p in poses])
        fps = float(1.0 / np.median(np.diff(ts))) if len(ts) > 1 and np.median(np.diff(ts)) > 0 else 30.0
        step = 2 if fps > 40 else 1
        poses = poses[::step][:MAX_FRAMES]

        first = _depth(z, f"{base}depth/{int(poses[0]['frame']):06d}.png")
        dh, dw = first.shape
        if dw * dh > MAX_DEPTH_PX:
            raise ValueError("implausible depth size")

        with tempfile.TemporaryDirectory() as td:
            cap = None
            w, h = 1920, 1440
            if vid is not None:
                p = Path(td) / "rgb.mp4"
                with z.open(vid) as src, open(p, "wb") as dst:
                    while chunk := src.read(1 << 20):
                        dst.write(chunk)
                cap = cv2.VideoCapture(str(p))
                if cap.isOpened():
                    w, h = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
                    if w * h > MAX_RGB_PX or w <= 0 or h <= 0:
                        raise ValueError("implausible video size")
                else:
                    cap = None
            s = min(1.0, RGB_W / w)
            rgb_wh = (int(round(w * s)), int(round(h * s)))
            sm = ScanMeta(id=scan_id, created_utc=utc_now(), source="stray", depth_wh=(dw, dh), rgb_wh=rgb_wh,
                          K_rgb=scale_K(K, s).tolist(), frame_count=0, fps=fps / step, device="stray-scanner",
                          label=label)
            wr = ScanWriter(folder, sm)
            try:
                video_at = -1
                frame_img = None
                t0 = poses[0]["timestamp"]
                for p in poses:
                    fi = int(p["frame"])
                    rgb = None
                    if cap is not None:
                        while video_at < fi:  # decode forward to this frame
                            ok, frame_img = cap.read()
                            if not ok:
                                cap.release()
                                cap, frame_img = None, None
                                break
                            video_at += 1
                        if frame_img is not None and video_at == fi:
                            small = cv2.resize(frame_img, rgb_wh, interpolation=cv2.INTER_AREA) if s < 1 else frame_img
                            rgb = cv2.cvtColor(small, cv2.COLOR_BGR2RGB)
                    depth = _depth(z, f"{base}depth/{fi:06d}.png")
                    if depth.shape != (dh, dw):
                        raise ValueError(f"depth frame {fi}: size {depth.shape} differs from {(dh, dw)}")
                    cname = f"{base}confidence/{fi:06d}.png"
                    conf = _png(z, cname) if cname in names else np.full((dh, dw), 2, np.uint8)
                    if conf.shape != (dh, dw):
                        conf = np.full((dh, dw), 2, np.uint8)
                    T = quat_to_T(p["qx"], p["qy"], p["qz"], p["qw"], p["x"], p["y"], p["z"]) @ CV_TO_ARKIT
                    t = p["timestamp"] - t0
                    wr.add_frame(t, T, rgb, depth.astype(np.uint16), conf.astype(np.uint8))
                    wr.add_pose(t, T)
            except BaseException:
                wr.close()
                raise
            finally:
                if cap is not None:
                    cap.release()
            return wr.close()


def _png(z: zipfile.ZipFile, name: str) -> np.ndarray:
    img = cv2.imdecode(np.frombuffer(_read_small(z, name, MAX_PNG_BYTES), np.uint8), cv2.IMREAD_UNCHANGED)
    if img is None:
        raise ValueError(f"{name}: not a readable image")
    return img


def _depth(z: zipfile.ZipFile, name: str) -> np.ndarray:
    d = _png(z, name)
    if d.ndim != 2 or d.dtype != np.uint16:
        raise ValueError(f"{name}: depth must be 16-bit millimetres")
    return d


def write_stray(path: Path, reader, every: int = 1, fps: float = 60.0) -> None:
    """Write a scan folder as a Stray Scanner zip (tests, and handing recordings around)."""
    from scipy.spatial.transform import Rotation

    m = reader.meta
    with tempfile.TemporaryDirectory() as td:
        vid = Path(td) / "rgb.mp4"
        vw = cv2.VideoWriter(str(vid), cv2.VideoWriter_fourcc(*"mp4v"), fps, tuple(m.rgb_wh))
        rows = ["timestamp, frame, x, y, z, qx, qy, qz, qw"]
        with zipfile.ZipFile(path, "w", zipfile.ZIP_STORED) as z:
            k = 0
            for i in range(0, len(reader), every):
                f = reader.frame(i)
                vw.write(cv2.cvtColor(f.rgb, cv2.COLOR_RGB2BGR))
                ok, png = cv2.imencode(".png", f.depth_mm.astype(np.uint16))
                z.writestr(f"rec/depth/{k:06d}.png", png.tobytes())
                ok, cpng = cv2.imencode(".png", f.conf.astype(np.uint8))
                z.writestr(f"rec/confidence/{k:06d}.png", cpng.tobytes())
                T_cv = f.T_wc @ CV_TO_ARKIT  # Stray stores OpenCV camera axes
                q = Rotation.from_matrix(T_cv[:3, :3]).as_quat()
                x, y, zz = T_cv[:3, 3]
                rows.append(f"{k / fps:.6f}, {k}, {x:.6f}, {y:.6f}, {zz:.6f}, {q[0]:.8f}, {q[1]:.8f}, {q[2]:.8f}, {q[3]:.8f}")
                k += 1
            vw.release()
            z.write(vid, "rec/rgb.mp4")
            z.writestr("rec/odometry.csv", "\n".join(rows) + "\n")
            K = np.array(m.K_rgb)
            z.writestr("rec/camera_matrix.csv", "\n".join(",".join(f"{v:.6f}" for v in row) for row in K) + "\n")
