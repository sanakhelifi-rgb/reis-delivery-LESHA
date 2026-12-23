# `kyc-spec-checker` (V1.1) — unified KYC SFD checker

One tool, one SFD, **one JSON verdict, one Excel workbook**. Physical merge
of two legacy tools (both still shipped and unchanged):

| Suite | Lineage | Checks | Where the results land |
|-------|---------|--------|------------------------|
| **Template conformity** | `kyc-sfd-xlsx-checker` v0.1.0 | C1–C12 × **32 entities** (17 historical + 15 V1.1 additions — QA Lot B), derived from `Config_Template_KYC_V*.xlsx` | The **Checklist** sheets of the output workbook (entity × criterion grid + Récap) |
| **LOV / risk-entity cohesion** | `kyc-lov-risk-checker` v0.3.0 | A0–A7 (catalogue + `R<n>-<Label>` internal coherence) + B1/C1a/C1b/C2/C3/D1–D3 (cross-check) | The **"LOV & Risk Entities"** sheet of the *same* workbook |

Rationale: since the annex was dissolved into the SFD (template V1.1), both
legacy tools read the *same single file* through the *same `kyc_sfd`
extractor* and cover two halves of the same DPS-CQ review
(`DPS03-DEF-KYC-F`). The V1.1 in the name tracks the SFD template generation
this checker targets; legacy V2.2 entity names are aliased internally.

## Phase and module

- **DPS-CQ phase:** DEF (Target Definition)
- **Module:** KYC

## Check-ID namespacing

The two historic suites both used ids `C2`/`C3`. In the merged verdict:

- template-suite ids are unchanged — `C1:FicheProjet` … `C12:Role`
  (same shape as the legacy reports);
- LOV-suite ids are prefixed — `LOV:A0` … `LOV:D3` (suffix `#k` when a
  check yields several findings).

A single final `VERDICT` entry carries the merged global verdict (worst of
the two suites; an ERROR in either suite forces at least `Bloquant`).

## Usage via `qcheck`

```bash
# Full — both suites, one workbook: Checklist + LOV findings sheet (default)
qcheck run --tool kyc-spec-checker --sfd ./client/sfd-kyc.xlsx

# One suite only
qcheck run --tool kyc-spec-checker --sfd ./client/sfd-kyc.xlsx --mode template
qcheck run --tool kyc-spec-checker --sfd ./client/sfd-kyc.xlsx --mode lov
qcheck run --tool kyc-spec-checker --sfd ./client/sfd-kyc.xlsx --mode lov-step1

# Explicit output path (always exactly one xlsx)
qcheck run --tool kyc-spec-checker \
  --sfd ./client/sfd-kyc.xlsx \
  --output ./out/spec_check_client_abc.xlsx

# Dry run — JSON verdict + console summary, NO Excel written
qcheck run --tool kyc-spec-checker --sfd ./client/sfd-kyc.xlsx --dry-run
```

`--output` always names the single workbook: the updated Checklist in
`full`/`template` modes, a standalone findings workbook in lov-only modes.

## Standalone CLI

```bash
python runner_hook.py --sfd ./SFD_KYC.xlsx
python runner_hook.py --sfd ./SFD_KYC.xlsx --mode template --dry-run
```

## How the tool gets its data

Identical to the legacy tools — one workbook, two extractor profiles:

| Source | Profile | Role |
|--------|---------|------|
| The **client SFD** (`--sfd`) | `kyc_sfd` | Auto-extracted by the engine into `ctx.args["sfd_data"]` (cached by sha256 under `extracted/kyc_sfd/`). Shape A (Entity column) and Shape B (sheet-name prefix) both supported. |
| The same SFD, second pass | `kyc_referentiels` | Parsed in-process by the LOV suite to harvest the LOV catalogue (`LQT_Lists` + optional `3.4 LOVs`). |
| The **shipped template** in `data/` | `kyc_config_template` | Contractual schema reference. Highest-version `Config_Template_KYC_V*.xlsx` auto-picked; `lib/template_schema.py:build_schema` derives the C2–C11 validation rules. |

### Template lifecycle

- The **V1.1 template is bundled** with the tool (`data/Config_Template_KYC_V1_1.xlsx`)
  — identical (same SHA256) to the contractual reference distributed by the QA team.
- `--template <path>` **overrides** the bundled one for a single run.
- To roll out a new template generation, drop
  `Config_Template_KYC_V<x>_<y>.xlsx` into `data/`: the highest version is
  **auto-discovered** (version-tuple sort, `_pick_latest_template`) and the
  schema (columns, required, types, formats, enums, ranges, keys, FK refs)
  is re-derived on the next run — no code change for routine template
  evolutions. Only project-policy constants (C3 cardinality, C8 regex
  patterns, module flags, FK overrides) may need a review.

