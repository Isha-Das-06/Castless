"""Record a live Record3D scan to a scan folder (hardware: iPhone Pro over USB).

    python scripts/record.py --sid demo --scan-id bare --seconds 20

Every live session is recorded; replay reads the same folder (plan section 5.1).
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from castless.capture.sources.base import SourceError  # noqa: E402
from castless.capture.sources.record3d_live import Record3DSource  # noqa: E402
from castless.core.scanio import ScanWriter, create_session, scan_dir, session_dir, utc_now  # noqa: E402
from castless.core.types import ScanMeta  # noqa: E402


def record(sid: str, scan_id: str, seconds: float, label: str | None = None) -> Path:
    if not (session_dir(sid) / "session.json").exists():
        create_session(sid=sid)
    src = Record3DSource()
    src.start()
    folder = scan_dir(sid, scan_id)
    writer = None
    t_end = time.perf_counter() + seconds
    try:
        for f in src.frames():
            if writer is None:
                meta = ScanMeta(id=scan_id, created_utc=utc_now(), source="record3d", depth_wh=src.depth_wh,
                                rgb_wh=src.rgb_wh, K_rgb=src.K_rgb.tolist(), frame_count=0, fps=0.0,
                                device=src.device, label=label)
                writer = ScanWriter(folder, meta)
            writer.add_frame(f.t, f.T_wc, f.rgb, f.depth_mm, f.conf)
            writer.add_pose(f.t, f.T_wc)
            if time.perf_counter() > t_end:
                break
    finally:
        src.stop()
        if writer is not None:
            n = writer.count
            dur = max(writer._t[-1] - writer._t[0], 1e-6) if n > 1 else 1.0
            writer.meta = writer.meta.model_copy(update={"fps": n / dur})
            writer.close()
    return folder


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sid", default="live")
    ap.add_argument("--scan-id", default="scan")
    ap.add_argument("--seconds", type=float, default=20.0)
    ap.add_argument("--label", choices=["A", "B"], default=None)
    a = ap.parse_args()
    try:
        print(record(a.sid, a.scan_id, a.seconds, a.label))
    except SourceError as e:
        print(f"{e.code}: {e} ({e.hint})")
        sys.exit(2)


if __name__ == "__main__":
    main()
