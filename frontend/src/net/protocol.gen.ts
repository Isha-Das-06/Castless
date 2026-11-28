/* Generated from castless/core/types.py by scripts/export_schema.py + npm run gen:types. Do not edit. */

/**
 * Container that pulls every contract type into one schema.
 */
export interface Protocol {
  server:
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
  client:
    | SessionModeCmd
    | ScanStartCmd
    | ScanStopCmd
    | RescanStartCmd
    | DesignPreviewCmd
    | StickerArmCmd
    | StickerPlaceCmd
    | StickerClearCmd
    | OutputsRequestCmd
    | PingCmd;
  design_params: DesignParams;
  landmarks: Landmarks;
  arm_frame: ArmFrame;
  validation: ValidationReport;
  comparison: Comparison;
  session: SessionInfo;
  scan_meta: ScanMeta;
}
/**
 * This interface was referenced by `Protocol`'s JSON-Schema
 * via the `definition` "HelloMsg".
 */
export interface HelloMsg {
  v?: 1;
  sid?: string;
  seq?: number;
  type?: "hello";
  mode: "live" | "replay";
  recordings?: string[];
  recording?: string | null;
  rescan_recording?: string | null;
}
/**
 * This interface was referenced by `Protocol`'s JSON-Schema
 * via the `definition` "ScanStatusMsg".
 */
export interface ScanStatusMsg {
  v?: 1;
  sid?: string;
  seq?: number;
  type?: "scan.status";
  scan_id: string;
  label: "A" | "B";
  state: "streaming" | "fusing" | "processing" | "ready" | "error";
  fps?: number;
  frames?: number;
  tracking?: "normal" | "limited" | "lost";
}
/**
 * This interface was referenced by `Protocol`'s JSON-Schema
 * via the `definition` "ScanCoverageMsg".
 */
export interface ScanCoverageMsg {
  v?: 1;
  sid?: string;
  seq?: number;
  type?: "scan.coverage";
  scan_id: string;
  pct: number;
  regions: CoverageRegions;
  prompt?: string | null;
  focus_region?: ("thumb" | "wrist" | "forearm") | null;
}
/**
 * This interface was referenced by `Protocol`'s JSON-Schema
 * via the `definition` "CoverageRegions".
 */
export interface CoverageRegions {
  thumb: number;
  wrist: number;
  forearm: number;
}
/**
 * This interface was referenced by `Protocol`'s JSON-Schema
 * via the `definition` "ScanDoneMsg".
 */
export interface ScanDoneMsg {
  v?: 1;
  sid?: string;
  seq?: number;
  type?: "scan.done";
  scan_id: string;
  skin_url: string;
  wrist_circ_mm: number;
}
/**
 * This interface was referenced by `Protocol`'s JSON-Schema
 * via the `definition` "PipelineStepMsg".
 */
export interface PipelineStepMsg {
  v?: 1;
  sid?: string;
  seq?: number;
  type?: "pipeline.step";
  job_id: string;
  step: "fuse" | "landmarks" | "shell" | "relief" | "vents" | "validate" | "export";
  state: "start" | "done" | "fail";
  ms?: number | null;
}
/**
 * This interface was referenced by `Protocol`'s JSON-Schema
 * via the `definition` "LandmarksMsg".
 */
export interface LandmarksMsg {
  v?: 1;
  sid?: string;
  seq?: number;
  type?: "landmarks";
  scan_id: string;
  pts_mm: LandmarkPoints;
  /**
   * @minItems 3
   * @maxItems 3
   */
  forearm_axis: [number, number, number];
}
/**
 * This interface was referenced by `Protocol`'s JSON-Schema
 * via the `definition` "LandmarkPoints".
 */
