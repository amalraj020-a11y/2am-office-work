"""Static, read-only checks on a checked-out repository. Never executes repository code.

Every finding: {category, severity, title, detail, path, line, sensitive, fingerprint}. Findings that could help an
attacker (possible secrets, committed .env files) are marked sensitive=True and never contain the matched value.
"""
from __future__ import annotations

import ast
import hashlib
import json
import re
from pathlib import Path

SKIP_DIRS = {".git", "node_modules", "venv", ".venv", "__pycache__", "dist", "build", ".next", "vendor", "out", "coverage", ".turbo"}
JSONC_NAMES = ("tsconfig", "jsconfig", ".eslintrc", "devcontainer", "settings.json", "launch.json", "tasks.json")  # JSON-with-comments files
GENERATED_REFS = {"flutter_bootstrap.js", "flutter.js", "main.dart.js"}  # created at build time by Flutter
MAX_FILES, MAX_BYTES = 4000, 600_000
SECRET_PATTERNS = [
    ("AWS access key id", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("GitHub token", re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{50,})\b")),
    ("Google API key", re.compile(r"\bAIza[0-9A-Za-z_\-]{35}\b")),
    ("Private key block", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----")),
    ("Slack token", re.compile(r"\bxox[abprs]-[0-9A-Za-z-]{20,}\b")),
    ("Hard-coded credential", re.compile(r"(?i)\b(?:api[_-]?key|secret|token|passwd|password)\b\s*[:=]\s*['\"]([^'\"\s]{14,})['\"]")),
]
PLACEHOLDER = re.compile(r"(?i)example|your[_-]|xxx|changeme|placeholder|dummy|<|\$\{|\{\{|process\.env|os\.environ|getenv|\*\*\*")


def fp(repo: str, category: str, title: str, path: str = "") -> str:
    return "f" + hashlib.sha1(f"{repo}|{category}|{title}|{path}".encode()).hexdigest()[:10]


def finding(repo, category, severity, title, detail="", path="", line=0, sensitive=False, fixable=False) -> dict:
    return {"repo": repo, "category": category, "severity": severity, "title": title, "detail": detail, "path": path,
            "line": line, "sensitive": sensitive, "fixable": fixable, "fingerprint": fp(repo, category, title, path)}


def iter_files(root: Path):
    count = 0
    for path in sorted(root.rglob("*")):
        if any(part in SKIP_DIRS or part.endswith(".worktrees") for part in path.relative_to(root).parts) or not path.is_file():
            continue
        count += 1
        if count > MAX_FILES:
            return
        yield path


def read_text(path: Path) -> str | None:
    try:
        if path.stat().st_size > MAX_BYTES:
            return None
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None


def check_html(repo: str, root: Path, path: Path, text: str) -> list[dict]:
    rel, out = str(path.relative_to(root)), []
    lower = text.lower()
    if "<html" in lower and "<head" in lower:
        if not re.search(r"<meta[^>]+name=[\"']viewport[\"']", lower):
            out.append(finding(repo, "frontend", "medium", "Page has no viewport meta tag (not mobile-responsive)", "", rel, fixable=True))
        if not re.search(r"<title>\s*\S", lower):
            out.append(finding(repo, "frontend", "low", "Page has no <title>", "", rel))
    missing_alt = len(re.findall(r"<img\b(?![^>]*\balt=)[^>]*>", text, flags=re.I))
    if missing_alt:
        out.append(finding(repo, "accessibility", "low", f"{missing_alt} image(s) without alt text", "", rel))
    for match in re.finditer(r"(?:href|src)=[\"']([^\"'#?]+)", text, flags=re.I):
        ref = match.group(1).strip()
        if re.match(r"(?i)(https?:|//|/|mailto:|tel:|javascript:|data:|\{|<|%|\$)", ref) or "{{" in ref or not ref or ref in GENERATED_REFS:
            continue  # root-absolute (/x) paths depend on the deploy root (Vite/Next/Pages) and cannot be verified from the repo alone
        target = path.parent / ref
        if not target.exists():
            out.append(finding(repo, "frontend", "medium", f"Broken local reference: {ref}", "", rel))
    return out


def check_secrets(repo: str, rel: str, text: str) -> list[dict]:
    out = []
    for number, line in enumerate(text.splitlines(), 1):
        if len(line) > 2000:
            continue
        for label, pattern in SECRET_PATTERNS:
            match = pattern.search(line)
            if match and not PLACEHOLDER.search(match.group(0)):
                out.append(finding(repo, "security", "high", f"Possible {label} committed", "value withheld", rel, number, sensitive=True))
                break
    return out


def parse_deps(root: Path) -> list[tuple[str, str, str]]:
    """(ecosystem, name, exact version) only where the version is pinned/locked; never guesses."""
    deps: list[tuple[str, str, str]] = []
    for req in root.glob("requirements*.txt"):
        for line in (read_text(req) or "").splitlines():
            m = re.match(r"^\s*([A-Za-z0-9_.\-]+)\s*==\s*([A-Za-z0-9_.\-+]+)", line)
            if m:
                deps.append(("PyPI", m.group(1), m.group(2)))
    lock = root / "package-lock.json"
    if lock.exists():
        try:
            data = json.loads(read_text(lock) or "{}")
            for key, val in (data.get("packages") or {}).items():
                name = key.split("node_modules/")[-1]
                if name and isinstance(val, dict) and val.get("version"):
                    deps.append(("npm", name, val["version"]))
        except ValueError:
            pass
    return sorted(set(deps))[:400]


def scan_repo(repo: str, root: Path) -> list[dict]:
    findings: list[dict] = []
    names = {p.name.lower() for p in root.iterdir()} if root.exists() else set()
    if not any(n.startswith("readme") for n in names):
        findings.append(finding(repo, "docs", "low", "No README"))
    if not any(n.startswith("license") for n in names):
        findings.append(finding(repo, "docs", "low", "No LICENSE file"))
    if ".gitignore" not in names:
        findings.append(finding(repo, "hygiene", "low", "No .gitignore"))
    has_tests = any(p.name.startswith("test_") or p.name.endswith((".test.js", ".spec.js", "_test.py")) or p.parent.name in ("tests", "test", "__tests__")
                    for p in iter_files(root) if p.suffix in (".py", ".js", ".ts"))
    if not has_tests and any(p.suffix in (".py", ".js", ".ts") for p in iter_files(root)):
        findings.append(finding(repo, "quality", "low", "No automated tests found"))
    for d in sorted({p.name for p in root.iterdir() if p.is_dir() and p.name.endswith(".worktrees")}):
        findings.append(finding(repo, "hygiene", "medium", f"Git worktree directory committed: {d}"))
    for path in iter_files(root):
        rel = str(path.relative_to(root))
        if path.name == ".env" or (path.name.startswith(".env.") and not path.name.endswith((".example", ".sample", ".template"))):
            findings.append(finding(repo, "security", "high", "Environment file committed", "contents withheld", rel, sensitive=True))
            continue
        if path.suffix.lower() in {".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".mp4", ".zip", ".pdf", ".woff", ".woff2", ".ttf", ".db", ".sqlite"}:
            continue
        text = read_text(path)
        if text is None:
            continue
        findings += check_secrets(repo, rel, text)
        suffix = path.suffix.lower()
        if suffix in (".html", ".htm"):
            findings += check_html(repo, root, path, text)
        elif suffix == ".py":
            try:
                ast.parse(text)
            except SyntaxError as exc:
                findings.append(finding(repo, "backend", "high", "Python syntax error", str(exc.msg), rel, exc.lineno or 0))
        elif suffix == ".json" and path.name != "package-lock.json" and not any(n in path.name.lower() or n in rel.lower() for n in JSONC_NAMES):
            try:
                json.loads(text)
            except ValueError:
                findings.append(finding(repo, "config", "medium", "Invalid JSON file", "", rel))
    return findings
