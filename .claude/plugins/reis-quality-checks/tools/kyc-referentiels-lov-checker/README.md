# `kyc-referentiels-lov-checker` — LOV in DB vs SFD LOV catalogue

Audit of the List Of Values configured in the Reis KYC database (generic `lov` table + its tags via `lov_tags` / `lov_in_tag`, plus dedicated tables like `agency`, `client_segment`) against the project's KYC SFD — specifically the V1.1 `LQT_Lists` sheet (with optional `3.4 LOVs` client declarations) carried inside the SFD workbook.

Pipeline 100% driven by the SFD's LOV catalogue — no LOV is hardcoded. Scope depends on what's declared in the catalogue.

## Phase and module

- **DPS-CQ phase:** BUILD (Target Construction)
- **Module:** KYC

## Input format (Phase C migration)

The tool consumes a single KYC SFD xlsx via the `kyc_referentiels` extractor profile. The legacy two-file workflow (separate `*_Referentiels_KYC_V*.xlsx` file with a SOMMAIRE sheet) is gone, and so is the V2.2 `LOV_Catalogue` + `LOV_Values` pair — the V1.1 `LQT_Lists` sheet (grouped by a `Liste` column) does the same job.

Minimum SFD content the profile needs:

| Sheet | Columns (required) | Columns (optional) |
|-------|--------------------|--------------------|
| `LQT_Lists` | `Liste`, `Code`, `Libellé` | — |
| `3.4 LOVs` (client-declared) | `Code`, `Libellé` | `Type Valeurs`, `Description` |

Column names are fuzzy-matched (accents/case tolerated). Each `Liste` value in `LQT_Lists` becomes one `DiscoveredLOV`; rows are grouped by `Liste`. A declared LOV with zero rows surfaces as an anomaly (informational, not blocking).

## Scope

| Covered | Out of scope |
|---------|--------------|
| `LQT_Lists` (+ optional `3.4 LOVs`) from the SFD | Risk entities (`risk_entity`/`risk_value` → `kyc-risk-entity-config-checker`) |
| LOV → `lov` tag or dedicated table matching | LOV / risk-entity cohesion inside the SFD (→ `kyc-lov-risk-checker`, `kyc-sfd-xlsx-checker`) |
| Completeness, labels, integrity, activation | Database fixes (strict read-only) |

## Typical workflow

1. **`db` mode** — produce a JSON snapshot via 4 MCP `delivery-db` queries (lov, lov_tags, lov_in_tag, information_schema.columns) + 1 query per resolved dedicated table (R3/R4). Or set DB coords in `quality-checks/project.yaml` and let the tool auto-derive `db_url` from `ctx.db`.
2. **`csv` mode** — provide the 3 generic CSVs directly (+ N dedicated CSVs via `--extra-table-csv name=path`).
3. Run the checker — it discovers LOVs from the catalogue, resolves each source, applies the 9 criteria.

## Resolution strategies (R1 → R5)

| Code | Strategy | Trigger |
|------|----------|---------|
| R1_OVERRIDE | User JSON override | `--mapping-json` |
| R2_LOV_TAG | Fuzzy Jaccard `Liste` ↔ `lov_tags.name` | threshold ≥ 0.5 |
| R3_TABLE | Fuzzy Jaccard `Liste` ↔ PostgreSQL tables | threshold ≥ 0.5 |
| R4_HINT | Catalogue `data/lov_source_hints.json` | alias match |
| R5_NONE | Unresolved | returns top-3 candidates |

`Liste` values (e.g. `Civility`, `LegalForm`) tend to match `lov_tags.name` directly, so R2 produces score-1.0 resolutions most of the time.

## Checks performed (per resolved LOV)

| ID | Severity | Description |
|----|----------|-------------|
| C1a | blocker  | Catalogue code absent from Reis |
| C1b | minor    | Active Reis code absent from catalogue |
| C2a | blocker  | Label diverges on a matched code |
| C2b | major    | Code diverges — pair established by label |
| C3a | major    | Reis source empty, catalogue non-empty |
| C3b | minor    | Duplicate code on the Reis side |
| C3c | minor    | Empty code/label on an active Reis row |
| C4a | major    | Catalogue code disabled in Reis |
| C4b | info     | Reis disabled code not covered by catalogue |

## Usage via `qcheck`

```bash
qcheck run --tool kyc-referentiels-lov-checker \
  --xlsx ./client/SFD_KYC.xlsx \
  --db-mode csv \
  --lov-csv ./snapshot/lov.csv \
  --lov-tags-csv ./snapshot/lov_tags.csv \
  --lov-in-tag-csv ./snapshot/lov_in_tag.csv
```

## Tier 1 workflow — human review (two passes)

```bash
# Pass 1 — auto, emits a mapping for review
qcheck run --tool kyc-referentiels-lov-checker \
  --xlsx ./client/SFD_KYC.xlsx \
  --db-mode db --db-snapshot /tmp/snap.json \
  --emit-mapping ./client/mapping.json

# Human step: reviewer edits mapping.json (status: validated, etc.)

# Pass 2 — re-run with the validated mapping
qcheck run --tool kyc-referentiels-lov-checker \
  --xlsx ./client/SFD_KYC.xlsx \
  --db-mode db --db-snapshot /tmp/snap.json \
  --mapping-json ./client/mapping.json
```

## Standalone CLI

```bash
python runner_hook.py --xlsx ./SFD.xlsx --db-mode csv \
  --lov-csv lov.csv --lov-tags-csv lov_tags.csv --lov-in-tag-csv lov_in_tag.csv \
  --output report.xlsx
```

## Output

- `quality-checks/outputs/kyc-referentiels-lov-checker/run_<ts>.json` — canonical verdict (one row per finding, plus per-LOV NOT_CHECKED rows when R5_NONE, plus a final `VERDICT` row).
- `quality-checks/outputs/kyc-referentiels-lov-checker/report_<ts>.xlsx` — styled Excel report (Summary + Discovery + Mapping + CQ-1…CQ-4 + Technical anomalies sheets).
- Optional mapping JSON for Tier 1 audit trail.
