"""Export the pydantic contract to JSON Schema for the frontend type generator.

    python scripts/export_schema.py [--out frontend/src/net/protocol.schema.json]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pydantic import BaseModel  # noqa: E402

from castless.core import types as T  # noqa: E402


class Protocol(BaseModel):
    """Container that pulls every contract type into one schema."""

    server: T.ServerMessage
    client: T.ClientMessage
    design_params: T.DesignParams
    landmarks: T.Landmarks
    arm_frame: T.ArmFrame
    validation: T.ValidationReport
    comparison: T.Comparison
    session: T.SessionInfo
    scan_meta: T.ScanMeta


def schema() -> dict:
    return Protocol.model_json_schema(by_alias=True, mode="serialization")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "frontend/src/net/protocol.schema.json"))
    a = ap.parse_args()
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(schema(), indent=2))
    print(out)


if __name__ == "__main__":
    main()
