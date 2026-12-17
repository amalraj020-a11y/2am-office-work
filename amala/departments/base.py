from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

from ..config import Config, Department
from ..execlog import ExecLog
from ..providers import Chain
from ..state import State


class MissingIntegration(Exception):
    """A required secret / external authorization is absent. Job becomes BLOCKED with this message."""


@dataclass
class DeptResult:
    status: str                       # one of config.STATUSES
    summary: str
    details: dict = field(default_factory=dict)
    commits: list = field(default_factory=list)   # [{"account","paths","message"}]


@dataclass
class DeptContext:
    cfg: Config
    dept: Department
    state: State
    log: ExecLog
    chain: Chain
    now: dt.datetime
    slot_time: dt.datetime
    job_key: str
    repo: Path
    dry_run: bool = False
    extras: dict = field(default_factory=dict)


class BaseDepartment:
    def run(self, ctx: DeptContext) -> DeptResult:  # pragma: no cover - interface
        raise NotImplementedError
