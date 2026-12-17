"""Placeholder for departments that are not built yet. They are disabled in config; if forced, they say so honestly."""
from .base import BaseDepartment, DeptContext, DeptResult


class Department(BaseDepartment):
    def run(self, ctx: DeptContext) -> DeptResult:
        return DeptResult("SKIPPED", f"{ctx.dept.name} is not implemented yet; no work was performed.",
                          {"implemented": False})
