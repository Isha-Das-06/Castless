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


def _clean(node, top: bool = False):
    """Make the 2020-12 schema friendly to json-schema-to-typescript:
    tuples (prefixItems) become fixed-length ``items`` arrays, and property titles are dropped so
    each field does not become its own type alias (model titles in $defs are kept)."""
    if isinstance(node, dict):
        if "prefixItems" in node:
            items = node.pop("prefixItems")
            node["items"] = items
            node["minItems"] = node["maxItems"] = len(items)
            node.pop("additionalItems", None)
        if not top and "title" in node and "properties" not in node and node.get("type") != "object":
            node.pop("title")
        for k, v in list(node.items()):
            if k == "$defs":
                for dv in v.values():
                    _clean(dv, top=True)
            else:
                _clean(v)
    elif isinstance(node, list):
        for v in node:
            _clean(v)
    return node


def schema() -> dict:
    return _clean(Protocol.model_json_schema(by_alias=True, mode="serialization"), top=True)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "frontend/src/net/protocol.schema.json"))
    a = ap.parse_args()
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes((json.dumps(schema(), indent=2) + chr(10)).encode("utf-8"))  # LF on every OS
    print(out)


if __name__ == "__main__":
    main()
