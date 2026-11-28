"""Replay a recorded scan folder through fusion and write derived/skin_world_mm.ply.

    python scripts/replay.py data/sessions/<sid>/scans/<scan_id> [--speed 1.0]
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from castless.capture.fusion import Fusion, fuse_source  # noqa: E402
from castless.capture.sources.replay import ReplaySource  # noqa: E402
from castless.geometry.skin import build_skin  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("scan_folder", type=Path)
    ap.add_argument("--speed", type=float, default=0.0, help="1.0 = real time, 0 = fast as possible")
    a = ap.parse_args()
    src = ReplaySource(a.scan_folder, speed=a.speed, load_rgb=False)
    t0 = time.perf_counter()

    def tick(i, fu: Fusion):
        if i % 10 == 0:
            print(f"frame {i:4d}  integrated {fu.stats.integrated}  jumps {fu.stats.rejected_jump}")

    fusion = fuse_source(src, Fusion(src.K_depth, src.depth_wh), on_frame=tick)
    skin, table, _ = build_skin(a.scan_folder, fusion=fusion)
    print(f"skin: {len(skin.vertices)} verts, {len(skin.faces)} faces in {time.perf_counter() - t0:.1f} s")
    print(f"table: {None if table is None else table.to_json()}")
    for w in fusion.stats.warnings:
        print("warning:", w)


if __name__ == "__main__":
    main()
