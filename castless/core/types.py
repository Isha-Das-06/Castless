"""The Castless contract (plan section 5).

Every geometry value on the wire is float32 millimetres in ArmFrame:
origin at the wrist crease, +z proximal, +y dorsal (table normal), +x = y × z.
The frame is always right-handed so exported meshes are never mirrored; palm down, the radial
(thumb) side is -x for a right hand and +x for a left hand. Code finds the radial side from the
thumb landmark, never from the sign of x.

These pydantic models are exported to JSON Schema by ``scripts/export_schema.py``
and turned into ``frontend/src/net/protocol.gen.ts``.
"""
from __future__ import annotations

import re
from typing import Annotated, Literal, Optional, Union

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

Vec3 = tuple[float, float, float]
Mat4 = list[list[float]]

ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


_WIN_RESERVED = {"con", "prn", "aux", "nul", *(f"com{i}" for i in range(1, 10)), *(f"lpt{i}" for i in range(1, 10))}


def is_safe_id(value: str) -> bool:
    """IDs become folder names, so only a strict character set is allowed."""
    return bool(ID_RE.fullmatch(value or "")) and value.lower() not in _WIN_RESERVED


SafeId = Annotated[str, Field(pattern=ID_RE.pattern)]


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


# --------------------------------------------------------------------------- core


LandmarkName = Literal[
    "wrist",
    "thumb_cmc",
    "thumb_mcp",
    "thumb_ip",
    "thumb_tip",
    "index_mcp",
    "middle_mcp",
    "pinky_mcp",
    "radial_styloid",
    "ulnar_styloid",
]
LANDMARK_NAMES: tuple[str, ...] = LandmarkName.__args__  # type: ignore[attr-defined]


class LandmarkPoints(_Model):
    wrist: Vec3
    thumb_cmc: Vec3
    thumb_mcp: Vec3
    thumb_ip: Vec3
    thumb_tip: Vec3
    index_mcp: Vec3
    middle_mcp: Vec3
    pinky_mcp: Vec3
    radial_styloid: Vec3
    ulnar_styloid: Vec3


class Landmarks(_Model):
    pts_mm: LandmarkPoints
    source: Literal["mediapipe", "manual", "synthetic"] = "mediapipe"
    confidence: float = Field(1.0, ge=0.0, le=1.0)


class ArmFrame(_Model):
    T_world_arm: Mat4 = Field(description="4x4, maps ArmFrame mm to world mm")
    crease_z: float = 0.0
    handedness: Literal["right", "left"] = "right"
    R_profile: list[tuple[float, float]] = Field(
        default_factory=list, description="(z_mm, mean radius mm) along the forearm"
    )


class DistalParams(_Model):
    # negative: the splint ends that far before the knuckles (MCP heads), so the fingers can bend
    plane_offset_mm: float = Field(-12.0, ge=-30, le=40)


class ThumbParams(_Model):
    mode: Literal["cutout", "none"] = "cutout"
    clearance_mm: float = Field(3.0, ge=0, le=10)


class StrapParams(_Model):
    count: int = Field(2, ge=0, le=4)
    slot_len_mm: float = Field(28.0, ge=10, le=50)
    slot_w_mm: float = Field(4.0, ge=2, le=10)


class ReliefParams(_Model):
    on: bool = True
    height_mm: float = Field(2.5, ge=0, le=6)
    radius_mm: float = Field(8.0, ge=2, le=20)
    curvature_pct: float = Field(95.0, ge=50, le=100)
    extra_pts: list[Vec3] = Field(default_factory=list, max_length=12)


class VentParams(_Model):
    on: bool = True
    airflow: float = Field(0.5, ge=0.0, le=1.0)
    min_strut_mm: float = Field(2.5, ge=1.5, le=8)
    cell_min_mm: float = Field(6.0, ge=3, le=30)
    cell_max_mm: float = Field(18.0, ge=4, le=40)
    pattern: Literal["voronoi", "honeycomb", "stars", "scales", "marker"] = "voronoi"
    seed: int = 7


class NameParams(_Model):
    text: str = Field("", max_length=24)
    height_mm: float = Field(12.0, ge=4, le=30)
    depth_mm: float = Field(1.0, ge=0.3, le=2.0)
    side: Literal["radial", "ulnar", "dorsal"] = "radial"


