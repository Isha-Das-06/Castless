"""Scan folder I/O (plan section 5.1).

``data/sessions/{sid}/scans/{scan_id}/`` holds meta.json, frames/{rgb,depth,conf},
frames/index.npz, poses_hi.npz, events.jsonl and derived/. Live capture writes it,
replay reads exactly the same layout.
"""
from __future__ import annotations

import json
import secrets
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

import cv2
import numpy as np

from castless import config
from castless.core.types import ScanMeta, SessionInfo, is_safe_id


def new_id(prefix: str) -> str:
    return f"{prefix}_{time.strftime('%Y%m%d_%H%M%S')}_{secrets.token_hex(3)}"


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _check_id(value: str) -> str:
    if not is_safe_id(value):
        raise ValueError(f"unsafe id: {value!r}")
    return value


def session_dir(sid: str, root: Path | None = None) -> Path:
    return (root or config.SESSIONS_DIR) / _check_id(sid)


def scan_dir(sid: str, scan_id: str, root: Path | None = None) -> Path:
    return session_dir(sid, root) / "scans" / _check_id(scan_id)


def design_dir(sid: str, did: str, root: Path | None = None) -> Path:
    return session_dir(sid, root) / "designs" / _check_id(did)


def write_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, indent=2))
    tmp.replace(path)


def read_json(path: Path):
    return json.loads(Path(path).read_text())


def create_session(label: str = "", handedness: str = "right", sid: str | None = None,
                   root: Path | None = None) -> SessionInfo:
    info = SessionInfo(id=sid or new_id("s"), label=label, handedness=handedness, created=utc_now())
    d = session_dir(info.id, root)
    (d / "scans").mkdir(parents=True, exist_ok=True)
    (d / "designs").mkdir(parents=True, exist_ok=True)
    write_json(d / "session.json", info.model_dump(mode="json"))
    return info


def load_session(sid: str, root: Path | None = None) -> SessionInfo:
    return SessionInfo.model_validate(read_json(session_dir(sid, root) / "session.json"))


# ------------------------------------------------------------------- writer


def _imwrite(path: Path, img: np.ndarray, params: list[int] | None = None) -> None:
    if not cv2.imwrite(str(path), img, params or []):
        raise OSError(f"could not write {path}")


def _imread(path: Path, flags: int) -> np.ndarray:
    img = cv2.imread(str(path), flags)
    if img is None:
        raise OSError(f"could not read {path}")
    return img


class ScanWriter:
    """Writes frames as they arrive. meta.json is written up front and index.npz is
    flushed every ``flush_every`` frames, so an aborted scan is still readable."""

    def __init__(self, folder: Path, meta: ScanMeta, flush_every: int = 30):
        self.folder = Path(folder)
        self.meta = meta
        self.flush_every = flush_every
        for sub in ("frames/rgb", "frames/depth", "frames/conf", "derived"):
            (self.folder / sub).mkdir(parents=True, exist_ok=True)
        write_json(self.folder / "meta.json", self.meta.model_dump(mode="json"))
        self._t: list[float] = []
        self._T: list[np.ndarray] = []
        self._has_depth: list[bool] = []
        self._hi_t: list[float] = []
        self._hi_T: list[np.ndarray] = []
        self._events = open(self.folder / "events.jsonl", "a", encoding="utf-8")

    @property
    def count(self) -> int:
        return len(self._t)

    def add_frame(self, t: float, T_wc: np.ndarray, rgb: np.ndarray | None,
                  depth_mm: np.ndarray | None, conf: np.ndarray | None) -> int:
        i = len(self._t)
        if rgb is not None:
            _imwrite(self.folder / f"frames/rgb/{i:06d}.jpg", cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR),
                     [cv2.IMWRITE_JPEG_QUALITY, 92])
        if depth_mm is not None:
            _imwrite(self.folder / f"frames/depth/{i:06d}.png", depth_mm.astype(np.uint16))
        if conf is not None:
            _imwrite(self.folder / f"frames/conf/{i:06d}.png", conf.astype(np.uint8))
        self._t.append(float(t))
        self._T.append(np.asarray(T_wc, np.float64))
        self._has_depth.append(depth_mm is not None)
        if self.flush_every and len(self._t) % self.flush_every == 0:
            self._write_index()
        return i

    def _write_index(self) -> None:
        n = len(self._t)
        np.savez(self.folder / "frames/index.npz", t=np.array(self._t),
                 T_wc=np.array(self._T).reshape(n, 4, 4), has_depth=np.array(self._has_depth))
        self.meta = self.meta.model_copy(update={"frame_count": n})
        write_json(self.folder / "meta.json", self.meta.model_dump(mode="json"))

    def add_pose(self, t: float, T_wc: np.ndarray) -> None:
        self._hi_t.append(float(t))
        self._hi_T.append(np.asarray(T_wc, np.float64))

    def add_event(self, event: dict) -> None:
        self._events.write(json.dumps(event) + "\n")
        self._events.flush()

    def close(self) -> ScanMeta:
        if not self._events.closed:
            self._events.close()
        self._write_index()
        if self._hi_t:
            np.savez(self.folder / "poses_hi.npz", t=np.array(self._hi_t),
                     T_wc=np.array(self._hi_T).reshape(-1, 4, 4))
        return self.meta

    def __enter__(self) -> "ScanWriter":
        return self

    def __exit__(self, *exc) -> None:
        self.close()


