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


VIEWPORTS = {"desktop": {"width": 1280, "height": 800}, "mobile": {"width": 390, "height": 844}}


def capture(html_path: Path, out_png: Path) -> Path | None:
    """Single desktop screenshot (kept for callers that want one image)."""
    got = capture_pair(html_path, out_png.parent, names={"desktop": out_png.name})
    return got.get("desktop")


def capture_pair(html_path: Path, out_dir: Path, names: dict | None = None) -> dict:
    """Desktop + mobile screenshots of the same page. Returns {kind: Path} for the ones that succeeded; never raises."""
    names = names or {"desktop": "desktop.png", "mobile": "mobile.png"}
    out: dict = {}
    try:
        if not ensure_playwright():
            return out
        from playwright.sync_api import sync_playwright
        out_dir.mkdir(parents=True, exist_ok=True)
        with sync_playwright() as pw:
            b = pw.chromium.launch()
            try:
                for kind, vp in VIEWPORTS.items():
                    if kind not in names:
                        continue
                    png = out_dir / names[kind]
                    pg = b.new_page(viewport=vp, device_scale_factor=1)
                    try:
                        pg.goto(html_path.resolve().as_uri())
                        pg.screenshot(path=str(png), full_page=False)
                    finally:
                        pg.close()
                    if png.exists() and png.stat().st_size < 900_000:
                        out[kind] = png
            finally:
                b.close()
    except Exception:  # noqa: BLE001
        return out
    return out
