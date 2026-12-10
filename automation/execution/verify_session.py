#!/usr/bin/env python3
"""Run both model solutions in a no-network, resource-limited Docker sandbox."""
from __future__ import annotations

import argparse
import json
import os
import re
import selectors
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

IMAGES = {
    "python": ("python:3.12-alpine", ["python", "-I", "/code/solution.py"]),
    "javascript": ("node:22-alpine", ["node", "/code/solution.js"]),
    "cpp": ("gcc:14", ["sh", "-c", "g++ -std=c++20 -O2 -pipe /code/solution.cpp -o /tmp/main && /tmp/main"]),
    "java": ("eclipse-temurin:21-jdk-alpine", []),
    "sql": ("python:3.12-alpine", ["python", "-I", "-c", "import json,sqlite3,sys; d=json.load(sys.stdin); c=sqlite3.connect(':memory:'); c.enable_load_extension(False); c.executescript(d['setup_sql']); s=open('/code/solution.sql',encoding='utf-8').read(); c.set_authorizer(lambda a,x,y,z,t: sqlite3.SQLITE_OK if a in (sqlite3.SQLITE_SELECT,sqlite3.SQLITE_READ,sqlite3.SQLITE_FUNCTION,sqlite3.SQLITE_RECURSIVE) else sqlite3.SQLITE_DENY); r=c.execute(s).fetchall(); print(json.dumps([list(x) for x in r],ensure_ascii=False,separators=(',',':')))"]),
}
MAX_OUTPUT = 64 * 1024
TIMEOUT_SECONDS = 20


class SandboxError(RuntimeError):
    pass


