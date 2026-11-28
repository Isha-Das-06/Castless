import { create } from "zustand";

import type { StepId, TickerStage } from "../app/steps";
import {
  DEFAULT_PARAMS,
  type CompareResultMsg,
  type DesignParams,
  type DesignReadyMsg,
  type ErrorMsg,
  type LandmarkPoints,
  type OutputsReadyMsg,
  type ServerMsg,
  type StampEventMsg,
  type StickersDetectedMsg,
  type TimelineMsg,
} from "../net/protocol";
import type { ConnState } from "../net/transport";

export interface ScanState {
  scanId: string;
  label: "A" | "B";
  state: "streaming" | "fusing" | "processing" | "ready" | "error";
  fps: number;
  frames: number;
  tracking: string;
  coverage: { pct: number; regions: { thumb: number; wrist: number; forearm: number }; prompt: string | null; focus: string | null } | null;
  skinUrl: string | null;
  wristCircMm: number | null;
  landmarks: LandmarkPoints | null;
}

export type StageState = "idle" | "active" | "done" | "fail";

export interface Toast {
  id: number;
  code: string;
  message: string;
  hint?: string | null;
}

export interface AppState {
  step: StepId;
  conn: ConnState;
  transport: "ws" | "replay";
  mode: "live" | "replay";
  recordings: string[];
  recording: string | null; // the recording the next scan replays (null: the server's default)
  rescanRecording: string | null; // the recording the next rescan replays (null: none yet)
  sid: string;
  scans: Record<string, ScanState>;
  scanA: string | null;
  scanB: string | null;
  ticker: Record<TickerStage, StageState>;
  params: DesignParams;
  design: DesignReadyMsg | null;
  finalDesign: DesignReadyMsg | null;
  compare: CompareResultMsg | null;
  timeline: TimelineMsg | null;
  outputs: OutputsReadyMsg | null;
  stamps: StampEventMsg[];
  detected: StickersDetectedMsg | null;
  progress: { pct: number; label: string } | null;
  toasts: Toast[];
  heatmap: boolean;
  comfort: boolean;
  theme: "dark" | "light";
  debug: boolean;
  handTracking: boolean;
  webcam: boolean;
  cameraPreset: number;
  rescanView: "old" | "new";
  scanPart: "top" | "bottom" | "total";
  videoView: boolean; // side by side: the recording with the splint on the arm, and the 3D splint
  videoScan: "A" | "B"; // on Rescan: which recording plays
  designBusy: "idle" | "draft" | "final";
  designUpdatedAt: number; // ms timestamp of the last splint update shown
  morphT: number;
  comfortAfter: boolean;
  placing: string | null; // sticker design waiting for a click on the splint
  arTier: number;
  outputsView: "pattern" | "slicer" | "unroll";
  tapeCm: number | null;
  lastMsgAt: number;
  msgCount: number;

  setStep(s: StepId): void;
  setParams(p: Partial<DesignParams>): void;
  apply(msg: ServerMsg, acceptDesign?: (reqId: number) => boolean): void;
  setConn(c: ConnState): void;
  toggle(k: "heatmap" | "comfort" | "debug" | "handTracking" | "webcam"): void;
  setTheme(t: "dark" | "light"): void;
  dismissToast(id: number): void;
  reset(): void;
}

const IDLE_TICKER: Record<TickerStage, StageState> = {
  Scan: "idle",
  Fuse: "idle",
  Landmarks: "idle",
  Shell: "idle",
  Check: "idle",
  Rescan: "idle",
  Output: "idle",
};

const STEP_TO_STAGE: Record<string, TickerStage> = {
  fuse: "Fuse",
  landmarks: "Landmarks",
  shell: "Shell",
  relief: "Shell",
  vents: "Shell",
  validate: "Check",
  export: "Output",
};

let toastId = 0;