## Checks performed

### Suite 1 — template conformity (per entity)

| ID | Severity | Source of expectation | Description |
|----|----------|----------------------|-------------|
| C1 | blocker | hardcoded (ENTITY_ORDER) | Entity sheet present |
| C2 | blocker | **template** | Column structure |
| C3 | major   | hardcoded CARDINALITY | Minimum cardinality (≥1 row) |
| C4 | blocker | **template** (Unique col) ∪ hardcoded KEYS | Primary-key uniqueness |
| C5 | blocker | **template** Required col | Unconditionally-mandatory fields |
| C6 | major   | **template** Required `"<Field> = <Value>"` | Conditionally-mandatory fields |
| C7 | major   | **template** Type col | Data types (integer, boolean) |
| C8 | minor   | **template** Format col + hardcoded FORMAT_PATTERNS | Formats (YYYY-MM-DD, HH:MM) |
| C9 | blocker | **template** Reference col + LQT_* lookups | Values within LOV / enumerations |
| C10 | major  | **template** Min_value/Max_value | Numeric ranges + interval coverage |
| C11 | blocker | **template** `LIST:<sheet>` refs ∪ hardcoded CROSS_ENTITY_REFS (override) | Inter-entity consistency (FK) |
| C12 | major  | FicheProjet booleans | Scope consistency (modules) |

### Suite 2 — LOV / risk-entity cohesion

| ID | Severity | Description |
|----|----------|-------------|
| LOV:A0 | blocker | Synthesised registry non-empty (≥1 declared LOV or R-sheet) |
| LOV:A1 | blocker | Every declared LOV has rows; every R-sheet has a registry entry |
| LOV:A2 | blocker | Columns conform to type (LOV: Code+Label; R-sheet: +Risk level) |
| LOV:A3 | major   | ≥ 1 data row per LOV / R-sheet |
| LOV:A4 | blocker | Codes unique per LOV / per R-sheet |
| LOV:A5 | blocker | Code + Label non-null; Risk level non-null on R-sheets |
| LOV:A6 | minor   | Risk level non-empty (format sanity) |
| LOV:A7 | major   | No orphan sheet not declared |
| LOV:B1  | blocker | R-sheet `Risk level` values exist in `3.1 RiskLevels.Code` |
| LOV:C1a | blocker | Every `3.2 RiskEntities` row has its reference-values column filled |
| LOV:C1b | blocker | Each RiskEntity row resolves to an R-sheet (matched by entity name) |
| LOV:C2  | major   | FormField LOV refs exist in the LOV catalogue or risk-entity registry |
| LOV:C3  | minor   | An R-sheet's linked entity (RiskEntity `API Key`) is declared |
| LOV:D1  | blocker | Risk-level codes used in R-sheets absent from `3.1 RiskLevels.Code` |
| LOV:D2  | major   | RiskEntity rows that don't resolve to any R-sheet |
| LOV:D3  | minor   | Declared LOVs not referenced by any FormField (orphan candidates) |

## Output — one of each

- `quality-checks/<project>/outputs/kyc-spec-checker/qcheck-report-…json`
  — ONE merged canonical verdict (template + `LOV:` checks + global `VERDICT`)