def _bounded_attached_run(container_id: str, stdin_text: str) -> tuple[int, bytes]:
    process = subprocess.Popen(
        ["docker", "start", "-ai", container_id],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        env={"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "LANG": "C.UTF-8"},
        bufsize=0,
    )
    assert process.stdin is not None and process.stdout is not None
    try:
        process.stdin.write(stdin_text.encode("utf-8"))
        process.stdin.close()
        selector = selectors.DefaultSelector()
        selector.register(process.stdout, selectors.EVENT_READ)
        output = bytearray()
        deadline = time.monotonic() + TIMEOUT_SECONDS
        while selector.get_map():
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise SandboxError("execution exceeded the 20-second limit")
            events = selector.select(min(0.25, remaining))
            if process.poll() is not None and not events:
                # Drain the final pipe data before checking EOF.
                events = selector.select(0)
                if not events:
                    break
            for key, _ in events:
                chunk = os.read(key.fileobj.fileno(), min(8192, MAX_OUTPUT + 1 - len(output)))
                if not chunk:
                    selector.unregister(key.fileobj)
                else:
                    output.extend(chunk)
                    if len(output) > MAX_OUTPUT:
                        raise SandboxError("program output exceeded 64 KiB")
        try:
            return_code = process.wait(timeout=max(0.1, deadline - time.monotonic()))
        except subprocess.TimeoutExpired:
            raise SandboxError("execution did not exit") from None
        return return_code, bytes(output)
    except (BrokenPipeError, OSError):
        raise SandboxError("sandbox process failed while reading input/output") from None
    finally:
        if process.poll() is None:
            process.kill()
            try:
                process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                pass
        try:
            selector.close()
        except UnboundLocalError:
            pass


def _ensure_image(image: str) -> None:
    result = subprocess.run(["docker", "image", "inspect", image], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if result.returncode == 0:
        return
    result = subprocess.run(["docker", "pull", image], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=300)
    if result.returncode != 0:
        raise SandboxError(f"could not obtain runner image {image}: {result.stdout[-1000:]}")


def run_case(language: str, source: str, test: dict) -> str:
    if language not in IMAGES:
        raise SandboxError(f"unsupported language: {language}")
    image, command = IMAGES[language]
    _ensure_image(image)
    with tempfile.TemporaryDirectory(prefix="hackarang-verify-") as temp:
        root = Path(temp)
        os.chmod(root, 0o755)
        suffix = {"python": "py", "javascript": "js", "cpp": "cpp", "java": "java", "sql": "sql"}[language]
        if language == "java":
            public_class = re.search(r"\bpublic\s+(?:(?:final|abstract)\s+)?class\s+([A-Za-z_$][\w$]*)", source)
            any_class = re.search(r"\bclass\s+([A-Za-z_$][\w$]*)", source)
            class_name = public_class.group(1) if public_class else (any_class.group(1) if any_class else "Main")
            filename = f"{class_name}.java"
            command = ["sh", "-c", f"mkdir -p /tmp/classes && (javac -d /tmp/classes /code/{filename} >/tmp/javac.log 2>&1 || {{ cat /tmp/javac.log; exit 1; }}) && java -cp /tmp/classes {class_name}"]
        else:
            filename = f"solution.{suffix}"
        (root / filename).write_text(source, encoding="utf-8")
        os.chmod(root / filename, 0o644)
        create = [
            "docker", "create", "--interactive", "--network=none", "--read-only", "--pids-limit=32",
            "--memory=256m", "--cpus=1", "--cap-drop=ALL", "--security-opt=no-new-privileges",
            "--user=65534:65534", "--tmpfs", "/tmp:rw,nosuid,nodev,size=16m",
            "--mount", f"type=bind,src={root},dst=/code,readonly",
            "--env", "PYTHONDONTWRITEBYTECODE=1", image, *command,
        ]
        try:
            container_id = subprocess.check_output(create, text=True, stderr=subprocess.STDOUT, timeout=60).strip()
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as error:
            detail = getattr(error, "output", b"")
            if isinstance(detail, bytes):
                detail = detail.decode("utf-8", errors="replace")
            raise SandboxError(f"could not create isolated container: {str(detail)[-800:]}") from None
        payload = json.dumps({"setup_sql": test["setup_sql"]}, ensure_ascii=False) if language == "sql" else test["input"]
        try:
            code, output = _bounded_attached_run(container_id, payload)
        finally:
            subprocess.run(["docker", "rm", "-f", container_id], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15)
        text = output.decode("utf-8", errors="replace")
        if code != 0:
            raise SandboxError(f"program exited {code}: {text[-1200:]}")
        return text.strip()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    bundle = json.loads(args.bundle.read_text(encoding="utf-8"))
    language = bundle["problem"]["language"]
    if language not in IMAGES:
        raise SandboxError(f"unsupported language: {language}")
    solutions = {"candidate": bundle["solution"]["code"], "independent": bundle["review"]["independent_solution_code"]}
    results = {name: [] for name in solutions}
    for index, test in enumerate(bundle["tests"], start=1):
        expected = json.dumps(test["expected_rows"], ensure_ascii=False, separators=(",", ":")) if language == "sql" else test["expected"].strip()
        for name, source in solutions.items():
            try:
                actual = run_case(language, source, test)
            except SandboxError as error:
                raise SandboxError(f"{name} solution, test {index}: {error}") from None
            passed = actual == expected
            results[name].append({"case": test.get("name", f"case-{index}"), "passed": passed})
            if not passed:
                raise SandboxError(f"{name} solution failed test {index}: expected {expected[:500]!r}, got {actual[:500]!r}; input={test.get('input', '')[:500]!r}")
    report = {
        "session_id": bundle["session_id"],
        "verified": True,
        "language": language,
        "candidate_passed": len(results["candidate"]),
        "independent_passed": len(results["independent"]),
        "tests": results["candidate"],
        "sandbox": "Docker, network disabled, read-only filesystem, 256 MiB memory, 20-second process timeout",
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    summary = os.getenv("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as handle:
            handle.write(f"## Verification passed\n\n- Candidate and independent solutions passed {len(bundle['tests'])} tests each.\n- Sandbox: network disabled; read-only filesystem; resource-limited.\n")
    print(f"Verified both implementations against {len(bundle['tests'])} test cases.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (SandboxError, OSError, ValueError, KeyError, json.JSONDecodeError, subprocess.TimeoutExpired) as error:
        print(f"Verification failed safely: {type(error).__name__}: {error}", file=sys.stderr)
        raise SystemExit(1)
