# `aml-spec-checker` — AML SFD conformity

Verifies an AML SFD Config Excel file at two control levels:

- **Template conformity (C1–C6)** — required sheets present, column structure, mandatory fields, LOV-conformant values, cross-references, data types.
- **Business quality DPS10-DEF-AML-F (CQ1–CQ6)** — project sheet completeness, segmentation, indicators, thresholds, workflow, role permissions.

Outputs (under the consumer's `quality-checks/outputs/aml-spec-checker/`):
- `run_<ts>.json` — canonical verdict (12 check entries C1–C6 + CQ1–CQ6)
- `report_<ts>.html` — HTML view rendered by `qcheck report`
- A detailed Excel report `Rapport_Conformite_AML_<sfd-stem>.xlsx` with a Summary sheet + one detail sheet per criterion

## Phase and module

- **DPS-CQ phase:** DEF (Target Definition)
- **Module:** AML

## How the tool gets its data

Provide a single `.xlsx` via `--sfd`. The runner auto-extracts it through the `aml_sfd` extractor profile and caches the YAML under `quality-checks/extracted/aml_sfd/`. The tool consumes `ctx.args["sfd_data"]` directly (the parsed dict) — no second xlsx read. A fallback path through `read_sfd()` (the tool's legacy openpyxl reader) is kept if extraction was skipped or failed.

The V1.2 spec template (`Config_Template_AML_V1.2.xlsx`) is bundled at `tools/aml-spec-checker/data/` and is loaded at module-import time — the column lists, required fields, LOV enums, cross-references, and types the checker enforces are *derived from it*, not hand-coded. Sheet identification is by **substring match on normalized sheet names** (see `core/extractors/aml_sfd.py:ENTITY_PROFILE`). Seventeen logical entities are recognised: `FicheProjet`, `Segments`, `SegmentCriteres`, `Indicateurs`, `SeuilsIndicateurs`, `WF_AML`, `WF_FORMS`, `Mail_Templates`, `Queues`, `QueueRules`, `CaseConfigurations`, `CaseTaskAccessModes`, `Reportings`, `ReportFields`, `Stock`, `Roles`, `Sections_Access` — the names map to the V1.1 sheet titles (`1.1 ProjectInfo`, `5.4 Queues`, `8.1 Roles`, …) via `LEGACY_ENTITY_ALIAS` so the check functions can keep their legacy French names.

A reusable sample SFD ships at `agent-handoff/scripts/generate_sample_aml_sfd.py` — regenerate with `python agent-handoff/scripts/generate_sample_aml_sfd.py` to get a 12-sheet `AML_SFD_SAMPLE.xlsx` that scores **12/12 OK** on this tool.

## Usage via `qcheck`

```bash
# Full mode (C1–C6 + CQ1–CQ6) — default
qcheck run --tool aml-spec-checker --sfd ./client/sfd-aml.xlsx

# Template conformity only
qcheck run --tool aml-spec-checker --sfd ./client/sfd-aml.xlsx --mode dry

# Business quality only
qcheck run --tool aml-spec-checker --sfd ./client/sfd-aml.xlsx --mode quality

# Render HTML report from the latest run
qcheck report --tool aml-spec-checker
```

If `--sfd` is omitted, `qcheck run` reads `manifest.yaml` and prompts interactively (default folder hint: `quality-checks/inputs/aml-spec-checker/`). The output Excel path is auto-generated under `quality-checks/outputs/aml-spec-checker/`; pass `--output <path>` only if you want a custom location.

## Arguments

| Arg | Required | Description |
|-----|----------|-------------|
| `--sfd <path>` | ✅ | AML SFD Excel file to check (`.xlsx`). |
| `--output <path>` | ❌ | Excel report path. Default: `quality-checks/outputs/aml-spec-checker/Rapport_Conformite_AML_<sfd-stem>.xlsx`. |
| `--mode full\|dry\|quality` | ❌ | `full` = C1–C6 + CQ1–CQ6 (default); `dry` = template only; `quality` = quality only. |

## Checks performed

| ID  | Severity | Description |
|-----|----------|-------------|
| C1  | blocker  | Required sheets present |
| C2  | blocker  | Column structure (missing=blocker, casing=minor) |
| C3  | blocker  | Mandatory fields filled per row (incl. template-declared conditional rules: e.g. `Type projet=GR ⇒ Nombre d'entités`, `Cumul=true ⇒ Type de Cumul`) |
| C4  | blocker  | Values conformant to LOV (LQT bucket refs, inline `a;b;c`, and single-value literals like `Module=AML`) |
| C5  | blocker  | Cross-reference consistency (17 FK relations derived from the template) |
| C6  | major    | Data types and formats (bool, int, date, ISO-8601 duration) |
| C7  | blocker  | Feature-flag / Mode ↔ sheet coherence (Workflow AML=TRUE ⇒ 5.1 + 5.2 present; Mode=Queues ⇒ 5.4–5.7 present; …) |
| CQ1 | minor    | FicheProjet: Client, numeric Version, Date |
| CQ2 | major    | Segmentation: rule per segment, default identified |
| CQ3 | major    | Indicators: label, frequency, score, period |
| CQ4 | major    | Thresholds: coverage, exactly 1 default per Code Seuil, no duplicates |
| CQ5 | major    | Workflow: steps, HUMAINE roles, forms, Ordre uniqueness + contiguity from 1, SpEL parentheses |
| CQ6 | major    | Habilitations: ≥1 role, access matrix, Workflow-section role coverage |
| CQ7 | blocker  | Primary-key uniqueness per entity (top-level entities only — composite-key entities are covered by CQ4) |
| CQ8 | major    | Mail_Templates: every `${...}` placeholder names a variable (empty `${}` or unclosed `${` → KO). Expression syntax is **not** checked at spec stage — `${x!""}`, `${client.nom}`, `${montant?string("0.00")}` are all accepted. |

## Template V1.2 changes (2026-07)

Delivered by the Quality Director after team feedback; the checker derives its rules from the bundled template, so these apply automatically:

- **5.2 WF_AML_Forms**: key column renamed `Code KYC FORM` → `Code AML FORM` (the tool still reads V1.1-era SFDs using the old name as fallback in CQ coverage checks).
- **5.7 CaseTaskAccessModes**: new `Code Formulaire` field — conditionally required (`Task Name = FORM_SUBMISSION;FORM_SUBMISSION_DS`, value-list syntax new in V1.2) and cross-referenced with the explicit-column form `LIST:5.2 WF_AML_Forms[Code AML FORM]` (also new in V1.2).
- **7.1 Stock**: 4 new required fields (`Profondeur historique transactions/operations/contrats`, `Alertes stock`).
- **5.1 WF_AML**: `Délai` type relaxed to string; `Notification` now references `5.3 Mail_Templates` (relationship inverted — the old Mail_Templates→WF_AML back-reference is gone).
- **5.4 Queues**: `Type` choices now `TM;Manual;Post-batch;DS` (DS added); `Role` is single-valued.

## Expected sheets in the SFD (V1.2)

| Sheet | Required? |
|-------|-----------|
| `1.1 ProjectInfo` | Yes |
| `2.1 Segments` | Yes |
| `2.2 SegmentCriteria` | Yes |
| `3.1 Indicators` | Yes |
| `4.1 Thresholds` | Yes |
| `8.1 Roles` | Yes |
| `5.1 WF_AML` | Conditional — gated by C7 (`Workflow AML` flag / `Mode=Workflow` or `Hybride`) |
| `5.2 AML_Forms` (ex-`5.2 WF_AML_Forms`) | Conditional — gated by C7. Both sheet names are accepted. |
| `5.3 Mail_Templates` | Conditional |
| `5.4 Queues` | Conditional — gated by C7 (`Mode=Queues` or `Hybride`) |
| `5.5 QueueRules` | Conditional — gated by C7 |
| `5.6 CaseConfigurations` | Conditional — gated by C7 |
| `5.7 CaseTaskAccessModes` | Conditional — gated by C7 |
| `6.1 Reports` | Conditional — gated by C7 (`Reportings` flag) |
| `6.2 Report_Fields` | Conditional — gated by C7 |
| `7.1 Stock` | Conditional — gated by C7 (`Balayage AML` flag); vertical Paramètre/Valeur layout |
| `8.2 SectionsAccess` | Conditional |

## SFD template to hand to the projects, and the reference test file

The config template in `data/` is a *schema declaration* (Entity / Field /
Type / Required / Reference rows) — it is not fillable. Two generated
artefacts sit at the repo root for that:

| File | What it is | Use |
|------|-----------|-----|
| `SFD-AML-TEMPLATE-V1.5.xlsx` | Blank fillable SFD template — 17 sheets, 146 columns, generated from the bundled config template | **The template projects fill in.** Headers are exactly the declared column names, required headers are dark blue, each header carries a note (type, bounds, allowed values, references) and closed lists have dropdowns. |
| `AML_SFD_DEMO_CONFORME.xlsx` | Complete demo SFD (fictional DEMO BANK) filled on that template | **The reference test file.** Scores **15/15 OK — verdict OK**. Any KO on it is a regression, not a spec anomaly. |

Regenerate both after **any** change to the bundled config template — that is
what keeps "conform to the template" and "passes the checker" the same
statement:

```bash
py scripts/generate_aml_sfd_template.py          # → SFD-AML-TEMPLATE-V1.5.xlsx
py scripts/generate_aml_sfd_demo.py              # → AML_SFD_DEMO_CONFORME.xlsx
py tools/aml-spec-checker/runner_hook.py --sfd ../AML_SFD_DEMO_CONFORME.xlsx --output /tmp/check.xlsx
```

Both generators read the schema through the same
`core.extractors.aml_config_template` + `lib/template_schema.build_schema`
path the checker uses at import time, so a template column can never drift
from a checked column. The demo dataset is written **by column name**, so it
survives column reordering and new template columns.

The demo file doubles as a sensitivity harness: blanking a required cell,
putting an off-LOV value, breaking a cross-reference, mistyping a numeric
field, duplicating a primary key or emptying a conditionally-required field
each raise the expected criterion (verified: C3, C4, C5, C6, CQ3, CQ7).

## Reading the verdict

Each entry in the JSON / HTML has the shape:

```json
{
  "id":          "C3",
  "status":      "KO",
  "label":       "Mandatory fields filled",
  "expected":    "OK",
  "actual":      "KO",
  "ecart":       "12 anomaly(ies) — see sheet C3 in the Excel report",
  "criticality": "blocker"
}
```

For per-anomaly detail (row numbers, found values), open the corresponding sheet in the Excel report.

## Practical notes

- If the target Excel report is already open in Excel, the script fails with a permission error. Close the file before re-running.
- In `--mode dry`, workflow / mail / reporting sheets aren't tested.
- `data/Config_Template_AML_V1.2.xlsx` is the **spec source** — every check rule is derived from it at import time. To change a rule (add a LOV value, mark a field as required, declare a new cross-reference), edit the template, not the Python. `lib/template_schema.py` and `lib/` in general are internal helpers — manual edits there are reserved for engineering work.
- Force re-extraction (e.g. after a manifest edit): pass `--re-extract`.
