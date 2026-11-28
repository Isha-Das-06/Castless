"""Offline test (plan section 11): every asset the stage needs is served from our own origin.

Static checks on the built frontend (skipped if ``frontend/dist`` is missing): fonts, MediaPipe wasm
and model are bundled; no page loads a script or stylesheet from another host; the only external
URLs left in the JavaScript are known-inert (XML namespaces, docs links, lazy decoders for compressed
glTF we never produce) or blocked by the pages' connect-src CSP (MediaPipe telemetry).
The manual part stays: wifi off at hour 12 and 32, and run the demo.
"""
import re
from pathlib import Path

import pytest

DIST = Path(__file__).resolve().parent.parent / "frontend" / "dist"
ALLOWED_HOSTS = {
    "www.w3.org", "schema.org", "github.com", "reactjs.org", "jcgt.org", "gsap.com",  # strings, not requests
    "www.gstatic.com", "cdn.jsdelivr.net",  # model-viewer: Draco / Basis / Lottie loaders, unused for our GLBs
    "odml.pa.googleapis.com",  # MediaPipe usage telemetry: blocked by the CSP below
}

pytestmark = pytest.mark.skipif(not (DIST / "index.html").exists(), reason="frontend not built")


def test_offline_assets_are_bundled():
    assert (DIST / "mediapipe/hand_landmarker.task").stat().st_size > 1_000_000
    wasm = list((DIST / "mediapipe/wasm").glob("*.wasm"))
    assert wasm and all(w.stat().st_size > 100_000 for w in wasm)
    fonts = list((DIST / "assets").glob("*.woff2"))
    assert any("ibm-plex-sans" in f.name for f in fonts) and any("ibm-plex-mono" in f.name for f in fonts)
    assert (DIST / "ar.html").exists()


def test_pages_load_nothing_from_other_hosts():
    for page in ("index.html", "ar.html"):
        html = (DIST / page).read_text(encoding="utf-8")
        assert not re.search(r"<(script|link)[^>]+(src|href)=\"https?://", html), page
        assert "connect-src 'self'" in html, f"{page} lacks the connect-src CSP"


def test_only_known_external_urls_in_bundles():
    hosts = set()
    for f in list((DIST / "assets").glob("*.js")) + list((DIST / "assets").glob("*.css")):
        hosts |= set(re.findall(r"https?://([a-zA-Z0-9.-]+)", f.read_text(encoding="utf-8", errors="ignore")))
    unknown = hosts - ALLOWED_HOSTS
    assert not unknown, f"new external hosts in the bundle: {sorted(unknown)}"