- `…/qcheck-report-kyc-spec-checker-<ts>.xlsx` — ONE workbook:
  Checklist grid (colour-coded) + Récap + "LOV & Risk Entities" findings
  sheet (+ the engine's 📋 Exécution audit sheet)
- `quality-checks/<project>/extracted/kyc_sfd/<sfd-stem>.yaml` +
  `extracted/kyc_config_template/<template>.yaml` — inspectable YAMLs

## Architecture (for whoever adapts this tool next)

```
runner_hook.py        orchestrator only: mode dispatch, LOV: prefixing,
                      verdict merge, single-workbook assembly, standalone CLI
lib/template_suite.py C1–C12 logic (ex kyc-sfd-xlsx-checker runner_hook)
lib/template_schema.py template-YAML → validation-rules derivation
lib/lov_suite.py      AnnexChecker (A0–A7) + adapter + findings-sheet writers
lib/sfd_crosscheck.py B1/C/D pure check logic
data/                 Config_Template_KYC_V*.xlsx + canonical Checklist
```

- Sibling modules are loaded **by file path under unique module names**
  (`_kyc_spec_checker_*`) — never `from lib import …` — so this tool can
  never accidentally pick up a legacy tool's `lib` package from
  `sys.modules` when several tools run in one qcheck session.
- The legacy tools (`kyc-sfd-xlsx-checker`, `kyc-lov-risk-checker`) are
  untouched. This tool carries its own copies of their logic and evolves
  independently; retiring the legacy pair is a separate, later decision.

## V1.1 ↔ V2.2 name translation (fixed in the first adaptation pass)

The verbatim merge inherited a family of false positives from the legacy
tools: parts of the check code looked entities up under V2.2 internal names
while the extractor emits V1.1 names. All fixed in this tool (legacy tools
unchanged):

- **alias `BusinessRule → RegleForçage`** (was `RegleMetier`, a name no
  check constant uses → `3.3 BusinessRules` was never checked and
  C1:RegleForçage false-flagged "sheet absent");
- **schema lookups aliased** (`_alias_schema_entities`) — template-derived
  rules now fire for renamed entities (RiskLevel→NiveauRisque, …) instead of
  silently falling back to hardcoded legacy constants;
- **LOV adapter accepts V1.1 keys** (`RiskLevel`, `RiskEntity`) and scans
  ALL `*FormField` entities (V1.1 emits `WFEERFormField`, `WFScanFormField`,
  … — not the V2.2 `WFFormField`);
- **canonical reference matching** — `R1-Country`, `LOV: X`, RSK codes,
  API keys, entity display names and catalogue label parts all resolve to
  the same registry entry (`_canon` + registry aliases);
- **C2 Shape-B aware** — the `Entity` column is a Shape-A format marker,
  required only when the sheet actually carries it;
- **C4 ScreeningList** uses the V1.1 composite key (Configuration List,
  Liste, Sous-liste) when the sheet has the V1.1 layout;
- **C9 resolves V1.1 `LIST:LQT[Liste=X]`** references to the extractor's
  `LQT_X` lookup keys;
- **C5/C6 on FicheProjet evaluate conditional Required** expressions
  (`Module = KYC`) — empty module-scope flags are now flagged;
- **module flags aligned with ProjectInfo V1.1** (QA Lot A): `ReportingConfig`
  is driven by `Report` (legacy `Reportings` still accepted) and
  `RecertificationConfig` by `Recertification periodique` OR
  `Recertification evenementielle` (legacy `Recertification` still accepted);
- **C11 foreign keys derived from the template** (QA Lot C): every
  `LIST:<sheet>` Reference in the template becomes an FK rule
  (`_schema_fk_rules` — target entity resolved via the template's own
  sheet↔entity map, target key = template Unique ▸ legacy KEYS ▸ first
  column); `CROSS_ENTITY_REFS` remains as override for FKs the template
  can't express (`None` literal, `Code Fiche KYC → KYCFormField`). LOV-domain
  targets (`LOV`, `LOV_List`, `RSK_List`) are excluded — they belong to the
  LOV suite. The canonical Checklist's C11 cells were activated for the six
  FK-bearing entities they wrongly suppressed (WF_EER, BalayageKYC,
  RecertificationConfig, InitiationConfig, ReportingConfig, SectionAccess);
- **declared-but-empty LOVs fail LOV:A3**; **inline enums** (`Accept /
  Reject`) surface as N/A informational findings instead of false KOs;
  **cascade-skipped checks** (LOV:C1b/C3/D2/D3) report an explicit N/A
  instead of disappearing from the verdict.

## Known limitations (open)

1. **C9 vs LOV:C2 dedup** — a typo in a LOV value can still fire both
   (different angles on the same data).
2. **C11 vs LOV:B1/D1/C1b** — C11 covers generic FK rules; the LOV suite
   re-checks the risk-level / risk-entity edges with finer messages.
3. **LOV / risk-entity name collision** — when a catalogue LOV and an RSK
   list share a name (e.g. `legal_form`), the risk-entity side wins in
   A3/A4 row counting, so an empty LOV of that name is masked.
4. ~~Checklist grid covers the 17 V2.2 entities only~~ — **resolved (QA
   Lots B+D)**: ENTITY_ORDER and the canonical Checklist grid now cover 32
   entities (everything in the V1.1 template except `LOV`/`LOV_List`/
   `RSK_List`, which belong to the LOV suite). Module flags, C3 cardinality
   minimums and the C12 FicheProjet module table cover the new entities;
   `RecertificationTrigger` is gated on event-driven recertification only;
   `Tag` and `ReportForm` are presence-optional (`OPTIONAL_ENTITIES` —
   dangling references stay C11's job); typographic apostrophes (`’`) in
   template column names are normalised to `'` when matching SFD headers.
5. **Structural N/A cells in the canonical Checklist** (e.g.
   C10:NiveauRisque) suppress those checks by authored design — review
   whether that layout is still right for V1.1. (The C11 row was already
   re-activated for the six FK-bearing entities as part of QA Lot C.)

## Practical notes

- **The canonical template and checklist under `data/`** are never modified —
  the checklist is copied to the output path before writing.
- **`--dry-run`** writes the JSON verdict but no Excel.
- **Forcing a re-extract**: pass `--re-extract` to invalidate the YAML cache.
- **If the output workbook is open in Excel** when the tool runs →
  permission error. Close the file.
