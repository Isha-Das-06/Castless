"""Project-wide constants. All lengths are millimetres unless the name says otherwise."""
from __future__ import annotations

from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = REPO_ROOT / "data"
SESSIONS_DIR = DATA_DIR / "sessions"
ASSETS_DIR = REPO_ROOT / "assets"
DEMO_DATA_DIR = REPO_ROOT / "demo_data"
FRONTEND_DIST = REPO_ROOT / "frontend" / "dist"

# Reference card used for scale checks (ISO/IEC 7810 ID-1).
CARD_W_MM = 85.60
CARD_H_MM = 53.98

# Material
PLA_DENSITY_G_CM3 = 1.24
# Rough FDM throughput used when PrusaSlicer is not installed (mm^3 of plastic per minute).
PRINT_RATE_MM3_PER_MIN = 180.0

# Capture (section 6)
DEPTH_WH = (256, 192)
TSDF_VOXEL_MM = 1.5
TSDF_TRUNC_MM = 6.0
DEPTH_MAX_M = 0.6
CONF_KEEP = 2
POSE_JUMP_MAX_M = 0.03
INTEGRATE_EVERY = 2
COVERAGE_VOXEL_MM = 4.0
POINT_FRAME_VOXEL_MM = 2.5

# Geometry
DRAFT_RES_MM = 1.0
FINAL_RES_MM = 0.6
BAND_MIN_MM = -1.0
BAND_MAX_MM = 13.0
DESIGN_IMG_RES_MM = 0.5
MESH_LRU = 8

# Measurement region along the forearm (ArmFrame z, mm)
SLAB_Z0_MM = 20.0
SLAB_Z1_MM = 120.0

# Scheduling (section 5.4)
SLIDER_DEBOUNCE_MS = 120

# Server
HOST = "127.0.0.1"
PORT = 8000
BOUND_HOST = HOST  # what the server actually listens on (set by ``app.main``); 0.0.0.0 = reachable from phones
WIRE_VERSION = 1

# AR / download GLB budget
GLB_MAX_TRIANGLES = 100_000
