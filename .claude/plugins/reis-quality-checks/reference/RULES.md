# DPS-CQ Rules R1–R6 — contractual logic

These six rules define the **state machine** of a REIS delivery audit. They're inherited from DPS-CQ V1.1 and remain in V4. Source: `dashboard/core/engine/project.ts` (TypeScript reference implementation, parked).

The toolkit currently implements **R1** and **R2** in `core/catalogue.py` (used by `qcheck coverage`). **R3–R6** are NOT yet implemented in Python — they're documented here so when we extend the toolkit to compute project-level state (gate go/no-go, phase progression), the contract is locked.

---

## R1 — Module filter for applicable checklists

> The active modules of a project (KYC / AML / TFS) determine which of the 28 checklists apply.

| Module | Applicable checklist refs |
|--------|---------------------------|
| **TOUS** (all projects) | `DPS01-INST-ALL-T`, `DPS02-INST-ALL-P`, `DPS12-REC-ALL-R` |
| **KYC** | `DPS03-DEF-KYC-F`, `DPS04-DEF-KYC-T`, `DPS05-CONST-KYC-C`, `DPS06-CONST-KYC-I`, `DPS07-REC-KYC-I`, `DPS08-REC-KYC-R`, `DPS09-FORM-KYC-F`, `DPS15-PREGL-KYC-S`, `DPS16-PREGL-KYC-C`, `FD01-KYC-Handover`, `FD02-KYC`, `FC01-KYC` |
| **AML** | `DPS10-DEF-AML-F`, `DPS11-CONST-AML-T`, `DPS17-PREGL-AML-S`, `DPS18-PREGL-AML-C`, `FD01-AML-Handover`, `FD02-AML`, `FC02-AML` |
| **TFS** | `DPS13-DEF-TFS-F`, `DPS14-CONST-TFS-T`, `DPS19-PREGL-TFS-C`, `FD01-TFS-Handover`, `FD02-TFS`, `FC03-TFS` |

A KYC-only project sees `TOUS + KYC` = **15 checklists** of the 28. KYC+AML = 22. KYC+AML+TFS = 28.

**Python implementation:** `core/catalogue.py::applicable_checklists(catalogue, modules)` — uses `moduleId` from `process-model.json` instead of a hardcoded MODULE_REFS map (equivalent result, less duplication).

---

## R2 — Always-required checklists

> `DPS01-INST-ALL-T` and `DPS02-INST-ALL-P` (infrastructure environments) are mandatory regardless of modules. The `DPC-CQ` checklist (CQ process self-assessment) is always required too.

**Python implementation:** `applicable_checklists(...)` includes them via the `always_required_refs` set, even if `TOUS` isn't enabled.

---

## R3 — Checklist status aggregation

> The status of a checklist is derived from the statuses of its criteria using a worst-of-N rule.

Resolution order (highest precedence wins):

```
BLOCAGE   if any bloquant criterion is BLOCAGE or KO
TBD       else if any criterion is TBD
RESERVE   else if any criterion is RESERVE
OK        else if all criteria are OK or NA
TBD       (fallback — empty checklist)
```

**Python implementation:** _Not yet implemented._ Sketch:

```python
def compute_checklist_status(criteria: list[dict]) -> str:
    if not criteria:
        return "TBD"
    if any(c.get("bloquant") and c.get("statut") in ("BLOCAGE", "KO") for c in criteria):
        return "BLOCAGE"
    if any(c.get("statut") == "TBD" for c in criteria):
        return "TBD"
    if any(c.get("statut") == "RESERVE" for c in criteria):
        return "RESERVE"
    if all(c.get("statut") in ("OK", "NA") for c in criteria):
        return "OK"
    return "TBD"
```

---

## R4 — Quality gate eligibility (Go/No-Go)

> A quality gate (one per phase, e.g. `QG-DEF`, `QG-BUILD`) goes to `GO` only when **all linked checklists are OK** *and* a human reviewer makes an explicit decision. Until then the gate is `TBD`.

Eligibility:
- **Eligible (GO allowed)** — every linked checklist is OK (no BLOCAGE, no TBD, no RESERVE).
- **Blocked** — at least one linked checklist is BLOCAGE → list the blocking criteria numbers.
- **Pending** — at least one linked checklist is TBD → list the pending checklists.

The decision itself is human-only (`GO`, `GO_RESERVE`, `NO_GO`, `TBD`). The toolkit/dashboard never auto-decides — it only computes eligibility.

**Python implementation:** _Not yet implemented._ Would map cleanly to `core/catalogue.py::compute_gate_eligibility(gate, checklists_with_status)`.

---

## R5 — Sequential phase progression

> Phases advance one at a time, in this order:

```
INST → DEF → BUILD → VAL → FORM → PREGL → GL → POST
```

> A project can leave its current phase only when that phase's quality gate has been decided `GO` or `GO_RESERVE`. `NO_GO` keeps the project in the current phase. `TBD` blocks progression with the message *"Gate <label> requires a Go/No-Go decision"*.

**Python implementation:** _Not yet implemented._ Would be `core/catalogue.py::can_advance_phase(current_phase, gates)` returning `(can_advance, next_phase, reason)`.

---

## R6 — OPT (optional) checklists may be marked NA with PM justification

> A checklist tagged `OPT` (optional / scope-dependent) may be set to `NA` (Not Applicable) by the project — but the PM (Project Manager) must record a justification. The `NA` status counts as OK for R3/R4 aggregation.

The catalogue carries an `applicable: boolean` field per checklist that the audit can override.

**Python implementation:** _Not yet implemented._ Would mean adding `not_applicable: { <ref>: <justification-string> }` to `project.yaml`, and `core/catalogue.py` would skip those refs from the eligibility check (with the audit trail).

---

## Where each rule fires today

| Rule | Implemented in toolkit? | Used by |
|------|:---:|---|
| R1 module filter | ✅ `core/catalogue.py::applicable_checklists` | `qcheck coverage` |
| R2 always-required refs | ✅ `core/catalogue.py` (`always_required_refs` set) | `qcheck coverage` |
| R3 checklist status | ❌ | (future) `qcheck status` rolling up tool runs |
| R4 gate eligibility | ❌ | (future) `qcheck gate <gate-id>` |
| R5 phase progression | ❌ | (future) `qcheck advance` |
| R6 OPT NA with justification | ❌ | (future) `project.yaml: not_applicable:` block |

The R3–R6 work is **per-project state aggregation** — the layer above per-tool runs. We don't need it to run individual checks ; we need it when the toolkit starts answering "is project X ready to enter phase Y?".

---

## Reference: gate ↔ checklist linkage

The `process-model.json` field `qualityGates[].linkedChecklists` declares which checklists a gate depends on. Use `python -c "import json; print([(g['id'], g['linkedChecklists']) for g in json.load(open('reference/process-model.json', encoding='utf-8'))['qualityGates']])"` to dump them.

## Reference: criterion status alphabet

`OK`, `KO`, `TBD`, `RESERVE`, `BLOCAGE`, `NA`. Tools' `runner_hook.run(ctx)` returns `OK`/`KO`/`NA`/`TBD`/`ERROR`. The `BLOCAGE` and `RESERVE` statuses are reviewer-set in the dashboard ; the toolkit doesn't emit them today.