const initial = () => ({
  step: "ready" as StepId,
  sid: "",
  scans: {},
  scanA: null,
  scanB: null,
  ticker: { ...IDLE_TICKER },
  params: structuredClone(DEFAULT_PARAMS),
  design: null,
  finalDesign: null,
  compare: null,
  timeline: null,
  outputs: null,
  stamps: [],
  detected: null,
  progress: null,
  toasts: [],
  rescanView: "old" as "old" | "new",
  scanPart: "total" as "top" | "bottom" | "total",
  videoView: true, // side by side by default: the real video next to the 3D
  videoScan: "B" as "A" | "B",
  designBusy: "idle" as "idle" | "draft" | "final",
  designUpdatedAt: 0,
  morphT: 1,
  comfortAfter: true,
  placing: null as string | null,
  arTier: 1,
  outputsView: "pattern" as "pattern" | "slicer" | "unroll",
  tapeCm: null as number | null,
  lastMsgAt: 0,
  msgCount: 0,
});

export const useStore = create<AppState>()((set, get) => ({
  ...initial(),
  conn: "closed",
  transport: "ws",
  mode: "replay",
  recordings: [],
  recording: null,
  rescanRecording: null,
  heatmap: true,
  comfort: false,
  theme: "dark",
  debug: false,
  handTracking: false,
  webcam: false,
  cameraPreset: 0,

  setStep: (step) => set({ step }),
  setParams: (p) => set({ params: { ...get().params, ...p } }),
  setConn: (conn) => set({ conn }),
  toggle: (k) => set({ [k]: !get()[k] } as Partial<AppState>),
  setTheme: (theme) => set({ theme }),
  dismissToast: (id) => set({ toasts: get().toasts.filter((t) => t.id !== id) }),
  reset: () => set({ ...initial() }),

  apply: (msg, acceptDesign) => {
    const s = get();
    const base = { lastMsgAt: performance.now(), msgCount: s.msgCount + 1, sid: msg.sid || s.sid };
    switch (msg.type) {
      case "hello":
        set({ ...base, mode: msg.mode, recordings: msg.recordings ?? [], recording: msg.recording ?? null,
          rescanRecording: msg.rescan_recording ?? null });
        return;
      case "scan.status": {
        const prev = s.scans[msg.scan_id];
        const scan: ScanState = {
          ...(prev ?? emptyScan(msg.scan_id, msg.label)),
          state: msg.state,
          fps: msg.fps ?? 0,
          frames: msg.frames ?? 0,
          tracking: msg.tracking ?? "normal",
        };
        const ticker = { ...s.ticker };
        if (msg.label === "B") ticker.Rescan = msg.state === "ready" ? "done" : msg.state === "error" ? "fail" : "active";
        else ticker.Scan = msg.state === "streaming" ? "active" : msg.state === "error" ? "fail" : "done";
        // a new rescan replaces the last comparison (and its splint view)
        const freshB = msg.label === "B" && !prev && msg.state === "streaming";
        // a new first scan: the last rescan compared against the old one, so it no longer applies
        // (its splint and arm are in the old scan's frame and would float off the new arm)
        const freshA = msg.label === "A" && !!s.scanA && s.scanA !== msg.scan_id;
        if (msg.state === "streaming" && !prev && msg.label === "A") {
          for (const k of ["Fuse", "Landmarks", "Shell", "Check"] as TickerStage[]) ticker[k] = "idle";
        }
        set({
          ...base,
          scans: { ...s.scans, [msg.scan_id]: scan },
          ticker,
          ...(msg.label === "A" ? { scanA: msg.scan_id } : { scanB: msg.scan_id }),
          ...(freshB ? { compare: null, rescanView: "old" as const } : {}),
          // ...and its stickers sat on the old arm: the server builds the new splint without them
          ...(freshA ? { compare: null, scanB: null, rescanView: "old" as const,
            params: { ...s.params, stickers: [] } } : {}),
        });
        return;
      }
      case "scan.coverage": {
        const prev = s.scans[msg.scan_id] ?? emptyScan(msg.scan_id, "A");
        set({
          ...base,
          scans: {
            ...s.scans,
            [msg.scan_id]: {
              ...prev,
              coverage: { pct: msg.pct, regions: msg.regions, prompt: msg.prompt ?? null, focus: msg.focus_region ?? null },
            },
          },
        });
        return;
      }
      case "scan.done": {
        const prev = s.scans[msg.scan_id] ?? emptyScan(msg.scan_id, "A");
        const stage: TickerStage = prev.label === "B" ? "Rescan" : "Scan";
        set({
          ...base,
          scans: { ...s.scans, [msg.scan_id]: { ...prev, skinUrl: msg.skin_url, wristCircMm: msg.wrist_circ_mm } },
          ticker: { ...s.ticker, [stage]: "done", Fuse: "done" },
        });
        return;
      }
      case "landmarks": {
        const prev = s.scans[msg.scan_id] ?? emptyScan(msg.scan_id, "A");
        set({ ...base, scans: { ...s.scans, [msg.scan_id]: { ...prev, landmarks: msg.pts_mm } } });
        return;
      }
      case "pipeline.step": {
        const stage = STEP_TO_STAGE[msg.step];
        if (!stage) return set(base);
        const st: StageState = msg.state === "start" ? "active" : msg.state === "done" ? "done" : "fail";
        set({ ...base, ticker: { ...s.ticker, [stage]: st } });
        return;
      }
      case "design.ready": {
        if (acceptDesign && !acceptDesign(msg.req_id)) return set(base);
        set({ ...base, design: msg, ...(msg.quality === "final" && msg.design_id ? { finalDesign: msg } : {}) });
        return;
      }
      case "compare.result":
        set({ ...base, compare: msg, ticker: { ...s.ticker, Rescan: "done" } });
        return;
      case "timeline":
        set({ ...base, timeline: msg });
        return;
      case "stamp.event":
        set({ ...base, stamps: [...s.stamps, msg], placing: null });
        return;
      case "stickers.detected":
        set({ ...base, detected: msg });
        return;
      case "outputs.ready":
        set({ ...base, outputs: msg, ticker: { ...s.ticker, Output: "done" } });
        return;
      case "job.progress":
        set({ ...base, progress: msg.pct >= 100 ? null : { pct: msg.pct, label: msg.label ?? "" } });
        return;
      case "error":
        set({ ...base, toasts: [...s.toasts.slice(-3), toastFrom(msg)] });
        return;
    }
  },
}));

