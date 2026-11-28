# Castless

Scan a forearm with an iPhone Pro (Record3D), get a printable splint, a 1:1 flat pattern and a phone-AR
preview; rescan later to measure swelling and refit. Plan: `.claude/plan/castless.md`.

## Demo, pitch and video (HerHacks 2026)

| What | Link |
|---|---|
| 🎥 Demo video (explainer, 720p, captions) | [landing/castless_explainer.mp4](landing/castless_explainer.mp4) |
| 📊 Pitch deck (slides) | https://claude.ai/artifact/KvrP7vDiX2r52hvnVNAkEs |
| 🗣️ Pitch speech (plain words) | [demo/deck/Castless-pitch-simple.pdf](demo/deck/Castless-pitch-simple.pdf) |
| 🗣️ Pitch speech (full, with judge Q&A) | [demo/deck/Castless-pitch-speech.pdf](demo/deck/Castless-pitch-speech.pdf) |
| 📸 Screenshots of every step | [demo/deck/shots/](demo/deck/shots/) |

## Run

```powershell
python -m pip install --user uv
python -m uv sync                      # Python 3.11 env (.venv)
cd frontend; npm install; npm run build; cd ..
.venv\Scripts\python scripts\make_demo_bundle.py   # canned demo for X / cold entry (then rebuild the frontend)
.venv\Scripts\python -m castless.server.app        # replay mode, http://localhost:8000
.venv\Scripts\python -m castless.server.app --live # Record3D over USB
```

No phone? `python scripts/make_synthetic_scan.py --sid demo --scan-id bare` (and `--scan-id sleeve
--sleeve 3 --label B`) makes recordings the server can replay.

Keys: `1`-`9` steps, `Space` main action, `D` live/recorded, `X` canned panic replay, `R R` reset,
`H` hand tracking (Design), `C` webcam, `F` heatmap, `P` comfort, `M` tape, `Q` AR tier, `Z` camera,
`T` theme, `` ` `` debug, `Shift+S` record the stream.

No cable? Start with `--host 0.0.0.0` (allow Python through the Windows firewall when asked), put the
phone and laptop on the same Wi-Fi (a phone hotspot works), scan the QR on the Ready step and send the
Record3D `.r3d` export from `/upload`. It becomes the recording that Start scan replays.

Phone AR over the travel router: set `CASTLESS_WIFI_SSID` / `CASTLESS_WIFI_PASS`, open the AR step and
scan the two QR codes (start the server with `--host 0.0.0.0`).

## Test

```powershell
.venv\Scripts\python -m pytest
cd frontend; npx vitest run
.venv\Scripts\python scripts\bench_regen.py        # slider regen gate (target 1 s, pass < 2 s)
.venv\Scripts\python scripts\run_golden.py         # golden scans in demo_data\golden_*
```

## Layout

`castless/core` contract (pydantic -> `frontend/src/net/protocol.gen.ts`), wire formats, scan folders ·
`castless/capture` sources (Record3D, replay, .r3d), TSDF fusion, coverage, stamp, stickers ·
`castless/geometry` skin, landmarks, grid/shell, design layer, validate, measure/register, flatten,
export, timeline · `castless/server` FastAPI (REST + one WebSocket + static frontend + `/ar`) ·
`frontend` React chrome + imperative three.js engine.

Conventions: wire geometry is float32 mm in ArmFrame (origin at the wrist crease, +y table normal,
+z proximal, +x = y × z; palm down the radial side is -x for a right hand). Poses are ARKit
camera-to-world; `T_cv = T_arkit @ diag(1,-1,-1,1)`; pixel centres at integer coordinates.
