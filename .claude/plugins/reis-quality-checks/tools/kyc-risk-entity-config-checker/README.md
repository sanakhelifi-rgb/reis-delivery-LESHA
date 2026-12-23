# `kyc-risk-entity-config-checker` — risk_entity / risk_value: DB vs SFD

Verifies the conformity of the Reis KYC risk-entity configuration against the SFD:

- **CQ-1**: configured entities conform to the SPECS (values, label, weight).
- **CQ-2**: no active entity has a null weighting.

## Phase and module

- **DPS-CQ phase:** BUILD (Target Construction)
- **Module:** KYC

## Tables queried

`risk_entity`, `risk_value`, `risk_level` (DB mode) or equivalent CSV exports.

> **Note on `risk_level`.** The numeric level is stored in the column
> `risk_level_value` (not `value`). The DB query aliases it to `value`; a CSV
> export may use either column name. If the `risk_level` table can't be read,
> the tool prints a `[WARN]` and falls back to an order-based mapping — treat
> any C6 results from that run as unreliable rather than as real divergences.

## How the tool gets its data

| Side | Source today |
|------|--------------|
| **SFD** | Provide a single `.xlsx` via `--sfd-xlsx`. The runner auto-extracts it through the `kyc_sfd` extractor profile (caches the YAML under `quality-checks/extracted/kyc_sfd/`). The tool then consumes `ctx.args["sfd_data"]` — **no JSON intermediate**. The annex / `R<n>-<label>` value sheets are read inline from the SFD's `risk_entity_values` section; a separate `--annex` xlsx is still accepted as a legacy fallback. PDF SFD (`--sfd-mode pdf` + `--sfd-pdf`) routes through `lib/source_sfd_pdf.py`. |
| **DB**  | `--db-mode db` connects to Postgres directly. The URL is **auto-derived** from `quality-checks/project.yaml` + `DATABASE_PASSWORD` in `.env` — `--db-url` is no longer required. Alternative: `--db-mode csv` with `--risk-entity-csv` / `--risk-value-csv` / `--risk-level-csv` exports. JSON snapshots via `--db-snapshot` also work. |

## Usage via `qcheck`

```bash
# DB mode + xlsx SFD (preferred — db_url auto-derived from project.yaml)
qcheck run --tool kyc-risk-entity-config-checker \
  --db-mode db \
  --sfd-mode xlsx --sfd-xlsx ./client/sfd-kyc.xlsx \
  --output ./out/risk_entity_v1.xlsx

# CSV mode + PDF
qcheck run --tool kyc-risk-entity-config-checker \
  --db-mode csv --risk-entity-csv ./re.csv --risk-value-csv ./rv.csv --risk-level-csv ./rl.csv \
  --sfd-mode pdf --sfd-pdf ./client/sfd.pdf \
  --output ./out/risk_entity_v1.xlsx
```

Any required input you skip on the CLI is prompted interactively by the engine (default folder hint: `quality-checks/inputs/kyc-risk-entity-config-checker/`).

## Checks performed

### Entities (CQ-1 + CQ-2)

| ID | Severity | Description |
|----|----------|-------------|
| C1 | blocker  | Union of SFD vs DB entities |
| C2 | blocker  | SFD weighting = `risk_entity.coef` |
| C3 | major    | SFD label = `risk_entity.label` |
| C4 | blocker (CQ-2) | No active entity with coef=0 or NULL |

### Values (2-pass code → label matching)

| ID | Severity | Description |
|----|----------|-------------|
| C5a | major   | Value genuinely absent from the DB |
| C5b | minor   | Value in DB not in SFD |
| C5c | blocker | Code diverges (DB↔SFD interop broken) |
| C5d | minor   | Label diverges (post-normalisation) |
| C6 | blocker  | Risk level diverges (FR/EN aliases tolerated) |
| C7 | minor    | Annex/PDF present for value evaluation |

Each check lands as one entry in the canonical `{tool, phase, checks: […]}` verdict — `qcheck report` renders it as HTML.

## Matching algorithm (Option 3 — 2 passes)

1. **Pass 1**: match by normalised `code` (accents/casing stripped).
2. **Pass 2**: for remaining singletons, pair by normalised `label` → flagged `CODE DIVERGENT` (C5c).
3. Unpaired singletons: `MISSING IN DB` (C5a) / `IN DB OUTSIDE SFD` (C5b).
4. For each pair, level and label are re-evaluated independently.

## risk_level FR ⇄ EN equivalents

| Level | FR | EN |
|-------|-----|-----|
| Low | RF | LR |
| Medium | RM | MR |
| High | RE | HR |
| Undetermined | RI | IR |

## Tier 1 workflow — human review (two passes)

```bash
# Pass 1 — auto, emits the template
qcheck run --tool kyc-risk-entity-config-checker \
  --db-mode csv --risk-entity-csv ./re.csv --risk-value-csv ./rv.csv \
  --sfd-mode xlsx --sfd-xlsx ./sfd.xlsx \
  --emit-mapping ./mapping.json \
  --output ./out/v1.xlsx

# Human step: reviewer edits mapping.json (status: validated, db_name corrected, etc.)

# Pass 2 — re-run with the validated mapping
qcheck run --tool kyc-risk-entity-config-checker \
  --db-mode csv --risk-entity-csv ./re.csv --risk-value-csv ./rv.csv \
  --sfd-mode xlsx --sfd-xlsx ./sfd.xlsx \
  --mapping ./mapping.json \
  --output ./out/v2.xlsx
```

## Tier 2 workflow — interactive CLI (`--interactive`)

One-shot alternative for terminal workshops. **CLI-only**: not available via the dashboard. For each ambiguous entity the script displays the DB candidates and the user types `1-N` / `accept` / `n` / `s` / `q`.

## Output

- `quality-checks/outputs/kyc-risk-entity-config-checker/run_<ts>.json` — canonical verdict (one entry per check + a final `VERDICT`)
- Excel report: Summary + CQ-2 null weight + entity detail + per-entity value detail + technical anomalies (colour-coded by criticality)
- Optional mapping JSON for audit trail
- `quality-checks/extracted/kyc_sfd/<sfd-stem>.yaml` — extracted YAML (inspectable; sha256-cached, only re-parsed if the SFD changes)
