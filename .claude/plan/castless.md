# Implementation Plan: Castless (whole system)

Source: `Castless_full_plan.pdf` (v3). Planning method: `/multi-plan` without the ccg-workflow runtime. The two views came from two Claude planning subagents instead of Codex and Antigravity: backend/geometry, and frontend/UX. Claude synthesized them below. The repo is empty, so every file below is new.

### Task Type
- [ ] Frontend
- [ ] Backend
- [x] Fullstack (A = capture, B = geometry engine, C = frontend and pitch, working in parallel against stubs)

---

## 1. Decisions that change or sharpen the PDF

1. **The volar side is never seen, because the arm rests on the table.**
   - Remove the table plane (RANSAC) before fusion.
   - The default shell is a dorsal/radial shell of about 200°, which is how most resting-hand and wrist splints are built anyway.
   - Volume is computed per slice and each slice is closed with the table chord.
   - For a fuller wrap, prop the arm on two narrow foam blocks (elbow and palm). The same code handles closed slices.
2. **A compression sleeve is too thin to measure.** A 0.5 mm sleeve adds only about 12 mL over 100 mm, which is close to LiDAR noise.
   - **Buy a 3 mm neoprene or 5 mm foam tubular sleeve** (about 75 mL change).
   - Report the slab-averaged median radial change, not per-point values.
3. **Most design features are 2D images in an unwrapped arm space** (z along the arm, s = arc length).
   - This covers the trim arc, strap slots, vents, patterns, the name, marker paths and sticker zones.
   - A bilinear lookup lifts them onto the voxel grid. Only the thumb cutout and the distal MCP trim plane are true 3D SDFs.
   - Sliders become 2D work plus one marching cubes pass, which is fast.
   - The flat pattern reuses the same outlines pushed through the flattening map.
4. **One canonical frame and one set of units on the wire.**
   - *ArmFrame*: origin at the wrist crease, **+z proximal** along the forearm, **+y dorsal** (the table normal), +x radial (mirrored for a left hand).
   - All wire geometry is **float32 mm in ArmFrame**. The frontend applies `scale 0.001` once on a root group.
   - GLBs for AR and downloads are in meters, Y-up.
5. **The frontend owns animation pacing; backend events only gate it.** The "splint grows" sequence has minimum beat durations, so a fast backend still looks deliberate and a slow one shows a shimmer.
6. **Every step can be entered cold.** Each demo step declares what artifacts it needs. Anything missing loads from the demo bundle. Jumping between steps, demo mode and crash recovery all use that one code path.
7. **Everything is served from one origin: FastAPI at `http://localhost:8000`.** It serves the built frontend, `/api`, `/ws` and `/ar`.
   - No CORS.
   - The webcam (`getUserMedia`) needs a secure context, and localhost counts.
   - Run no Vite dev server on stage.
8. **The repo path contains a space** (`projects claude`). Build `record3d` from a path without spaces, or move the repo to `C:\dev\castless`.

---

## 2. Architecture

```
iPhone Pro (Record3D, USB) ──► capture/ (A) ──► Scan folder on disk (always recorded)
                                   │                    │
                    binary point frames 5–10 Hz         ▼
                                   │            geometry/ (B): skin → landmarks → grid/SDF
                                   │              → shell (band, trim, relief, vents, designs)
                                   │              → validate → measure/compare → flatten → export
                                   ▼                    │
                      server/ FastAPI: REST + one WebSocket /ws + static frontend + /ar
                                   │  JSON events + mesh URLs (.cmesh binary; GLB for AR)
                                   ▼
                      frontend/ (C): React chrome + imperative three.js Engine
                         Transport = WsTransport | ReplayTransport (events.jsonl)
                                   │
                         judge's phone ◄── /ar/{id} model-viewer (travel router + QR)
```

**Replay parity.**
- The backend logs every outgoing WS message to `data/sessions/{sid}/ws_log.jsonl`.
- Copying a good session folder into `frontend/public/demo/<name>/` turns it into the frontend's canned fixture.
- Live, backend replay (`D` key) and frontend-only panic (`X` key) are three tiers of the same flow.

---

## 3. Stack

### Python (A + B): Python **3.11 via `uv`**, numpy **1.26.4** pinned
| Need | Choice |
|---|---|
| Capture | `record3d` (built from source; needs CMake ≥3.13, VS 2022 C++ Build Tools, iTunes/Apple Devices) |
| TSDF / ICP / raycast | Open3D 0.19: `t.geometry.VoxelBlockGrid` (CPU), `registration_icp` point-to-plane with TukeyLoss, `RaycastingScene` (closest points with normals give a signed distance on open meshes) |
| Coverage | own numpy count grid at 4 mm |
| Marching cubes | `skimage.measure.marching_cubes(..., mask=)` |
| Landmarks | `mediapipe` Tasks HandLandmarker; commit `assets/hand_landmarker.task`; install only opencv-contrib, not opencv-python as well |
| Mesh ops | `trimesh` 4.x (I/O, GLB, 3MF), `manifold3d` (manifold check), `pymeshfix` (last-resort repair) |
| Flatten | `libigl` pinned (smoke-test `igl.lscm` / `igl.ARAP`); about 60 lines of scipy LSCM as the fallback |
| 2D design layer | `scipy.ndimage`, `cKDTree`, `skimage.morphology.skeletonize`, `find_contours`, `shapely`, Pillow (name text, OFL font) |
| Outputs | `reportlab` (1 mm = 72/25.4 pt), `ezdxf` (mm units), PrusaSlicer CLI (optional, for print time and grams) |
| Server | `fastapi`, `uvicorn[standard]`, pydantic v2; **threads, not processes** (spawn plus Open3D on Windows is a mess) |
| Tests | `pytest`, `pytest-benchmark` |

