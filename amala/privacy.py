"""Guard for the PUBLIC amala-state branch: nothing private may be published.

`audit_state_dir` scans every file (and every text column of the SQLite database) for email addresses, phone numbers,
secrets and explicit PRIVATE markers. The state push is aborted when anything is found, so a department that wrongly
writes client/outreach data into job results fails loudly instead of leaking.
"""
from __future__ import annotations

import re
import sqlite3
from pathlib import Path

EMAIL = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
ALLOWED_EMAIL_SUFFIX = ("@users.noreply.github.com",)
PHONE = re.compile(r"(?<![\w./_\-])\+?\d[\d\s().\-]{8,}\d(?![\w./_])")
SECRET = re.compile(r"(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{30,}|AIza[0-9A-Za-z_\-]{30,}|sk-[A-Za-z0-9]{20,}|gsk_[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16}|-----BEGIN [A-Z ]*PRIVATE KEY-----)")
TIMESTAMP = re.compile(r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(:\d{2})?")
PRIVATE_MARK = re.compile(r"\[\[PRIVATE\]\]|__PRIVATE__")


def scan_text(text: str) -> list[str]:
    hits = []
    for m in EMAIL.finditer(text):
        if not m.group(0).lower().endswith(ALLOWED_EMAIL_SUFFIX):
            hits.append("email address")
    cleaned = TIMESTAMP.sub("", text)
    for m in PHONE.finditer(cleaned):
        raw = m.group(0)
        digits = re.sub(r"\D", "", raw)
        formatted = bool(re.search(r"[+\s().\-]", raw))
        # bare digit runs are only phones if they look like one (10-digit Indian mobile, or 91+10); run ids/epochs are not
        if (formatted and 10 <= len(digits) <= 15) or (not formatted and ((len(digits) == 10 and digits[0] in "6789") or (len(digits) == 12 and digits.startswith("91")))):
            hits.append("phone-like number")
    if SECRET.search(text):
        hits.append("secret/token pattern")
    if PRIVATE_MARK.search(text):
        hits.append("PRIVATE marker")
    return hits


def audit_state_dir(directory: Path) -> list[dict]:
    problems = []
    for path in sorted(Path(directory).rglob("*")):
        if ".git" in path.parts or not path.is_file():
            continue
        rel = str(path.relative_to(directory))
        if path.suffix == ".db":
            try:
                db = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
                for (table,) in db.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall():
                    for row in db.execute(f'SELECT * FROM "{table}"'):
                        for value in row:
                            if isinstance(value, str):
                                problems += [{"file": rel, "where": table, "kind": k} for k in set(scan_text(value))]
                db.close()
            except sqlite3.Error as exc:
                problems.append({"file": rel, "where": "db", "kind": f"unreadable database ({type(exc).__name__})"})
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            problems.append({"file": rel, "where": "-", "kind": "binary file in public state"}); continue
        problems += [{"file": rel, "where": "-", "kind": k} for k in set(scan_text(text))]
    return problems
