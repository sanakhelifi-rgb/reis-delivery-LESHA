"""core.catalogue — loads `reference/process-model.json` and computes the
automation coverage for a given project.

The catalogue is the contractual DPS-CQ V4 list of every quality criterion
(28 checklists, 464 criteria, 8 quality gates). The toolkit's 12 tools
automate parts of it ; the rest is manual. This module exposes:

    load_catalogue()          → dict (raw JSON)
    applicable_checklists()   → list of checklists matching a project's modules (R1)
    coverage_for_project()    → dict with per-checklist automation coverage

Read-only — never modifies the catalogue.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from .loader import package_root


# ── helpers ────────────────────────────────────────────────────────────────

def catalogue_path() -> Path:
    return package_root() / "reference" / "process-model.json"


def load_catalogue() -> dict[str, Any]:
    """Load process-model.json. Raises FileNotFoundError if absent."""
    p = catalogue_path()
    if not p.exists():
        raise FileNotFoundError(
            f"Catalogue missing at {p}. "
            f"Restore from dashboard/reference/process-model.json."
        )
    return json.loads(p.read_text(encoding="utf-8"))


def applicable_checklists(catalogue: dict, modules: list[str]) -> list[dict]:
    """Apply DPS-CQ rule R1 — keep only checklists whose module matches the
    project's enabled modules (always include `TOUS`, `ALL`, and the
    always-required refs DPS01/DPS02/DPC-CQ).

    `modules` examples: ['KYC'], ['KYC', 'AML'], ['KYC', 'AML', 'TFS'].
    """
    enabled = {m.upper() for m in modules}
    enabled.update({"TOUS", "ALL"})
    always_required_refs = {"DPS01-INST-ALL-T", "DPS02-INST-ALL-P", "DPC-CQ"}

    out: list[dict] = []
    for cl in catalogue.get("checklists", []):
        mod = (cl.get("moduleId") or cl.get("module") or "").upper()
        ref = cl.get("ref", "")
        if mod in enabled or ref in always_required_refs:
            out.append(cl)
    return out


# ── per-tool covers metadata ───────────────────────────────────────────────

@dataclass
class ToolCoverage:
    tool_id: str
    tool_phase: str
    tool_modules: list[str]
    covers_refs: list[str] = field(default_factory=list)
    n_checks_in_yaml: int = 0  # rough indicator of how many criteria the tool actually verifies


def discover_tools() -> list[ToolCoverage]:
    """Walk `tools/*/manifest.yaml` and read each tool's `covers:` list."""
    out: list[ToolCoverage] = []
    tools_dir = package_root() / "tools"
    for tool_dir in sorted(tools_dir.iterdir()):
        if not tool_dir.is_dir() or tool_dir.name.startswith("_"):
            continue
        manifest = tool_dir / "manifest.yaml"
        if not manifest.exists():
            continue
        try:
            m = yaml.safe_load(manifest.read_text(encoding="utf-8")) or {}
        except yaml.YAMLError:
            continue
        checks_path = tool_dir / "checks.yaml"
        n_checks = 0
        if checks_path.exists():
            try:
                ch = yaml.safe_load(checks_path.read_text(encoding="utf-8")) or {}
                n_checks = len(ch.get("checks", []) or [])
            except yaml.YAMLError:
                pass
        out.append(ToolCoverage(
            tool_id=m.get("id", tool_dir.name),
            tool_phase=m.get("phase", ""),
            tool_modules=m.get("modules", []) or [],
            covers_refs=list(m.get("covers", []) or []),
            n_checks_in_yaml=n_checks,
        ))
    return out


# ── coverage computation ───────────────────────────────────────────────────

@dataclass
class ChecklistCoverage:
    ref: str
    nom: str
    phase: str
    module: str
    total_criteria: int
    bloquant_criteria: int
    automating_tools: list[str] = field(default_factory=list)

    @property
    def is_automated(self) -> bool:
        return bool(self.automating_tools)


@dataclass
class ProjectCoverage:
    project: str
    modules: list[str]
    checklists: list[ChecklistCoverage]

    @property
    def total_criteria(self) -> int:
        return sum(c.total_criteria for c in self.checklists)

    @property
    def bloquant_criteria(self) -> int:
        return sum(c.bloquant_criteria for c in self.checklists)

    @property
    def automated_checklists(self) -> int:
        return sum(1 for c in self.checklists if c.is_automated)

    @property
    def automated_criteria_estimate(self) -> int:
        """Rough estimate: for each automated checklist, count its criteria.
        This is an UPPER BOUND — the tool covers parts of the checklist, not
        necessarily all of it. The honest count requires per-criterion mapping.
        """
        return sum(c.total_criteria for c in self.checklists if c.is_automated)


def coverage_for_project(modules: list[str], project_name: str = "") -> ProjectCoverage:
    """Compute per-checklist automation coverage for a project's modules."""
    catalogue = load_catalogue()
    tools = discover_tools()

    # Build inverted index: catalogue ref → list of tool ids that cover it
    ref_to_tools: dict[str, list[str]] = {}
    for t in tools:
        for ref in t.covers_refs:
            ref_to_tools.setdefault(ref, []).append(t.tool_id)

    out_checklists: list[ChecklistCoverage] = []
    for cl in applicable_checklists(catalogue, modules):
        criteria = cl.get("criteria", []) or []
        bloquant = sum(1 for c in criteria if c.get("bloquant"))
        out_checklists.append(ChecklistCoverage(
            ref=cl.get("ref", ""),
            nom=cl.get("nom", ""),
            phase=cl.get("phaseId", ""),
            module=cl.get("moduleId", ""),
            total_criteria=len(criteria),
            bloquant_criteria=bloquant,
            automating_tools=ref_to_tools.get(cl.get("ref", ""), []),
        ))

    return ProjectCoverage(
        project=project_name,
        modules=list(modules),
        checklists=out_checklists,
    )