### Frontend (C)
- Vite + TypeScript + React 18 for the screen chrome.
- **three.js used directly in one `Engine` class**, not react-three-fiber, because the busy paths are imperative.
- Zustand for state.
- three-mesh-bvh for raycasts.
- gsap for the pipeline animation.
- A hand-written SVG volume chart.
- `@mediapipe/tasks-vision` with its wasm files and model copied into `public/mediapipe/`, never loaded from a CDN.
- `@google/model-viewer` on a separate `ar.html` page.
- `qrcode`.
- Self-hosted fonts: Atkinson Hyperlegible Next, plus Fredoka for the Design step only.

**One source of truth for types.**
- B's pydantic models in `castless/core/types.py` are exported to JSON Schema (`scripts/export_schema.py`).
- That schema is turned into `frontend/src/net/protocol.gen.ts` with `json-schema-to-typescript`.
- `protocol.ts` re-exports the generated types and adds the binary decoders.

---

## 4. Repo layout

```
castless/                         # repo root (move out of the path with a space if record3d complains)
  pyproject.toml  uv.lock  .python-version
  castless/
    config.py                     # constants: card 85.60x53.98, PLA 1.24 g/cm3, defaults
    core/  types.py  scanio.py  wire.py  xform.py  cache.py
    capture/ (A)
      sources/ base.py record3d_live.py replay.py r3d_import.py vggt_import.py
      fusion.py  coverage.py  stickers.py  stamp.py  card_scale.py
    geometry/ (B)
      skin.py landmarks.py grid.py design2d.py vents.py relief.py shell.py
      validate.py register.py measure.py timeline.py flatten.py export.py
    pipeline.py                   # process_scan, preview_design, finalize_design, compare
    server/ app.py ws.py jobs.py stub.py
            routes_sessions.py routes_scans.py routes_designs.py routes_compare.py
  scripts/ smoke_imports.py record.py replay.py make_synthetic_scan.py bench_regen.py
           export_schema.py vggt_remote.py
  tests/  fixtures/synthetic_arm.py  test_*.py  golden/
  assets/ hand_landmarker.task  fonts/  slicer/pla.ini
  demo_data/                      # golden scans: keep on USB + cloud, not git
  data/                           # gitignored runtime sessions
  frontend/
    index.html ar.html vite.config.ts      # multi-page; dev proxy /api /ws -> :8000
    public/ mediapipe/ fonts/ stickers/ demo/<session>/{ws_log.jsonl, *.cmesh, *.glb, pattern.svg}
    src/
      app/    App.tsx steps.ts keyboard.ts theme.css tokens.ts
      state/  store.ts
      net/    protocol.ts protocol.gen.ts transport.ts wsTransport.ts replayTransport.ts
              pointFrame.ts cmesh.ts
      scene/  Engine.ts cameraRig.ts PointCloudLayer.ts ArmLayer.ts SplintLayer.ts
              heatmapMaterial.ts colormaps.ts grow.ts morph.ts decals.ts raycast.ts
      hands/  HandTracker.ts oneEuro.ts gestures.ts pointerBus.ts HandCursor.tsx
      ui/     ModeBar PipelineTicker BigStat Legend SliderPanel StickerTray DesignPanel
              VolumeChart TimelineScrubber QrPanel SlicerView PatternView ScanPrompt DebugOverlay
      steps/  ReadyStep ScanStep SplintStep FitStep DesignStep RescanStep TimelineStep ArStep OutputsStep
    src-ar/ar-main.ts
```

---

## 5. Contracts (agree in hour 0–1, then freeze)

### 5.1 Scan folder on disk (live sessions always record; replay reads the same folder)
```
data/sessions/{sid}/
  session.json            {id, label, handedness, created, reference_scan_id}
  ws_log.jsonl            every outgoing WS message (becomes the frontend demo fixture)
  scans/{scan_id}/
    meta.json             {id, created_utc, display_time, source:"record3d"|"replay"|"vggt",
                           depth_wh:[256,192], rgb_wh, K_rgb, depth_units:"mm_u16",
                           pose_conv:"arkit_c2w", frame_count, fps, device,
                           calib:{stamp_offset_cam_m:[x,y,z]}}
    frames/rgb/{i:06d}.jpg  frames/depth/{i:06d}.png (uint16 mm)  frames/conf/{i:06d}.png
    frames/index.npz      t[N], T_wc[N,4,4] (ARKit c2w), has_depth[N]
    poses_hi.npz          full-rate pose stream (for tap detection)
    events.jsonl          {"t", "type":"tap"|"marker"|...}
    derived/ skin_world_mm.ply table_plane.json landmarks.json arm_frame.json coverage.npy
             stickers.json grid_{res}.npz
  designs/{did}/ params.json validation.json metrics.json shell.{stl,3mf,glb,cmesh}
                 pattern.{pdf,dxf,svg,json}
```
ARKit c2w → OpenCV: `T_cv = T_arkit @ diag(1,-1,-1,1)`. Scale `K_rgb` by depth_w/rgb_w for the depth image.

