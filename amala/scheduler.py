"""IST slot calculation, catch-up of delayed runs and missed-run detection."""
from __future__ import annotations

import datetime as dt
from dataclasses import dataclass

from .config import Config, Department
from .state import State
from .timeutil import iso, slot_instant, to_ist


@dataclass(frozen=True)
class Slot:
    department: Department
    scheduled_at: dt.datetime  # aware, IST

    @property
    def job_key(self) -> str:
        return f"{self.department.id}:{self.scheduled_at.date().isoformat()}"


def slots_between(cfg: Config, start: dt.datetime, end: dt.datetime, enabled_only: bool = True) -> list[Slot]:
    """All scheduled slots with start < scheduled <= end (aware datetimes). Nothing before go_live is ever due or 'missed'."""
    go_live = dt.datetime.fromisoformat(cfg.scheduler["go_live"])
    start = max(start, go_live - dt.timedelta(seconds=1))
    first, last = to_ist(start).date() - dt.timedelta(days=1), to_ist(end).date()
    out, day = [], first
    while day <= last:
        for dept in cfg.departments.values():
            if enabled_only and not dept.enabled:
                continue
            when = slot_instant(day, dept.ist_time)
            if start < when <= end:
                out.append(Slot(dept, when))
        day += dt.timedelta(days=1)
    return sorted(out, key=lambda s: (s.scheduled_at, s.department.id))


def due_slots(cfg: Config, now: dt.datetime) -> list[Slot]:
    """Slots whose time has passed, inside the catch-up window (GitHub cron can be late)."""
    window = dt.timedelta(hours=cfg.scheduler["catchup_hours"])
    return slots_between(cfg, now - window, now)


def next_slots(cfg: Config, now: dt.datetime, count: int = 4) -> list[Slot]:
    return slots_between(cfg, now, now + dt.timedelta(hours=26))[:count]


def missed_slots(cfg: Config, state: State, now: dt.datetime, lookback_hours: int = 26) -> list[Slot]:
    """Enabled slots past the grace period with no job record at all."""
    grace = dt.timedelta(minutes=cfg.scheduler["missed_grace_minutes"])
    out = []
    for slot in slots_between(cfg, now - dt.timedelta(hours=lookback_hours), now - grace):
        if state.get(slot.job_key) is None:
            out.append(slot)
    return out