export interface LandmarkPoints {
  /**
   * @minItems 3
   * @maxItems 3
   */
  wrist: [number, number, number];
  /**
   * @minItems 3
   * @maxItems 3
   */
  thumb_cmc: [number, number, number];
  /**
   * @minItems 3
   * @maxItems 3
   */
  thumb_mcp: [number, number, number];
  /**
   * @minItems 3
   * @maxItems 3
   */
  thumb_ip: [number, number, number];
  /**
   * @minItems 3
   * @maxItems 3
   */
  thumb_tip: [number, number, number];
  /**
   * @minItems 3
   * @maxItems 3
   */
  index_mcp: [number, number, number];
  /**
   * @minItems 3
   * @maxItems 3
   */
  middle_mcp: [number, number, number];
  /**
   * @minItems 3
   * @maxItems 3
   */
  pinky_mcp: [number, number, number];
  /**
   * @minItems 3
   * @maxItems 3
   */
  radial_styloid: [number, number, number];
  /**
   * @minItems 3
   * @maxItems 3
   */
  ulnar_styloid: [number, number, number];
}
/**
 * This interface was referenced by `Protocol`'s JSON-Schema
 * via the `definition` "DesignReadyMsg".
 */
export interface DesignReadyMsg {
  v?: 1;
  sid?: string;
  seq?: number;
  type?: "design.ready";
  req_id: number;
  quality: "draft" | "final";
  design_id?: string | null;
  mesh_url: string;
  glb_url?: string | null;
  stl_url?: string | null;
  validation: ValidationReport;
  metrics: DesignMetrics;
}
/**
 * This interface was referenced by `Protocol`'s JSON-Schema
 * via the `definition` "ValidationReport".
 */
export interface ValidationReport {
  watertight: boolean;
  manifold: boolean;
  islands_removed?: number;
  min_wall_mm: number;
  median_wall_mm?: number;
  thin_area_pct?: number;
  overhang_cm2?: number;
  repaired?: string[];
  pass: boolean;
  checks?: Check[];
}
/**
 * This interface was referenced by `Protocol`'s JSON-Schema
 * via the `definition` "Check".
 */
export interface Check {
  name: string;
  pass: boolean;
  value?: number | null;
}
/**
 * This interface was referenced by `Protocol`'s JSON-Schema
 * via the `definition` "DesignMetrics".
 */
export interface DesignMetrics {
  volume_cm3: number;
  grams: number;
  vents?: number;
  min_wall_mm: number;
}
/**
 * This interface was referenced by `Protocol`'s JSON-Schema
 * via the `definition` "CompareResultMsg".
 */
export interface CompareResultMsg {
  T_new_to_ref: number[][];
  icp_rmse_mm: number;
  fitness: number;
  region?: Region;
  vol_ref_ml: number;
  vol_new_ml: number;
  delta_ml: number;
  mean_radial_mm: number;
  median_radial_mm: number;
  max_mm: number;
  /**
   * (z_mm, circ_ref_mm, circ_new_mm)
   */
  circ_profile?: [number, number, number][];
  interference_pct?: number;
  align_warning?: boolean;
  type?: "compare.result";
  v?: 1;
  sid?: string;
  seq?: number;
  cid: string;
  from: string;
  to: string;
  heat_url: string;
  oldsplint_fit_url: string;
}
/**
 * This interface was referenced by `Protocol`'s JSON-Schema
 * via the `definition` "Region".
 */
export interface Region {
  z0?: number;
  z1?: number;
}
/**
 * This interface was referenced by `Protocol`'s JSON-Schema
 * via the `definition` "TimelineMsg".
 */
export interface TimelineMsg {
  v?: 1;
  sid?: string;
  seq?: number;
  type?: "timeline";
  points: TimelinePoint[];
  morph_url?: string | null;
  trend: Trend;
}
/**
 * This interface was referenced by `Protocol`'s JSON-Schema
 * via the `definition` "TimelinePoint".
 */
export interface TimelinePoint {
  scan_id: string;
  t: string;
  vol_ml: number;
  simulated?: boolean;
}
/**
 * This interface was referenced by `Protocol`'s JSON-Schema
 * via the `definition` "Trend".
 */
