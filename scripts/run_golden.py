"""Golden tests (plan section 11): run recorded scans end to end and compare with stored metrics.

A golden folder holds ``A/`` (a scan folder), optionally ``B/`` (a rescan) and ``expected.json``:

    demo_data/golden_<name>/A/...   demo_data/golden_<name>/B/...   demo_data/golden_<name>/expected.json

Tolerances: forearm volume +/- 2 %, dmL +/- 5 %, validator pass must match, triangle count +/- 10 %.

    python scripts/run_golden.py [demo_data] [--make]

``--make`` (re)writes expected.json from the current run. Work happens on a temp copy, so the golden
folders are never modified.
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

TOL = {"vol_ml": 0.02, "delta_ml": 0.05, "triangles": 0.10}


def measure(golden: Path) -> dict:
    from castless.core.types import DesignParams
    from castless.geometry.measure import compare_skins, slab_volume_ml
    from castless.pipeline import preview_design, process_scan

    with tempfile.TemporaryDirectory() as td:
        work = Path(td)
        out: dict = {}
        ctxs = {}
        for label in ("A", "B"):
            src = golden / label
            if not (src / "meta.json").exists():
                continue
            dst = work / "sessions" / "golden" / "scans" / label
            shutil.copytree(src, dst, ignore=shutil.ignore_patterns("derived"))
            ctx = process_scan(dst, force=True)
            ctxs[label] = ctx
            r = preview_design(ctx, DesignParams(), "draft")
            out[label] = {"vol_ml": round(slab_volume_ml(ctx.skin_arm, ctx.table_y), 2),
                          "valid": bool(r.validation.pass_), "triangles": int(len(r.mesh.faces))}
        if "A" in ctxs and "B" in ctxs:
            a, b = ctxs["A"], ctxs["B"]
            c = compare_skins(a.skin_arm, a.table_y, a.lm, b.skin_arm, b.table_y, b.lm)
            out["delta_ml"] = round(c.vol_new_ml - c.vol_ref_ml, 2)
            out["median_radial_mm"] = round(c.median_radial_mm, 2)
        return out


def check(got: dict, exp: dict) -> list[str]:
    errs = []
    for label in ("A", "B"):
        if label not in exp:
            continue
        g, e = got.get(label), exp[label]
        if g is None:
            errs.append(f"{label}: missing")
            continue
        if abs(g["vol_ml"] - e["vol_ml"]) > TOL["vol_ml"] * e["vol_ml"]:
            errs.append(f"{label}: volume {g['vol_ml']} vs {e['vol_ml']}")
        if g["valid"] != e["valid"]:
            errs.append(f"{label}: validator {g['valid']} vs {e['valid']}")
        if abs(g["triangles"] - e["triangles"]) > TOL["triangles"] * e["triangles"]:
            errs.append(f"{label}: triangles {g['triangles']} vs {e['triangles']}")
    if "delta_ml" in exp and abs(got.get("delta_ml", 1e9) - exp["delta_ml"]) > TOL["delta_ml"] * abs(exp["delta_ml"]):
        errs.append(f"dmL {got.get('delta_ml')} vs {exp['delta_ml']}")
    return errs


def run(base: Path, make: bool = False) -> dict[str, list[str]]:
    results = {}
    for g in sorted(base.glob("golden_*")):
        got = measure(g)
        if make:
            (g / "expected.json").write_text(json.dumps(got, indent=2))
            results[g.name] = []
            continue
        exp_p = g / "expected.json"
        results[g.name] = check(got, json.loads(exp_p.read_text())) if exp_p.exists() else ["no expected.json"]
    return results


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("base", nargs="?", type=Path, default=ROOT / "demo_data")
    ap.add_argument("--make", action="store_true")
    a = ap.parse_args()
    res = run(a.base, a.make)
    if not res:
        print(f"no golden_* folders in {a.base}")
    for name, errs in res.items():
        print(f"{name}: {'OK' if not errs else 'FAIL'}")
        for e in errs:
            print("   ", e)
    sys.exit(1 if any(res.values()) else 0)


if __name__ == "__main__":
    main()