function emptyScan(scanId: string, label: "A" | "B"): ScanState {
  return {
    scanId,
    label,
    state: "streaming",
    fps: 0,
    frames: 0,
    tracking: "normal",
    coverage: null,
    skinUrl: null,
    wristCircMm: null,
    landmarks: null,
  };
}

function toastFrom(m: ErrorMsg): Toast {
  return { id: ++toastId, code: m.code, message: m.message, hint: m.hint };
}

/** The scan the current design work is based on. */
/** The print-quality splint of the first scan (AR and Outputs show the arm as first scanned, not a
 * rescan's regenerated splint); null while it has not been built yet. */
export function firstScanFinal(s: AppState): AppState["finalDesign"] {
  const f = s.finalDesign;
  if (!f) return null;
  return !s.scanA || f.mesh_url.includes(s.scanA) ? f : null;
}

export function activeScan(s: AppState): ScanState | null {
  const id = s.step === "rescan" || s.step === "timeline" ? (s.scanB ?? s.scanA) : (s.scanA ?? s.scanB);
  return id ? (s.scans[id] ?? null) : null;
}

export function haveArtifacts(s: AppState) {
  const a = s.scanA ? s.scans[s.scanA] : null;
  return {
    skin: !!a?.skinUrl,
    landmarks: !!a?.landmarks,
    design: !!s.design,
    finalDesign: !!s.finalDesign,
    compare: !!s.compare,
    timeline: !!s.timeline,
    outputs: !!s.outputs,
  };
}

/** The user has a scan of their own on a live server (anything but a failed one). */
export function hasOwnScan(s: AppState): boolean {
  if (s.transport !== "ws") return false;
  const a = s.scanA ? s.scans[s.scanA] : null;
  return !!a && a.state !== "error";
}
