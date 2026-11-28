import { useEffect, useMemo, useRef, useState } from "react";

import * as THREE from "three";

import { Engine } from "../scene/Engine";
import { probe as probeAt, type Probe } from "../scene/raycast";
import { firstScanFinal, useStore } from "../state/store";
import { DesignBusyOverlay } from "../ui/DesignStatus";
import { VideoOverlay } from "../ui/VideoOverlay";
import { DebugOverlay, Progress, Toasts } from "../ui/Overlays";
import { session, setMorphHook } from "./session";
import type { StepId } from "./steps";

/** Which layers each step shows. */
type Vis = { points: boolean; arm: boolean; splint: boolean; old: boolean; pins: boolean; timeline: boolean; unroll: boolean };
const V = (p: Partial<Vis>): Vis => ({ points: false, arm: false, splint: false, old: false, pins: false, timeline: false, unroll: false, ...p });
const VIS: Record<StepId, Vis> = {
  ready: V({ arm: true, splint: true }),
  scan: V({ points: true }),
  splint: V({ arm: true, splint: true, pins: true }),
  fit: V({ arm: true, splint: true }),
  design: V({ arm: true, splint: true }),
  rescan: V({ arm: true, old: true }),
  timeline: V({ timeline: true }),
  ar: V({ splint: true }),
  outputs: V({ splint: true }),
};

export let engineRef: Engine | null = null;

const UNDER_STEPS = new Set<StepId>(["ready", "splint", "fit", "design"]);
const PRINT_STEPS = new Set<StepId>(["splint", "fit", "design"]);
const VIDEO_STEPS = new Set<StepId>(["splint", "fit", "design", "outputs", "rescan"]);

/** The scan id of an uploaded phone recording ("session/scan"), or null for canned demo data. */
function recId(name: string | null | undefined): string | null {
  if (!name || name.startsWith("demo/")) return null;
  return name.split("/")[1] ?? null;
}

/** Inverse of a row-major rigid 4x4. */
function invRigid(T: number[]): number[] {
  const m = new THREE.Matrix4().set(...(T as [number, number, number, number, number, number, number, number,
    number, number, number, number, number, number, number, number])).invert();
  return m.transpose().toArray(); // Matrix4 stores column-major: transpose to read it back row-major
}

/** Where the camera looks from for each part of the arm (ArmFrame: +y up, +z to the elbow). */
const PART_VIEW: Record<"top" | "bottom" | "total", [number, number, number]> = {
  top: [0.5, 0.75, 0.45],
  bottom: [0.45, -0.75, 0.5],
  total: [0.85, 0.05, 0.55],
};