### 5.2 Core types (`core/types.py`)
- `Landmarks{pts_mm:{wrist, thumb_cmc, thumb_mcp, thumb_ip, thumb_tip, index_mcp, middle_mcp, pinky_mcp, radial_styloid, ulnar_styloid}, source:"mediapipe"|"manual", confidence}`
- `ArmFrame{T_world_arm, crease_z:0, R_profile:[(z,R)]}`
- `DesignParams`:

  ```
  {res_mm:1.0, gap_mm:1.0, thickness_mm:2.4, arc_deg:200,
   distal:{plane_offset_mm:10}, proximal_len_mm:150,
   thumb:{mode:"cutout"|"none", clearance_mm:3},
   straps:{count:2, slot_len_mm:28, slot_w_mm:4},
   relief:{on, height_mm:2.5, radius_mm:8, curvature_pct:95, extra_pts:[]},
   vents:{on, airflow:0..1, min_strut_mm:2.5, cell_min_mm:6, cell_max_mm:18,
          pattern:"voronoi"|"honeycomb"|"stars"|"scales"|"marker", seed},
   name:{text, height_mm:12, depth_mm:1.0, side:"radial"},
   stickers:[{id, design, pos_mm, normal, size_mm, rot_deg, mode:"emboss"|"cutout",
              source:"screen"|"phone"|"detected"}]}
  ```
- `ValidationReport{watertight, manifold, islands_removed, min_wall_mm, thin_area_pct, overhang_cm2, repaired[], pass, checks:[{name, pass, value}]}`
- `Comparison{T_new_to_ref, icp_rmse_mm, fitness, region:{z0:20,z1:120}, vol_ref_ml, vol_new_ml, delta_ml, mean_radial_mm, median_radial_mm, max_mm, circ_profile[], interference_pct}`

### 5.3 Binary formats
**Point frame** (WS binary; A sends it, C decodes it in `pointFrame.ts`):
```
u8 type=1 | u8 flags | u16 scan_no | u32 seq | u32 count | f32[3] origin_mm
| int16[count*3] xyz mm relative to origin | u8[count] observation count
```
- Each frame is a full snapshot, never a delta.
- 5–10 Hz, voxel-downsampled to 2–3 mm, about 10–40k points.

**Mesh** (`.cmesh`, fetched over HTTP by URL; never pushed over the socket):
```
"CMSH" | u32 header_len | JSON {kind, id, req_id, nv, nf, attrs:[{name, dtype:"f32", comps}]} | pad4
| f32 V[nv*3] (mm, ArmFrame) | u32 F[nf*3] | attrs...
```
Standard attributes:
- `gap_mm`: splint-to-skin gap
- `support` (0..1)
- `pressure`: the proxy value
- `dist_mm`: rescan signed distance
- `clearance_mm`: below 0 where the old splint now digs in
- `flat_uv` (2 comps): for the unroll morph

GLB (meters, decimated to about 50–100k triangles) is used only for AR and downloads.

### 5.4 WebSocket `/ws`
Every JSON message carries `{v:1, type, sid, seq}`. Binary frames carry point frames only.

**Server → client**
```
hello            {mode:'live'|'replay', recordings[]}
scan.status      {scan_id, label:'A'|'B', state:'streaming'|'fusing'|'processing'|'ready'|'error', fps, frames, tracking}
scan.coverage    {scan_id, pct, regions:{thumb, wrist, forearm}, prompt?, focus_region?}
scan.done        {scan_id, skin_url, wrist_circ_mm}
pipeline.step    {job_id, step:'fuse'|'landmarks'|'shell'|'relief'|'vents'|'validate'|'export', state:'start'|'done'|'fail', ms?}
landmarks        {scan_id, pts_mm, forearm_axis}
design.ready     {req_id, quality:'draft'|'final', design_id?, mesh_url, glb_url?, stl_url?,
                  validation:ValidationReport, metrics:{volume_cm3, grams, vents, min_wall_mm}}
compare.result   {cid, from, to, ...Comparison, heat_url, oldsplint_fit_url}
timeline         {points:[{scan_id, t, vol_ml, simulated?}], morph_url, trend:{ml_per_day, threshold_ml, refit_in_days}}
stamp.event      {sticker_id, design, pos_mm, normal, snap_dist_mm}
stickers.detected {items:[{design, pos_mm, normal}], strokes_url?}
outputs.ready    {design_id, pattern_svg_url, pdf_url, dxf_url, distortion_p95_pct, slicer:{print_min, grams, layers}}
job.progress     {job_id, pct, label}
error            {code, message, recoverable, hint}
   codes: E_NO_DEVICE E_TRACKING_JUMP E_LOW_COVERAGE E_NO_HAND E_ALIGN_POOR E_VALIDATION E_EMPTY_FIELD
```
**Client → server**
```
session.mode     {mode:'live'|'replay', recording?}
scan.start       {label}          scan.stop        rescan.start
design.preview   {req_id, scan_id, quality:'draft'|'final', params:DesignParams}
sticker.arm      {sticker_id, design}     // the next phone tap places this design
sticker.place    {id, design, pos_mm, normal, scale, rot_deg, source}
outputs.request  {design_id}              ping {t}
```

**Scheduling rules**
- The client debounces sliders by **120 ms** (trailing) and sends `draft` while dragging and `final` on release.
- At most one request is in flight plus one queued.
- The client drops any `design.ready` whose `req_id` is older than the latest it sent.
- The server runs one geometry worker thread with latest-wins coalescing.