# ------------------------------------------------------------------- links


def frames_root(folder: Path) -> Path:
    """A replay scan keeps its own derived/ but reads frames from the recording it links to."""
    folder = Path(folder)
    link = folder / "link.json"
    if link.exists():
        target = Path(json.loads(link.read_text())["frames_from"]).resolve()
        roots = [folder.resolve().parents[2], config.DEMO_DATA_DIR.resolve()]  # <root>/<sid>/scans/<scan>
        if any(target.is_relative_to(r) for r in roots) and (target / "meta.json").exists():
            return target
    return folder


def create_replay_scan(folder: Path, recording: Path, scan_id: str, label: str | None = None) -> ScanMeta:
    """A new scan entry that replays ``recording`` (no frame copies)."""
    folder = Path(folder)
    (folder / "derived").mkdir(parents=True, exist_ok=True)
    src_meta = ScanMeta.model_validate(read_json(frames_root(recording) / "meta.json"))
    meta = src_meta.model_copy(update={"id": scan_id, "created_utc": utc_now(), "source": "replay", "label": label})
    write_json(folder / "link.json", {"frames_from": str(frames_root(recording).resolve())})
    write_json(folder / "meta.json", meta.model_dump(mode="json"))
    return meta


# ------------------------------------------------------------------- reader


@dataclass
class Frame:
    i: int
    t: float
    T_wc: np.ndarray  # ARKit camera-to-world, metres
    rgb: np.ndarray | None
    depth_mm: np.ndarray | None
    conf: np.ndarray | None


class ScanReader:
    def __init__(self, folder: Path):
        self.folder = Path(folder)  # own folder: derived/ lives here
        self.src = frames_root(self.folder)  # where frames, index and poses live
        self.meta = ScanMeta.model_validate(read_json(self.folder / "meta.json"))
        idx = np.load(self.src / "frames/index.npz")
        self.t = idx["t"]
        self.T_wc = idx["T_wc"]
        self.has_depth = idx["has_depth"]

    def __len__(self) -> int:
        return len(self.t)

    @property
    def K_rgb(self) -> np.ndarray:
        return np.array(self.meta.K_rgb, np.float64)

    @property
    def K_depth(self) -> np.ndarray:
        """``K_rgb`` scaled by depth_w / rgb_w (section 5.1)."""
        return scale_K(self.K_rgb, self.meta.depth_wh[0] / self.meta.rgb_wh[0])

    def frame(self, i: int, load_rgb: bool = True) -> Frame:
        if not 0 <= i < len(self):
            raise IndexError(f"frame {i} out of range 0..{len(self) - 1}")
        f = self.src / "frames"
        rgb = depth = conf = None
        if load_rgb:
            p = f / f"rgb/{i:06d}.jpg"
            if p.exists():
                rgb = cv2.cvtColor(_imread(p, cv2.IMREAD_COLOR), cv2.COLOR_BGR2RGB)
        p = f / f"depth/{i:06d}.png"
        if p.exists():
            depth = _imread(p, cv2.IMREAD_UNCHANGED)
        p = f / f"conf/{i:06d}.png"
        if p.exists():
            conf = _imread(p, cv2.IMREAD_UNCHANGED)
        return Frame(i, float(self.t[i]), self.T_wc[i], rgb, depth, conf)

    def frames(self, load_rgb: bool = True, step: int = 1) -> Iterator[Frame]:
        for i in range(0, len(self), step):
            yield self.frame(i, load_rgb)

    def events(self) -> list[dict]:
        p = self.src / "events.jsonl"
        if not p.exists():
            return []
        return [json.loads(line) for line in p.read_text().splitlines() if line.strip()]

    def poses_hi(self) -> tuple[np.ndarray, np.ndarray] | None:
        p = self.src / "poses_hi.npz"
        if not p.exists():
            return None
        z = np.load(p)
        return z["t"], z["T_wc"]

    def derived(self, name: str) -> Path:
        d = self.folder / "derived"
        d.mkdir(exist_ok=True)
        return d / name


def scale_K(K: np.ndarray, s: float) -> np.ndarray:
    """Intrinsics for an image resized by ``s`` with pixel centres at integer coordinates."""
    K = np.array(K, float).copy()
    K[0, 0] *= s
    K[1, 1] *= s
    K[0, 2] = (K[0, 2] + 0.5) * s - 0.5
    K[1, 2] = (K[1, 2] + 0.5) * s - 0.5
    return K


def arkit_to_cv(T_arkit: np.ndarray) -> np.ndarray:
    """ARKit c2w (y up, -z forward) to OpenCV c2w (y down, +z forward)."""
    return np.asarray(T_arkit) @ np.diag([1.0, -1.0, -1.0, 1.0])
