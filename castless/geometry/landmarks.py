"""Landmarks and the ArmFrame.

Sources, in order of preference:
1. ``manual``: the 4-click override from the UI (``PUT /scans/{id}/landmarks``), stored in
   derived/landmarks_manual.json.
2. ``mediapipe``: HandLandmarker on up to 30 RGB frames; each 2D landmark is lifted with the
   confidence-2 depth at that pixel and the per-landmark median is taken across frames.
3. ``synthetic``: ground truth of a synthetic scan (synthetic_gt.json), used when MediaPipe
   finds no hand (the synthetic RGB is a plain shaded mesh, not a photo of a hand).

The ArmFrame is built from the table plane and the skin, using landmarks only for the rough
direction and the wrist position:
  +y = table normal, +z = forearm axis (PCA of the forearm skin, pointing proximal),
  +x = y × z (right-handed; palm down the radial side is -x for a right hand and +x for a left
  hand; ``radial_sign`` reads it from the thumb), origin = centre of the wrist cross-section, halfway between table and dorsal top.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import trimesh

from castless import config
from castless.capture.fusion import TablePlane, backproject
from castless.core import xform
from castless.core.scanio import ScanReader
from castless.core.types import LANDMARK_NAMES, ArmFrame, LandmarkPoints, Landmarks

# MediaPipe hand landmark indices
MP_INDEX = {"wrist": 0, "thumb_cmc": 1, "thumb_mcp": 2, "thumb_ip": 3, "thumb_tip": 4, "index_mcp": 5,
            "middle_mcp": 9, "pinky_mcp": 17}
MODEL_PATH = config.ASSETS_DIR / "hand_landmarker.task"


class NoHandError(RuntimeError):
    code = "E_NO_HAND"


# ------------------------------------------------------------------ detection


def detect_mediapipe(reader: ScanReader, max_frames: int = 90) -> tuple[dict[str, np.ndarray], float, str | None]:
    """World-metre landmarks from MediaPipe + depth. Raises NoHandError."""
    if not MODEL_PATH.exists():
        raise NoHandError(f"missing {MODEL_PATH}")
    import mediapipe as mp
    from mediapipe.tasks import python as mp_python
    from mediapipe.tasks.python import vision

    opts = vision.HandLandmarkerOptions(base_options=mp_python.BaseOptions(model_asset_path=str(MODEL_PATH)),
                                        num_hands=1, min_hand_detection_confidence=0.4)
    picks = np.linspace(0, len(reader) - 1, min(max_frames, len(reader))).astype(int)
    samples: dict[str, list[np.ndarray]] = {k: [] for k in MP_INDEX}
    hands: list[str] = []
    K_d = reader.K_depth
    with vision.HandLandmarker.create_from_options(opts) as det:
        for n_tried, i in enumerate(picks):
            # A real sweep starts at the elbow, so the hand often appears only a third of the way in
            # (a real iPhone scan: first hand at ~18 % of the recording). Give up only if none of the
            # first two thirds of the samples shows one.
            if n_tried >= (2 * len(picks)) // 3 and not any(samples.values()):
                break
            f = reader.frame(int(i))
            if f.rgb is None or f.depth_mm is None:
                continue
            res = det.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=np.ascontiguousarray(f.rgb)))
            if not res.hand_landmarks:
                continue
            if res.handedness:
                hands.append(res.handedness[0][0].category_name.lower())
            lm = res.hand_landmarks[0]
            dh, dw = f.depth_mm.shape
            for name, idx in MP_INDEX.items():
                u = int(round(lm[idx].x * dw - 0.5))  # normalised coords -> integer pixel centres
                v = int(round(lm[idx].y * dh - 0.5))
                if not (0 <= u < dw and 0 <= v < dh):
                    continue
                win = f.depth_mm[max(v - 1, 0):v + 2, max(u - 1, 0):u + 2].astype(float)
                cw = f.conf[max(v - 1, 0):v + 2, max(u - 1, 0):u + 2] if f.conf is not None else None
                ok = win > 0 if cw is None else (win > 0) & (cw >= 2)
                if not ok.any():
                    continue
                depth = np.zeros_like(f.depth_mm)
                depth[v, u] = np.median(win[ok])
                P = backproject(depth, K_d, f.T_wc)
                if len(P):
                    samples[name].append(P[0])
    got = {k: np.median(np.array(v), axis=0) for k, v in samples.items() if len(v) >= 3}
    need = {"wrist", "middle_mcp", "thumb_cmc"}
    if not need <= set(got):
        raise NoHandError("MediaPipe did not find the hand in enough frames")
    conf = float(np.mean([min(len(samples[k]) / 10.0, 1.0) for k in MP_INDEX]))
    # MediaPipe reports handedness as seen in a (non-mirrored) camera image of the back of the hand;
    # treat it as advisory only.
    hand = max(set(hands), key=hands.count) if hands else None
    return {k: v * 1000.0 for k, v in got.items()}, conf, hand


def synthetic_truth(folder: Path) -> tuple[dict[str, np.ndarray], str] | None:
    from castless.core.scanio import frames_root

    p = frames_root(folder) / "synthetic_gt.json"
    if not p.exists():
        return None
    gt = json.loads(p.read_text())
    T = np.array(gt["T_world_arm_mm"])
    return {k: xform.apply(T, np.array(v)[None])[0] for k, v in gt["landmarks_arm_mm"].items()}, gt["handedness"]


# ------------------------------------------------------------------ arm frame


@dataclass
class Profile:
    """Per-z cross-section summary of the skin in ArmFrame (mm)."""

    z: np.ndarray
    cx: np.ndarray
    cy: np.ndarray
    a: np.ndarray  # half width along x
    b: np.ndarray  # half height along y
    R: np.ndarray  # mean radius (ellipse perimeter / 2 pi)

    def at(self, z, field: str) -> np.ndarray:
        return np.interp(z, self.z, getattr(self, field))

    def save(self, path: Path) -> None:
        np.savez(path, z=self.z, cx=self.cx, cy=self.cy, a=self.a, b=self.b, R=self.R)

    @staticmethod
    def load(path: Path) -> "Profile":
        d = np.load(path)
        return Profile(d["z"], d["cx"], d["cy"], d["a"], d["b"], d["R"])


def _smooth(y: np.ndarray, k: int = 7) -> np.ndarray:
    if len(y) < k:
        return y
    pad = np.pad(y, k // 2, mode="edge")
    return np.convolve(pad, np.ones(k) / k, mode="valid")


def _fill(z, y, ok):
    if ok.sum() == 0:
        return np.zeros_like(z)
    return np.interp(z, z[ok], y[ok])


def compute_profile(V_arm: np.ndarray, table_y: float, dz: float = 2.0, thumb_z: float | None = None) -> Profile:
    z = np.arange(np.floor(V_arm[:, 2].min()), np.ceil(V_arm[:, 2].max()) + dz, dz)
    bins = np.clip(((V_arm[:, 2] - z[0]) / dz).astype(int), 0, len(z) - 1)
    xmin = np.full(len(z), np.nan)
    xmax = np.full(len(z), np.nan)
    ytop = np.full(len(z), np.nan)
    order = np.argsort(bins)
    sb = bins[order]
    starts = np.searchsorted(sb, np.arange(len(z)))
    ends = np.searchsorted(sb, np.arange(len(z)), side="right")
    from castless.geometry.armshape import section_ellipse

    for i in range(len(z)):
        if ends[i] - starts[i] < 8:
            continue
        P = V_arm[order[starts[i]:ends[i]]]
        xmin[i], xmax[i] = np.percentile(P[:, 0], [1, 99])
        ytop[i] = np.percentile(P[:, 1], 99)
        if z[i] >= 0:  # forearm/wrist: if the sides were not scanned, the cap underestimates the width
            cx_i, _, a_i, _, est = section_ellipse(P[:, 0], P[:, 1], table_y)
            if est:
                xmin[i], xmax[i] = cx_i - a_i, cx_i + a_i
    ok = np.isfinite(xmin)
    xmin, xmax, ytop = _fill(z, xmin, ok), _fill(z, xmax, ok), _fill(z, ytop, ok)
    cx = (xmin + xmax) / 2
    a = (xmax - xmin) / 2
    if thumb_z is not None:
        # the thumb widens the hand slices on one side: hold the centre/width of the wrist there
        hand = z < 0
        i0 = np.argmin(np.abs(z - 0.0))
        cx[hand] = cx[i0]
    b = np.maximum((ytop - table_y) / 2, 1.0)
    cy = table_y + b
    a, b, cx, cy = _smooth(a), _smooth(b), _smooth(cx), _smooth(cy)
    h = ((a - b) / (a + b)) ** 2
    R = (a + b) / 2 * (1 + 3 * h / (10 + np.sqrt(4 - 3 * h)))
    return Profile(z, cx, cy, a, b, R)


def build_arm_frame(skin_world: trimesh.Trimesh, table: TablePlane, lm_world: dict[str, np.ndarray],
                    handedness: str = "right") -> tuple[np.ndarray, float]:
    """Returns (T_world_arm in mm, table_y in ArmFrame)."""
    V = np.asarray(skin_world.vertices)
    y = xform.unit(table.n)
    wrist = np.asarray(lm_world["wrist"], float)
    distal = np.asarray(lm_world["middle_mcp"] if "middle_mcp" in lm_world else lm_world["index_mcp"], float)
    z0 = wrist - distal
    z0 = xform.unit(z0 - (z0 @ y) * y)
    # refine the axis with PCA of the forearm skin (30..150 mm proximal of the wrist), projected on the table
    # Axis through the centroids of two distance shells around the wrist (projected on the table).
    # Each shell cuts the forearm in a slice that is symmetric about the axis, so its centroid lies
    # on the axis whatever the first guess was (a window along the guessed axis shears the estimate).
    rel = V - wrist
    rel = rel - np.outer(rel @ y, y)
    dist = np.linalg.norm(rel, axis=1)
    z = z0
    for _ in range(3):
        prox = rel @ z > 0
        near = prox & (dist > 40) & (dist < 70)
        far = prox & (dist > 120) & (dist < 150)
        if near.sum() < 100 or far.sum() < 100:
            break
        z = xform.unit(rel[far].mean(0) - rel[near].mean(0))
    x = np.cross(y, z)
    R = np.stack([x, y, z], 1)  # columns are the arm axes in world
    # provisional origin at the wrist landmark, then centre the wrist cross-section
    T = xform.make(R, wrist)
    Va = xform.apply(xform.inv(T), V)
    table_y = -(table.d * 1000.0 + wrist @ y)  # height of the table in this provisional frame
    band = np.abs(Va[:, 2]) < 2.0
    if band.sum() > 20:
        xs = Va[band, 0]
        cx = (np.percentile(xs, 1) + np.percentile(xs, 99)) / 2
        top = np.percentile(Va[band, 1], 99)
        cy = (top + table_y) / 2
    else:
        cx, cy = 0.0, 0.0
    origin = wrist + R @ np.array([cx, cy, 0.0])
    T = xform.make(R, origin)
    return T, float(table_y - cy)


def radial_sign(lm_arm: dict[str, np.ndarray], handedness: str) -> float:
    """+1 if the radial (thumb) side is +x in ArmFrame. Measured from the thumb when available."""
    for k in ("thumb_cmc", "thumb_mcp", "thumb_tip"):
        if k in lm_arm and abs(lm_arm[k][0]) > 5.0:
            return float(np.sign(lm_arm[k][0]))
    return -1.0 if handedness == "right" else 1.0


def estimate_missing(lm_arm: dict[str, np.ndarray], prof: Profile, handedness: str) -> dict[str, np.ndarray]:
    """Fill landmarks MediaPipe/manual input did not provide, from the skin profile."""
    out = dict(lm_arm)
    rs = radial_sign(lm_arm, handedness)
    a0, cy0 = prof.at(0.0, "a"), prof.at(0.0, "cy")
    out.setdefault("wrist", np.array([0.0, 0.0, 0.0]))
    out.setdefault("radial_styloid", np.array([rs * a0, cy0, 0.0]))
    out.setdefault("ulnar_styloid", np.array([-rs * a0, cy0, 0.0]))
    if "thumb_cmc" in out and "thumb_tip" in out:
        c, t = out["thumb_cmc"], out["thumb_tip"]
        out.setdefault("thumb_mcp", c + 0.45 * (t - c))
        out.setdefault("thumb_ip", c + 0.75 * (t - c))
    if "thumb_cmc" in out and "thumb_mcp" in out:
        # Real scans often lose the thumb's far end (out of frame, tucked, or no depth there). Extend
        # the metacarpal with typical bone ratios: proximal phalanx ~0.67, distal ~0.55 of it.
        c, m = out["thumb_cmc"], out["thumb_mcp"]
        d = m - c
        out.setdefault("thumb_ip", m + 0.67 * d)
        out.setdefault("thumb_tip", out["thumb_ip"] + 0.55 * d)
    elif "thumb_cmc" in out:
        # only the base: point the thumb distally and towards the radial side (ArmFrame: -z is distal)
        c = out["thumb_cmc"]
        d = np.array([rs * 0.45, 0.0, -0.9]) * 45.0
        out.setdefault("thumb_mcp", c + d)
        out.setdefault("thumb_ip", c + 1.67 * d)
        out.setdefault("thumb_tip", c + 2.22 * d)
    mid = out.get("middle_mcp")
    if mid is not None:
        am = prof.at(mid[2], "a")
        out.setdefault("index_mcp", np.array([rs * 0.65 * am, mid[1], mid[2] + 3]))
        out.setdefault("pinky_mcp", np.array([-rs * 0.7 * am, mid[1], mid[2] + 8]))
    missing = [k for k in LANDMARK_NAMES if k not in out]
    if missing:
        raise NoHandError(f"cannot estimate landmarks: {missing}")
    return out


def to_landmarks(lm_arm: dict[str, np.ndarray], source: str, confidence: float) -> Landmarks:
    pts = LandmarkPoints(**{k: tuple(float(c) for c in lm_arm[k]) for k in LANDMARK_NAMES})
    return Landmarks(pts_mm=pts, source=source, confidence=float(np.clip(confidence, 0, 1)))


def landmarks_array(lm: Landmarks) -> dict[str, np.ndarray]:
    return {k: np.array(getattr(lm.pts_mm, k), float) for k in LANDMARK_NAMES}


def thumb_radius(V_arm: np.ndarray, lm: dict[str, np.ndarray]) -> float:
    """Median distance from skin points near the thumb segment to its axis."""
    a, b = lm["thumb_cmc"], lm["thumb_tip"]
    ab = b - a
    t = np.clip(((V_arm - a) @ ab) / (ab @ ab), 0, 1)
    d = np.linalg.norm(V_arm - (a + t[:, None] * ab), axis=1)
    near = (t > 0.3) & (t < 0.8) & (d < 20)
    if near.sum() < 20:
        return 10.0
    return float(np.clip(np.median(d[near]), 6.0, 16.0))


def manual_to_world(folder: Path, pts_arm: dict[str, list[float]]) -> dict[str, list[float]]:
    """Manual clicks arrive in the scan's current ArmFrame; store them in world mm."""
    af = json.loads((Path(folder) / "derived/arm_frame.json").read_text())
    T = np.array(af["T_world_arm"])
    return {k: xform.apply(T, np.array(v, float)[None])[0].tolist() for k, v in pts_arm.items()}