### 5.5 REST (`/api`)
```
POST /sessions                       GET /sessions/{sid}
POST /sessions/{sid}/scans/start     {source:"record3d"|"replay", replay_of?, speed?} -> {scan_id}
POST /scans/{id}/stop                -> finalize fusion, process_scan (emits pipeline.step)
POST /sessions/{sid}/scans/import    multipart zip | VGGT output | .r3d
GET  /scans/{id}                     summary, landmarks, coverage, warnings
GET  /scans/{id}/skin.cmesh?attrs=coverage,pressure
PUT  /scans/{id}/landmarks           manual override (4 clicks in C's UI)
PATCH /scans/{id}                    {display_time}
POST /scans/{id}/designs             {params} -> {design_id}   (final, 0.6 mm)
GET  /designs/{did}  /shell.{cmesh,glb,stl,3mf}  /pattern.{pdf,dxf,svg,json}  /print_estimate
POST /sessions/{sid}/compare         {ref, new} -> Comparison;  GET /compare/{cid}/heat.cmesh
GET  /sessions/{sid}/timeline        GET /sessions/{sid}/morph.cmesh?from&to  (base V,F + per-vertex delta)
POST /stamp/calibrate
GET  /ar/{did}                       model-viewer page
```

---

## 6. Performance budget

**Capture**
- TSDF voxel 1.5 mm, `sdf_trunc` 6 mm, `depth_max` 0.6 m. Keep only pixels with confidence 2.
- Integrate every second frame (about 5 ms each on CPU).
- Extract the live mesh at 2 Hz, cropped to the ROI.
- Reject frames whose pose jumps more than 3 cm.

**Geometry grid**
- Preview (draft) grid: 1.0 mm, about 110×90×220 (2.2 M voxels), with about 400k active.
- Final grid: 0.6 mm (about 10 M voxels), about 5 s with a progress bar.

**Cache layers**

| Layer | Contents | Cost | Rebuilt when |
|---|---|---|---|
| L0 per scan | skin, landmarks, ArmFrame, curvature | ~10 s | once, in the background job |
| L1 per (scan, res) | skin SDF, active band −1…13 mm, per-voxel (z, θ, s, r), base support map | ~1 s | once |
| L2 per param subset | 2D images at 0.5 mm in (z, s): trim/slots, vents, name, stickers, marker; relief field | 20–100 ms each | only when their own params change |
| L3 | LRU of 8 finished meshes keyed by the full param hash | 0 | slider back-and-forth is instant |

**Slider regeneration target: under 1.0 s**

| Step | Time |
|---|---|
| Band field | 10 ms |
| 2D lookups | 30 ms |
| Vents | 100 ms |
| `ndimage.label` island removal | 30 ms |
| Masked marching cubes | 300–450 ms |
| Pack and serve | 50 ms |

`scripts/bench_regen.py` gates this from hour 8.

**Frontend**
- Point cloud: one preallocated 150k-point `BufferGeometry` with `setDrawRange`.
- `pixelRatio` ≤ 1.5, no shadows, `RoomEnvironment` lighting.
- Hand tracking runs only in the Design step, at 30 Hz from a 640×480 webcam.

---

## 7. Implementation Steps (36 h; owners A / B / C)

| Hours | A: Capture | B: Geometry + server | C: Frontend + pitch | Done when |
|---|---|---|---|---|
| **0–1 (all)** | Agree contracts | `core/types.py`, `wire.py`, `server/stub.py` (canned events and meshes), `export_schema.py` | `protocol.ts` from the generated types, scaffold, `Transport` interface | Stub serves a canned `design.ready`; C loads it |
| **1–4** | Record3D live on Windows, `ScanWriter`, `ReplaySource`, binary point frames. By hour 3–4, record the **golden set**: bare arm; 3 mm sleeve; neon stickers + marker; a scan with 3 taps | `make_synthetic_scan.py` (raycast depth frames of the analytic arm in ARKit convention), fusion on synthetic data, `skin.py`, `grid.py` | Store, mode bar, presenter keys, `Engine`, `PointCloudLayer` driven by a procedural mock | Live colored point cloud on the laptop; golden scan replays through fusion to a skin mesh. **Cut:** Record3D not working by hour 2 → capture relay (risk 1) |
| **4–12** | Live mesh streaming, table RANSAC, coverage grid + regions | `landmarks.py` (MediaPipe lift + manual override), ArmFrame, `shell.py` (band, arc trim, MCP plane, thumb capsule, slots), `validate.py`, STL export, WS `design.preview`, cache layers | Load `.cmesh`, grow animation, pipeline ticker, sliders with `req_id`, heatmap shader + legend; **hand-tracking spike** (offline wasm, cursor, dwell, pinch), pulled forward because it needs no backend | Golden scan → validated STL; sliders regenerate in under 1 s; synthetic shell test passes. **Cut:** drop the thumb cutout before dropping the validator |
| **12–18** | Harden the rescan flow; VGGT smoke run | `register.py`, `measure.py`, compare + fit/clearance heatmap, regenerate | Rescan step, tape compare (`M`), panic (`X`), canned data for steps 1–6 | Golden bare/sleeve pair: median radial change within 0.5 mm of the sleeve; steps 1–6 run live and recorded. **Cut (PDF):** live scan shaky → main demo on recorded scans |
| **18–24** | Scan a teammate with 0/1/2 bandage layers to build a real timeline | `flatten.py` + PDF/DXF/SVG, `timeline.py`, morph export | Timeline (morph, SVG chart, prediction), Outputs (pattern, downloads), **AR page + router test on a real iPhone and a real Android phone** | 1:1 PDF's 50 mm square measures 50 mm; refit ETA shows; judge-phone AR works over the router. **Cut:** if LSCM/ARAP misbehaves, ship the raw (z, s) unwrap plus its distortion map |
| **24–28** | Vertex-color sticker detection (green/magenta/blue only) | `relief.py` + pressure proxy, patterns, name emboss, **basic uniform Voronoi vents** (needed for demo step 3) | Design step: pattern chips, name, sticker tray, comfort before/after; projector check at about hour 24 | Comfort before/after visible; vents and name on the shell |
| **28–32** | `stamp.py` tap detection + calibration, marker skeleton → (z, s) paths | Stickers and marker paths into the 2D design layer | Place on screen, then stamp on arm, then show detected stickers; record a golden run | **Cut (PDF):** if behind, keep only pick on screen + place on screen |
| **32–34** | Coverage prompts polish | Smart vents driven by the support map, AR GLB decimation, slicer estimate | Slicer view, polish, projector pass, backup video (OBS on recorded data, edited in DaVinci) | Backup video exported |
| **34–36** | Code freeze at 34 | Bug fixes only | Two full rehearsals with a teammate as the judge | — |

