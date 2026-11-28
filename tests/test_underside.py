"""Top / bottom / whole-arm view: the estimated underside (Scan step)."""
import numpy as np
import trimesh

from castless.geometry.underside import arm_parts, select


def _tube(t0_deg: float, t1_deg: float, r=30.0, cy=10.0, length=200.0, closed=False) -> trimesh.Trimesh:
    """A cylinder along z; ``closed`` wraps all the way round, else only the arc t0..t1 (seen from above)."""
    nt, nz = 72, 60
    ts = np.radians(np.linspace(0, 360, nt, endpoint=False) if closed else np.linspace(t0_deg, t1_deg, nt))
    zs = np.linspace(0, length, nz)
    T, Z = np.meshgrid(ts, zs)
    V = np.column_stack([r * np.cos(T).ravel(), cy + r * np.sin(T).ravel(), Z.ravel()])
    F = []
    cols = nt if closed else nt - 1
    for i in range(nz - 1):
        for j in range(cols):
            a, b = i * nt + j, i * nt + (j + 1) % nt
            c, d = a + nt, b + nt
            F += [[a, c, b], [b, c, d]]
    return trimesh.Trimesh(V, np.array(F), process=True)


def test_flat_on_the_table_estimates_the_hidden_side():
    table_y = 10.0 - 28.0
    skin = _tube(-20, 200)  # the top and sides the phone saw, 240 degrees round
    p = arm_parts(skin, table_y)
    est = p.V[p.estimated > 0]
    assert len(est) > 100 and p.estimated_pct > 30
    assert est[:, 1].min() >= table_y - 1e-6  # clipped at the table, never through it
    assert est[:, 1].max() < 10.0  # the estimate is below the arm's centre
    # the estimate closes the arc: completed sections reach the bottom of the ellipse
    assert abs(est[:, 1].min() - table_y) < 2.0  # tucked 1.5 mm inside the arm
    top_V, _, top_est = select(p, "top")
    bot_V, _, bot_est = select(p, "bottom")
    all_V, all_F, _ = select(p, "total")
    assert top_est.sum() == 0 and bot_est.sum() > 0
    assert len(all_F) == len(p.F) and top_V[:, 1].min() >= bot_V[:, 1].min()
    est_V, est_F, est_flag = select(p, "estimated")  # the patch alone, drawn under the arm on later steps
    assert len(est_F) > 0 and est_flag.min() == 1 and len(est_F) < len(select(p, "bottom")[1])


def test_top_only_scan_gets_a_realistic_width():
    """A real scan that missed the sides: only the top cap of the wrist was seen. The width comes from
    the cap's curve and the table contact, within typical forearm proportions, not from the cap's span."""
    from castless.geometry.armshape import section_ellipse, sides_seen
    from castless.geometry.measure import complete_section

    a, b, table_y = 30.0, 21.0, -20.0  # a 60 x 42 mm section resting on the table (depth/width 0.7)
    cy = table_y + b
    t = np.radians(np.linspace(35, 145, 40))  # only the top 110 degrees were scanned
    pts = np.column_stack([a * np.cos(t), cy + b * np.sin(t)])
    assert not sides_seen(pts[:, 1], table_y)
    cx, cy_e, a_e, b_e, estimated = section_ellipse(pts[:, 0], pts[:, 1], table_y)
    assert estimated and abs(a_e - a) < 2.0 and abs(b_e - b) < 1.0
    area = complete_section(pts, False, table_y).area
    assert abs(area - np.pi * a * b) / (np.pi * a * b) < 0.06
    assert np.ptp(pts[:, 0]) / 2 < a - 4  # what the old width (the cap's span) would have said


def test_hand_on_the_table_gets_a_flat_base():
    """Nothing was visible under the palm: the hand rests on the table, so its base is the table."""
    from castless.geometry.underside import hand_floor

    table_y = -15.0
    xs, zs = np.meshgrid(np.linspace(-40, 40, 40), np.linspace(-110, 0, 50))
    V = np.column_stack([xs.ravel(), table_y + 2 + 8 * np.cos(xs.ravel() / 40), zs.ravel()])  # a flat hand
    Vf, Ff = hand_floor(V, table_y)
    assert len(Ff) > 100 and np.allclose(Vf[:, 1], table_y + 0.3)
    tri = Vf[Ff]
    n = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    assert (n[:, 1] < 0).all()  # facing down: the outside of the base
    area = 0.5 * np.linalg.norm(n, axis=1).sum()
    assert 0.7 * 80 * 110 < area < 1.0 * 80 * 110  # the footprint, 4 mm inside the outline
    assert len(hand_floor(V + [0, 40, 0], table_y)[1]) == 0  # lifted off the table: no base


def test_propped_up_arm_needs_no_estimate():
    skin = _tube(0, 360, closed=True)  # swept all the way round
    p = arm_parts(skin, table_y=-100.0)
    assert (p.estimated > 0).sum() == 0 and p.estimated_pct == 0.0
    _, F_bottom, _ = select(p, "bottom")
    assert len(F_bottom) > 0  # the real underside is there
