"""Safe, deterministic fixes only. Every fix is re-checked, and delivered as a pull request: never a direct push to a default branch."""
from __future__ import annotations

import re
from pathlib import Path

from .checks import iter_files, read_text

VIEWPORT = '<meta name="viewport" content="width=device-width, initial-scale=1">'


def add_viewport(root: Path) -> list[str]:
    changed = []
    for path in iter_files(root):
        if path.suffix.lower() not in (".html", ".htm"):
            continue
        text = read_text(path)
        if not text or re.search(r"<meta[^>]+name=[\"']viewport[\"']", text, re.I):
            continue
        new, n = re.subn(r"(<head[^>]*>)", r"\1\n  " + VIEWPORT, text, count=1, flags=re.I)
        if n:
            path.write_text(new, encoding="utf-8")
            changed.append(str(path.relative_to(root)))
    return changed


FIXES = {"viewport": add_viewport}


def apply_safe_fixes(root: Path) -> dict[str, list[str]]:
    return {name: files for name, fn in FIXES.items() if (files := fn(root))}