export interface Trend {
  ml_per_day: number;
  threshold_ml: number;
  refit_in_days?: number | null;
}
/**
 * This interface was referenced by `Protocol`'s JSON-Schema
 * via the `definition` "StampEventMsg".
 */
export interface StampEventMsg {
  v?: 1;
  sid?: string;
  seq?: number;
  type?: "stamp.event";
  sticker_id: string;
  design: string;
  /**
   * @minItems 3
   * @maxItems 3
   */
  pos_mm: [number, number, number];
  /**
   * @minItems 3
   * @maxItems 3
   */
  normal: [number, number, number];
  snap_dist_mm: number;
}
/**
 * This interface was referenced by `Protocol`'s JSON-Schema
 * via the `definition` "StickersDetectedMsg".
 */
export interface StickersDetectedMsg {
  v?: 1;
  sid?: string;
  seq?: number;
  type?: "stickers.detected";
  items: DetectedSticker[];
  strokes_url?: string | null;
}
/**
 * This interface was referenced by `Protocol`'s JSON-Schema
 * via the `definition` "DetectedSticker".
 */
export interface DetectedSticker {
  design: string;
  /**
   * @minItems 3
   * @maxItems 3
   */
  pos_mm: [number, number, number];
  /**
   * @minItems 3
   * @maxItems 3
   */
  normal: [number, number, number];
}
/**
 * This interface was referenced by `Protocol`'s JSON-Schema
 * via the `definition` "OutputsReadyMsg".
 */
export interface OutputsReadyMsg {
  v?: 1;
  sid?: string;
  seq?: number;
  type?: "outputs.ready";
  design_id: string;
  pattern_svg_url: string;
  pdf_url: string;
  dxf_url: string;
  distortion_p95_pct: number;
  slicer: SlicerEstimate;
}
/**
 * This interface was referenced by `Protocol`'s JSON-Schema
 * via the `definition` "SlicerEstimate".
 */
export interface SlicerEstimate {
  print_min: number;
  grams: number;
  layers: number;
  estimated?: boolean;
}
/**
 * This interface was referenced by `Protocol`'s JSON-Schema
 * via the `definition` "JobProgressMsg".
 */
export interface JobProgressMsg {
  v?: 1;
  sid?: string;
  seq?: number;
  type?: "job.progress";
  job_id: string;
  pct: number;
  label?: string;
}
/**
 * This interface was referenced by `Protocol`'s JSON-Schema
 * via the `definition` "ErrorMsg".
 */
export interface ErrorMsg {
  v?: 1;
  sid?: string;
  seq?: number;
  type?: "error";
  code:
    | "E_NO_DEVICE"
    | "E_TRACKING_JUMP"
    | "E_LOW_COVERAGE"
    | "E_NO_HAND"
    | "E_ALIGN_POOR"
    | "E_VALIDATION"
    | "E_EMPTY_FIELD"
    | "E_BAD_REQUEST"
    | "E_INTERNAL";
  message: string;
  recoverable?: boolean;
  hint?: string | null;
}
/**
 * This interface was referenced by `Protocol`'s JSON-Schema
 * via the `definition` "SessionModeCmd".
 */
export interface SessionModeCmd {
  v?: 1;
  sid?: string;
  seq?: number;
  type?: "session.mode";
  mode: "live" | "replay";
  recording?: string | null;
}
/**
 * This interface was referenced by `Protocol`'s JSON-Schema
 * via the `definition` "ScanStartCmd".
 */
export interface ScanStartCmd {
  v?: 1;
  sid?: string;
  seq?: number;
  type?: "scan.start";
  label?: "A" | "B";
}
/**
 * This interface was referenced by `Protocol`'s JSON-Schema
 * via the `definition` "ScanStopCmd".
 */
