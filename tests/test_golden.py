"""Golden runner on a synthetic golden pair (real golden scans live in demo_data/, outside git)."""
import json
import shutil

import pytest


@pytest.fixture(scope="module")
def golden_base(synth_bare, synth_sleeve, tmp_path_factory):
    base = tmp_path_factory.mktemp("golden")
    g = base / "golden_synth"
    shutil.copytree(synth_bare, g / "A", ignore=shutil.ignore_patterns("derived"))
    shutil.copytree(synth_sleeve, g / "B", ignore=shutil.ignore_patterns("derived"))
    return base


def test_golden_make_then_check(golden_base):
    from scripts.run_golden import run

    assert run(golden_base, make=True) == {"golden_synth": []}
    exp = json.loads((golden_base / "golden_synth/expected.json").read_text())
    assert exp["A"]["valid"] and exp["delta_ml"] == pytest.approx(57.0, rel=0.05)
    assert run(golden_base) == {"golden_synth": []}
    # a 5 % volume drift must fail
    exp["A"]["vol_ml"] *= 1.05
    (golden_base / "golden_synth/expected.json").write_text(json.dumps(exp))
    errs = run(golden_base)["golden_synth"]
    assert any("volume" in e for e in errs)