**Never cut:** demo mode and panic, mode bar and keys, heatmap and legend, rescan numbers, LAN AR with QR.

**Frontend cut order:** unroll morph → slicer animation (use a screenshot plus stats) → real-sticker display → stamp on arm → open-palm rotate → Tier 0 AR → optimistic thickness preview.

---

## 8. Demo screen map (C)

**Layout at 1920×1080:**
- Top mode bar: `Ready · Scan · Splint · Fit · Design · Rescan · Timeline · AR · Outputs`, a live/recorded chip, and a connection dot.
- Left 68%: 3D viewport.
- Right 32%: panel for the current step.
- Bottom: pipeline ticker `Scan → Fuse → Landmarks → Shell → Check → Rescan → Output`, lit by `pipeline.step` events.

| # | Viewport | Panel |
|---|---|---|
| 1 Ready | Turntable of the last splint | "Rest your forearm on the table", device status |
| 2 Scan | Live points: bluish-green covered, vermilion missing (pulsing) | Coverage ring, 48 px prompt, per-region bars |
| 3 Splint | Landmark pins → shell grows elbow to fingers → vents punch → relief pulses | Sliders (thickness, vent density, support↔airflow), validator checklist |
| 4 Fit | Gap heatmap with 1 mm contour lines, hover probe | Legend in mm, wrist circumference 120 px, `M` tape compare, comfort toggle |
| 5 Design | Pattern plus sticker decals | Pattern chips, name, 6 huge stickers, webcam mini-window, mode tabs |
| 6 Rescan | Scan B heatmap; old splint in wireframe, vermilion where it no longer fits; crossfade to the regenerated splint | "+75 mL", "+3.0 mm median", "sleeve: 3.0 mm" |
| 7 Timeline | Morph via `morphTargetInfluences` | SVG volume graph, scrubber, dashed trend, "Refit in ~9 days" |
| 8 AR | Splint at real scale | Wifi QR + URL QR, tier badge |
| 9 Outputs | Slicer clip-plane sweep / flat pattern with distortion map / unroll morph | Print time, grams, PDF/DXF/STL buttons |

**Keys:**

| Key | Action |
|---|---|
| `1`–`9`, `←` `→`, PgUp PgDn | Jump / previous / next step (PgUp/PgDn also come from a presentation clicker) |
| `Space` | The step's main action |
| `D` | Live ↔ backend replay |
| `X` | Panic: frontend-only canned data |
| `R R` (twice within 1 s) | Reset session |
| `H` | Hand tracking on/off |
| `C` | Webcam mini-window on/off |
| `F` | Heatmap on/off |
| `P` | Comfort before/after |
| `M` | Enter tape measurement |
| `Q` | Fullscreen QR / cycle AR tier |
| `Z` | Camera presets |
| `T` | Light/dark theme |
| `` ` `` | Debug overlay |
| `Shift+S` | Record the incoming WS stream as a fixture |

**Visual direction**
- **Two registers on one set of tokens:**
  - "Clinic" for the numbers-first steps.
  - "Sticker-book" for Design only.
- Dark default theme: bg `#0E1116`, panels `#171B22` with 1 px `#2A313C` borders, text `#F4F1EA`.
- **Okabe-Ito color meanings, fixed across the app:**

  | Color | Meaning |
  |---|---|
  | Green `#009E73` | Good / covered |
  | Vermilion `#D55E00` | Problem / missing / tight / no longer fits |
  | Orange `#E69F00` | Caution |
  | Sky `#56B4E9` → blue `#0072B2` | Loose |
  | Violet `#A78BFA` | Interactive elements only, never data |

- Contour lines and numeric probes back up every color scale.
- Type is Atkinson Hyperlegible Next, nothing under 24 px at 1080p, and headline numbers at 120 px.
- The arm is drawn neutral gray at 35% opacity, never skin-colored. The splint is warm white `#EDE8DF`.

**Hand tracking**
- **Cursor:** mirrored index tip, with only the central 60% of the frame mapped to the full screen. One Euro filter (minCutoff 1.0, beta 0.02).
- **Pinch:** distance(4,8) ÷ distance(0,9). On below 0.25, off above 0.40, held for 2 frames. The cursor locks when the pinch starts.
- **Dwell:** a 1.0 s ring with magnetic targets and a 150 ms grace period. 800 ms cooldown after a selection, with a pop sound.
- **Open palm** held for 300 ms rotates the arm.
- **Mouse:** the last active input wins.
- **Kit:** bring a small USB LED light for a dim room.

