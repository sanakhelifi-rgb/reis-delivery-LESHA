# `stock-check-aml` — pre-MEP AML stock verification

Automated verification of the AML stock imported into the Reis Postgres DB **before go-live**. 9 SQL checks against 4 tables (`aml_dm_contract`, `aml_dm_transaction`, `aml_dm_operation`, `aml_transaction_alert`). All 5 criteria are **blocker** since October 2025 (DPS-CQ V4).

## Phase and module

- **DPS-CQ phase:** PREGL (Pre Go Live)
- **Module:** AML

## Inputs

| Parameter | Source | Required |
|-----------|--------|----------|
| `expected-contract-count` | Client's stock file (count the rows being imported) | ✅ |
| `expected-tx-count` | Client's stock file | ✅ |
| `expected-operation-count` | Client's stock file | ❌ — skipping it makes C2b / C3b / C4c report `NA` |
| `mep-date` | Contractual go-live date (`YYYY-MM-DD`) | ✅ |
| `pth-max-days` | Required historical depth in days (typically 730 = 2 years) | ✅ |

No SFD xlsx — this tool is DB-only. The DB URL is **auto-derived** from `quality-checks/project.yaml` + `DATABASE_PASSWORD` in `.env`; you don't have to pass `--db-url` manually.

## Usage via `qcheck`

```bash
qcheck run --tool stock-check-aml \
  --expected-contract-count 12500 \
  --expected-tx-count 850000 \
  --expected-operation-count 1200000 \
  --mep-date 2026-04-15 \
  --pth-max-days 730
```

Any required input you skip is **prompted interactively** by the engine. Output Excel path auto-generated under `quality-checks/outputs/stock-check-aml/checklist_<timestamp>.xlsx`; pass `--out <path>` to override.

## Checks performed

| ID | Severity | Blocker since | Description |
|----|----------|---------------|-------------|
| C1  | blocker | 2025-10-01 | Contract count = expected |
| C2  | blocker | 2025-10-01 | Transaction count = expected |
| C2b | blocker | 2025-10-01 | Operation count = expected *(if `expected-operation-count` provided)* |
| C3  | blocker | 2025-10-19 | Transaction historical depth ≥ PTH |
| C3b | blocker | 2025-10-19 | Operation historical depth ≥ PTH *(conditional)* |
| C4a | blocker | 2025-10-19 | `MONITORED=TRUE` on contracts (NULL → KO) |
| C4b | blocker | 2025-10-19 | `MONITORED=TRUE` on transactions |
| C4c | blocker | 2025-10-19 | `MONITORED=TRUE` on operations *(conditional)* |
| C5  | blocker | 2025-10-19 | AML sweep executed + alerts closed |

Each check lands as a separate entry in the canonical `run_<ts>.json` verdict (rich `run(ctx)`). Skipped checks (operation-* when no `expected-operation-count`) report `status: NA`.

## Output

- `quality-checks/outputs/stock-check-aml/run_<ts>.json` — canonical verdict (9 per-check entries + final `VERDICT`)
- `quality-checks/outputs/stock-check-aml/stock_check_aml_<ts>.xlsx` — Excel report with one row per check: Criterion / Description / DB value / Expected / Status / Blocker
- `qcheck report --tool stock-check-aml` renders the latest JSON as HTML

## Typical corrective actions

| KO | Action |
|----|--------|
| C1 / C2 / C2b | Provide the list of missing records + proof of client sharing |
| C3 / C3b | Import the missing transactions/operations to cover the required period |
| C4a / b / c | Update the `monitored = TRUE` flag on the affected records |
| C5 (no alerts) | Run the AML sweep job on the stock |
| C5 (open alerts) | Force-close the raised alerts |

## Edge cases

- **`aml_dm_operation` table empty** → C2b/C3b/C4c report `KO — empty table` (when `expected-operation-count` is supplied) or `NA — skipped` (when not).
- **`mep-date` in the past** → normal for pre-MEP audits.
- **Negative `ecart_jours` on C3/C3b** → extra margin (stock deeper than PTH).
- **No DB connection** → `INPUT/ERROR` entry. Check `project.yaml:db` and `DATABASE_PASSWORD`.
