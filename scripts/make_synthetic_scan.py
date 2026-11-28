"""Raycast depth/RGB frames of the analytic arm in ARKit convention and write a scan folder.

Phone-free development: the output has exactly the section 5.1 layout, so replay, fusion and
the whole pipeline run on it unchanged. Ground truth goes to ``synthetic_gt.json``.

    python scripts/make_synthetic_scan.py --sid demo --scan-id bare --sleeve 0
    python scripts/make_synthetic_scan.py --sid demo --scan-id sleeve --sleeve 3 --noise 1
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from castless import config  # noqa: E402
from castless.core.scanio import ScanWriter, create_session, scan_dir, session_dir, utc_now, write_json  # noqa: E402
from castless.core.types import ScanMeta  # noqa: E402
from tests.fixtures.synthetic_arm import SyntheticArm, T_world_arm_default  # noqa: E402

RGB_WH = (640, 480)
DEPTH_WH = config.DEPTH_WH
SKIN_RGB = np.array([196, 160, 138], np.float32)
TABLE_RGB = np.array([92, 94, 100], np.float32)


def K_for(wh, hfov_deg=62.0) -> np.ndarray:
    w, h = wh
    f = (w / 2) / np.tan(np.radians(hfov_deg) / 2)
    return np.array([[f, 0, w / 2], [0, f, h / 2], [0, 0, 1.0]])


def look_at_arkit(eye, target, up_hint) -> np.ndarray:
    """ARKit c2w: camera +x right, +y up, looks down -z. Metres."""
    f = target - eye
    f /= np.linalg.norm(f)
    r = np.cross(f, up_hint)
    if np.linalg.norm(r) < 1e-6:
        r = np.cross(f, [0.0, 0.0, 1.0])
    r /= np.linalg.norm(r)
    u = np.cross(r, f)
    T = np.eye(4)
    T[:3, 0], T[:3, 1], T[:3, 2], T[:3, 3] = r, u, -f, eye
    return T


def trajectory(T_wa_mm: np.ndarray, n: int, radius_m=0.30, seed=0) -> list[np.ndarray]:
    """Arc over the arm from the radial side, across dorsal, to the ulnar side, while sweeping
    along its length. Returns ARKit c2w poses (metres)."""
    R = T_wa_mm[:3, :3]
    o = T_wa_mm[:3, 3] / 1000.0
    ex, ey, ez = R[:, 0], R[:, 1], R[:, 2]
    rng = np.random.default_rng(seed)
    poses = []
    for i in range(n):
        u = i / max(n - 1, 1)
        roll = np.radians(-80 + 160 * u)  # around the long axis, 0 = straight above (dorsal)
        zz = (-110 + 290 * (0.5 - 0.5 * np.cos(u * 6 * np.pi))) / 1000.0  # zig-zag along the arm
        target = o + ez * zz + ey * 0.005
        d = np.cos(roll) * ey + np.sin(roll) * ex
        eye = target + d * radius_m + ez * 0.04 * np.sin(u * 9) + rng.normal(0, 0.002, 3)
        poses.append(look_at_arkit(eye, target, ez))
    return poses


def build_scene(arm: SyntheticArm, T_wa_mm: np.ndarray):
    import open3d as o3d

    mesh = arm.mesh()
    Vw = (T_wa_mm[:3, :3] @ mesh.vertices.T).T + T_wa_mm[:3, 3]
    scene = o3d.t.geometry.RaycastingScene()
    arm_id = scene.add_triangles(o3d.core.Tensor((Vw / 1000.0).astype(np.float32)),
                                 o3d.core.Tensor(mesh.faces.astype(np.uint32)))
    # table: world y = 0 plane, 0.8 m square around the arm
    c = T_wa_mm[:3, 3] / 1000.0
    s = 0.4
    tv = np.array([[c[0] - s, 0, c[2] - s], [c[0] + s, 0, c[2] - s], [c[0] + s, 0, c[2] + s],
                   [c[0] - s, 0, c[2] + s]], np.float32)
    table_id = scene.add_triangles(o3d.core.Tensor(tv), o3d.core.Tensor(np.array([[0, 2, 1], [0, 3, 2]], np.uint32)))
    return scene, arm_id, table_id, mesh


def render(scene, arm_id, T_c2w_arkit, K, wh, T_wa_mm, stickers=()):
    import open3d as o3d

    w, h = wh
    u, v = np.meshgrid(np.arange(w) + 0.5, np.arange(h) + 0.5)
    d_cv = np.stack([(u - K[0, 2]) / K[0, 0], (v - K[1, 2]) / K[1, 1], np.ones_like(u)], -1).reshape(-1, 3)
    R_cv = T_c2w_arkit[:3, :3] @ np.diag([1.0, -1.0, -1.0])
    dirs = d_cv @ R_cv.T
    org = np.broadcast_to(T_c2w_arkit[:3, 3], dirs.shape)
    rays = o3d.core.Tensor(np.hstack([org, dirs]).astype(np.float32))
    ans = scene.cast_rays(rays)
    t = ans["t_hit"].numpy()  # with d_cv.z = 1, t is the z-depth in metres
    gid = ans["geometry_ids"].numpy()
    nrm = ans["primitive_normals"].numpy()
    hit = np.isfinite(t)
    cosang = np.abs(np.einsum("ij,ij->i", nrm, dirs / np.linalg.norm(dirs, axis=1, keepdims=True)))
    pts_w = org + dirs * np.where(hit, t, 0)[:, None]
    return t.reshape(h, w), hit.reshape(h, w), (gid == arm_id).reshape(h, w), cosang.reshape(h, w), pts_w.reshape(h, w, 3)


def make_scan(sid: str, scan_id: str, sleeve: float = 0.0, noise: float = 0.0, n_frames: int = 72,
              fps: float = 12.0, yaw_deg: float = 20.0, handedness: str = "right", root: Path | None = None,
              label: str | None = None, stickers=(), seed: int = 0, taps=()) -> Path:
    if n_frames < 2:
        raise ValueError("need at least 2 frames")
    rng = np.random.default_rng(seed)
    arm = SyntheticArm(sleeve_t=sleeve, handedness=handedness, stickers=list(stickers))
    T_wa = T_world_arm_default(yaw_deg=yaw_deg, sleeve_t=sleeve)
    scene, arm_id, _, _ = build_scene(arm, T_wa)
    if not (session_dir(sid, root) / "session.json").exists():
        create_session(label="synthetic", handedness=handedness, sid=sid, root=root)
    folder = scan_dir(sid, scan_id, root)
    K_rgb, K_d = K_for(RGB_WH), K_for(DEPTH_WH)
    meta = ScanMeta(id=scan_id, created_utc=utc_now(), source="synthetic", depth_wh=DEPTH_WH, rgb_wh=RGB_WH,
                    K_rgb=K_rgb.tolist(), frame_count=0, fps=fps, device="synthetic", label=label)
    wr = ScanWriter(folder, meta)
    poses = trajectory(T_wa, n_frames, seed=seed)
    T_aw = np.linalg.inv(T_wa)
    for i, T in enumerate(poses):
        t_d, hit, on_arm, cosang, _ = render(scene, arm_id, T, K_d, DEPTH_WH, T_wa)
        depth = np.where(hit, t_d * 1000.0, 0.0)
        if noise > 0:
            depth = np.where(hit, depth + rng.normal(0, noise, depth.shape), 0.0)
        depth[depth > config.DEPTH_MAX_M * 1000] = 0
        conf = np.where(hit, np.where(cosang > 0.3, 2, 1), 0).astype(np.uint8)
        t_c, hit_c, on_arm_c, cos_c, pts_c = render(scene, arm_id, T, K_rgb, RGB_WH, T_wa)
        shade = (0.55 + 0.45 * cos_c)[..., None]
        rgb = np.where(on_arm_c[..., None], SKIN_RGB, TABLE_RGB) * shade
        if stickers:
            P_arm = (pts_c.reshape(-1, 3) * 1000.0) @ T_aw[:3, :3].T + T_aw[:3, 3]
            P_arm = P_arm.reshape(pts_c.shape)
            for pos, color, radius in stickers:
                m = on_arm_c & (np.linalg.norm(P_arm - np.asarray(pos), axis=-1) < radius)
                rgb[m] = np.asarray(color, np.float32) * shade[m]
        rgb = np.where(hit_c[..., None], rgb, 20.0)
        wr.add_frame(i / fps, T, np.clip(rgb, 0, 255).astype(np.uint8), depth.astype(np.uint16), conf)
    # 60 Hz pose stream, linear in position + slerp in rotation
    from scipy.spatial.transform import Rotation, Slerp

    ts = np.arange(n_frames) / fps
    rots = Rotation.from_matrix(np.array([p[:3, :3] for p in poses]))
    slerp = Slerp(ts, rots)
    th = np.arange(0, ts[-1], 1 / 60.0)
    pos = np.stack([np.interp(th, ts, [p[k, 3] for p in poses]) for k in range(3)], -1)
    Rh = slerp(th).as_matrix()
    for k, tk in enumerate(th):
        T = np.eye(4)
        T[:3, :3], T[:3, 3] = Rh[k], pos[k]
        wr.add_pose(float(tk), T)
    for tap in taps:
        wr.add_event({"t": float(tap), "type": "tap"})
    wr.close()
    write_json(folder / "synthetic_gt.json", {
        "T_world_arm_mm": T_wa.tolist(),
        "landmarks_arm_mm": arm.landmarks(),
        "sleeve_t_mm": sleeve,
        "noise_mm": noise,
        "handedness": handedness,
        "table_y_arm_mm": arm.table_y,
        "slab_volume_ml": arm.slab_volume_ml(),
        "wrist_circ_mm": arm.wrist_circ_mm(),
    })
    return folder


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sid", default="synthetic")
    ap.add_argument("--scan-id", default="bare")
    ap.add_argument("--sleeve", type=float, default=0.0, help="radial sleeve offset t, mm")
    ap.add_argument("--noise", type=float, default=0.0, help="depth noise sigma, mm")
    ap.add_argument("--frames", type=int, default=72)
    ap.add_argument("--yaw", type=float, default=20.0)
    ap.add_argument("--hand", choices=["right", "left"], default="right")
    ap.add_argument("--label", choices=["A", "B"], default=None)
    a = ap.parse_args()
    out = make_scan(a.sid, a.scan_id, a.sleeve, a.noise, a.frames, yaw_deg=a.yaw, handedness=a.hand, label=a.label)
    print(out)


if __name__ == "__main__":
    main()
