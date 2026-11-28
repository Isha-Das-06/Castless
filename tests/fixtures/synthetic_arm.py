"""Analytic arm with known volume, landmarks and sleeve ground truth (plan section 11).

ArmFrame (mm): origin at the wrist crease, +z proximal, +y dorsal, +x = y × z (right-handed).
Palm down, the thumb (radial side) is at +x for a LEFT hand and at -x for a right hand, so the
default arm here is a left hand; ``handedness="right"`` mirrors it.

* Forearm, z in [0, 200]: elliptical frustum, wrist a=30 / b=20, proximal a=40 / b=30.
  ``a`` is the radial-ulnar half width (x), ``b`` the dorsal-volar half height (y).
  The ellipse centre sits at y = b(z) - 20 so the volar side lies flat on the table
  plane y = -20 (the arm rests on the table, decision 1.1).
* Hand, z in [-130, 0]: a smooth loft (palm, then a flat finger block), same flat bottom.
* Thumb: capsule from the CMC joint towards the tip.
* Sleeve: every cross-section is offset outward by ``t`` (Steiner: A(t) = A + P t + pi t^2),
  and the table drops to y = -20 - t.

Cross-sections perpendicular to z are ellipses of area pi a b whatever their centre, so the
forearm slab volume is exact: integral of pi a(z) b(z) dz. (The h/3 (A1 + A2 + sqrt(A1 A2))
formula of the plan is exact only for similar sections; ``frustum_volume_formula_ml`` keeps
it for reference.)
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

FOREARM_LEN = 200.0
TABLE_Y = -20.0

# Hand / forearm profile knots: (z, a, b). Centre y = b - 20 keeps the bottom flat.
PROFILE = np.array(
    [
        [-130.0, 38.0, 9.0],
        [-85.0, 42.0, 12.0],
        [-60.0, 42.0, 13.0],
        [0.0, 30.0, 20.0],
        [200.0, 40.0, 30.0],
    ]
)

THUMB_CMC = np.array([26.0, -4.0, -20.0])
THUMB_TIP = np.array([56.0, -8.0, -78.0])
THUMB_R = 9.0


def landmarks_arm(handedness: str = "left") -> dict[str, list[float]]:
    lm = {
        "wrist": [0.0, 0.0, 0.0],
        "radial_styloid": [30.0, 0.0, 0.0],
        "ulnar_styloid": [-30.0, 0.0, 0.0],
        "thumb_cmc": THUMB_CMC.tolist(),
        "thumb_mcp": (THUMB_CMC + 0.45 * (THUMB_TIP - THUMB_CMC)).tolist(),
        "thumb_ip": (THUMB_CMC + 0.75 * (THUMB_TIP - THUMB_CMC)).tolist(),
        "thumb_tip": THUMB_TIP.tolist(),
        "index_mcp": [28.0, -4.0, -85.0],
        "middle_mcp": [8.0, -3.0, -88.0],
        "pinky_mcp": [-30.0, -6.0, -80.0],
    }
    if handedness == "right":
        lm = {k: [-v[0], v[1], v[2]] for k, v in lm.items()}
    return lm


def ab(z):
    z = np.asarray(z, float)
    a = np.interp(z, PROFILE[:, 0], PROFILE[:, 1])
    b = np.interp(z, PROFILE[:, 0], PROFILE[:, 2])
    return a, b


def centre_y(z):
    return ab(z)[1] + TABLE_Y


def ellipse_perimeter(a, b):
    """Ramanujan II, relative error < 1e-9 for these aspect ratios."""
    a, b = np.asarray(a, float), np.asarray(b, float)
    h = ((a - b) / (a + b)) ** 2
    return np.pi * (a + b) * (1 + 3 * h / (10 + np.sqrt(4 - 3 * h)))


def section_area(z, t: float = 0.0):
    a, b = ab(z)
    return np.pi * a * b + ellipse_perimeter(a, b) * t + np.pi * t * t


def slab_volume_ml(z0: float = 20.0, z1: float = 120.0, t: float = 0.0, n: int = 4001) -> float:
    z = np.linspace(z0, z1, n)
    return float(np.trapz(section_area(z, t), z) / 1000.0)


def frustum_volume_formula_ml(z0=20.0, z1=120.0, t=0.0) -> float:
    A1, A2 = section_area(z0, t), section_area(z1, t)
    return float((z1 - z0) / 3 * (A1 + A2 + np.sqrt(A1 * A2)) / 1000.0)


def mean_radius(z) -> np.ndarray:
    a, b = ab(z)
    return ellipse_perimeter(a, b) / (2 * np.pi)


@dataclass
class SyntheticArm:
    sleeve_t: float = 0.0
    handedness: str = "left"
    dz: float = 2.0
    n_theta: int = 144
    stickers: list = field(default_factory=list)  # [(pos_arm_mm, rgb, radius_mm)]

    @property
    def table_y(self) -> float:
        return TABLE_Y - self.sleeve_t

    def landmarks(self) -> dict[str, list[float]]:
        return landmarks_arm(self.handedness)

    # ------------------------------------------------------------ mesh

    def _tube(self) -> tuple[np.ndarray, np.ndarray]:
        z = np.arange(PROFILE[0, 0], FOREARM_LEN + 1e-9, self.dz)
        a, b = ab(z)
        cy = centre_y(z)
        th = np.linspace(0, 2 * np.pi, self.n_theta, endpoint=False)
        ct, st = np.cos(th), np.sin(th)
        # ellipse point and outward unit normal, then offset by t
        x = a[:, None] * ct[None]
        y = b[:, None] * st[None]
        nx = b[:, None] * ct[None]
        ny = a[:, None] * st[None]
        nn = np.hypot(nx, ny)
        t = self.sleeve_t
        x = x + t * nx / nn
        y = y + t * ny / nn + cy[:, None]
        V = np.stack([x, y, np.broadcast_to(z[:, None], x.shape)], -1).reshape(-1, 3)
        nz, nt = len(z), self.n_theta
        F = []
        idx = np.arange(nz * nt).reshape(nz, nt)
        i0, i1 = idx[:-1], idx[1:]
        j0, j1 = i0, np.roll(i0, -1, axis=1)
        k0, k1 = i1, np.roll(i1, -1, axis=1)
        F.append(np.stack([j0, j1, k0], -1).reshape(-1, 3))  # outward winding
        F.append(np.stack([j1, k1, k0], -1).reshape(-1, 3))
        # caps (fan around a centre vertex)
        c0 = len(V)
        c1 = c0 + 1
        V = np.vstack([V, [[0, cy[0], z[0]], [0, cy[-1], z[-1]]]])
        r0, r1 = idx[0], idx[-1]
        F.append(np.stack([np.full(nt, c0), np.roll(r0, -1), r0], -1))
        F.append(np.stack([np.full(nt, c1), r1, np.roll(r1, -1)], -1))
        F = np.vstack(F)
        return V, F

    def _capsule(self) -> tuple[np.ndarray, np.ndarray]:
        from scipy.spatial import ConvexHull

        r = THUMB_R + self.sleeve_t
        u = np.random.default_rng(0).normal(size=(600, 3))
        u /= np.linalg.norm(u, axis=1, keepdims=True)
        pts = np.vstack([THUMB_CMC + r * u, THUMB_TIP + r * u])
        hull = ConvexHull(pts)
        F = hull.simplices.copy()
        # orient outward
        c = pts.mean(0)
        nrm = np.cross(pts[F[:, 1]] - pts[F[:, 0]], pts[F[:, 2]] - pts[F[:, 0]])
        flip = np.einsum("ij,ij->i", nrm, pts[F[:, 0]] - c) < 0
        F[flip] = F[flip][:, ::-1]
        return pts, F

    def mesh(self):
        """Watertight trimesh of the arm in ArmFrame mm."""
        import manifold3d as m3d
        import trimesh

        def to_manifold(V, F):
            return m3d.Manifold(m3d.Mesh(vert_properties=np.asarray(V, np.float32),
                                         tri_verts=np.asarray(F, np.uint32)))

        tube = to_manifold(*self._tube())
        thumb = to_manifold(*self._capsule())
        arm = tube + thumb
        out = arm.to_mesh()
        V = np.asarray(out.vert_properties)[:, :3].astype(np.float64)
        F = np.asarray(out.tri_verts).astype(np.int64)
        if self.handedness == "right":
            V[:, 0] *= -1
            F = F[:, ::-1]
        return trimesh.Trimesh(V, F, process=True)

    # ------------------------------------------------------------ truth

    def slab_volume_ml(self, z0=20.0, z1=120.0) -> float:
        return slab_volume_ml(z0, z1, self.sleeve_t)

    def wrist_circ_mm(self) -> float:
        a, b = ab(0.0)
        return float(ellipse_perimeter(a + 0, b) + 2 * np.pi * self.sleeve_t)


def T_world_arm_default(yaw_deg: float = 20.0, sleeve_t: float = 0.0,
                        offset_mm=(0.0, 0.0, -420.0)) -> np.ndarray:
    """ArmFrame mm -> world mm. ARKit world is y-up; the table is world y = 0.

    arm +x -> world -z, arm +y -> world +y, arm +z -> world +x, then a yaw about +y.
    """
    R = np.array([[0.0, 0.0, 1.0], [0.0, 1.0, 0.0], [-1.0, 0.0, 0.0]])
    c, s = np.cos(np.radians(yaw_deg)), np.sin(np.radians(yaw_deg))
    Ry = np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])
    T = np.eye(4)
    T[:3, :3] = Ry @ R
    # arm point (0, table_y, 35) should land at world (offset_x, 0, offset_z)
    anchor = T[:3, :3] @ np.array([0.0, TABLE_Y - sleeve_t, 35.0])
    T[:3, 3] = np.array(offset_mm) - anchor
    return T