**Phone AR**
- `ar.html?id=` uses `<model-viewer ar ar-modes="scene-viewer quick-look" ar-scale="fixed">`. Leave WebXR out.
- Tiers:
  0. Public HTTPS host. Optional, and it puts the judge's arm mesh in the cloud, so say so.
  1. Travel router plus two QR codes (wifi join, URL).
  2. Hand over the team's phone.
  3. Play a screen recording.
- Test Quick Look and Scene Viewer over plain HTTP by hour 20. If they refuse, use a `cloudflared` tunnel for HTTPS.
- Pitch honestly: AR places the splint at true scale. It does not track the arm.

---

## 9. Key pseudo-code (B and A)

```python
# --- grid + SDF band + trim (grid.py / shell.py) ---
def build_grid(skin, arm, res):                                   # L1, cached
    P = grid_points(bbox(trim_region(arm)).pad(12), res)          # (N,3) mm, ArmFrame
    q = scene.compute_closest_points(P)                           # open mesh OK
    d = norm(P - q.points) * sign(dot(P - q.points, q.normals))   # + outside (air)
    active = (d > -1) & (d < 13)
    z, th = P[active,2], atan2(P[active,0], P[active,1])          # theta=0 dorsal
    return Grid(d, active, z, th, s=th * R_of_z(z), r=hypot(P[active,0], P[active,1]))

def shell_field(G, p, L2):
    off  = p.gap + L2.relief                                      # relief lifts inner surface
    band = max(off - G.d, G.d - (off + p.thickness))              # <0 inside wall
    band = min(band, L2.emboss_sdf(G))                            # name/sticker emboss
    f = max(band,
            sample(L2.trim_img, G.z, G.s),                        # arc +/- arc_deg/2, z range, rounded
            plane_sdf(G.P, mcp_plane(lm, p.distal.plane_offset_mm)),
            -capsule_sdf(G.P, lm.thumb_cmc, lm.thumb_ip, r=thumb_r + p.thumb.clearance_mm),
            -sample(L2.slots_img, G.z, G.s),
            -sample(L2.vent_img,  G.z, G.s))                      # radial prisms -> through-holes
    vol = full(G.dims, +1); vol[G.active] = f
    keep = largest_components(ndimage.label(vol < 0), min_frac=0.02)
    vol[~keep & (vol < 0)] = +1
    V, F, *_ = marching_cubes(vol, 0, spacing=(res,)*3, mask=G.active_dilated)
    return Mesh(V + origin, F)

# --- relief (relief.py) ---
def relief_field(G, lm, skin, p):
    C  = [lm.radial_styloid, lm.ulnar_styloid, lm.thumb_cmc] + p.relief.extra_pts
    C += cluster_centers(skin.V[skin.H > percentile(skin.H, p.relief.curvature_pct)], eps=6)
    D2 = cdist2(G.P_active, snap_to_skin(C))
    return p.relief.height_mm * exp(-D2 / (2 * p.relief.radius_mm**2)).max(axis=1)

def pressure_proxy(skin, clearance):                              # labeled "proxy" in the UI
    k = clip(skin.H_convex / skin.H_convex.p95, 0, 1)
    return k * exp(-clearance / 1.5)

# --- Voronoi vents in (z,s) (vents.py) ---
def vent_image(img, support, p):
    r = lerp(p.cell_max_mm, p.cell_min_mm, p.airflow * (1 - support))
    seeds = hex_lattice(mean(r)) if p.pattern == "honeycomb" else variable_poisson(img, r, rng(p.seed))
    d, i = cKDTree(seeds).query(img.pts, k=2)
    s1, s2 = seeds[i[:,0]], seeds[i[:,1]]
    edge = (d[:,1]**2 - d[:,0]**2) / (2 * norm(s2 - s1, axis=1))  # exact distance to bisector
    hole = edge - (p.min_strut_mm + (1 - p.airflow) * 3.0 * support) / 2
    hole[support > 0.8] = -1                                      # trim edges, straps, wrist band, relief, name
    if p.pattern == "marker": hole = stroke_w/2 - edt(~skeleton(marker_img)) * px
    return hole.reshape(img.shape)
# support = max(edge_falloff(<8mm), strap_zones, wrist_band(|z|<15), thumb_zone, relief_zones)

# --- swelling (measure.py) ---
def slab_volume(skin, table, z0=20, z1=120, dz=1.0):
    areas, circs = [], []
    for z in arange(z0, z1 + dz, dz):
        loop = largest_chain(mesh_plane(skin, [0,0,1], [0,0,z]))
        if is_open(loop): loop = close_with_table_chord(loop, table)
        poly = Polygon(loop).buffer(0); areas.append(poly.area); circs.append(poly.exterior.length)
    return simpson(areas, dx=dz) / 1000.0, circs                  # mL, mm

def compare(ref, new):
    T = align_table_planes(kabsch(new.lm, ref.lm), new.table, ref.table)
    T = icp_point_to_plane(new.skin, ref.skin, T, max_corr=5, loss=Tukey(2.0))  # crop z in [-30,160]
    if not (rmse < 2.5 and fitness > 0.6): warn(E_ALIGN_POOR); T = landmark_only(T)
    Vn = transform(new.skin.V, T)
    dist = trilinear(ref.grid.d, Vn)                              # + = bigger than before
    clearance = trilinear(ref.design.offset_field, Vn) - dist     # <0 = old splint digs in
    (vr, _), (vn, _) = slab_volume(ref.skin), slab_volume(Vn)
    return vn - vr, median(dist[in_slab(Vn)]), dist, clearance

# --- flat pattern (flatten.py) ---
def flat_pattern(skin, arm, design):
    Z, TH = meshgrid(arange(zd, zp, 1.0), arange(-a/2, a/2, 1.0 / Rmean))   # seam outside the arc
    hits = scene.cast_rays(axis_pt(Z), radial(TH))
    P = hits.p + hits.n * (design.gap + relief(hits.p))           # inner surface
    V, F, vid = largest_component(*grid_triangulate(P, trim_mask(Z, TH) & ~thumb_capsule(P)))
    uv = igl.lscm(V, F, b := two_far_boundary_verts(V, F), initial_positions(b))
    uv = igl.ARAP(V, F, 2, empty).solve(empty, uv)                # isometric refine
    distortion = per_face_area_ratio(V, F, uv)                    # heatmap; warn if p95 > 3%
    outlines = [map_bilinear(scatter_to_grid(vid, uv), c) for c in find_contours(outline_mask)]
    write_dxf(outlines); write_svg(outlines)
    write_pdf(outlines, scale_square_mm=50, ruler_mm=100, note="print at 100%")

# --- tap detection (stamp.py), pose stream ~60 Hz ---
def detect_tap(buf, skin_scene, offset_cam, armed):
    v = norm(gradient(savgol(buf.pos, 7, 2), buf.t, axis=0), axis=1)
    pre, post = v[(buf.t > now-0.30) & (buf.t < now-0.08)], v[buf.t >= now-0.08]
    tip  = buf.T[-1] @ [*offset_cam, 1]
    snap = skin_scene.compute_closest_points(tip)
    if armed and pre.max() > 0.20 and post.max() < 0.02 and pre.max() / max(post.mean(), 1e-3) > 10 \
       and norm(tip - snap.p) < 0.03 and now - last_tap > 1.0:
        emit("stamp.event", snap.p, snap.n, norm(tip - snap.p))
# calibrate(): 3 taps on a known landmark/sticker -> least-squares offset_cam
```

