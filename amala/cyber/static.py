"""Static analysis (Python via ast, JS/TS via narrow regexes) and GitHub Actions workflow security. Code is parsed, never executed."""
from __future__ import annotations

import ast
import re
from pathlib import Path

from ..qa.checks import finding, iter_files, read_text

REMEDIATION = {
    "eval": "Replace eval/exec with ast.literal_eval, a dispatch table or a real parser; never pass external input.",
    "shell": "Pass an argument list (shell=False) and validate inputs; avoid building commands from variables.",
    "pickle": "Use JSON or another data-only format; only unpickle data you produced and signed.",
    "yaml": "Use yaml.safe_load (or Loader=yaml.SafeLoader).",
    "tls": "Remove verify=False / rejectUnauthorized:false; trust the system CA bundle or pin a CA file.",
    "hash": "Use SHA-256+ for integrity and bcrypt/scrypt/argon2 for passwords.",
    "debug": "Never run Flask/Django with debug=True outside local development; read it from the environment.",
    "sql": "Use parameterised queries (cursor.execute(sql, params)); never format values into SQL strings.",
    "mktemp": "Use tempfile.mkstemp / NamedTemporaryFile.",
    "xss": "Use textContent or a sanitiser (e.g. DOMPurify) instead of writing untrusted data as HTML.",
    "jsexec": "Avoid child_process.exec with interpolated strings; use execFile/spawn with an argument array.",
}


def _dynamic(node) -> bool:
    return isinstance(node, (ast.JoinedStr, ast.BinOp, ast.Name, ast.Call, ast.Attribute, ast.Subscript)) and not isinstance(node, ast.Constant)


def _fname(call: ast.Call) -> str:
    f = call.func
    parts = []
    while isinstance(f, ast.Attribute):
        parts.append(f.attr); f = f.value
    if isinstance(f, ast.Name):
        parts.append(f.id)
    return ".".join(reversed(parts))


def _kw(call: ast.Call, name: str):
    return next((k.value for k in call.keywords if k.arg == name), None)


def scan_python(repo: str, rel: str, text: str) -> list[dict]:
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError):
        return []
    low = any(p in ("tests", "test") or p.startswith("test_") for p in Path(rel).parts)
    out = []

    def add(node, sev, title, key):
        out.append(finding(repo, "static-analysis", "low" if low and sev != "high" else sev, title, REMEDIATION[key], rel, node.lineno))

    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        name = _fname(node)
        if name in ("eval", "exec") and node.args and _dynamic(node.args[0]):
            add(node, "medium", f"Dynamic {name}() call", "eval")
        elif name.startswith("subprocess.") and isinstance(_kw(node, "shell"), ast.Constant) and _kw(node, "shell").value is True:
            add(node, "high" if node.args and _dynamic(node.args[0]) else "medium", "subprocess with shell=True", "shell")
        elif name == "os.system" and node.args and _dynamic(node.args[0]):
            add(node, "medium", "os.system with a non-constant command", "shell")
        elif name in ("pickle.load", "pickle.loads", "marshal.loads", "cPickle.loads"):
            add(node, "medium", f"{name} can execute code from untrusted data", "pickle")
        elif name == "yaml.load" and _kw(node, "Loader") is None and len(node.args) < 2:
            add(node, "medium", "yaml.load without a safe Loader", "yaml")
        elif _kw(node, "verify") is not None and isinstance(_kw(node, "verify"), ast.Constant) and _kw(node, "verify").value is False:
            add(node, "medium", "TLS certificate verification disabled (verify=False)", "tls")
        elif name in ("hashlib.md5", "hashlib.sha1"):
            add(node, "low", f"Weak hash {name.split('.')[1]}", "hash")
        elif name.endswith(".run") and isinstance(_kw(node, "debug"), ast.Constant) and _kw(node, "debug").value is True:
            add(node, "medium", "Web app started with debug=True", "debug")
        elif name == "tempfile.mktemp":
            add(node, "low", "tempfile.mktemp is race-prone", "mktemp")
        elif name.endswith(".execute") and node.args and isinstance(node.args[0], (ast.JoinedStr, ast.BinOp)) and \
                (isinstance(node.args[0], ast.JoinedStr) or isinstance(node.args[0].op, (ast.Add, ast.Mod))):
            add(node, "high", "SQL statement built with string formatting", "sql")
        elif name.endswith(".execute") and node.args and isinstance(node.args[0], ast.Call) and _fname(node.args[0]).endswith(".format"):
            add(node, "high", "SQL statement built with str.format", "sql")
    return out


JS_RULES = [
    (re.compile(r"(?<![\w.])eval\s*\(|new Function\s*\("), "medium", "Dynamic code execution (eval / new Function)", "eval"),
    (re.compile(r"\.innerHTML\s*=(?!=)|document\.write\s*\(|dangerouslySetInnerHTML"), "medium", "HTML injection sink (innerHTML / document.write / dangerouslySetInnerHTML)", "xss"),
    (re.compile(r"child_process.*\bexec(?:Sync)?\s*\(\s*[`'\"].*(\$\{|\+)"), "high", "Shell command built from interpolated input", "jsexec"),
    (re.compile(r"rejectUnauthorized\s*:\s*false|NODE_TLS_REJECT_UNAUTHORIZED\s*=\s*['\"]?0"), "medium", "TLS certificate verification disabled", "tls"),
]


