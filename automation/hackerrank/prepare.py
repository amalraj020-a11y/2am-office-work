#!/usr/bin/env python3
"""Generate and independently review a solution for one curated public practice task."""
from __future__ import annotations

import datetime as dt
import importlib.util
import json
import os
import sys
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[2]
TZ = ZoneInfo("Asia/Kolkata")
CATALOG = ROOT / "config" / "hackerrank-catalog.json"
WORK = ROOT / ".hackarang-work"
RUNNER = ROOT / "automation" / "scheduler" / "run_session.py"


def load_runner():
    spec = importlib.util.spec_from_file_location("hackarang_run_session", RUNNER)
    if spec is None or spec.loader is None:
        raise RuntimeError("Could not load the shared free-provider adapters")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def accepted_slugs() -> set[str]:
    result = set()
    for path in (ROOT / "daily-reports").glob("*.json"):
        try:
            report = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        status_text = str(report.get("result", "")) + " " + str(report.get("submission", ""))
        if report.get("platform") != "HackerRank" or not any(word in status_text.lower() for word in ("accept", "solved")):
            continue
        url = report.get("problem_url", "")
        if "/challenges/" in url:
            result.add(url.split("/challenges/", 1)[1].split("/", 1)[0])
    return result


def generate(runner, task: dict) -> tuple[dict, dict]:
    prompt = f"""Write a complete, standalone Python 3 program for this public practice exercise.
Task: {task['title']}
Source: {task['url']}
Task summary: {task['summary']}
Input/output example:
INPUT:
{task['sample_input']}
OUTPUT:
{task['sample_output']}
The program must read all input from stdin and write only the required output to stdout. Return JSON only with fields: code, approach, time_complexity, space_complexity. Do not use external packages, network access, files, or interactive prompts. Keep the solution efficient for the named challenge.
"""
    options = []
    for name, model, _key in runner._openrouter_candidates():
        options.append({"name": name + " (OpenRouter)", "model": model, "key_label": name.upper()})
    if os.getenv("GEMINI_API_KEY"):
        options.extend([{"name": "Google AI Studio", "model": runner.GEMINI_MODEL},
                        {"name": "Google AI Studio", "model": runner.GEMINI_FALLBACK_MODEL}])
    deepseek = os.getenv("DEEPSEEK_API_KEY", "")
    if deepseek and runner.deepseek_has_free_grant(deepseek):
        options.append({"name": "DeepSeek", "model": runner.DEEPSEEK_MODEL})
    if os.getenv("GROQ_API_KEY"):
        options.append({"name": "Groq", "model": runner.GROQ_MODEL})
    errors = []
    for option in options:
        try:
            system = "Return one JSON object with complete standalone Python source in code, plus approach, time_complexity, and space_complexity. Solve the named task; do not invent a different challenge."
            name = option["name"]
            if "OpenRouter" in name:
                key = os.environ[option["key_label"] + "_API_KEY"]
                payload = {"model": option["model"], "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}], "temperature": 0.2, "max_tokens": 8192}
                response = runner._post_json("https://openrouter.ai/api/v1/chat/completions", payload,
                    {"Authorization": f"Bearer {key}", "HTTP-Referer": "https://github.com/amalraj020-a11y/2am-office-work", "X-Title": "Hackarang AI"})
                raw = response["choices"][0]["message"]["content"]
            elif name == "Google AI Studio":
                key = os.environ["GEMINI_API_KEY"]
                url = f"https://generativelanguage.googleapis.com/v1beta/models/{option['model']}:generateContent"
                response = runner._post_json(url, {"systemInstruction": {"parts": [{"text": system}]},
                    "contents": [{"parts": [{"text": prompt}]}],
                    "generationConfig": {"responseMimeType": "application/json", "temperature": 0.2, "maxOutputTokens": 8192}}, {"x-goog-api-key": key})
                raw = "".join(part.get("text", "") for part in response["candidates"][0]["content"]["parts"])
            elif name == "Groq":
                key = os.environ["GROQ_API_KEY"]
                response = runner._post_json("https://api.groq.com/openai/v1/chat/completions",
                    {"model": option["model"], "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
                     "temperature": 0.2, "max_completion_tokens": 8192, "response_format": {"type": "json_object"}},
                    {"Authorization": f"Bearer {key}"})
                raw = response["choices"][0]["message"]["content"]
            elif name == "DeepSeek":
                key = os.environ["DEEPSEEK_API_KEY"]
                response = runner._post_json("https://api.deepseek.com/chat/completions",
                    {"model": option["model"], "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
                     "response_format": {"type": "json_object"}, "temperature": 0.2, "max_tokens": 8192},
                    {"Authorization": f"Bearer {key}"})
                raw = response["choices"][0]["message"]["content"]
            else:
                raise ValueError("Unsupported generator provider")
            candidate = runner.parse_json_object(raw)
            code = candidate.get("code")
            if not isinstance(code, str) or not code.strip() or len(code) > 20000:
                raise ValueError("model response must include bounded standalone Python source")
            if "```" in code:
                raise ValueError("source must be plain code without markdown fences")
            if not all(isinstance(candidate.get(k), str) and candidate[k].strip()
                       for k in ("approach", "time_complexity", "space_complexity")):
                raise ValueError("missing approach or complexity analysis")
            return candidate, {"name": option["name"], "model": option["model"]}
        except (runner.ProviderError, ValueError) as error:
            errors.append(f"{option['name']}: {error}")
    raise RuntimeError("No configured free generator returned a valid solution (" + "; ".join(errors) + ")")


def review(runner, task: dict, candidate: dict, tests: list[dict], generator: dict) -> tuple[dict, dict]:
    bundle = {
        "problem": {"title": task["title"], "statement": task["summary"], "language": "python"},
        "solution": candidate,
        "tests": tests,
    }
    prompt = runner._review_prompt(bundle)
    text, _usage, provider = runner.independent_review(
        os.getenv("GROQ_API_KEY", ""), os.getenv("GEMINI_API_KEY", ""), prompt,
        exclude_model=generator["model"],
    )
    result = runner.parse_json_object(text)
    issues = runner._test_output_audit_issues(bundle["problem"], tests, result)
    if result.get("verdict") != "approve" or result.get("issues") or issues:
        raise RuntimeError("Independent AI review did not approve the solution and test outputs")
    if not isinstance(result.get("independent_solution_code"), str) or not result["independent_solution_code"].strip():
        raise RuntimeError("Independent review did not provide a second implementation")
    return result, provider


def main() -> int:
    if len(sys.argv) != 2 or sys.argv[1] not in ("morning", "afternoon"):
        print("usage: prepare.py morning|afternoon", file=sys.stderr)
        return 2
    slot = sys.argv[1]
    now = dt.datetime.now(TZ)
    session_id = f"{now.date().isoformat()}-{slot}-hackerrank"
    if (ROOT / "daily-reports" / f"{session_id}.json").exists():
        print(f"Session already recorded: {session_id}")
        return 0

    try:
        catalog = json.loads(CATALOG.read_text(encoding="utf-8"))
        accepted = accepted_slugs()
        candidates = [item for item in catalog if item["slug"] not in accepted]
        if not candidates:
            raise RuntimeError("Curated HackerRank queue is empty; add new practice tasks before the next session")
        # Prefer the earliest not-yet-accepted task; each successful session advances the queue.
        task = candidates[0]
        candidate, generator = generate(load_runner(), task)
        tests = [{"name": "sample", "input": task["sample_input"], "expected": task["sample_output"]}]
        tests.extend({"name": f"edge-{i}", "input": item["input"], "expected": item["output"]}
                     for i, item in enumerate(task.get("extra_tests", []), start=1))
        runner = load_runner()
        review_result, reviewer = review(runner, task, candidate, tests, generator)
        bundle = {
            "session_id": session_id,
            "session": slot,
            "date": now.date().isoformat(),
            "timezone": "Asia/Kolkata",
            "problem": {"slug": task["slug"], "title": task["title"], "url": task["url"],
                        "summary": task["summary"], "language": "python"},
            "solution": candidate,
            "review": {"verdict": review_result["verdict"], "issues": review_result["issues"],
                       "independent_solution_code": review_result["independent_solution_code"],
                       "approach": review_result.get("independent_approach", ""), "provider": reviewer},
            "generator": generator,
            "tests": tests,
        }
        WORK.mkdir(parents=True, exist_ok=True)
        (WORK / "hackerrank-bundle.json").write_text(json.dumps(bundle, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"Prepared reviewed candidate for {task['title']} ({generator['name']}); awaiting sandbox and HackerRank acceptance.")
        return 0
    except (OSError, ValueError, KeyError, RuntimeError, json.JSONDecodeError) as error:
        print(f"HackerRank candidate preparation stopped safely: {type(error).__name__}: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