```ts
// Frontend: slider scheduling (SliderPanel -> wsTransport)
onSliderInput = debounceTrailing(120, () => send({type:'design.preview', req_id: ++latest, quality:'draft', params}))
onSliderRelease = () => send({type:'design.preview', req_id: ++latest, quality:'final', params})
onDesignReady = (m) => { if (m.req_id < latest) return; splintLayer.crossfadeTo(await loadCmesh(m.mesh_url), 300) }

// Grow reveal (heatmapMaterial onBeforeCompile): s = dot(pos, forearmAxis)
// if (s > uGrow) discard; emissive band near uGrow; pos += normal * mix(3.0, 0.0, settle) * 0.001
```

---

## 10. Key Files

| File | Operation | Owner | Description |
|---|---|---|---|
| `castless/core/types.py` | Create | B | The contract: pydantic models, exported to TS |
| `castless/core/wire.py` | Create | B | `.cmesh` pack/unpack, point-frame pack, GLB helpers |
| `castless/server/stub.py` | Create | B | Canned events and meshes so C can work from hour 1 |
| `castless/server/ws.py`, `jobs.py` | Create | B | WS hub, latest-wins single geometry worker, `ws_log.jsonl` |
| `castless/capture/sources/record3d_live.py`, `replay.py` | Create | A | Frame sources; replay uses the same interface |
| `castless/capture/fusion.py`, `coverage.py` | Create | A | TSDF + table removal; coverage grid and prompts |
| `castless/capture/stamp.py`, `stickers.py` | Create | A | Tap detection; neon/marker detection |
| `castless/geometry/grid.py`, `shell.py` | Create | B | SDF band shell, trim, cutouts, marching cubes |
| `castless/geometry/register.py`, `measure.py` | Create | B | Alignment, slab volume, heatmaps |
| `castless/geometry/flatten.py`, `export.py` | Create | B | LSCM/ARAP pattern; STL/3MF/GLB/PDF/DXF |
| `tests/fixtures/synthetic_arm.py` | Create | B | Analytic arm with known volume and sleeve ground truth |
| `scripts/make_synthetic_scan.py`, `bench_regen.py` | Create | B | Phone-free development; regen-time gate |
| `frontend/src/net/protocol.ts`, `transport.ts`, `replayTransport.ts` | Create | C | Contract mirror; live and replay transports are indistinguishable to the UI |
| `frontend/src/scene/Engine.ts`, `heatmapMaterial.ts`, `grow.ts` | Create | C | Imperative three.js core |
| `frontend/src/hands/gestures.ts`, `oneEuro.ts` | Create | C | Hand cursor, pinch, dwell, palm |
| `frontend/src/app/steps.ts`, `keyboard.ts` | Create | C | Step requirements (cold entry) and presenter keys |
| `frontend/ar.html`, `src-ar/ar-main.ts` | Create | C | Phone AR page |

---

## 11. Tests

**Synthetic arm fixture**
- Elliptical frustum: wrist a=30, b=20 mm; proximal a=40, b=30 mm at z=200 mm.
- Hand box, thumb cylinder and known landmarks.
- Optional table plane, noise σ = 1 mm, and a radial sleeve offset t.
- Volume: `V = h/3·(A1 + A2 + √(A1·A2))`. Sleeve: `A(t) = A + P·t + π·t²`.

