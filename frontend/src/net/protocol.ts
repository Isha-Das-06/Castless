// Contract mirror. Types come from castless/core/types.py via protocol.gen.ts; this file makes the
// discriminant fields required and adds the unions the app switches on.
import type * as G from "./protocol.gen";

type Wire<T, K extends string> = Omit<T, "type" | "v" | "seq" | "sid"> & {
  type: K;
  v: 1;
  seq: number;
  sid: string;
};

export type HelloMsg = Wire<G.HelloMsg, "hello">;
export type ScanStatusMsg = Wire<G.ScanStatusMsg, "scan.status">;
export type ScanCoverageMsg = Wire<G.ScanCoverageMsg, "scan.coverage">;
export type ScanDoneMsg = Wire<G.ScanDoneMsg, "scan.done">;
export type PipelineStepMsg = Wire<G.PipelineStepMsg, "pipeline.step">;
export type LandmarksMsg = Wire<G.LandmarksMsg, "landmarks">;
export type DesignReadyMsg = Wire<G.DesignReadyMsg, "design.ready">;
export type CompareResultMsg = Wire<G.CompareResultMsg, "compare.result">;
export type TimelineMsg = Wire<G.TimelineMsg, "timeline">;
export type StampEventMsg = Wire<G.StampEventMsg, "stamp.event">;
export type StickersDetectedMsg = Wire<G.StickersDetectedMsg, "stickers.detected">;
export type OutputsReadyMsg = Wire<G.OutputsReadyMsg, "outputs.ready">;
export type JobProgressMsg = Wire<G.JobProgressMsg, "job.progress">;
export type ErrorMsg = Wire<G.ErrorMsg, "error">;

export type ServerMsg =
  | HelloMsg
  | ScanStatusMsg
  | ScanCoverageMsg
  | ScanDoneMsg
  | PipelineStepMsg
  | LandmarksMsg
  | DesignReadyMsg
  | CompareResultMsg
  | TimelineMsg
  | StampEventMsg
  | StickersDetectedMsg
  | OutputsReadyMsg
  | JobProgressMsg
  | ErrorMsg;

type Cmd<T, K extends string> = Omit<T, "type" | "v" | "seq" | "sid"> & { type: K; v?: 1 };

export type ClientCmd =
  | Cmd<G.SessionModeCmd, "session.mode">
  | Cmd<G.ScanStartCmd, "scan.start">
  | Cmd<G.ScanStopCmd, "scan.stop">
  | Cmd<G.RescanStartCmd, "rescan.start">
  | Cmd<G.DesignPreviewCmd, "design.preview">
  | Cmd<G.StickerArmCmd, "sticker.arm">
  | Cmd<G.StickerPlaceCmd, "sticker.place">
  | Cmd<G.StickerClearCmd, "sticker.clear">
  | Cmd<G.OutputsRequestCmd, "outputs.request">
  | Cmd<G.PingCmd, "ping">;

export type DesignPreviewCmd = Extract<ClientCmd, { type: "design.preview" }>;

export type {
  DesignParams,
  ValidationReport,
  DesignMetrics,
  LandmarkPoints,
  Comparison,
  TimelinePoint,
  Sticker,
} from "./protocol.gen";

export type Vec3 = [number, number, number];
export type PipelineStepName = G.PipelineStepMsg["step"];
export type ErrorCode = G.ErrorMsg["code"];

/** Defaults mirror castless/core/types.py DesignParams (checked by tests/protocol.test.ts). */
export const DEFAULT_PARAMS: G.DesignParams = {
  res_mm: 1.0,
  gap_mm: 1.0,
  thickness_mm: 2.4,
  arc_deg: 200,
  distal: { plane_offset_mm: 10 },
  proximal_len_mm: 150,
  thumb: { mode: "cutout", clearance_mm: 3 },
  straps: { count: 2, slot_len_mm: 28, slot_w_mm: 4 },
  relief: { on: true, height_mm: 2.5, radius_mm: 8, curvature_pct: 95, extra_pts: [] },
  vents: { on: true, airflow: 0.5, min_strut_mm: 2.5, cell_min_mm: 6, cell_max_mm: 18, pattern: "voronoi", seed: 7 },
  name: { text: "", height_mm: 12, depth_mm: 1.0, side: "radial" },
  stickers: [],
};

export function isServerMsg(x: unknown): x is ServerMsg {
  return typeof x === "object" && x !== null && typeof (x as { type?: unknown }).type === "string";
}