export function Viewport() {
  const host = useRef<HTMLDivElement>(null);
  const [engine, setEngine] = useState<Engine | null>(null);
  const [probe, setProbe] = useState<Probe | null>(null);
  const step = useStore((s) => s.step);
  const videoView = useStore((s) => s.videoView);
  const canVideo = useStore((s) => s.transport === "ws" && !!s.scanA && s.scans[s.scanA]?.state === "ready" && !!s.design
    && (s.step !== "rescan" || (!!s.compare && !!s.scanB && s.scans[s.scanB]?.state === "ready")));
  // Ready, and Rescan before its result: the raw phone video as uploaded, next to the 3D
  const rawId = useStore((s) => {
    if (s.transport !== "ws") return null;
    if (s.step === "ready") return recId(s.recording);
    if (s.step === "rescan" && !s.compare) return recId(s.rescanRecording);
    return null;
  });
  const rawSplit = videoView && !!rawId;
  const split = rawSplit || (videoView && canVideo && VIDEO_STEPS.has(step));
  const scanA = useStore((s) => s.scanA);
  const scanB = useStore((s) => s.scanB);
  const skinA = useStore((s) => (s.scanA ? s.scans[s.scanA]?.skinUrl : null));
  const skinB = useStore((s) => (s.scanB ? s.scans[s.scanB]?.skinUrl : null));
  const designUrl = useStore((s) => s.design?.mesh_url);
  const compare = useStore((s) => s.compare);
  const rescanView = useStore((s) => s.rescanView);
  const videoScanSel = useStore((s) => s.videoScan);
  const v = useMemo(() => {
    if (step !== "rescan" || !compare || !scanB) {
      return { scanId: scanA, skin: skinA, splint: designUrl, T: null as number[] | null,
        label: undefined as string | undefined };
    }
    const oldInRef = compare.oldsplint_fit_url; // the old splint, in the first scan's frame
    if (videoScanSel === "A") {
      return { scanId: scanA, skin: skinA, splint: oldInRef, T: null, label: "First scan · the splint as made" };
    }
    // the rescan: the old splint moved onto the new arm, or the splint regenerated for it
    const regen = rescanView === "new" && !!designUrl?.includes(scanB);
    return { scanId: scanB, skin: skinB, splint: regen ? designUrl : oldInRef,
      T: regen ? null : invRigid(compare.T_new_to_ref.flat() as number[]),
      label: regen ? "Rescan · the regenerated splint" : "Rescan · the old splint (red = now too tight)" };
  }, [step, compare, scanA, scanB, skinA, skinB, designUrl, rescanView, videoScanSel]);
  const videoScan = useStore((s) => s.videoScan);

  useEffect(() => {
    if (!host.current) return;
    const e = new Engine(host.current);
    engineRef = e;
    setEngine(e);
    const off = session.points.on((f) => e.setPoints(f));
    setMorphHook((t) => e.timeline.animateTo(t));
    return () => {
      off();
      e.dispose();
      engineRef = null;
    };
  }, []);

  // store -> engine wiring
  useEffect(() => {
    if (!engine) return;
    let lastSkin: string | null = null;
    let lastMesh: string | null = null;
    let grownFor: string | null = null;
    let lastPreset = -1;
    let lastOld: string | null = null;
    let lastMorph: string | null = null;
    let lastUnroll: string | null = null;
    let lastSweep = false;
    let lastView: string | null = null;
    let lastUnder: string | null = null;
    const apply = () => {
      const s = useStore.getState();
      const scanId = s.step === "rescan" || s.step === "timeline" ? (s.scanB ?? s.scanA) : (s.scanA ?? s.scanB);
      const scan = scanId ? s.scans[scanId] : null;
      // Ready with nothing scanned yet: turn the arm from the uploaded recording (processed on upload)
      const openerId = s.step === "ready" && s.transport === "ws" && !scan?.skinUrl ? recId(s.recording) : null;
      const vis = { ...VIS[s.step] };
      const rescanHeat = s.step === "rescan" && !!s.compare;
      if (rescanHeat) {
        vis.old = s.rescanView === "old";
        vis.splint = s.rescanView === "new";
      }
      // once the scan is fused the live points are cleared: show the finished arm in their place,
      // cut to the top, the bottom (estimated where the phone could not see) or the whole arm
      const partsView = s.step === "scan" && !!scan?.skinUrl && scan.state !== "streaming";
      if (partsView) {
        vis.points = false;
        vis.arm = true;
      }
      const partsUrl = partsView && s.transport === "ws" ? session.url(scan!.skinUrl!.replace(/skin\.cmesh.*$/, `parts.cmesh?part=${s.scanPart}`)) : null;
      const hasMorph = !!s.timeline?.morph_url;
      if (s.step === "timeline" && !hasMorph) vis.arm = true;
      // while the rescan streams, show its live dots (as the Scan step does), not an empty view
      const b = s.scanB ? s.scans[s.scanB] : null;
      if (s.step === "rescan" && !s.compare && b && b.state !== "ready" && b.state !== "error") {
        vis.points = true;
        vis.arm = false;
        vis.old = false;
        vis.splint = false;
      }
      if (s.step === "outputs") {
        vis.splint = s.outputsView !== "unroll";
        vis.unroll = s.outputsView === "unroll";
      }
      // the estimated palm side under the arm where the splint is shown (the Scan step draws its own)
      const underUrl = s.transport === "ws" && scan?.skinUrl && scan.state === "ready" && UNDER_STEPS.has(s.step)
        ? session.url(scan.skinUrl.replace(/skin\.cmesh.*$/, "parts.cmesh?part=estimated")) : null;
      if (underUrl && underUrl !== lastUnder) {
        lastUnder = underUrl;
        void engine.loadUnder(underUrl);
      }
      engine.setVisible({ points: vis.points, arm: vis.arm && (!!scan?.skinUrl || !!openerId), splint: vis.splint, old: vis.old,
        timeline: vis.timeline && hasMorph, unroll: vis.unroll, under: !!underUrl });
      const morphUrl = session.url(s.timeline?.morph_url);
      if (morphUrl && morphUrl !== lastMorph) {
        lastMorph = morphUrl;
        void engine.loadMorph(morphUrl).then(() => engine.timeline.set(useStore.getState().morphT));
      }
      // sibling of the pattern SVG, so a replay bundle resolves it too
      const unrollUrl = s.outputs ? session.url(s.outputs.pattern_svg_url.replace(/pattern\.svg$/, "pattern.cmesh")) : null;
      if (s.step === "outputs" && s.outputsView === "unroll" && unrollUrl) {
        if (unrollUrl !== lastUnroll) {
          lastUnroll = unrollUrl;
          void engine.loadUnroll(unrollUrl).then(() => engine.unroll.animateTo(1));
        } else if (lastView !== "unroll") engine.unroll.animateTo(1);
      } else if (lastView === "unroll") engine.unroll.set(0);
      const sweep = s.step === "outputs" && s.outputsView === "slicer";
      if (sweep !== lastSweep) {
        lastSweep = sweep;
        engine.setSlicerSweep(sweep);
      }
      lastView = s.step === "outputs" ? s.outputsView : null;
      const armUrl = partsUrl
        ? partsUrl
        : rescanHeat
        ? session.url(s.compare!.heat_url)
        : openerId
        ? session.url(`/api/scans/${openerId}/skin.cmesh`)
        : (() => {
            const u = session.url(scan?.skinUrl);
            return u ? `${u}${u.includes("?") ? "" : "?attrs=coverage,pressure"}` : null;
          })();
      if (armUrl && armUrl !== lastSkin) {
        lastSkin = armUrl;
        const part = partsUrl ? s.scanPart : null;
        void engine.loadSkin(armUrl).then(() => {
          engine.frameArm(0.9, part ? PART_VIEW[part] : undefined);
          engine.points.clear();
          if (rescanHeat) engine.arm.showHeat("dist", "dist_mm", useStore.getState().rescanView === "old" ? 0.45 : 1);
          if (part) engine.arm.showHeat("estimated", "estimated", 1);
        });
      }
      const oldUrl = rescanHeat ? session.url(s.compare!.oldsplint_fit_url) : null;
      if (oldUrl && oldUrl !== lastOld) {
        lastOld = oldUrl;
        void engine.loadOld(oldUrl);
      }
      engine.setLandmarks(vis.pins ? (scan?.landmarks ?? null) : null);
      // AR and Outputs show the first scan's print-quality splint (what the QR and the files are),
      // not the newest splint, which after a rescan is the one rebuilt for the rescanned arm
      const firstFinal = s.step === "ar" || s.step === "outputs" ? firstScanFinal(s) : null;
      const meshUrl = session.url(firstFinal?.mesh_url ?? s.design?.mesh_url);
      if (meshUrl && meshUrl !== lastMesh) {
        lastMesh = meshUrl;
        const grow = scanId !== null && grownFor !== scanId && (s.step === "splint" || s.step === "scan");
        if (grow) grownFor = scanId;
        // the print-quality splint that ends a change builds itself up from the table, like a printer
        const print = !grow && s.design?.quality === "final" && PRINT_STEPS.has(s.step);
        void engine.loadSplint(meshUrl, { grow, print });
      }
      // On Rescan the arm is drawn in the first scan's frame; the regenerated splint is built in the
      // rescan's own frame, so carry it across (T_new_to_ref) or it floats off the arm.
      const so = engine.splint.object;
      so.matrixAutoUpdate = false;
      const carry = s.step === "rescan" && s.compare && s.scanB && s.design?.mesh_url?.includes(s.scanB);
      if (carry) {
        so.matrix.set(...(s.compare!.T_new_to_ref.flat() as [number, number, number, number, number, number,
          number, number, number, number, number, number, number, number, number, number]));
      } else {
        so.matrix.identity();
      }
      so.matrixWorldNeedsUpdate = true;
      const comfortView = s.comfort && (s.step === "fit" || s.step === "design");
      if (comfortView) engine.setVisible({ splint: false, arm: true });
      // the fit colours belong to the Fit step: on Splint the round relief pads read as stickers
      const heatOn = s.heatmap && s.step === "fit";
      engine.splint.setHeat(heatOn, "gap");
      // the old splint digs into the swollen arm: see it through a translucent arm
      if (s.step === "rescan" && s.compare) engine.arm.showHeat("dist", "dist_mm", s.rescanView === "old" ? 0.45 : 1);
      else if (partsUrl) engine.arm.showHeat("estimated", "estimated", 1);
      else engine.arm.showHeat(comfortView ? "pressure" : null, s.comfortAfter ? "pressure" : "pressure_before");
      engine.rig.setTurntable(s.step === "ready");
      if (s.cameraPreset !== lastPreset) {
        if (lastPreset >= 0) engine.rig.jump(s.cameraPreset);
        lastPreset = s.cameraPreset;
      }
      engine.onProbe = s.step === "fit" ? setProbe : null;
      if (s.step !== "fit") setProbe(null);
      document.documentElement.dataset.theme = s.theme;
    };
    apply();
    return useStore.subscribe(apply);
  }, [engine]);

  // sticker placement: a click on the splint while a sticker is picked
  useEffect(() => {
    if (!engine) return;
    const dom = engine.renderer.domElement;
    const onClick = (ev: MouseEvent) => {
      const s = useStore.getState();
      if (!s.placing || s.step !== "design" || !engine.splint.mesh) return;
      const r = dom.getBoundingClientRect();
      const ndc = new THREE.Vector2(((ev.clientX - r.left) / r.width) * 2 - 1, -((ev.clientY - r.top) / r.height) * 2 + 1);
      const hit = probeAt(engine.splint.mesh, engine.rig.camera, ndc);
      if (hit) {
        const p = hit.point;
        const n = hit.normal;
        session.placeSticker(s.placing, [p.x, p.y, p.z], [n.x, n.y, n.z]);
      }
    };
    dom.addEventListener("click", onClick);
    return () => dom.removeEventListener("click", onClick);
  }, [engine]);

  return (
    <div className="viewport" aria-label="3D view" style={{ cursor: step === "design" && useStore.getState().placing ? "crosshair" : undefined }}>
      <div className={`engine-host ${split ? "right" : ""}`} ref={host} />
      {rawSplit && (
        <VideoOverlay
          key={`raw-${rawId}`}
          scanId={rawId}
          skinUrl={null}
          splintUrl={null}
          raw
          label={step === "ready" ? "Your phone video · as uploaded" : "Your rescan video · as uploaded"}
        />
      )}
      {split && !rawSplit && (
        <VideoOverlay
          key={v.scanId ?? "none"}
          scanId={v.scanId}
          skinUrl={v.skin}
          splintUrl={v.splint}
          splintToScan={v.T}
          label={v.label}
          sources={step === "rescan" ? [{ id: "A", label: "First scan" }, { id: "B", label: "Rescan" }] : undefined}
          source={videoScan}
          onSource={(id) => useStore.setState({ videoScan: id as "A" | "B" })}
        />
      )}
      <div className="hud" aria-hidden style={split ? { left: "calc(50% + 0.9em)" } : undefined}>
        <span>ArmFrame · mm</span>
      </div>
      {((canVideo && VIDEO_STEPS.has(step)) || !!rawId) && (
        <button
          className={`action secondary view-toggle ${split ? "on" : ""}`}
          onClick={() => useStore.setState({ videoView: !videoView })}
        >
          {split ? "3D only" : rawId ? "Show my video" : "Show on my video"} <span className="kbd">V</span>
        </button>
      )}
      {step === "fit" && probe && probe.value != null && (
        <div className="probe">
          gap <b>{probe.value.toFixed(1)} mm</b>
        </div>
      )}
      {(step === "splint" || step === "fit" || step === "design") && <DesignBusyOverlay />}
      <Progress />
      <Toasts />
      <DebugOverlay fps={() => engine?.fps() ?? 0} />
    </div>
  );
}