def scan_js(repo: str, rel: str, text: str) -> list[dict]:
    low = any(p in ("tests", "test", "__tests__") for p in Path(rel).parts) or ".test." in rel or ".spec." in rel
    out = []
    for n, line in enumerate(text.splitlines(), 1):
        if len(line) > 1500 or line.lstrip().startswith(("//", "*", "/*")):
            continue
        for rx, sev, title, key in JS_RULES:
            if rx.search(line):
                out.append(finding(repo, "static-analysis", "low" if low and sev != "high" else sev, title, REMEDIATION[key], rel, n))
    return out


def static_scan(repo: str, root: Path) -> list[dict]:
    out = []
    for path in iter_files(root):
        rel = str(path.relative_to(root))
        if path.suffix == ".py":
            text = read_text(path)
            out += scan_python(repo, rel, text) if text else []
        elif path.suffix in (".js", ".jsx", ".ts", ".tsx", ".mjs") and not path.name.endswith(".min.js"):
            text = read_text(path)
            out += scan_js(repo, rel, text) if text else []
    return out


# ---- GitHub Actions workflows ------------------------------------------------------------------------------------------
INJECT = re.compile(r"\$\{\{\s*(?:github\.head_ref|github\.event\.(?:issue|pull_request|comment|review|head_commit|pages|discussion)[\w.\[\]*]*\."
                    r"(?:title|body|message|name|email|label|ref|default_branch))\s*\}\}")
SHA_PIN = re.compile(r"@[0-9a-f]{40}\b")
FIRST_PARTY = ("actions/", "github/")


def scan_workflow(repo: str, rel: str, text: str) -> list[dict]:
    out, run_indent = [], None
    unpinned = 0
    lines = text.splitlines()
    has_permissions = bool(re.search(r"^\s*permissions\s*:", text, re.M))
    for n, line in enumerate(lines, 1):
        stripped = line.strip()
        indent = len(line) - len(line.lstrip())
        if run_indent is not None and stripped and indent <= run_indent:
            run_indent = None
        m = re.match(r"^(\s*)-?\s*run:\s*(.*)$", line)
        in_run = run_indent is not None
        if m:
            in_run = True
            if m.group(2).strip() in ("|", ">", "|-", ">-", "|+", ">+", ""):
                run_indent = len(m.group(1)) + (2 if line.lstrip().startswith("-") else 0)
        if in_run and INJECT.search(line):
            out.append(finding(repo, "workflow-security", "high", "Untrusted event data interpolated into a shell step (script injection)",
                               "Pass it through an env: variable and quote \"$VAR\" in the script.", rel, n))
        if re.search(r"echo\s+.*\$\{\{\s*secrets\.", line):
            out.append(finding(repo, "workflow-security", "high", "Secret expanded directly into a shell command", "Use env: and never echo secrets.", rel, n))
        if re.search(r"permissions\s*:\s*write-all", line):
            out.append(finding(repo, "workflow-security", "medium", "Workflow grants write-all permissions", "Declare only the scopes each job needs.", rel, n))
        u = re.match(r"^\s*-?\s*uses:\s*([\w.\-]+/[\w.\-/]+)@(\S+)", line)
        if u and not u.group(1).startswith(FIRST_PARTY) and not SHA_PIN.search(line):
            unpinned += 1
    if re.search(r"^\s*(?:on:|\s*-?\s*)?.*pull_request_target", text, re.M) and re.search(r"ref:\s*\$\{\{\s*github\.event\.pull_request\.head", text):
        out.append(finding(repo, "workflow-security", "high", "pull_request_target checks out untrusted pull-request code",
                           "Do not check out PR head code in a privileged workflow; split into an unprivileged build and a privileged follow-up.", rel))
    if not has_permissions:
        out.append(finding(repo, "workflow-security", "low", "Workflow does not declare permissions",
                           "Add a top-level `permissions: contents: read` and widen per job only when required.", rel))
    if unpinned:
        out.append(finding(repo, "workflow-security", "low", f"{unpinned} third-party action(s) not pinned to a commit SHA",
                           "Pin third-party actions to full commit SHAs (Dependabot can keep them updated).", rel))
    return out


def workflow_scan(repo: str, root: Path) -> list[dict]:
    out = []
    for path in sorted((root / ".github" / "workflows").glob("*.y*ml")) if (root / ".github" / "workflows").exists() else []:
        text = read_text(path)
        if text:
            out += scan_workflow(repo, str(path.relative_to(root)), text)
    return out


def hygiene_scan(repo: str, root: Path) -> list[dict]:
    out = []
    if not (root / "SECURITY.md").exists() and not (root / ".github" / "SECURITY.md").exists():
        out.append(finding(repo, "security-policy", "low", "No SECURITY.md (vulnerability reporting policy)", "Add SECURITY.md describing how to report vulnerabilities."))
    if not (root / ".github" / "dependabot.yml").exists() and not (root / ".github" / "dependabot.yaml").exists() and \
            any((root / f).exists() for f in ("package.json", "requirements.txt", "pyproject.toml", "pubspec.yaml")):
        out.append(finding(repo, "supply-chain", "low", "Dependabot (automatic dependency updates) is not configured",
                           "Add .github/dependabot.yml for npm/pip/github-actions."))
    return out
