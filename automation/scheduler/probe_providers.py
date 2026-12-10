#!/usr/bin/env python3
"""Make one tiny, no-commit connectivity probe to each configured free model."""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request

PROVIDERS = (
    ("Muse", "MUSE_API_KEY", "meta/muse-ember-1.1:free"),
    ("NVIDIA Nemotron", "NVIDIA_API_KEY", "nvidia/nemotron-3-ultra-550b-a55b:free"),
    ("Flint", "FLINT_API_KEY", "recursive/flint-v1.1:free"),
)


def probe(name: str, key_name: str, model: str) -> tuple[bool, str]:
    key = os.getenv(key_name, "")
    if not key:
        return False, "secret not configured"
    payload = json.dumps({
        "model": model,
        "messages": [{"role": "user", "content": "Reply with exactly: PROBE_OK"}],
        # Reasoning models can spend a tiny token budget on internal reasoning
        # and return no visible answer, so allow a modest free response budget.
        "max_tokens": 512,
        "temperature": 0,
    }).encode("utf-8")
    request = urllib.request.Request(
        "https://openrouter.ai/api/v1/chat/completions",
        data=payload,
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json", "Accept": "application/json"},
        method="POST",
    )
    started = time.monotonic()
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            data = json.loads(response.read(65537).decode("utf-8"))
        choice = data["choices"][0]
        message = choice["message"].get("content")
        if isinstance(message, list):
            message = "".join(part.get("text", "") for part in message if isinstance(part, dict))
        if not isinstance(message, str) or not message.strip():
            fields = ",".join(sorted(choice.get("message", {}).keys()))[:120]
            return False, f"HTTP 200 but no text (message fields: {fields or 'none'}; finish: {choice.get('finish_reason', 'unknown')})"
        return True, f"HTTP 200, {time.monotonic() - started:.1f}s"
    except urllib.error.HTTPError as error:
        # Never print provider bodies or authorization headers to the Actions log.
        return False, f"HTTP {error.code}"
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, KeyError, IndexError, TypeError):
        return False, f"{time.monotonic() - started:.1f}s, network or invalid response"


def main() -> int:
    results = []
    for name, key_name, model in PROVIDERS:
        ok, detail = probe(name, key_name, model)
        status = "PASS" if ok else "FAIL"
        results.append((name, model, status, detail))
        print(f"{status}: {name} ({model}) — {detail}")
    summary = ["## Free model provider probe", "", "| Provider | Model | Result | Detail |", "|---|---|---|---|"]
    summary.extend(f"| {name} | `{model}` | **{status}** | {detail} |" for name, model, status, detail in results)
    summary.append("")
    summary.append("One small request per configured key; no challenge generated and no commit made.")
    path = os.getenv("GITHUB_STEP_SUMMARY")
    if path:
        with open(path, "a", encoding="utf-8") as handle:
            handle.write("\n".join(summary) + "\n")
    return 0 if any(row[2] == "PASS" for row in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
