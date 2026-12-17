"""Central execution log: JSONL file per day + SQLite events + stdout (always redacted)."""
from __future__ import annotations

import json
from pathlib import Path

from .redact import redact
from .state import State
from .timeutil import iso, now_utc


class ExecLog:
    def __init__(self, state: State, job_id: str | None = None, echo: bool = True):
        self.state, self.job_id, self.echo = state, job_id, echo
        self.dir = state.dir / "logs"
        self.dir.mkdir(parents=True, exist_ok=True)

    def bind(self, job_id: str | None) -> "ExecLog":
        return ExecLog(self.state, job_id, self.echo)

    def _emit(self, level: str, message: str, data=None) -> None:
        message = redact(message)
        safe = json.loads(redact(json.dumps(data, default=str))) if data is not None else None
        self.state.add_event(self.job_id, level, message, safe)
        record = {"ts": iso(now_utc()), "job": self.job_id, "level": level, "msg": message, "data": safe}
        day = record["ts"][:10]
        with (self.dir / f"{day}.jsonl").open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")
        if self.echo:
            print(f"[{record['ts']}] {level:<5} {self.job_id or '-'} {message}", flush=True)

    def info(self, message: str, data=None) -> None: self._emit("INFO", message, data)
    def warn(self, message: str, data=None) -> None: self._emit("WARN", message, data)
    def error(self, message: str, data=None) -> None: self._emit("ERROR", message, data)
