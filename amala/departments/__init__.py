from __future__ import annotations

import importlib

from .base import BaseDepartment


def load_department(module: str) -> BaseDepartment:
    mod = importlib.import_module(f"amala.departments.{module}")
    return mod.Department()
