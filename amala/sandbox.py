"""Shared untrusted-code sandbox and model-output parsing used by the coding departments."""
from __future__ import annotations

import json
import os
import re
import resource
import subprocess
import sys
import tempfile
from pathlib import Path

def parse_json_object(text: str) -> dict:
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip(), flags=re.I)
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < start:
        raise ValueError("no JSON object in model output")
    value = json.loads(text[start:end + 1])
    if not isinstance(value, dict):
        raise ValueError("model output is not an object")
    return value


def _limits() -> None:
    resource.setrlimit(resource.RLIMIT_CPU, (4, 4))
    resource.setrlimit(resource.RLIMIT_AS, (512 * 2**20, 512 * 2**20))
    resource.setrlimit(resource.RLIMIT_FSIZE, (1 * 2**20, 1 * 2**20))
    os.setsid()


def run_python(code: str, stdin: str, timeout: float = 6.0) -> tuple[str, str, int]:
    """Run untrusted code: isolated mode, empty environment, temp cwd, CPU/memory/file limits."""
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "solution.py"
        path.write_text(code, encoding="utf-8")
        try:
            proc = subprocess.run([sys.executable, "-I", str(path)], input=stdin, capture_output=True, text=True,
                                  timeout=timeout, cwd=tmp, env={"PATH": "/usr/bin:/bin"}, preexec_fn=_limits)
            return proc.stdout, proc.stderr[-400:], proc.returncode
        except subprocess.TimeoutExpired:
            return "", "timeout", -9