**Unit tests**

| Test | Pass when |
|---|---|
| Slab volume | within 1% (noise-free) and 2% (σ = 1 mm) |
| Sleeve t = 3 mm | median radial change 3.0 ± 0.3 mm; ΔmL within 5% |
| ICP recovers a 5°/10 mm offset | within 0.5° / 0.5 mm, sleeve on |
| Shell wall (raycast thickness) | 2.4 ± 0.15 mm |
| Inner gap | ± 0.15 mm |
| Mesh validity | watertight, one component |
| Flat pattern of a cylinder patch | width R·θ ± 0.5%, area distortion < 1% |
| PDF scale square | 141.73 pt |
| DXF | bbox equals the pattern extents |
| Tap detector | fires within 60 ms; no false positives on a 20 s sweep |
| Sticker clusters | within 3 mm |
| Wire formats | round trip |
| Fusion | 2 synthetic frames in ARKit convention fuse without mirroring |

**Golden tests.** `demo_data/golden_*` run end to end; compare metrics with tolerances (volume ± 2%, ΔmL ± 5%, validator pass, triangle count ± 10%).

**Contract test.** Every stub response validates against `types.py`, and the TS types are regenerated in CI and pre-commit.

**Benchmark gate.** Preview regeneration under 1.0 s on the demo laptop.

**Offline test.** Wifi off at hour 12 and hour 32. Every asset (MediaPipe wasm, fonts, model-viewer) must load.

---

## 12. Risks and Mitigation

| Risk | Mitigation |
|---|---|
| `record3d` won't build or connect on Windows | VS 2022 C++ tools + CMake, built outside paths with spaces. Then: (b) capture relay on a Mac/Linux laptop over TCP; (c) record on the phone and import `.r3d`/EXR; (d) VGGT video |
| ARKit/OpenCV pose mix-up mirrors the fusion | `T_cv = T_arkit @ diag(1,-1,-1,1)`, plus a synthetic 2-frame unit test |
| Sleeve change lost in noise | 3 mm neoprene or 5 mm foam sleeve; median slab radial change |
| ICP absorbs the swelling | Landmark + table prior, Tukey loss, 5 mm max correspondence, rmse/fitness gate, fallback to landmark-only |
| MediaPipe misses the hand | Median over 30 frames with confidence-2 depth; manual 4-click override via `PUT /landmarks` |
| Arm moves mid-scan | Arm rest, 20 s cap, jump filter, recorded fallback |
| Stamp happens in a new Record3D session (new world frame) | Keep the stream alive from scan through stamp; otherwise a short partial rescan + ICP |
| Neon detection vs skin tones | Green/magenta/blue only, saturation > 0.55, test on several skin tones |
| Islands or thin struts after vents | Label filter, strut ≥ 2.5 mm, opening then pymeshfix |
| libigl API drift | Pin + smoke test; scipy LSCM fallback |
| Mismatched frame or units between B and C | ArmFrame in mm everywhere on the wire; debug axes overlay; contract test |
| Assets load from the internet on stage | Bundle everything; offline tests |
| Backend crashes mid-demo | `X` panic loads canned data; cold-entry steps |
| Quick Look / Scene Viewer refuse HTTP | Test by hour 20; cloudflared HTTPS; phone and video tiers |
| GPU contention (three.js + MediaPipe) | Hand tracking only in Design; pixelRatio cap; no shadows |
| A two-scan "trend" looks thin | Real 0/1/2-layer history on a teammate; synthetic points drawn dashed and labeled "simulated" |
| Windows popups on stage | Focus Assist on, sleep off, Chrome fullscreen, 100% scaling, firewall rule for port 8000 on a private network |
| Medical claims | First-fit prototype for therapists; talk about workflow time, not outcomes |

---

## 13. Pre-hackathon checklist (confirm the rules allow environment prep)
- [ ] `uv` + Python 3.11. `scripts/smoke_imports.py` imports open3d, mediapipe, igl (runs lscm on a quad), manifold3d, skimage, reportlab, ezdxf and record3d.
- [ ] record3d builds on the actual Windows laptop and `get_connected_devices()` sees the iPhone. Record the real fps, depth/RGB sizes and K. Confirm the pose comes at full rate.
- [ ] Record3D USB streaming is unlocked in the app.
- [ ] Capture-relay fallback tested from a Mac or Linux laptop, if one exists.
- [ ] One VGGT run on the rented GPU (40-frame video, card scale recovered).
- [ ] PrusaSlicer CLI + PLA profile.
- [ ] Travel router; firewall rule for port 8000; laptop gets a fixed DHCP lease.
- [ ] `hand_landmarker.task`, MediaPipe wasm and OFL fonts downloaded into the repo.
- [ ] Buy: **3 mm neoprene or 5 mm foam sleeve**, neon stickers (green/magenta/blue), washable markers, tape measure, calipers, foam blocks, USB LED light, presentation clicker.
- [ ] Real iPhone + Android: Quick Look / Scene Viewer open a GLB from a LAN HTTP URL.

## 14. Open decisions for the team
1. Dorsal 200° shell (default) or foam-block propping for a fuller wrap?
2. Move the repo to a path without spaces (`C:\dev\castless`)?
3. Is a Mac or Linux laptop available for the capture relay?

### SESSION_ID (for /ccg:execute use)
- CODEX_SESSION: n/a (ccg-workflow runtime not installed; Claude subagents used)
- ANTIGRAVITY_SESSION: n/a
