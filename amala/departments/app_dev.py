"""11:00 IST MultiMax application development (GitHub account: amalraj020-a11y).

Takes the next unbuilt idea from the 3 AM research reports, builds a small browser-only prototype, tests it (policy, node syntax, load smoke), publishes it to
docs/apps/<slug>/ (GitHub Pages) and records it in docs/apps/index.json. One app per run; nothing is published unless every check passes.
"""
from __future__ import annotations

import json
import tempfile
from pathlib import Path

from ..devs import appbuild
from ..timeutil import to_ist
from .base import BaseDepartment, DeptContext, DeptResult

CONFIG_DIR = "docs/apps"


class Department(BaseDepartment):
    def run(self, ctx: DeptContext) -> DeptResult:
        out_root = ctx.repo / CONFIG_DIR
        index_path = out_root / "index.json"
        index = json.loads(index_path.read_text()) if index_path.exists() else {"apps": []}
        built = {a["idea_key"] for a in index["apps"]}
        idea = appbuild.pick_idea(ctx.repo / "research", built)
        if not idea:
            return DeptResult("PARTIALLY_COMPLETED", "No unbuilt research idea available yet (the 3 AM research department has not produced new ideas).", {"apps_built": 0, "backlog": 0})
        target = Path(tempfile.mkdtemp(prefix="amala-app-")) if ctx.dry_run else out_root
        res = appbuild.build(idea, ctx.chain, target)
        if res.get("failed"):
            ctx.log.warn(f"app build failed checks: {res['failed']}")
            return DeptResult("FAILED", f"Prototype did not pass its checks ({', '.join(res['failed'])}); nothing published.", {"apps_built": 0, "failed_checks": res["failed"]})
        if ctx.dry_run:
            return DeptResult("COMPLETED", f"[dry-run] built and tested '{res['name']}', not published.", {"apps_built": 1})
        index["apps"].append({"slug": res["slug"], "name": res["name"], "tagline": res["tagline"], "idea_key": appbuild.idea_key(idea), "idea_title": idea["title"],
                              "built_on": to_ist(ctx.slot_time).date().isoformat(), "tests": {k: v for k, v in res["tests"].items() if k != "passed"}})
        index_path.parent.mkdir(parents=True, exist_ok=True)
        index_path.write_text(json.dumps(index, indent=1), encoding="utf-8")
        paths = [f"{CONFIG_DIR}/{res['slug']}/index.html", f"{CONFIG_DIR}/index.json"]
        return DeptResult("COMPLETED", f"Built and tested app '{res['name']}' from a verified research idea; published to docs/apps/{res['slug']}/ after commit.",
                          {"apps_built": 1, "total_apps": len(index["apps"]), "slug": res["slug"]},
                          commits=[{"account": ctx.cfg.departments[ctx.dept.id].github_account, "paths": paths, "message": f"app_dev: {res['name']} prototype ({to_ist(ctx.slot_time).date().isoformat()})"}])
