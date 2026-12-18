"""Optional demo screenshots with headless Chromium (Playwright). Skipped (returns None) when the browser cannot be provided; never blocks outreach."""
from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
from pathlib import Path


def ensure_playwright() -> bool:
    if os.environ.get("AMALA_SCREENSHOTS") != "1":
        return False
    if importlib.util.find_spec("playwright") is None:
        r = subprocess.run([sys.executable, "-m", "pip", "install", "-q", "--break-system-packages", "playwright"], capture_output=True, timeout=300)
        if r.returncode:
            return False
    r = subprocess.run([sys.executable, "-m", "playwright", "install", "chromium"], capture_output=True, timeout=600)
    return r.returncode == 0


def capture(html_path: Path, out_png: Path) -> Path | None:
    try:
        if not ensure_playwright():
            return None
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            b = pw.chromium.launch()
            pg = b.new_page(viewport={"width": 1100, "height": 720})
            pg.goto(html_path.resolve().as_uri())
            pg.screenshot(path=str(out_png), full_page=False)
            b.close()
        return out_png if out_png.exists() and out_png.stat().st_size < 600_000 else None
    except Exception:  # noqa: BLE001
        return None
