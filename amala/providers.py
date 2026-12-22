"""AI provider chain with automatic fallback:
Gemini -> Groq -> DeepSeek -> OpenAI Codex -> Claude -> Ollama Qwen3.

* The same full message list (task context) is sent to every provider.
* Auth failures and exhausted quota are distinguished; both fall through, transient errors back off and retry.
* Providers marked paid-gated are skipped unless the gate env var is "1": no silent spending.
* A provider that hits auth/quota errors is circuit-broken in persistent state, so later runs don't hammer it.
* If every provider is unavailable the chain raises ProvidersExhausted and the job is paused (BLOCKED).
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Callable, Optional

from .redact import redact
from .state import State
from .timeutil import now_utc

Messages = list[dict]  # [{"role": "system"|"user"|"assistant", "content": str}]


class HttpError(Exception):
    def __init__(self, status: int, body: str = "", retry_after: int | None = None):
        super().__init__(f"HTTP {status}")
        self.status, self.body, self.retry_after = status, body, retry_after


class ProviderError(Exception):
    """kind: auth | quota | transient | unavailable | bad_response"""
    def __init__(self, kind: str, message: str, retry_after: int | None = None):
        super().__init__(message)
        self.kind, self.retry_after = kind, retry_after


class ProvidersExhausted(Exception):
    def __init__(self, attempts: list[dict]):
        self.attempts = attempts
        super().__init__("; ".join(f"{a['provider']}:{a['outcome']}" for a in attempts))


def urllib_transport(url: str, payload: dict, headers: dict, timeout: int = 60) -> dict:
    data = json.dumps(payload).encode("utf-8")
    # Several providers (Groq via Cloudflare) reject urllib's default User-Agent with HTTP 403.
    request = urllib.request.Request(url, data=data, method="POST", headers={
        "User-Agent": "Amala-MultiMax/1.0", "Accept": "application/json", **headers, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read(4_000_000).decode("utf-8"))
    except urllib.error.HTTPError as error:
        retry_after = error.headers.get("Retry-After", "") if error.headers else ""
        raise HttpError(error.code, error.read(2048).decode("utf-8", "replace"),
                        int(retry_after) if retry_after.isdigit() else None) from None
    except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as error:
        reason = getattr(error, "reason", error)
        if isinstance(error, TimeoutError) or isinstance(reason, TimeoutError) or "timed out" in str(reason):
            raise ProviderError("transient", "timeout") from None
        raise ProviderError("unavailable", f"network: {type(error).__name__}") from None
    except json.JSONDecodeError:
        raise ProviderError("bad_response", "response was not JSON") from None


_QUOTA_HINTS = re.compile(r"quota|rate.?limit|billing|insufficient|exhaust|credit|balance|resource_exhausted", re.I)


def classify(error: HttpError) -> ProviderError:
    body = error.body or ""
    if error.status in (402,) or (error.status == 429 and _QUOTA_HINTS.search(body)):
        return ProviderError("quota", f"quota/credit exhausted (HTTP {error.status})", error.retry_after)
    if error.status == 429:
        return ProviderError("transient", "rate limited (HTTP 429)", error.retry_after)
    if error.status in (401, 403):
        kind = "quota" if _QUOTA_HINTS.search(body) and error.status == 403 else "auth"
        return ProviderError(kind, f"HTTP {error.status} {kind}")
    if error.status in (404, 400) and re.search(r"model", body, re.I):
        return ProviderError("unavailable", f"model unavailable (HTTP {error.status})")
    if error.status >= 500:
        return ProviderError("transient", f"server error (HTTP {error.status})", error.retry_after)
    return ProviderError("bad_response", f"HTTP {error.status}: {body[:160]}")


@dataclass
class Provider:
    name: str
    api_key: Optional[str]
    model: str
    gate_env: Optional[str] = None
    requires_key: bool = True

    def gated(self) -> bool:
        return bool(self.gate_env) and os.environ.get(self.gate_env, "") != "1"

    def configured(self) -> bool:
        return bool(self.api_key) or not self.requires_key

    def call(self, messages: Messages, transport: Callable) -> str:
        n = self.name
        if n == "gemini":
            system = "\n".join(m["content"] for m in messages if m["role"] == "system")
            contents = [{"role": "model" if m["role"] == "assistant" else "user", "parts": [{"text": m["content"]}]}
                        for m in messages if m["role"] != "system"]
            payload = {"contents": contents, "generationConfig": {"temperature": 0.2, "maxOutputTokens": 8192}}
            if system:
                payload["systemInstruction"] = {"parts": [{"text": system}]}
            res = transport(f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent",
                            payload, {"x-goog-api-key": self.api_key})
            try:
                return "".join(p.get("text", "") for p in res["candidates"][0]["content"]["parts"])
            except (KeyError, IndexError, TypeError):
                raise ProviderError("bad_response", "gemini returned no text") from None
        if n in ("groq", "deepseek", "openai", "ollama"):
            urls = {"groq": "https://api.groq.com/openai/v1/chat/completions",
                    "deepseek": "https://api.deepseek.com/chat/completions",
                    "openai": "https://api.openai.com/v1/chat/completions",
                    "ollama": os.environ.get("OLLAMA_HOST", "http://localhost:11434").rstrip("/") + "/v1/chat/completions"}
            headers = {"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}
            res = transport(urls[n], {"model": self.model, "messages": messages, "temperature": 0.2, "max_tokens": 8192}, headers)
            try:
                return res["choices"][0]["message"]["content"]
            except (KeyError, IndexError, TypeError):
                raise ProviderError("bad_response", f"{n} returned no text") from None
        if n == "claude":
            system = "\n".join(m["content"] for m in messages if m["role"] == "system")
            msgs = [m for m in messages if m["role"] != "system"]
            payload = {"model": self.model, "max_tokens": 8192, "messages": msgs, "temperature": 0.2}
            if system:
                payload["system"] = system
            res = transport("https://api.anthropic.com/v1/messages", payload,
                            {"x-api-key": self.api_key, "anthropic-version": "2023-06-01"})
            try:
                return "".join(b.get("text", "") for b in res["content"])
            except (KeyError, TypeError):
                raise ProviderError("bad_response", "claude returned no text") from None
        raise ProviderError("unavailable", f"unknown provider {n}")


def build_providers(cfg_providers: list[dict], env: dict | None = None) -> list[Provider]:
    env = os.environ if env is None else env
    out = []
    for item in cfg_providers:
        key = None
        if item.get("env"):
            key = env.get(item["env"]) or (env.get(item["alt_env"]) if item.get("alt_env") else None)
        model = env.get(item["model_env"]) or item["model"]
        out.append(Provider(item["name"], key or None, model, item.get("gate_env"), requires_key=bool(item.get("env"))))
        fallback = env.get(item.get("fallback_model_env") or "") or item.get("fallback_model")
        if fallback and fallback != model:  # same provider, second model: shares the provider's circuit breaker
            out.append(Provider(item["name"], key or None, fallback, item.get("gate_env"), requires_key=bool(item.get("env"))))
    return out


def probe_all(providers: list[Provider], transport: Callable = urllib_transport) -> list[dict]:
    """One tiny request per configured provider. Reports key presence and outcome class, never secret values."""
    rows = []
    for p in providers:
        row = {"provider": p.name, "model": p.model, "key_present": bool(p.api_key) if p.requires_key else "n/a",
               "paid_gate": ("closed" if p.gated() else "open") if p.gate_env else "none"}
        if not p.configured():
            row["result"] = "NO_KEY"
        elif p.gated():
            row["result"] = "SKIPPED_PAID_GATE"
        else:
            try:
                text = p.call([{"role": "user", "content": "Reply with exactly: PROBE_OK"}], transport)
                row["result"] = "OK" if text and text.strip() else "EMPTY"
            except HttpError as http:
                err = classify(http)
                detail = ""
                try:
                    detail = json.loads(http.body).get("error", {}).get("message", "") if http.body.startswith("{") else ""
                except (ValueError, AttributeError):
                    pass
                row["result"] = f"HTTP_{http.status}_{err.kind.upper()}"
                row["detail"] = redact(detail.replace(p.api_key, "[REDACTED]") if p.api_key else detail)[:160]
            except ProviderError as err:
                row["result"] = f"{err.kind.upper()}"; row["detail"] = redact(err)[:120]
        rows.append(row)
    return rows


@dataclass
class Chain:
    providers: list[Provider]
    state: Optional[State] = None
    transport: Callable = urllib_transport
    sleep: Callable[[float], None] = time.sleep
    max_transient_retries: int = 2
    auth_block_hours: int = 12
    quota_block_hours: int = 6
    now: Callable[[], dt.datetime] = now_utc
    attempts: list = field(default_factory=list)  # every attempt with outcome (for the execution log)
    used: Optional[dict] = None                   # last successful provider/model

    def complete(self, messages: Messages) -> str:
        for provider in self.providers:
            if not provider.configured():
                self._note(provider, "skipped:no_credentials"); continue
            if provider.gated():
                self._note(provider, f"skipped:paid_gate({provider.gate_env}!=1)"); continue
            blocked = None
            if self.state:  # provider-wide (auth/quota) or model-specific (repeated timeouts) breaker
                blocked = self.state.provider_blocked(provider.name, self.now()) or self.state.provider_blocked(f"{provider.name}:{provider.model}", self.now())
            if blocked:
                self._note(provider, f"skipped:circuit_open({blocked['kind']} until {blocked['blocked_until']})"); continue
            result = self._try(provider, messages)
            if result is not None:
                self.used = {"provider": provider.name, "model": provider.model}
                return result
        raise ProvidersExhausted(list(self.attempts))

    def _try(self, provider: Provider, messages: Messages) -> Optional[str]:
        for attempt in range(self.max_transient_retries + 1):
            try:
                text = provider.call(messages, self.transport)
                if not text or not text.strip():
                    # Reasoning models (e.g. Groq gpt-oss) sometimes return empty content once;
                    # retry it like a transient error before moving on to the next provider.
                    raise ProviderError("transient", "empty response")
                self._note(provider, "ok", attempt=attempt + 1)
                return text
            except HttpError as http:
                error = classify(http)
            except ProviderError as perr:
                error = perr
            limit = 1 if str(error) == "timeout" else self.max_transient_retries  # a hung provider is retried once only
            if str(error) == "empty response":
                limit = 1  # one retry for empty output, then fall through to the next provider
            if error.kind == "transient" and attempt < limit:
                wait = min(error.retry_after or (2 ** attempt) * 2, 30)
                self._note(provider, f"retry:{error.kind}:{redact(error)}", attempt=attempt + 1, wait=wait)
                self.sleep(wait); continue
            self._note(provider, f"failed:{error.kind}:{redact(error)}", attempt=attempt + 1)
            self._trip(provider, error)
            return None
        return None

    def _trip(self, provider: Provider, error: ProviderError) -> None:
        if not self.state:
            return
        if error.kind == "transient" and str(error) == "timeout":  # model keeps hanging: bench just that model for 1h
            self.state.block_provider(f"{provider.name}:{provider.model}", self.now() + dt.timedelta(hours=1), "timeout", "model timed out twice")
            return
        hours = {"auth": self.auth_block_hours, "quota": self.quota_block_hours}.get(error.kind)
        if hours:
            self.state.block_provider(provider.name, self.now() + dt.timedelta(hours=hours), error.kind, redact(error))

    def _note(self, provider: Provider, outcome: str, **extra) -> None:
        self.attempts.append({"provider": provider.name, "model": provider.model, "outcome": outcome, **extra})
