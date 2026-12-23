# `reference/` — read-only catalogue data

This directory holds **canonical reference data** that the toolkit consumes but never modifies.

| File | Role |
|------|------|
| `process-model.json` | The exhaustive DPS-CQ V4 catalogue: 8 phases, 4 modules, 20 steps, 28 checklists, 464 criteria, 8 quality gates. |
| `RULES.md` | The R1–R6 contractual business rules (module filter, always-required refs, checklist status aggregation, gate eligibility, phase progression, OPT NA). R1+R2 are implemented in `core/catalogue.py` ; R3–R6 are documented for future implementation. |

## `process-model.json`

The exhaustive DPS-CQ V4 catalogue — the contractual list of every quality check that should be performed on a REIS delivery, regardless of whether it's automated by a tool or done by hand.

**Numbers** (V4):

| | |
|---|--:|
| Phases (INST → POST) | 8 |
| Modules (KYC, AML, TFS, TOUS) | 4 |
| Quality gates (one per phase) | 8 |
| Checklists (DPS01–DPS19, FD01-{KYC,AML,TFS}, FD02-{KYC,AML,TFS}, FC01-KYC, FC02-AML, FC03-TFS) | 28 |
| **Total criteria** | **464** |
| ↳ blocker (must-pass) | 392 |
| ↳ non-blocker | 72 |

## How the toolkit uses it

- **`core/catalogue.py`** — loads this JSON (resolved via `loader.package_root()`, so it works in both editable and wheel installs), applies R1 (filter by project modules) and surfaces coverage stats.
- **`qcheck coverage`** — prints what fraction of the catalogue is automated by our 12 tools for the project discovered via `quality-checks/` (or `--modules KYC,AML` to bypass project lookup).
- **Per-tool `manifest.yaml`** — declares `covers: [<checklist-ref>...]` so we know which automation-tool maps to which catalogue checklist.

The 12 tools' `runner_hook.py` files **never** read this catalogue — they have their own internal check IDs in their `checks.yaml`. The catalogue link is purely metadata for reporting / coverage tracking.

## DO NOT modify

- This file is the contractual reference. It's updated only when the CQ team publishes a new DPS-CQ version (V4 → V4.1 → V5 …).
- A copy of this file also lives at `dashboard/reference/process-model.json` (the parked Node prototype's reference) — they should stay in sync. When V5 is published, replace both.

## Schema reminder

The JSON content is in French (the catalogue is the canonical DPS-CQ V4 reference, French is the source language). The keys below are English ; the **values** keep the original French wording from the contractual catalogue.

```jsonc
{
  "version": "4.0",
  "phases":   [{ "id": "DEF", "label": "Definition de la cible", ... }, ...],
  "modules":  [{ "id": "KYC", "label": "Know Your Customer" }, ...],
  "checklists": [
    {
      "id":         "...",
      "ref":        "DPS10-DEF-AML-F",
      "nom":        "Revue SFD AML (Cellule Qualité)",
      "phaseId":    "DEF",
      "moduleId":   "AML",
      "totalCriteres": 23,
      "criteria":   [{ "id": "...", "num": 1, "critere": "...", "criticite": "...", "bloquant": true, ... }, ...],
      ...
    },
    ...
  ],
  "qualityGates": [{ "id": "QG-DEF", "label": "Go Définition cible", ... }, ...]
}
```
