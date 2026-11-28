"""Live server state and the WebSocket command handler.

Threads: one capture thread per scan, one JobRunner (scan processing, exports), one geometry worker
(design previews, latest-wins). All outgoing messages go through the Hub (ordered, logged).
"""
from __future__ import annotations

import json
import logging
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import numpy as np
from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from pydantic import ValidationError

from castless import config
from castless.core import types as T
from castless.core.cache import LRU, param_hash
from castless.core.scanio import (ScanWriter, create_replay_scan, create_session, design_dir, load_session, new_id,
                                  scan_dir, session_dir, utc_now)
from castless.core.wire import pack_cmesh
from castless.server.jobs import JobRunner, LatestWinsWorker
from castless.server.ws import Hub

log = logging.getLogger("castless.live")


@dataclass
class ScanEntry:
    scan_id: str
    folder: Path
    label: str = "A"
    state: str = "streaming"
    warnings: list = field(default_factory=list)
    coverage: dict = field(default_factory=dict)


class CaptureJob:
    """Reads a frame source, fuses, streams point frames / status / coverage, records live frames."""

    POINT_HZ = 8.0
    COVERAGE_EVERY_S = 1.0

    def __init__(self, state: "State", entry: ScanEntry, source, record: bool):
        self.state, self.entry, self.source, self.record = state, entry, source, record
        self.stop_evt = threading.Event()
        self.fusion = None
        self.frames = 0
        self.t = threading.Thread(target=self._run, name=f"capture-{entry.scan_id}", daemon=True)

    def start(self) -> None:
        self.t.start()

    def stop(self) -> None:
        self.stop_evt.set()

    def _status(self, state: str, fps: float = 0.0, tracking: str = "normal") -> None:
        self.entry.state = state
        self.state.hub.send(T.ScanStatusMsg(scan_id=self.entry.scan_id, label=self.entry.label, state=state,
                                            fps=round(fps, 1), frames=self.frames, tracking=tracking))

    def _run(self) -> None:
        from castless.capture.coverage import coverage_report
        from castless.capture.fusion import Fusion
        from castless.capture.sources.base import SourceError

        st, e = self.state, self.entry
        writer = None
        try:
            self.source.start()
            self._status("streaming")
            t_last_pts = t_last_cov = 0.0
            t0 = time.perf_counter()
            jumps_seen = 0
            for f in self.source.frames():
                if self.stop_evt.is_set():
                    break
                if self.fusion is None:
                    self.fusion = Fusion(self.source.K_depth, self.source.depth_wh)
                if self.record:
                    if writer is None:
                        meta = T.ScanMeta(id=e.scan_id, created_utc=utc_now(), source="record3d",
                                          depth_wh=self.source.depth_wh, rgb_wh=self.source.rgb_wh,
                                          K_rgb=np.asarray(self.source.K_rgb).tolist(), frame_count=0, fps=0.0,
                                          device=self.source.device, label=e.label)
                        writer = ScanWriter(e.folder, meta)
                    writer.add_frame(f.t, f.T_wc, f.rgb, f.depth_mm, f.conf)
                    writer.add_pose(f.t, f.T_wc)
                self.fusion.add_frame(f)
                self.frames += 1
                now = time.perf_counter()
                if self.fusion.stats.rejected_jump > jumps_seen:
                    jumps_seen = self.fusion.stats.rejected_jump
                    st.hub.send(T.ErrorMsg(code="E_TRACKING_JUMP", message="Tracking jumped; frame skipped",
                                           recoverable=True, hint="Move the phone more slowly"))
                fast = getattr(self.source, "speed", 1.0) == 0
                if (now - t_last_pts) >= 1 / self.POINT_HZ or (fast and self.frames % 6 == 0):
                    t_last_pts = now
                    # dots from the start, even before the table is found (ARKit's y is already up)
                    if self.fusion.stats.integrated > 0:
                        st.hub.send_binary(self.fusion.point_frame(0 if e.label == "A" else 1, self.frames))
                    self._status("streaming", fps=self.frames / max(now - t0, 1e-3))
                if (now - t_last_cov) >= self.COVERAGE_EVERY_S or (fast and self.frames % 24 == 0):
                    t_last_cov = now
                    if self.fusion.table is not None:
                        cov = coverage_report(self.fusion.counts, self.fusion.table.n, self.fusion.table.d * 1000)
                        e.coverage = cov
                        st.hub.send(T.ScanCoverageMsg(scan_id=e.scan_id, pct=cov["pct"],
                                                      regions=T.CoverageRegions(**cov["regions"]),
                                                      prompt=cov["prompt"], focus_region=cov["focus_region"]))
                    else:
                        st.hub.send(T.ScanCoverageMsg(
                            scan_id=e.scan_id, pct=0.0, regions=T.CoverageRegions(thumb=0, wrist=0, forearm=0),
                            prompt="Looking for the table: point the phone down at the arm for a moment"))
        except SourceError as err:
            st.hub.send(T.ErrorMsg(code=err.code, message=str(err), recoverable=True, hint=err.hint))
            self._status("error")
            return
        except Exception as err:  # noqa: BLE001
            log.exception("capture failed")
            st.hub.send(T.ErrorMsg(code="E_INTERNAL", message=f"capture failed: {err}", recoverable=True))
            self._status("error")
            return
        finally:
            try:
                self.source.stop()
            finally:
                if writer is not None:
                    writer.close()
        if self.fusion is None or self.fusion.stats.integrated == 0:
            st.hub.send(T.ErrorMsg(code="E_LOW_COVERAGE", message="No usable depth frames", recoverable=True,
                                   hint="Scan again with the arm in view"))
            self._status("error")
            return
        self.fusion.flush()
        st.jobs.submit(lambda: st.finish_scan(e, self.fusion), on_error=lambda err: st.job_error(e, err))


