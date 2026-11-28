"""Benchmark gate for slider regeneration (plan section 6). Target 1.0 s, pass under 2.0 s.

    python scripts/bench_regen.py [scan_folder]

With no folder a synthetic scan is generated in data/sessions/bench/.
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

TARGET_S, PASS_S = 1.0, 2.0


def run(folder: Path | None = None) -> dict:
    import numpy as np

    from castless.core.types import DesignParams
    from castless.pipeline import process_scan, preview_design

    if folder is None:
        from scripts.make_synthetic_scan import make_scan

        folder = ROOT / "data/sessions/bench/scans/bare"
        if not (folder / "meta.json").exists():
            make_scan("bench", "bare")
    ctx = process_scan(folder)
    times = []
    for i, th in enumerate(np.linspace(2.0, 3.2, 7)):
        p = DesignParams(thickness_mm=float(th), gap_mm=1.0 + 0.1 * (i % 3))
        t0 = time.perf_counter()
        preview_design(ctx, p, "draft")
        times.append(time.perf_counter() - t0)
    med = float(np.median(times))
    return {"median_s": med, "max_s": float(max(times)), "target_s": TARGET_S, "pass": med < PASS_S}


def main() -> None:
    r = run(Path(sys.argv[1]) if len(sys.argv) > 1 else None)
    flag = "MEETS TARGET" if r["median_s"] < TARGET_S else ("PASS (over target)" if r["pass"] else "FAIL")
    print(f"draft regen median {r['median_s']:.3f} s, max {r['max_s']:.3f} s -> {flag}")
    sys.exit(0 if r["pass"] else 1)


if __name__ == "__main__":
    main()