class Sticker(_Model):
    id: SafeId
    design: str = Field(max_length=32)
    pos_mm: Vec3
    normal: Vec3
    size_mm: float = Field(20.0, ge=5, le=60)
    rot_deg: float = 0.0
    mode: Literal["emboss", "cutout"] = "emboss"
    source: Literal["screen", "phone", "detected"] = "screen"


class DesignParams(_Model):
    res_mm: float = Field(1.0, ge=0.4, le=3.0)
    gap_mm: float = Field(1.0, ge=0.0, le=5.0)
    thickness_mm: float = Field(2.4, ge=1.2, le=6.0)
    arc_deg: float = Field(200.0, ge=90, le=360)
    distal: DistalParams = Field(default_factory=DistalParams)
    proximal_len_mm: float = Field(150.0, ge=40, le=260)
    thumb: ThumbParams = Field(default_factory=ThumbParams)
    straps: StrapParams = Field(default_factory=StrapParams)
    relief: ReliefParams = Field(default_factory=ReliefParams)
    vents: VentParams = Field(default_factory=VentParams)
    name: NameParams = Field(default_factory=NameParams)
    stickers: list[Sticker] = Field(default_factory=list, max_length=12)


class Check(_Model):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)
    name: str
    pass_: bool = Field(alias="pass")
    value: Optional[float] = None


class ValidationReport(_Model):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)
    watertight: bool
    manifold: bool
    islands_removed: int = 0
    min_wall_mm: float
    median_wall_mm: float = 0.0  # the typical wall; min_wall_mm is its thinnest 5 % (cut edges, struts)
    thin_area_pct: float = 0.0
    overhang_cm2: float = 0.0
    repaired: list[str] = Field(default_factory=list)
    pass_: bool = Field(alias="pass")
    checks: list[Check] = Field(default_factory=list)


class Region(_Model):
    z0: float = 20.0
    z1: float = 120.0


class Comparison(_Model):
    T_new_to_ref: Mat4
    icp_rmse_mm: float
    fitness: float
    region: Region = Field(default_factory=Region)
    vol_ref_ml: float
    vol_new_ml: float
    delta_ml: float
    mean_radial_mm: float
    median_radial_mm: float
    max_mm: float
    circ_profile: list[tuple[float, float, float]] = Field(
        default_factory=list, description="(z_mm, circ_ref_mm, circ_new_mm)"
    )
    interference_pct: float = 0.0
    align_warning: bool = False


class DesignMetrics(_Model):
    volume_cm3: float
    grams: float
    vents: int = 0
    min_wall_mm: float


# ----------------------------------------------------------------- disk records


class SessionInfo(_Model):
    id: SafeId
    label: str = ""
    handedness: Literal["right", "left"] = "right"
    created: str
    reference_scan_id: Optional[SafeId] = None


class Calib(_Model):
    stamp_offset_cam_m: Vec3 = (0.0, 0.0, 0.0)


class ScanMeta(_Model):
    id: SafeId
    created_utc: str
    display_time: Optional[str] = None
    source: Literal["record3d", "replay", "vggt", "synthetic", "r3d", "stray"]
    depth_wh: tuple[Annotated[int, Field(gt=0)], Annotated[int, Field(gt=0)]] = (256, 192)
    rgb_wh: tuple[Annotated[int, Field(gt=0)], Annotated[int, Field(gt=0)]]
    K_rgb: Annotated[list[Annotated[list[float], Field(min_length=3, max_length=3)]],
                     Field(min_length=3, max_length=3)]
    depth_units: Literal["mm_u16"] = "mm_u16"
    pose_conv: Literal["arkit_c2w"] = "arkit_c2w"
    frame_count: int
    fps: float
    device: str = ""
    calib: Calib = Field(default_factory=Calib)
    label: Optional[Literal["A", "B"]] = None


# -------------------------------------------------------------- WS: server -> client