class State:
    def __init__(self, root: Path | None = None, mode: str = "replay"):
        self.root = Path(root or config.SESSIONS_DIR)
        self.root.mkdir(parents=True, exist_ok=True)
        self.hub = Hub()
        self.jobs = JobRunner()
        self.worker = LatestWinsWorker(self._run_preview)
        self.mode = mode
        self.recording: Optional[str] = None
        self.speed = 1.0
        self.MAX_REPLAY_S = 15.0  # longest a replayed recording takes on screen
        self.session: Optional[T.SessionInfo] = None
        self.scans: dict[str, ScanEntry] = {}
        self.contexts: dict[str, object] = {}
        self.previews = LRU(48)
        self.capture: Optional[CaptureJob] = None
        self.latest_req = -1
        self.armed_sticker: Optional[tuple[str, str]] = None
        self.stamp_thread: Optional[threading.Thread] = None
        self.stamp_offset = np.zeros(3)
        self.recent_poses: list = []
        self.recent_taps: list = []
        self.stickers: list[T.Sticker] = []
        self.last_design: dict[str, str] = {}  # scan_id -> design_id
        self.last_params: dict[str, T.DesignParams] = {}  # scan_id -> params of its latest design
        self.lock = threading.RLock()
        self._scan_locks: dict[str, threading.Lock] = {}
        self.heavy = threading.Semaphore(1)  # REST design/compare/import: one at a time

    # ------------------------------------------------------------ session

    def ensure_session(self) -> T.SessionInfo:
        with self.lock:
            if self.session is None:
                self.new_session()
            return self.session

    def new_session(self, label: str = "", handedness: str = "right") -> T.SessionInfo:
        with self.lock:
            if self.capture is not None:
                self.capture.stop()
            self.session = create_session(label=label, handedness=handedness, root=self.root)
            self.scans.clear()
            self.contexts.clear()
            self.last_design.clear()
            self.last_params.clear()
            self.stickers.clear()
            self.latest_req = -1
            self.hub.set_session(self.session.id, session_dir(self.session.id, self.root))
            return self.session

    def use_session(self, sid: str) -> T.SessionInfo:
        with self.lock:
            self.session = load_session(sid, self.root)
            self.hub.set_session(sid, session_dir(sid, self.root))
            return self.session

    # ------------------------------------------------------------ lookup

    def recordings(self) -> list[str]:
        out = []
        for meta in sorted(self.root.glob("*/scans/*/frames/index.npz")):
            scan = meta.parent.parent
            out.append(f"{scan.parent.parent.name}/{scan.name}")
        for meta in sorted(config.DEMO_DATA_DIR.glob("*/frames/index.npz")):
            out.append(f"demo/{meta.parent.parent.name}")
        return out

    def hello(self) -> T.HelloMsg:
        return T.HelloMsg(mode=self.mode, recordings=self.recordings(),
                          recording=self.recording or self.latest_phone_upload(),
                          rescan_recording=self.pick_recording("B"))

    def latest_phone_upload(self) -> Optional[str]:
        """The newest first-scan (A) recording imported from a phone, so a restart keeps replaying it."""
        best: tuple[str, str] | None = None
        for meta in self.root.glob("*/scans/*/meta.json"):
            try:
                m = json.loads(meta.read_text())
            except (OSError, ValueError):
                continue
            if m.get("source") not in ("r3d", "stray") or m.get("label", "A") not in (None, "A"):
                continue
            if not (meta.parent / "frames/index.npz").exists():
                continue
            key = m.get("created_utc", "")
            if best is None or key > best[0]:
                best = (key, f"{meta.parent.parent.parent.name}/{meta.parent.name}")
        return best[1] if best else None

    def source_of(self, name: str) -> Optional[str]:
        try:
            return json.loads((self.resolve_recording(name) / "meta.json").read_text()).get("source")
        except (ValueError, OSError):
            return None

    def pick_recording(self, label: str) -> Optional[str]:
        """Backend replay: scan A replays the chosen recording; the rescan prefers a recording labelled B
        from the same recorded session (so a demo replays bare arm, then sleeve)."""
        recs = self.recordings()
        if not recs:
            return None
        chosen = self.recording or self.latest_phone_upload() or recs[0]
        if label == "A":
            return chosen
        group = chosen.split("/")[0]

        def label_of(name: str) -> Optional[str]:
            try:
                return json.loads((self.resolve_recording(name) / "meta.json").read_text()).get("label")
            except (ValueError, OSError):
                return None

        for name in recs:
            if name != chosen and name.split("/")[0] == group and label_of(name) == "B":
                return name
        if self.source_of(chosen) in ("r3d", "stray"):
            # A real arm must not be compared with the synthetic swollen arm (a real demo showed
            # "+119 mL"): only another phone recording counts as its rescan.
            phone_b = [n for n in recs if n != chosen and label_of(n) == "B" and self.source_of(n) in ("r3d", "stray")]
            return phone_b[-1] if phone_b else None
        for name in recs:
            if name != chosen and label_of(name) == "B":
                return name
        return chosen

    def resolve_recording(self, name: str) -> Path:
        parts = name.split("/")
        if len(parts) != 2 or not all(T.is_safe_id(p) for p in parts):
            raise ValueError(f"bad recording name {name!r}")
        p = config.DEMO_DATA_DIR / parts[1] if parts[0] == "demo" else scan_dir(parts[0], parts[1], self.root)
        if not (p / "meta.json").exists():
            raise ValueError(f"unknown recording {name!r}")
        return p

    def scan_folder(self, scan_id: str) -> Path:
        if not T.is_safe_id(scan_id):
            raise KeyError(scan_id)
        e = self.scans.get(scan_id)
        if e is not None:
            return e.folder
        hits = list(self.root.glob(f"*/scans/{scan_id}"))
        if not hits:
            raise KeyError(scan_id)
        return hits[0]

    def context(self, scan_id: str):
        from castless.pipeline import process_scan

        with self.lock:
            ctx = self.contexts.get(scan_id)
            if ctx is not None:
                return ctx
            lk = self._scan_locks.setdefault(scan_id, threading.Lock())
        with lk:  # parallel callers wait for one process_scan
            with self.lock:
                ctx = self.contexts.get(scan_id)
            if ctx is None:
                ctx = process_scan(self.scan_folder(scan_id))
                with self.lock:
                    self.contexts[scan_id] = ctx
        return ctx

    def design_folder(self, did: str) -> Path:
        if not T.is_safe_id(did):
            raise KeyError(did)
        hits = list(self.root.glob(f"*/designs/{did}"))
        if not hits:
            raise KeyError(did)
        return hits[0]

    # ------------------------------------------------------------ scans

    def start_scan(self, label: str = "A", source: Optional[str] = None, replay_of: Optional[str] = None,
                   speed: Optional[float] = None) -> str:
        from castless.capture.sources.replay import ReplaySource

        sess = self.ensure_session()
        with self.lock:
            if self.capture is not None and self.capture.t.is_alive():
                raise RuntimeError("a scan is already running")
            scan_id = new_id("scan")
            folder = scan_dir(sess.id, scan_id, self.root)
            entry = ScanEntry(scan_id, folder, label)
            src_kind = source or ("record3d" if self.mode == "live" else "replay")
            if src_kind == "record3d":
                from castless.capture.sources.record3d_live import Record3DSource

                folder.mkdir(parents=True, exist_ok=True)
                job = CaptureJob(self, entry, Record3DSource(), record=True)
            else:
                rec = replay_of or self.pick_recording(label)
                if rec is None:
                    if label == "B":
                        raise ValueError("No rescan recording yet: on the phone page, send the second scan "
                                         "with \"Rescan\" selected")
                    raise ValueError("no recording to replay")
                create_replay_scan(folder, self.resolve_recording(rec), scan_id, label)
                sp = self.speed if speed is None else speed
                if sp > 0:
                    # a real phone recording can run over a minute: replay it in about MAX_REPLAY_S
                    try:
                        m = json.loads((self.resolve_recording(rec) / "meta.json").read_text())
                        duration = float(m.get("frame_count", 0)) / max(float(m.get("fps", 30)), 1.0)
                        sp = max(sp, duration / self.MAX_REPLAY_S)
                    except (OSError, ValueError):
                        pass
                # past ~2.5x real time, skip frames so fusion keeps up (it still integrates every other one)
                stride = max(1, int(sp // 2.5)) if sp > 0 else 1
                job = CaptureJob(self, entry, ReplaySource(folder, speed=sp, load_rgb=False, stride=stride),
                                 record=False)
            self.scans[scan_id] = entry
            self.capture = job
        job.start()
        return scan_id

    def stop_scan(self) -> None:
        if self.capture is not None:
            self.capture.stop()

    def finish_scan(self, entry: ScanEntry, fusion) -> None:
        from castless.geometry.skin import build_skin
        from castless.pipeline import process_scan, wrist_circ_mm

        job = f"scan_{entry.scan_id}"
        emit = self._emitter(job)
        entry.state = "processing"
        self.hub.send(T.ScanStatusMsg(scan_id=entry.scan_id, label=entry.label, state="processing",
                                      frames=fusion.stats.seen))
        t0 = time.perf_counter()
        emit("fuse", "start", None)
        skin_w, table, _ = build_skin(entry.folder, fusion=fusion)
        cov = np.minimum(fusion.counts.lookup(np.asarray(skin_w.vertices)) / 5.0, 1.0).astype(np.float32)
        np.save(entry.folder / "derived/coverage.npy", cov)
        emit("fuse", "done", round((time.perf_counter() - t0) * 1000, 1))
        ctx = process_scan(entry.folder, handedness=self.session.handedness if self.session else None,
                           emit=lambda s, st, ms: None if s == "fuse" else emit(s, st, ms), force=False)
        with self.lock:
            self.contexts[entry.scan_id] = ctx
            if entry.label == "A" and self.session is not None:
                self.session = self.session.model_copy(update={"reference_scan_id": entry.scan_id})
        self.hub.send(T.ScanDoneMsg(scan_id=entry.scan_id, skin_url=f"/api/scans/{entry.scan_id}/skin.cmesh",
                                    wrist_circ_mm=round(wrist_circ_mm(ctx), 1)))
        lm = ctx.landmarks
        self.hub.send(T.LandmarksMsg(scan_id=entry.scan_id, pts_mm=lm.pts_mm, forearm_axis=(0.0, 0.0, 1.0)))
        entry.state = "ready"
        self.hub.send(T.ScanStatusMsg(scan_id=entry.scan_id, label=entry.label, state="ready",
                                      frames=fusion.stats.seen))
        # the splint / the rescan comparison first: sticker and marker detection is a bonus and must
        # never hold up the result
        self.after_scan(entry)
        try:
            self.detect_colours(entry, ctx)
        except Exception:  # noqa: BLE001  (colour detection is a bonus, never block the scan)
            log.exception("sticker/marker detection failed")

    def after_scan(self, entry: ScanEntry) -> None:
        """First splint for scan A; compare for scan B (slice 6)."""
        if entry.label == "A":
            self.submit_preview(T.DesignPreviewCmd(req_id=max(self.latest_req, 0), scan_id=entry.scan_id,
                                                   quality="draft", params=T.DesignParams()))
        else:
            self.on_rescan(entry)

    def reference_scan(self) -> Optional[str]:
        if self.session is not None and self.session.reference_scan_id:
            return self.session.reference_scan_id
        a = [e.scan_id for e in self.scans.values() if e.label == "A" and e.state == "ready"]
        return a[-1] if a else None

    def on_rescan(self, entry: ScanEntry) -> None:
        """Scan B: compare with the reference scan, then regenerate the splint on the new arm."""
        from castless.server.routes_compare import run_compare

        ref = self.reference_scan()
        params = self.last_params.get(ref, T.DesignParams()) if ref else T.DesignParams()
        # the new splint builds on the preview worker while the comparison runs (they share nothing)
        self.submit_preview(T.DesignPreviewCmd(req_id=max(self.latest_req, 0), scan_id=entry.scan_id,
                                               quality="draft", params=params))
        if ref and ref != entry.scan_id:
            self.hub.send(run_compare(self, ref, entry.scan_id))
            self.after_compare(ref, entry.scan_id)

    def after_compare(self, ref: str, new: str) -> None:
        self.hub.send(self.timeline_msg())

    def timeline_msg(self) -> T.TimelineMsg:
        """Volume per ready scan of the session, trend and refit estimate."""
        from castless.geometry.measure import slab_volume_ml
        from castless.geometry.timeline import build_timeline

        sess = self.ensure_session()
        # One point per recording (a visit), not per press of Scan: replaying the same video again
        # keeps only its newest scan. Its time is when the video was recorded, not when it replayed.
        by_source: dict[str, tuple[str, str, str, float]] = {}
        for meta_p in sorted((session_dir(sess.id, self.root) / "scans").glob("*/meta.json")):
            folder = meta_p.parent
            if not (folder / "derived/landmarks.json").exists():
                continue
            meta = json.loads(meta_p.read_text())
            try:
                ctx = self.context(folder.name)
            except Exception:  # noqa: BLE001
                continue
            vol_p = folder / "derived/slab_volume.json"
            if vol_p.exists():
                vol = json.loads(vol_p.read_text())["ml"]
            else:
                vol = slab_volume_ml(ctx.skin_arm, ctx.table_y)
                vol_p.write_text(json.dumps({"ml": vol}))
            src, t = str(folder), meta.get("display_time") or meta["created_utc"]
            link = folder / "link.json"
            if link.exists():
                try:
                    src = json.loads(link.read_text())["frames_from"]
                    t = meta.get("display_time") or json.loads((Path(src) / "meta.json").read_text())["created_utc"]
                except (OSError, ValueError, KeyError):
                    pass
            prev = by_source.get(src)
            if prev is None or meta["created_utc"] > prev[2]:
                by_source[src] = (folder.name, t, meta["created_utc"], float(vol))
        real = [(sid_, t, v) for sid_, t, _, v in by_source.values()]
        # a scan that missed the arm (a few mL) is a failed scan, not a measurement
        if len(real) >= 2:
            med = float(np.median([v for *_, v in real]))
            real = [r for r in real if r[2] >= 0.4 * med]
        tl = build_timeline(real)
        morph = None
        comps = sorted((session_dir(sess.id, self.root) / "compares").glob("*/morph.cmesh"))
        if comps:
            morph = f"/api/compare/{comps[-1].parent.name}/morph.cmesh"
        return T.TimelineMsg(points=[T.TimelinePoint(scan_id=p["scan_id"], t=p["t"], vol_ml=p["vol_ml"],
                                                     simulated=p["simulated"]) for p in tl.points],
                             morph_url=morph,
                             trend=T.Trend(ml_per_day=round(tl.ml_per_day, 2), threshold_ml=round(tl.threshold_ml, 1),
                                           refit_in_days=None if tl.refit_in_days is None else round(tl.refit_in_days, 1)))

    def detect_colours(self, entry: ScanEntry, ctx) -> None:
        """Neon stickers -> stickers.detected; marker drawings -> derived/marker_strokes.json."""
        from castless.capture.stickers import detect_marker_strokes, detect_stickers, skin_vertex_colors
        from castless.core import xform
        from castless.core.scanio import ScanReader

        reader = ScanReader(entry.folder)
        if not len(reader) or reader.frame(0).rgb is None:
            return
        V_world = xform.apply(ctx.T_world_arm, np.asarray(ctx.skin_arm.vertices))
        colors = skin_vertex_colors(reader, V_world)
        found = detect_stickers(ctx.skin_arm, colors)
        strokes = detect_marker_strokes(ctx.skin_arm, colors, ctx.prof)
        url = None
        if strokes:
            (entry.folder / "derived/marker_strokes.json").write_text(
                json.dumps({"strokes_zs": [s.round(2).tolist() for s in strokes]}))
            url = f"/api/scans/{entry.scan_id}/marker_strokes.json"
        if found or strokes:
            self.hub.send(T.StickersDetectedMsg(
                items=[T.DetectedSticker(design=f["design"], pos_mm=tuple(map(float, f["pos_mm"])),
                                         normal=tuple(map(float, f["normal"]))) for f in found],
                strokes_url=url))

    # ------------------------------------------------------------ stamp (phone tap)

    def on_sticker_arm(self, sticker_id: str, design: str) -> None:
        """Arm a sticker: the next phone tap on the arm places it (stamp.event)."""
        self.armed_sticker = (sticker_id, design)
        if self.stamp_thread is not None and self.stamp_thread.is_alive():
            return
        ref = self.reference_scan()
        if ref is None:
            self.hub.send(T.ErrorMsg(code="E_BAD_REQUEST", message="scan the arm before stamping"))
            return
        self.stamp_thread = threading.Thread(target=self._stamp_loop, args=(ref,), name="stamp", daemon=True)
        self.stamp_thread.start()

    def stamp_poses(self, ref: str):
        """Live: Record3D's full-rate pose stream. Replay: a recorded stamp_poses.npz next to the scan."""
        from castless.core.scanio import frames_root

        if self.mode == "live":
            from castless.capture.sources.record3d_live import Record3DSource

            src = Record3DSource()
            src.start()
            try:
                yield from src.poses()
            finally:
                src.stop()
            return
        p = frames_root(self.scan_folder(ref)) / "stamp_poses.npz"
        if not p.exists():
            self.hub.send(T.ErrorMsg(code="E_NO_DEVICE", message="no phone stream to stamp with",
                                     hint="Use live mode, or record stamp_poses.npz with the scan"))
            return
        z = np.load(p)
        t0 = time.perf_counter()
        for t, Tm in zip(z["t"], z["T_wc"]):
            if self.speed > 0:
                wait = (t - z["t"][0]) / self.speed - (time.perf_counter() - t0)
                if wait > 0:
                    time.sleep(wait)
            yield float(t), Tm

    def _stamp_loop(self, ref: str) -> None:
        from castless.capture.stamp import TapDetector, skin_query_from_mesh
        from castless.core import xform

        ctx = self.context(ref)
        T_wa = ctx.T_world_arm  # (not "T": that name is the types module here)
        V_w = xform.apply(T_wa, np.asarray(ctx.skin_arm.vertices)) / 1000.0
        det = TapDetector(offset_cam_m=self.stamp_offset, skin_query=skin_query_from_mesh(V_w, ctx.skin_arm.faces))
        Ti = xform.inv(T_wa)
        try:
            for t, T_wc in self.stamp_poses(ref):
                self.recent_poses.append((t, T_wc))
                if len(self.recent_poses) > 600:
                    del self.recent_poses[:-600]
                ev = det.feed(t, T_wc)
                if ev is None or self.armed_sticker is None:
                    continue
                self.recent_taps.append(ev.T_wc)
                sid, design = self.armed_sticker
                pos = xform.apply(Ti, ev.snap_world_m[None] * 1000.0)[0]
                nrm = xform.apply_dir(Ti, ev.normal[None])[0]
                self.hub.send(T.StampEventMsg(sticker_id=sid, design=design, pos_mm=tuple(map(float, pos)),
                                              normal=tuple(map(float, nrm)), snap_dist_mm=round(ev.snap_dist_m * 1000, 1)))
                self.armed_sticker = None
                return
        except Exception as e:  # noqa: BLE001
            log.exception("stamp failed")
            self.hub.send(T.ErrorMsg(code="E_NO_DEVICE", message=f"stamp stream failed: {e}"))

    def job_error(self, entry: ScanEntry, err: BaseException) -> None:
        from castless.geometry.landmarks import NoHandError

        msg = str(err)
        hint = None
        if isinstance(err, NoHandError):
            code, hint = "E_NO_HAND", "Click wrist, thumb base, thumb tip and middle knuckle (PUT /landmarks)"
        else:
            code = msg.split(":")[0] if msg.startswith("E_") else "E_INTERNAL"
        if code not in T.ErrorCode.__args__:  # type: ignore[attr-defined]
            code = "E_INTERNAL"
        entry.state = "error"
        self.hub.send(T.ErrorMsg(code=code, message=msg, recoverable=True, hint=hint))
        self.hub.send(T.ScanStatusMsg(scan_id=entry.scan_id, label=entry.label, state="error"))

    # ------------------------------------------------------------ designs

    def _emitter(self, job_id: str):
        def emit(step: str, state: str, ms: float | None) -> None:
            if step in T.PipelineStepName.__args__:  # type: ignore[attr-defined]
                self.hub.send(T.PipelineStepMsg(job_id=job_id, step=step, state=state, ms=ms))
        return emit

    def submit_preview(self, cmd: T.DesignPreviewCmd) -> None:
        with self.lock:
            self.latest_req = max(self.latest_req, cmd.req_id)
        self.worker.submit(cmd)

    def _persist_preview(self, sess_dir: Path, key: str, scan_id: str, params: T.DesignParams) -> None:
        """Keep the splint and its sliders on disk, so a restarted server shows them again."""
        try:
            p = sess_dir / "previews" / f"{key}.cmesh"
            data = self.previews.get(key)
            if data is not None and not p.exists():
                p.parent.mkdir(exist_ok=True)
                p.write_bytes(data)
            q = sess_dir / "params" / f"{scan_id}.json"
            q.parent.mkdir(exist_ok=True)
            q.write_text(params.model_dump_json())
        except OSError:
            log.exception("could not save the preview")

    def restore_last_session(self) -> bool:
        """After a restart, pick up the newest session with a finished first scan: its scans, splint,
        rescan comparison and timeline come back on the page without scanning again."""
        for sdir in sorted(self.root.glob("s_*"), reverse=True):
            log_p = sdir / "ws_log.jsonl"
            if not log_p.exists() or not (sdir / "session.json").exists():
                continue
            msgs = []
            for line in log_p.read_text(encoding="utf-8").splitlines():
                try:
                    msgs.append(json.loads(line)["msg"])
                except (ValueError, KeyError, TypeError):
                    continue
            ready: dict[str, str] = {}
            for d in msgs:
                if d.get("type") == "scan.status" and d.get("state") == "ready" and T.is_safe_id(d.get("scan_id", "")):
                    if (sdir / "scans" / d["scan_id"] / "derived/landmarks.json").exists():
                        ready[d["scan_id"]] = d.get("label") or "A"
            if "A" not in ready.values():
                continue
            self.use_session(sdir.name)
            for sid_, label in ready.items():
                self.scans[sid_] = ScanEntry(sid_, sdir / "scans" / sid_, label=label, state="ready")
            for p in (sdir / "params").glob("*.json"):
                try:
                    self.last_params[p.stem] = T.DesignParams.model_validate_json(p.read_text())
                except (ValueError, OSError):
                    pass
            latest: dict[tuple, dict] = {}
            regen: Optional[str] = None
            for i, d in enumerate(msgs):
                d = {**d, "_order": i}  # log order: seq restarts with every server run
                t = d.get("type")
                if t not in Hub.SNAPSHOT_TYPES or (d.get("scan_id") and d["scan_id"] not in ready):
                    continue
                if t == "design.ready":
                    key = d.get("mesh_url", "").removeprefix("/api/previews/").removesuffix(".cmesh")
                    f = sdir / "previews" / f"{key}.cmesh"
                    if not (T.is_safe_id(key) and f.exists()):
                        if d.get("quality") != "final":
                            regen = key.rsplit("_", 1)[0]
                        continue
                    self.previews.put(key, f.read_bytes())
                    if d.get("quality") != "final":
                        regen = None
                    latest[(t, d.get("quality") == "final")] = d
                else:
                    latest[(t, d.get("scan_id", ""))] = d
            comp = latest.get(("compare.result", ""))
            ref = comp.get("from") if comp else None
            if ref not in ready:
                ref = [s for s, lab in ready.items() if lab == "A"][-1]
            self.session = self.session.model_copy(update={"reference_scan_id": ref})
            with self.hub._lock:
                for d in sorted(latest.values(), key=lambda d: d["_order"]):
                    self.hub._seq += 1
                    self.hub.sent.append({**{k: v for k, v in d.items() if k != "_order"}, "seq": self.hub._seq})
            if regen in ready:  # the splint was only in memory: build it again from the saved sliders
                self.submit_preview(T.DesignPreviewCmd(req_id=0, scan_id=regen, quality="draft",
                                                       params=self.last_params.get(regen, T.DesignParams())))
            if ("timeline", "") in latest:  # rebuilt, so it follows the current timeline rules
                try:
                    self.hub.send(self.timeline_msg())
                except Exception:  # noqa: BLE001
                    log.exception("could not rebuild the timeline")
            log.info("restored session %s (%d scans)", sdir.name, len(ready))
            return True
        return False

    def _run_preview(self, cmd: T.DesignPreviewCmd) -> None:
        from castless.pipeline import finalize_design, preview_design

        # No req_id comparison here: the worker already keeps only the newest pending request, and
        # req_ids restart at 1 whenever a page reloads, so "lower id" does not mean "older".
        try:
            ctx = self.context(cmd.scan_id)
            params = cmd.params
            self.last_params[cmd.scan_id] = params
            if self.stickers and not params.stickers:
                # validate (model_copy would skip the max_length=12 bound)
                params = T.DesignParams.model_validate(
                    {**params.model_dump(), "stickers": [s.model_dump() for s in self.stickers[-self.MAX_STICKERS:]]})
            emit = self._emitter(f"p{cmd.req_id}")
            if cmd.quality == "final":
                did = new_id("d")
                sid = ctx.folder.parent.parent.name
                r, _ = finalize_design(ctx, params, design_dir(sid, did, self.root), did, emit=emit)
                with self.lock:
                    self.last_design[cmd.scan_id] = did
                glb, stl = f"/api/designs/{did}/shell.glb", f"/api/designs/{did}/shell.stl"
            else:
                r = preview_design(ctx, params, "draft", emit=emit)
                did, glb, stl = None, None, None
            key = f"{cmd.scan_id}_{r.params_hash}"
            if key not in self.previews:
                self.previews.put(key, pack_cmesh(r.mesh.vertices, r.mesh.faces, r.attrs, kind="shell",
                                                  id=did or key, req_id=cmd.req_id))
            self._persist_preview(ctx.folder.parent.parent, key, cmd.scan_id, cmd.params)
            self.hub.send(T.DesignReadyMsg(req_id=cmd.req_id, quality=cmd.quality, design_id=did,
                                           mesh_url=f"/api/previews/{key}.cmesh", glb_url=glb, stl_url=stl,
                                           validation=r.validation, metrics=r.metrics))
            if not r.validation.pass_:
                failed = [c.name for c in r.validation.checks if not c.pass_]
                self.hub.send(T.ErrorMsg(code="E_VALIDATION", message=f"checks failed: {failed}",
                                         recoverable=True, hint="Increase thickness or reduce vents"))
        except KeyError:
            self.hub.send(T.ErrorMsg(code="E_BAD_REQUEST", message=f"unknown scan {cmd.scan_id}", recoverable=True))
        except ValueError as err:
            code = "E_EMPTY_FIELD" if "E_EMPTY_FIELD" in str(err) else "E_BAD_REQUEST"
            self.hub.send(T.ErrorMsg(code=code, message=str(err), recoverable=True))

    # ------------------------------------------------------------ hooks for later slices

    def on_outputs(self, design_id: str) -> None:
        """Flat pattern (PDF/DXF/SVG/JSON + unroll cmesh) and the print estimate for a final design."""
        import trimesh as _tm

        from castless.geometry.export import print_estimate, write_pattern_files
        from castless.geometry.flatten import flat_pattern

        try:
            folder = self.design_folder(design_id)
        except KeyError:
            self.hub.send(T.ErrorMsg(code="E_BAD_REQUEST", message=f"unknown design {design_id}"))
            return
        job = f"out_{design_id}"
        self.hub.send(T.JobProgressMsg(job_id=job, pct=5, label="Flattening the pattern"))
        self.hub.send(T.PipelineStepMsg(job_id=job, step="export", state="start"))
        t0 = time.perf_counter()
        src = json.loads((folder / "source.json").read_text())
        ctx = self.context(src["scan_id"])
        params = T.DesignParams.model_validate(json.loads((folder / "params.json").read_text()))
        fp = flat_pattern(ctx, params)
        self.hub.send(T.JobProgressMsg(job_id=job, pct=60, label="Writing PDF / DXF / SVG"))
        meta = write_pattern_files(folder, fp, design_id)
        est = print_estimate(_tm.load(folder / "shell.stl"))
        self.hub.send(T.JobProgressMsg(job_id=job, pct=100, label="Done"))
        self.hub.send(T.PipelineStepMsg(job_id=job, step="export", state="done",
                                        ms=round((time.perf_counter() - t0) * 1000, 1)))
        if meta["warn"]:
            self.hub.send(T.ErrorMsg(code="E_VALIDATION", message=f"pattern distortion p95 {fp.p95_pct:.1f} %",
                                     recoverable=True, hint="Use the raw unwrap or reduce the arc"))
        base = f"/api/designs/{design_id}"
        self.hub.send(T.OutputsReadyMsg(design_id=design_id, pattern_svg_url=f"{base}/pattern.svg",
                                        pdf_url=f"{base}/pattern.pdf", dxf_url=f"{base}/pattern.dxf",
                                        distortion_p95_pct=round(fp.p95_pct, 2), slicer=est))

    MAX_STICKERS = 12

    def on_sticker_place(self, cmd: T.StickerPlaceCmd) -> None:
        st = T.Sticker.model_validate({"id": cmd.id, "design": cmd.design, "pos_mm": cmd.pos_mm,
                                       "normal": cmd.normal, "size_mm": min(max(20.0 * cmd.scale, 5.0), 60.0),
                                       "rot_deg": cmd.rot_deg, "source": cmd.source})
        with self.lock:  # newest 12 only
            self.stickers = ([s for s in self.stickers if s.id != st.id] + [st])[-self.MAX_STICKERS:]

    def on_sticker_clear(self, ids: Optional[list[str]] = None) -> None:
        """Clear (ids None) or undo stickers, so the preview stops merging phone-stamped ones back in."""
        with self.lock:
            self.stickers = [] if ids is None else [s for s in self.stickers if s.id not in set(ids)]
            if ids is None:
                self.armed_sticker = None

    # ------------------------------------------------------------ websocket

    async def handle(self, sock: WebSocket) -> None:
        from urllib.parse import urlparse

        origin = sock.headers.get("origin")
        host = sock.headers.get("host", "")
        if origin and urlparse(origin).netloc != host:
            await sock.close(code=1008)
            return
        if len(self.hub.clients) >= self.hub.MAX_CLIENTS:
            await sock.close(code=1013)
            return
        await sock.accept()
        await self.hub.attach(sock)
        self.ensure_session()
        snap = self.hub.snapshot()  # before hello is recorded
        hello = self.hub.stamp(self.hello())
        await sock.send_text(json.dumps(hello))
        for d in snap:  # a reloaded page picks up where the session is
            await sock.send_text(json.dumps(d))
        try:
            while True:
                msg = await sock.receive()
                if msg["type"] == "websocket.disconnect":
                    break
                raw = msg.get("text")
                if raw is None:
                    self.hub.send(T.ErrorMsg(code="E_BAD_REQUEST", message="binary frames are not accepted"))
                    continue
                try:
                    cmd = T.parse_client_message(raw)
                except ValidationError as e:
                    self.hub.send(T.ErrorMsg(code="E_BAD_REQUEST", message=str(e.errors()[:1])[:300]))
                    continue
                try:
                    self.dispatch(cmd)
                except (RuntimeError, ValueError, KeyError) as e:
                    self.hub.send(T.ErrorMsg(code="E_BAD_REQUEST", message=str(e)[:300], recoverable=True))
        except WebSocketDisconnect:
            pass
        finally:
            self.hub.detach(sock)

    def dispatch(self, cmd) -> None:
        if isinstance(cmd, T.SessionModeCmd):
            self.mode = cmd.mode
            if cmd.recording:
                self.resolve_recording(cmd.recording)
                self.recording = cmd.recording
            self.hub.send(self.hello())
        elif isinstance(cmd, T.ScanStartCmd):
            self.start_scan(cmd.label)
        elif isinstance(cmd, T.RescanStartCmd):
            self.start_scan("B")
        elif isinstance(cmd, T.ScanStopCmd):
            self.stop_scan()
        elif isinstance(cmd, T.DesignPreviewCmd):
            self.submit_preview(cmd)
        elif isinstance(cmd, T.StickerArmCmd):
            self.on_sticker_arm(cmd.sticker_id, cmd.design)
        elif isinstance(cmd, T.StickerPlaceCmd):
            self.on_sticker_place(cmd)
        elif isinstance(cmd, T.StickerClearCmd):
            self.on_sticker_clear(cmd.ids)
        elif isinstance(cmd, T.OutputsRequestCmd):
            self.jobs.submit(lambda: self.on_outputs(cmd.design_id))
        elif isinstance(cmd, T.PingCmd):
            pass


def build_live_router(state: State | None = None) -> APIRouter:
    from castless.server import routes_designs, routes_scans, routes_sessions

    state = state or State()
    r = APIRouter()

    @r.websocket("/ws")
    async def ws(sock: WebSocket):
        await state.handle(sock)

    r.include_router(routes_sessions.router(state))
    r.include_router(routes_scans.router(state))
    r.include_router(routes_designs.router(state))
    try:
        from castless.server import routes_compare

        r.include_router(routes_compare.router(state))
    except ImportError:
        pass
    r.state = state  # type: ignore[attr-defined]
    return r
