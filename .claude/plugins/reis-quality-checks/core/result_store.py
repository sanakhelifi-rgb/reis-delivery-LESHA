"""core.result_store — writes versioned per-run JSON under quality-checks/outputs/<tool_id>/.

Schema (from the user spec):
    {
      "project": str,
      "tool":    str,
      "phase":   str,
      "run_at":  ISO-8601,
      "score":   "OK/(OK+KO)" excluding NA,
      "checks":  [{id, status, expected, actual, ecart?, ...meta}]
    }
"""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

from .loader import ProjectContext


def write(verdict: dict, ctx: ProjectContext) -> Path:
    """Persist a verdict; return the JSON file path.

    Filename convention (per 2026-06-01 director decision):
        qcheck-report-<tool-id>-<YYYY-MM-DD_HHhMMmSS>.json

    Second-precision timestamp avoids the same-minute collision that used
    to silently overwrite previous runs and broke the dashboard's
    BEFORE/AFTER diff. The dashboard + `qcheck report` accept BOTH the
    new prefix AND the legacy `run_*.json` so historical files keep
    appearing in the run-history view without a migration step.
    """
    tool_id = verdict.get("tool", "unknown")
    out_dir = ctx.outputs_dir_for(tool_id)
    ts = datetime.now().strftime("%Y-%m-%d_%Hh%Mm%S")
    path = out_dir / f"qcheck-report-{tool_id}-{ts}.json"

    checks = verdict.get("checks", [])
    counts = _count(checks)
    total_scored = counts["OK"] + counts["KO"]
    score = f"{counts['OK']}/{total_scored}" if total_scored else "0/0"

    payload = {
        "project": ctx.project,
        "tool":    verdict.get("tool", "unknown"),
        "phase":   verdict.get("phase", "UNKNOWN"),
        "run_at":  datetime.now().isoformat(timespec="seconds"),
        "score":   score,
        "checks":  checks,
    }
    path.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False, default=str),
        encoding="utf-8",
    )
    return path


def _count(checks: list[dict]) -> dict[str, int]:
    counts = {"OK": 0, "KO": 0, "NA": 0, "TBD": 0, "ERROR": 0}
    for c in checks:
        s = c.get("status", "ERROR")
        counts[s] = counts.get(s, 0) + 1
    return counts