ErrorCode = Literal[
    "E_NO_DEVICE",
    "E_TRACKING_JUMP",
    "E_LOW_COVERAGE",
    "E_NO_HAND",
    "E_ALIGN_POOR",
    "E_VALIDATION",
    "E_EMPTY_FIELD",
    "E_BAD_REQUEST",
    "E_INTERNAL",
]
PipelineStepName = Literal["fuse", "landmarks", "shell", "relief", "vents", "validate", "export"]


class _Msg(_Model):
    v: Literal[1] = 1
    sid: str = ""
    seq: int = 0


class HelloMsg(_Msg):
    type: Literal["hello"] = "hello"
    mode: Literal["live", "replay"]
    recordings: list[str] = Field(default_factory=list)
    recording: Optional[str] = None  # the recording the next scan replays (None: the first one)
    rescan_recording: Optional[str] = None  # the recording the next rescan replays (None: none yet)


class ScanStatusMsg(_Msg):
    type: Literal["scan.status"] = "scan.status"
    scan_id: str
    label: Literal["A", "B"]
    state: Literal["streaming", "fusing", "processing", "ready", "error"]
    fps: float = 0.0
    frames: int = 0
    tracking: Literal["normal", "limited", "lost"] = "normal"


class CoverageRegions(_Model):
    thumb: float
    wrist: float
    forearm: float


class ScanCoverageMsg(_Msg):
    type: Literal["scan.coverage"] = "scan.coverage"
    scan_id: str
    pct: float
    regions: CoverageRegions
    prompt: Optional[str] = None
    focus_region: Optional[Literal["thumb", "wrist", "forearm"]] = None


class ScanDoneMsg(_Msg):
    type: Literal["scan.done"] = "scan.done"
    scan_id: str
    skin_url: str
    wrist_circ_mm: float


class PipelineStepMsg(_Msg):
    type: Literal["pipeline.step"] = "pipeline.step"
    job_id: str
    step: PipelineStepName
    state: Literal["start", "done", "fail"]
    ms: Optional[float] = None


class LandmarksMsg(_Msg):
    type: Literal["landmarks"] = "landmarks"
    scan_id: str
    pts_mm: LandmarkPoints
    forearm_axis: Vec3


class DesignReadyMsg(_Msg):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)
    type: Literal["design.ready"] = "design.ready"
    req_id: int
    quality: Literal["draft", "final"]
    design_id: Optional[str] = None
    mesh_url: str
    glb_url: Optional[str] = None
    stl_url: Optional[str] = None
    validation: ValidationReport
    metrics: DesignMetrics


class CompareResultMsg(Comparison):
    type: Literal["compare.result"] = "compare.result"
    v: Literal[1] = 1
    sid: str = ""
    seq: int = 0
    cid: str
    from_: str = Field(alias="from")
    to: str
    heat_url: str
    oldsplint_fit_url: str
    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class TimelinePoint(_Model):
    scan_id: str
    t: str
    vol_ml: float
    simulated: bool = False


class Trend(_Model):
    ml_per_day: float
    threshold_ml: float
    refit_in_days: Optional[float] = None


class TimelineMsg(_Msg):
    type: Literal["timeline"] = "timeline"
    points: list[TimelinePoint]
    morph_url: Optional[str] = None
    trend: Trend


class StampEventMsg(_Msg):
    type: Literal["stamp.event"] = "stamp.event"
    sticker_id: str
    design: str
    pos_mm: Vec3
    normal: Vec3
    snap_dist_mm: float


class DetectedSticker(_Model):
    design: str
    pos_mm: Vec3
    normal: Vec3


class StickersDetectedMsg(_Msg):
    type: Literal["stickers.detected"] = "stickers.detected"
    items: list[DetectedSticker]
    strokes_url: Optional[str] = None


class SlicerEstimate(_Model):
    print_min: float
    grams: float
    layers: int
    estimated: bool = True


class OutputsReadyMsg(_Msg):
    type: Literal["outputs.ready"] = "outputs.ready"
    design_id: str
    pattern_svg_url: str
    pdf_url: str
    dxf_url: str
    distortion_p95_pct: float
    slicer: SlicerEstimate


class JobProgressMsg(_Msg):
    type: Literal["job.progress"] = "job.progress"
    job_id: str
    pct: float
    label: str = ""