export interface ScanStopCmd {
  v?: 1;
  sid?: string;
  seq?: number;
  type?: "scan.stop";
}
/**
 * This interface was referenced by `Protocol`'s JSON-Schema
 * via the `definition` "RescanStartCmd".
 */
export interface RescanStartCmd {
  v?: 1;
  sid?: string;
  seq?: number;
  type?: "rescan.start";
}
/**
 * This interface was referenced by `Protocol`'s JSON-Schema
 * via the `definition` "DesignPreviewCmd".
 */
export interface DesignPreviewCmd {
  v?: 1;
  sid?: string;
  seq?: number;
  type?: "design.preview";
  req_id: number;
  scan_id: string;
  quality?: "draft" | "final";
  params: DesignParams;
}
/**
 * This interface was referenced by `Protocol`'s JSON-Schema
 * via the `definition` "DesignParams".
 */
export interface DesignParams {
  res_mm?: number;
  gap_mm?: number;
  thickness_mm?: number;
  arc_deg?: number;
  distal?: DistalParams;
  proximal_len_mm?: number;
  thumb?: ThumbParams;
  straps?: StrapParams;
  relief?: ReliefParams;
  vents?: VentParams;
  name?: NameParams;
  /**
   * @maxItems 12
   */
  stickers?:
    | []
    | [Sticker]
    | [Sticker, Sticker]
    | [Sticker, Sticker, Sticker]
    | [Sticker, Sticker, Sticker, Sticker]
    | [Sticker, Sticker, Sticker, Sticker, Sticker]
    | [Sticker, Sticker, Sticker, Sticker, Sticker, Sticker]
    | [Sticker, Sticker, Sticker, Sticker, Sticker, Sticker, Sticker]
    | [Sticker, Sticker, Sticker, Sticker, Sticker, Sticker, Sticker, Sticker]
    | [Sticker, Sticker, Sticker, Sticker, Sticker, Sticker, Sticker, Sticker, Sticker]
    | [Sticker, Sticker, Sticker, Sticker, Sticker, Sticker, Sticker, Sticker, Sticker, Sticker]
    | [Sticker, Sticker, Sticker, Sticker, Sticker, Sticker, Sticker, Sticker, Sticker, Sticker, Sticker]
    | [Sticker, Sticker, Sticker, Sticker, Sticker, Sticker, Sticker, Sticker, Sticker, Sticker, Sticker, Sticker];
}
/**
 * This interface was referenced by `Protocol`'s JSON-Schema
 * via the `definition` "DistalParams".
 */
export interface DistalParams {
  plane_offset_mm?: number;
}
/**
 * This interface was referenced by `Protocol`'s JSON-Schema
 * via the `definition` "ThumbParams".
 */
export interface ThumbParams {
  mode?: "cutout" | "none";
  clearance_mm?: number;
}
/**
 * This interface was referenced by `Protocol`'s JSON-Schema
 * via the `definition` "StrapParams".
 */
export interface StrapParams {
  count?: number;
  slot_len_mm?: number;
  slot_w_mm?: number;
}
/**
 * This interface was referenced by `Protocol`'s JSON-Schema
 * via the `definition` "ReliefParams".
 */
