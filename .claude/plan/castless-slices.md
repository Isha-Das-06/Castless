# Castless: slice plan (orch-build-mvp, Gate 1)

Source of truth: `.claude/plan/castless.md`. Size tier: **large** (spec doc, new external deps, public contract).
Order follows section 7. Every slice is tested on synthetic scans first. A slice is done when its
section 11 tests pass; then it is reviewed (code-reviewer, plus security-reviewer where file paths,
uploads or user input are touched) and committed as one `feat:` commit.

## Environment and setup (part of slice 1)
- `git init` in the current folder (the repo stays at this path; no move, see 14.2 below).
- Install `uv` (pip), then `uv python install 3.11`, venv with numpy 1.26.4 pinned and the section 3 stack.
- `.gitignore`: `data/`, `demo_data/`, `.venv/`, `node_modules/`, `frontend/dist/`.
- record3d: one `pip install record3d` attempt from a path without spaces. If it fails, `record3d_live.py` is a stub that raises `E_NO_DEVICE`.
- PrusaSlicer is not installed, so `print_estimate` uses volume x PLA 1.24 g/cm3 and a fixed mm3/min rate, flagged `estimated`.

## Section 14 defaults
1. Dorsal 200 degree shell (`arc_deg: 200`), table-chord slice closing.
2. Repo stays where it is. Only record3d is built from a path without spaces.
3. No Mac/Linux capture relay.

## Slices

| # | Slice | Main files | Done when (section 11 tests) |
|---|---|---|---|
| 1 | Contracts + synthetic foundation + server stub | `pyproject.toml`, `config.py`, `core/types.py`, `core/wire.py`, `core/scanio.py`, `tests/fixtures/synthetic_arm.py`, `scripts/make_synthetic_scan.py`, `server/stub.py` + minimal `app.py`, `scripts/export_schema.py` | Wire formats round trip (cmesh, point frame); fixture analytic volume matches the frustum formula; synthetic scan folder matches 5.1 layout; contract test: every stub response validates against `types.py` |
| 2 | Capture to skin | `capture/sources/{base,replay,record3d_live}.py`, ScanWriter, `capture/fusion.py` (TSDF, ARKit to OpenCV, conf filter, jump filter, table RANSAC), `geometry/skin.py`, `scripts/{record,replay}.py`, point-frame emission from replay | Fusion: 2 synthetic ARKit frames fuse without mirroring; full synthetic scan replays to a skin mesh with the table removed |
| 3 | Landmarks, shell, validation, STL | `geometry/{landmarks,grid,shell,validate,export}.py`, `core/{xform,cache}.py`, `capture/coverage.py`, `pipeline.py` (`process_scan`, `preview_design`), `scripts/bench_regen.py` | Shell wall 2.4 +/- 0.15 mm; inner gap +/- 0.15 mm; watertight, one component; draft regen under 1.0 s (bench gate). MediaPipe path built, synthetic scans use the manual/fixture landmark path |
| 4 | Live server | `server/{ws,jobs}.py`, `routes_{sessions,scans,designs}.py`, `ws_log.jsonl`, latest-wins single worker, `pipeline.step` events | WS integration test: `design.preview` gives a `design.ready` whose cmesh decodes; stale `req_id`s coalesce; contract test over live messages |
| 5 | Frontend core | Vite + TS + React, `protocol.gen.ts` from the schema, `transport`/`wsTransport`/`replayTransport`, store, mode bar, keys, `steps.ts` cold entry, `Engine`, `PointCloudLayer`, `SplintLayer`, grow, heatmap + legend, ticker, sliders (120 ms debounce, req_id), served by FastAPI at :8000 | Cross-language wire round trip (TS decodes Python-written cmesh and point frames); typecheck + build; steps 1-3 run against the synthetic session in the browser |
| 6 | Rescan and compare | `geometry/{register,measure}.py`, `routes_compare.py`, heat/clearance cmesh; Fit + Rescan steps | Slab volume within 1% (clean) / 2% (sigma 1 mm); sleeve t = 3 mm gives median 3.0 +/- 0.3 mm and dmL within 5%; ICP recovers 5 deg / 10 mm within 0.5 deg / 0.5 mm |
| 7 | Outputs, timeline, AR | `geometry/{flatten,timeline}.py`, PDF/DXF/SVG export, morph cmesh; Timeline, Outputs steps; `ar.html` + `src-ar/ar-main.ts`, QR | Cylinder patch width R.theta +/- 0.5%, distortion < 1%; PDF scale square 141.73 pt; DXF bbox equals pattern extents |
| 8 | Design layer | `geometry/{design2d,vents,relief}.py`, name emboss, stickers in the 2D layer, pressure proxy; Design step UI | Shell with vents, name and stickers still watertight / one component; wall test still passes; bench gate still under 1.0 s |
| 9 | Capture extras (mocked hardware) | `capture/{stamp,stickers,card_scale}.py`, `sources/{r3d_import,vggt_import}.py` (VGGT stub only), marker skeleton to (z, s) paths | Tap detector fires within 60 ms, no false positives on a 20 s synthetic sweep; sticker clusters within 3 mm on a synthetic colored skin |
| 10 | Hand tracking + demo tiers | `hands/{oneEuro,gestures,HandTracker,pointerBus}.ts`, `HandCursor`, demo bundle from `ws_log.jsonl`, `D` replay, `X` panic, golden runner | Gesture unit tests on recorded/synthetic landmark sequences; offline test: all assets load with no network |

## Hardware parts built against mocks only
record3d live capture, tap detection on a phone, webcam hand tracking, phone AR, travel router.

## Benchmark rule
The 1.0 s regen target is a target, not a blocker: under 2.0 s passes, and the measured number is logged.

## Inner loop
The section 11 tests are the pass gate (red, green, refactor per slice). The GAN generator/evaluator
loop is not run per slice; a browser check of the running app replaces its evaluator for slices 5, 7, 8, 10.
