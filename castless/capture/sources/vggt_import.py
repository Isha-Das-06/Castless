"""VGGT video reconstruction import: STUB (plan: the VGGT run is out of scope for this build).

The intended path (risk table, fallback d): a 40-frame phone video is reconstructed by VGGT on a
rented GPU (scripts/vggt_remote.py), giving per-frame depth + cameras up to an unknown scale; a
credit card in view fixes the scale (castless/capture/card_scale.py). This module would turn that
output into a scan folder with ``source="vggt"``.
"""
from __future__ import annotations

from pathlib import Path


class VggtNotAvailable(RuntimeError):
    code = "E_NO_DEVICE"


def import_vggt(output_dir: Path, folder: Path, scan_id: str, card_corners=None):
    raise VggtNotAvailable(
        "VGGT import is a stub in this build. Use Record3D live capture, a .r3d export "
        "(POST /api/sessions/{sid}/scans/import), or replay a recording.")