export interface ReliefParams {
  on?: boolean;
  height_mm?: number;
  radius_mm?: number;
  curvature_pct?: number;
  /**
   * @maxItems 12
   */
  extra_pts?:
    | []
    | [[number, number, number]]
    | [[number, number, number], [number, number, number]]
    | [[number, number, number], [number, number, number], [number, number, number]]
    | [[number, number, number], [number, number, number], [number, number, number], [number, number, number]]
    | [
        [number, number, number],
        [number, number, number],
        [number, number, number],
        [number, number, number],
        [number, number, number]
      ]
    | [
        [number, number, number],
        [number, number, number],
        [number, number, number],
        [number, number, number],
        [number, number, number],
        [number, number, number]
      ]
    | [
        [number, number, number],
        [number, number, number],
        [number, number, number],
        [number, number, number],
        [number, number, number],
        [number, number, number],
        [number, number, number]
      ]
    | [
        [number, number, number],
        [number, number, number],
        [number, number, number],
        [number, number, number],
        [number, number, number],
        [number, number, number],
        [number, number, number],
        [number, number, number]
      ]
    | [
        [number, number, number],
        [number, number, number],
        [number, number, number],
        [number, number, number],
        [number, number, number],
        [number, number, number],
        [number, number, number],
        [number, number, number],
        [number, number, number]
      ]
    | [
        [number, number, number],
        [number, number, number],
        [number, number, number],
        [number, number, number],
        [number, number, number],
        [number, number, number],
        [number, number, number],
        [number, number, number],
        [number, number, number],
        [number, number, number]
      ]
    | [
        [number, number, number],
        [number, number, number],
        [number, number, number],
        [number, number, number],
        [number, number, number],
        [number, number, number],
        [number, number, number],
        [number, number, number],
        [number, number, number],
        [number, number, number],
        [number, number, number]
      ]
    | [
        [number, number, number],
        [number, number, number],
        [number, number, number],
        [number, number, number],
        [number, number, number],
        [number, number, number],
        [number, number, number],
        [number, number, number],
        [number, number, number],
        [number, number, number],
        [number, number, number],
        [number, number, number]
      ];
}
/**
 * This interface was referenced by `Protocol`'s JSON-Schema
 * via the `definition` "VentParams".
 */
export interface VentParams {
  on?: boolean;
  airflow?: number;
  min_strut_mm?: number;
  cell_min_mm?: number;
  cell_max_mm?: number;
  pattern?: "voronoi" | "honeycomb" | "stars" | "scales" | "marker";
  seed?: number;
}
/**
 * This interface was referenced by `Protocol`'s JSON-Schema
 * via the `definition` "NameParams".
 */
export interface NameParams {
  text?: string;
  height_mm?: number;
  depth_mm?: number;
  side?: "radial" | "ulnar" | "dorsal";
}
/**
 * This interface was referenced by `Protocol`'s JSON-Schema
 * via the `definition` "Sticker".
 */
export interface Sticker {
  id: string;
  design: string;
  /**
   * @minItems 3
   * @maxItems 3
   */
  pos_mm: [number, number, number];
  /**
   * @minItems 3
   * @maxItems 3
   */
  normal: [number, number, number];
  size_mm?: number;
  rot_deg?: number;
  mode?: "emboss" | "cutout";
  source?: "screen" | "phone" | "detected";
}
/**
 * This interface was referenced by `Protocol`'s JSON-Schema
 * via the `definition` "StickerArmCmd".
 */
export interface StickerArmCmd {
  v?: 1;
  sid?: string;
  seq?: number;
  type?: "sticker.arm";
  sticker_id: string;
  design: string;
}
/**
 * This interface was referenced by `Protocol`'s JSON-Schema
 * via the `definition` "StickerPlaceCmd".
 */
export interface StickerPlaceCmd {
  v?: 1;
  sid?: string;
  seq?: number;
  type?: "sticker.place";
  id: string;
  design: string;
  /**
   * @minItems 3
   * @maxItems 3
   */
  pos_mm: [number, number, number];
  /**
   * @minItems 3
   * @maxItems 3
   */
  normal: [number, number, number];
  scale?: number;
  rot_deg?: number;
  source?: "screen" | "phone" | "detected";
}
/**
 * Forget placed stickers on the server too (phone-stamped ones would otherwise come back into the
 * splint): ``ids`` the ones to drop, or all of them when it is left out.
 *
 * This interface was referenced by `Protocol`'s JSON-Schema
 * via the `definition` "StickerClearCmd".
 */
