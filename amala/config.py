"""Configuration loading and validation. Secrets come only from the environment."""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = ROOT / "config" / "amala.json"
STATUSES = ("COMPLETED", "PARTIALLY_COMPLETED", "FAILED", "BLOCKED", "AWAITING_RESPONSE", "SKIPPED")


class ConfigError(ValueError):
    pass


@dataclass(frozen=True)
class Department:
    id: str
    name: str
    ist_time: str
    github_account: str
    enabled: bool
    module: str
    timeout_s: int = 900

    @property
    def hour(self) -> int:
        return int(self.ist_time.split(":")[0])


@dataclass(frozen=True)
class Config:
    raw: dict
    departments: dict[str, Department]
    accounts: dict[str, dict]
    scheduler: dict
    state_dir: Path
    repo_root: Path = ROOT

    def account_for(self, dept_id: str) -> dict:
        return self.accounts[self.departments[dept_id].github_account]


def load_config(path: Path | None = None, state_dir: str | os.PathLike | None = None) -> Config:
    path = path or CONFIG_PATH
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    if raw.get("timezone") != "Asia/Kolkata":
        raise ConfigError("timezone must be Asia/Kolkata")
    accounts = raw["github_accounts"]
    depts: dict[str, Department] = {}
    for item in raw["departments"]:
        dept = Department(**{k: item[k] for k in ("id", "name", "ist_time", "github_account", "enabled", "module")},
                          timeout_s=item.get("timeout_s", 900))
        if dept.github_account not in accounts:
            raise ConfigError(f"{dept.id}: unknown github account {dept.github_account}")
        if dept.id in depts:
            raise ConfigError(f"duplicate department {dept.id}")
        hh, mm = dept.ist_time.split(":")
        if not (0 <= int(hh) < 24 and 0 <= int(mm) < 60):
            raise ConfigError(f"{dept.id}: bad time {dept.ist_time}")
        depts[dept.id] = dept
    sd = state_dir or os.environ.get("AMALA_STATE_DIR") or (ROOT / ".amala-local")
    return Config(raw=raw, departments=depts, accounts=accounts, scheduler=raw["scheduler"], state_dir=Path(sd))
