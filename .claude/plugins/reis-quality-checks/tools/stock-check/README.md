# `stock-check` — KYC customer-stock integrity

Extended suite of **~104 SQL checks** on the integrity of the KYC customer stock imported into the Reis PostgreSQL database. Grouped into 13 criteria, aligned with the official DPS-CQ stock-check checklist (checkpoints 27–33 + 31a/31b sub-tests + 104).

## Phase and module

- **DPS-CQ phase:** PREGL (Pre Go Live)
- **Module:** KYC

## Tables queried

`customers`, `eai_outbound_id`, `form_instance`, `risk_calculation_result`, plus the referenced LOV tables (sex, marital_status, country, …).

## Usage via `qcheck`

```bash
qcheck run --tool stock-check \
  postgresql://user:pass@host:5432/reis_db \
  ./out/stock_check_results.xlsx
```

> Arguments are **positional** (legacy CLI): `<db_url> [output_path]`. `db_url` can be omitted if `DATABASE_URL` is set in the env.

## Standalone

```bash
python tools/stock-check/runner_hook.py "postgresql://user:pass@host:5432/reis_db"
```

## Checks performed

| ID | Severity | Checkpoint | Description |
|----|----------|------------|-------------|
| 1 | blocker | 27 | Customers missing from `eai_outbound_id` |
| 2 | blocker | 28 | Duplicates (sys_id_, system_) in `eai_outbound_id` |
| 3a | major | 29 | Duplicates (nid, tin) — PP |
| 3b | major | 29 | Duplicates `fiscal_no` — PM |
| 3c | major | 29 | Duplicates `trade_no` — PM |
| 4 | minor | 30 | `entity_type` missing |
| 4a–4g | major | 31a | Missing required fields per entity type (PP/PM × Front/Back) — 7 sub-checks |
| 5 | major | 31b | Off-LOV values (sex, marital_status, country, …) — multi-column loop |
| 6 | major | 32 | Customers without KYC `form_instance` |
| 7 | major | 33 | Customers without `risk_calculation_result` (type=0) |
| 104 | blocker | 104 | Stock not screened against watchlists (TFS) |

`4a–4g` aggregation expands into 7 individual checks on the `customers` table; `5` expands into N checks based on the number of configured LOV columns.

## Uniqueness criteria not applicable (project case: non-unique TIN/NID)

Some projects legitimately hold non-unique identifiers (e.g. a TIN shared across family members). Declare the field non-unique and the matching check (3a/3b/3c) is reported **N/A** instead of KO — excluded from the score, with the duplicate count still shown for information (traceability: the criterion is visibly *waived*, never silently skipped).

Three equivalent ways to declare it:

```bash
# 1. On the command line (tokens: nid_tin | fiscal_no | trade_no ; aliases nid, tin, tin/nid)
qcheck run --tool stock-check --non-unique-fields "tin/nid"

# 2. Per project, in quality-checks/<client>/expected-values.yaml
checks_by_tool:
  stock-check:
    3a: N/A        # TIN/NID uniqueness not applicable for this client

# 3. Standalone mode, via env
STOCK_CHECK_NON_UNIQUE=nid_tin python tools/stock-check/runner_hook.py <db_url>
```

> Longer term, once the Template Spec KYC gains a `Unique` column on the KYC forms sheet (task R13, TBD), the same mechanism can be fed from the spec instead of a manual declaration.

## Output

- `quality-checks/outputs/stock-check/run_<ts>.json` — canonical verdict (11 main rows)
- 3-sheet Excel report: Summary (global verdict), Criteria/Scripts (one SQL script per check), Results (anomalous rows). Colour-coded: OK green, FAIL red.

## Notes

- **Reis Front vs Reis Back**: the tool auto-detects the platform type from the table schema and applies the corresponding constraints (uniqueness rule variants).
- Default XLSX output: `stock_check_results_updated.xlsx` in the current directory if argument 2 isn't provided.

## Historical source

See `runner_hook.py` directly (`tools/stock-check/runner_hook.py`) — the 104-check logic still lives as embedded Python. The Excel output reproduces the canonical DPS-CQ checklist format.
