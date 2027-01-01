"""Static web frontend assets for the Phase 4 local browser & mobile UI."""

from __future__ import annotations

from pathlib import Path

STATIC_DIR = Path(__file__).resolve().parent / "static"
INDEX_HTML_PATH = STATIC_DIR / "index.html"
FAVICON_ICO_PATH = STATIC_DIR / "favicon.ico"