def locate(folder: Path, skin_world: trimesh.Trimesh, table: TablePlane, handedness: str = "right",
           manual: dict[str, list[float]] | None = None):
    """Run the landmark sources and build the ArmFrame. Returns (Landmarks, ArmFrame, Profile, table_y)."""
    reader = ScanReader(folder)
    source, conf = "mediapipe", 1.0
    lm_world: dict[str, np.ndarray] | None = None
    manual_arm = manual
    if manual_arm is None and (Path(folder) / "derived/landmarks_manual.json").exists():
        manual_arm = json.loads((Path(folder) / "derived/landmarks_manual.json").read_text()).get("world_mm")
    if manual_arm is None:
        try:
            lm_world, conf, _ = detect_mediapipe(reader)
        except NoHandError:
            truth = synthetic_truth(folder)
            if truth is None:
                raise
            lm_world, handedness = truth
            source, conf = "synthetic", 1.0
    if manual_arm is not None:
        # manual points are stored in world mm (see manual_to_world), so a refit frame cannot shift them
        lm_world = {k: np.array(v, float) for k, v in manual_arm.items()}
        source, conf = "manual", 1.0
    if "wrist" not in lm_world or not ({"middle_mcp", "index_mcp"} & set(lm_world)):
        raise NoHandError("landmarks need the wrist and the middle or index MCP")
    T, table_y = build_arm_frame(skin_world, table, lm_world, handedness)
    Ti = xform.inv(T)
    V_arm = xform.apply(Ti, np.asarray(skin_world.vertices))
    lm_arm = {k: xform.apply(Ti, v[None])[0] for k, v in lm_world.items()}
    prof = compute_profile(V_arm, table_y, thumb_z=lm_arm.get("thumb_cmc", [0, 0, 0])[2])
    seen = set(lm_arm)
    lm_arm = estimate_missing(lm_arm, prof, handedness)
    d = Path(folder) / "derived"
    if d.exists():  # which points were estimated rather than seen (scan-quality checks)
        (d / "landmarks_estimated.json").write_text(json.dumps(sorted(set(lm_arm) - seen)))
    landmarks = to_landmarks(lm_arm, source, conf)
    keep = (prof.z >= 0) & (prof.z <= 200)
    arm = ArmFrame(T_world_arm=T.tolist(), crease_z=0.0, handedness=handedness,
                   R_profile=[(float(z), float(r)) for z, r in zip(prof.z[keep][::5], prof.R[keep][::5])])
    return landmarks, arm, prof, table_y