export interface StickerClearCmd {
  v?: 1;
  sid?: string;
  seq?: number;
  type?: "sticker.clear";
  ids?:
    | []
    | [string]
    | [string, string]
    | [string, string, string]
    | [string, string, string, string]
    | [string, string, string, string, string]
    | [string, string, string, string, string, string]
    | [string, string, string, string, string, string, string]
    | [string, string, string, string, string, string, string, string]
    | [string, string, string, string, string, string, string, string, string]
    | [string, string, string, string, string, string, string, string, string, string]
    | [string, string, string, string, string, string, string, string, string, string, string]
    | [string, string, string, string, string, string, string, string, string, string, string, string]
    | null;
}
/**
 * This interface was referenced by `Protocol`'s JSON-Schema
 * via the `definition` "OutputsRequestCmd".
 */
export interface OutputsRequestCmd {
  v?: 1;
  sid?: string;
  seq?: number;
  type?: "outputs.request";
  design_id: string;
}
/**
 * This interface was referenced by `Protocol`'s JSON-Schema
 * via the `definition` "PingCmd".
 */
export interface PingCmd {
  v?: 1;
  sid?: string;
  seq?: number;
  type?: "ping";
  t: number;
}
/**
 * This interface was referenced by `Protocol`'s JSON-Schema
 * via the `definition` "Landmarks".
 */
export interface Landmarks {
  pts_mm: LandmarkPoints;
  source?: "mediapipe" | "manual" | "synthetic";
  confidence?: number;
}
/**
 * This interface was referenced by `Protocol`'s JSON-Schema
 * via the `definition` "ArmFrame".
 */
export interface ArmFrame {
  /**
   * 4x4, maps ArmFrame mm to world mm
   */
  T_world_arm: number[][];
  crease_z?: number;
  handedness?: "right" | "left";
  /**
   * (z_mm, mean radius mm) along the forearm
   */
  R_profile?: [number, number][];
}
/**
 * This interface was referenced by `Protocol`'s JSON-Schema
 * via the `definition` "Comparison".
 */
export interface Comparison {
  T_new_to_ref: number[][];
  icp_rmse_mm: number;
  fitness: number;
  region?: Region;
  vol_ref_ml: number;
  vol_new_ml: number;
  delta_ml: number;
  mean_radial_mm: number;
  median_radial_mm: number;
  max_mm: number;
  /**
   * (z_mm, circ_ref_mm, circ_new_mm)
   */
  circ_profile?: [number, number, number][];
  interference_pct?: number;
  align_warning?: boolean;
}
/**
 * This interface was referenced by `Protocol`'s JSON-Schema
 * via the `definition` "SessionInfo".
 */
export interface SessionInfo {
  id: string;
  label?: string;
  handedness?: "right" | "left";
  created: string;
  reference_scan_id?: string | null;
}
/**
 * This interface was referenced by `Protocol`'s JSON-Schema
 * via the `definition` "ScanMeta".
 */
export interface ScanMeta {
  id: string;
  created_utc: string;
  display_time?: string | null;
  source: "record3d" | "replay" | "vggt" | "synthetic" | "r3d" | "stray";
  /**
   * @minItems 2
   * @maxItems 2
   */
  depth_wh?: [number, number];
  /**
   * @minItems 2
   * @maxItems 2
   */
  rgb_wh: [number, number];
  /**
   * @minItems 3
   * @maxItems 3
   */
  K_rgb: [[number, number, number], [number, number, number], [number, number, number]];
  depth_units?: "mm_u16";
  pose_conv?: "arkit_c2w";
  frame_count: number;
  fps: number;
  device?: string;
  calib?: Calib;
  label?: ("A" | "B") | null;
}
/**
 * This interface was referenced by `Protocol`'s JSON-Schema
 * via the `definition` "Calib".
 */
export interface Calib {
  /**
   * @minItems 3
   * @maxItems 3
   */
  stamp_offset_cam_m?: [number, number, number];
}