class ErrorMsg(_Msg):
    type: Literal["error"] = "error"
    code: ErrorCode
    message: str
    recoverable: bool = True
    hint: Optional[str] = None


ServerMessage = Annotated[
    Union[
        HelloMsg,
        ScanStatusMsg,
        ScanCoverageMsg,
        ScanDoneMsg,
        PipelineStepMsg,
        LandmarksMsg,
        DesignReadyMsg,
        CompareResultMsg,
        TimelineMsg,
        StampEventMsg,
        StickersDetectedMsg,
        OutputsReadyMsg,
        JobProgressMsg,
        ErrorMsg,
    ],
    Field(discriminator="type"),
]

# -------------------------------------------------------------- WS: client -> server


class SessionModeCmd(_Msg):
    type: Literal["session.mode"] = "session.mode"
    mode: Literal["live", "replay"]
    recording: Optional[str] = None


class ScanStartCmd(_Msg):
    type: Literal["scan.start"] = "scan.start"
    label: Literal["A", "B"] = "A"


class ScanStopCmd(_Msg):
    type: Literal["scan.stop"] = "scan.stop"


class RescanStartCmd(_Msg):
    type: Literal["rescan.start"] = "rescan.start"


class DesignPreviewCmd(_Msg):
    type: Literal["design.preview"] = "design.preview"
    req_id: int
    scan_id: str
    quality: Literal["draft", "final"] = "draft"
    params: DesignParams


class StickerArmCmd(_Msg):
    type: Literal["sticker.arm"] = "sticker.arm"
    sticker_id: SafeId
    design: str = Field(max_length=32)


class StickerPlaceCmd(_Msg):
    type: Literal["sticker.place"] = "sticker.place"
    id: SafeId
    design: str = Field(max_length=32)
    pos_mm: Vec3
    normal: Vec3
    scale: float = Field(1.0, ge=0.25, le=3.0)
    rot_deg: float = 0.0
    source: Literal["screen", "phone", "detected"] = "screen"


class StickerClearCmd(_Msg):
    """Forget placed stickers on the server too (phone-stamped ones would otherwise come back into the
    splint): ``ids`` the ones to drop, or all of them when it is left out."""
    type: Literal["sticker.clear"] = "sticker.clear"
    ids: Optional[list[SafeId]] = Field(None, max_length=12)


class OutputsRequestCmd(_Msg):
    type: Literal["outputs.request"] = "outputs.request"
    design_id: str


class PingCmd(_Msg):
    type: Literal["ping"] = "ping"
    t: float


ClientMessage = Annotated[
    Union[
        SessionModeCmd,
        ScanStartCmd,
        ScanStopCmd,
        RescanStartCmd,
        DesignPreviewCmd,
        StickerArmCmd,
        StickerPlaceCmd,
        StickerClearCmd,
        OutputsRequestCmd,
        PingCmd,
    ],
    Field(discriminator="type"),
]

server_message_adapter: TypeAdapter = TypeAdapter(ServerMessage)
client_message_adapter: TypeAdapter = TypeAdapter(ClientMessage)


def parse_server_message(data: dict | str | bytes):
    if isinstance(data, (str, bytes)):
        return server_message_adapter.validate_json(data)
    return server_message_adapter.validate_python(data)


def parse_client_message(data: dict | str | bytes):
    if isinstance(data, (str, bytes)):
        return client_message_adapter.validate_json(data)
    return client_message_adapter.validate_python(data)


def dump(msg: BaseModel) -> dict:
    """Serialise with wire aliases (``pass``, ``from``)."""
    return msg.model_dump(mode="json", by_alias=True)


# Request bodies (REST)


class StartScanBody(_Model):
    source: Literal["record3d", "replay", "synthetic"] = "replay"
    replay_of: Optional[str] = None
    speed: float = Field(1.0, gt=0, le=10)
    label: Literal["A", "B"] = "A"


class CreateDesignBody(_Model):
    params: DesignParams = Field(default_factory=DesignParams)


class CompareBody(_Model):
    ref: SafeId
    new: SafeId


class CreateSessionBody(_Model):
    label: str = Field("", max_length=64)
    handedness: Literal["right", "left"] = "right"


class DisplayTimeBody(_Model):
    display_time: str = Field(max_length=40)
