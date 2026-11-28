import { useEffect, useRef, useState } from "react";

import { Engine } from "../scene/Engine";
import type { Probe } from "../scene/raycast";
import { useStore } from "../state/store";
import { DebugOverlay, Progress, Toasts } from "../ui/Overlays";
import { session } from "./session";
import type { StepId } from "./steps";

/** Which layers each step shows. */
const VIS: Record<StepId, { points: boolean; arm: boolean; splint: boolean; old: boolean; pins: boolean }> = {
  ready: { points: false, arm: true, splint: true, old: false, pins: false },
  scan: { points: true, arm: false, splint: false, old: false, pins: false },
  splint: { points: false, arm: true, splint: true, old: false, pins: true },
  fit: { points: false, arm: true, splint: true, old: false, pins: false },
  design: { points: false, arm: true, splint: true, old: false, pins: false },
  rescan: { points: false, arm: true, splint: false, old: true, pins: false },
  timeline: { points: false, arm: true, splint: false, old: false, pins: false },
  ar: { points: false, arm: false, splint: true, old: false, pins: false },
  outputs: { points: false, arm: false, splint: true, old: false, pins: false },
};

export let engineRef: Engine | null = null;

export function Viewport() {
  const host = useRef<HTMLDivElement>(null);
  const [engine, setEngine] = useState<Engine | null>(null);
  const [probe, setProbe] = useState<Probe | null>(null);
  const step = useStore((s) => s.step);

  useEffect(() => {
    if (!host.current) return;
    const e = new Engine(host.current);
    engineRef = e;
    setEngine(e);
    const off = session.points.on((f) => e.setPoints(f));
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
    const apply = () => {
      const s = useStore.getState();
      const scanId = s.step === "rescan" || s.step === "timeline" ? (s.scanB ?? s.scanA) : (s.scanA ?? s.scanB);
      const scan = scanId ? s.scans[scanId] : null;
      const vis = { ...VIS[s.step] };
      const rescanHeat = s.step === "rescan" && !!s.compare;
      if (rescanHeat) {
        vis.old = s.rescanView === "old";
        vis.splint = s.rescanView === "new";
      }
      engine.setVisible({ points: vis.points, arm: vis.arm && !!scan?.skinUrl, splint: vis.splint, old: vis.old });
      const armUrl = rescanHeat
        ? session.url(s.compare!.heat_url)
        : (() => {
            const u = session.url(scan?.skinUrl);
            return u ? `${u}${u.includes("?") ? "" : "?attrs=coverage,pressure"}` : null;
          })();
      if (armUrl && armUrl !== lastSkin) {
        lastSkin = armUrl;
        void engine.loadSkin(armUrl).then(() => {
          engine.frameArm(0.9);
          engine.points.clear();
          if (rescanHeat) engine.arm.showHeat("dist", "dist_mm", useStore.getState().rescanView === "old" ? 0.45 : 1);
        });
      }
      const oldUrl = rescanHeat ? session.url(s.compare!.oldsplint_fit_url) : null;
      if (oldUrl && oldUrl !== lastOld) {
        lastOld = oldUrl;
        void engine.loadOld(oldUrl);
      }
      engine.setLandmarks(vis.pins ? (scan?.landmarks ?? null) : null);
      const meshUrl = session.url(s.design?.mesh_url);
      if (meshUrl && meshUrl !== lastMesh) {
        lastMesh = meshUrl;
        const grow = scanId !== null && grownFor !== scanId && (s.step === "splint" || s.step === "scan");
        if (grow) grownFor = scanId;
        void engine.loadSplint(meshUrl, { grow });
      }
      const heatOn = s.heatmap && (s.step === "fit" || s.step === "splint");
      engine.splint.setHeat(heatOn, "gap");
      // the old splint digs into the swollen arm: see it through a translucent arm
      if (s.step === "rescan" && s.compare) engine.arm.showHeat("dist", "dist_mm", s.rescanView === "old" ? 0.45 : 1);
      else engine.arm.showHeat(s.step === "fit" && s.comfort ? "pressure" : null, "pressure");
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

  return (
    <div className="viewport" ref={host} aria-label="3D view">
      {step === "fit" && probe && probe.value != null && (
        <div className="probe">
          gap <b>{probe.value.toFixed(1)} mm</b>
        </div>
      )}
      <Progress />
      <Toasts />
      <DebugOverlay fps={() => engine?.fps() ?? 0} />
    </div>
  );
}
