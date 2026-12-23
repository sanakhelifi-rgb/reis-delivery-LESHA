# `post-golive-aml` — post-MEP AML monitoring

Verifies that the AML module is operating correctly **after go-live**. 10 SQL checks aligned with the official REIS monitoring report **RP_KYC_8** ("Monitoring Post Go Live AML").

## Phase and module

- **DPS-CQ phase:** POST (Post Go-Live monitoring)
- **Module:** AML

## How the tool works

Runs SQL checks against the Reis DB over a **monitoring window**. The window is anchored either on the Go-Live date (`--start-date`, recommended) or a relative lookback (`--lookback-days`, for spot checks). Most checks compare counts / batch-job activity / alert state from the window — empty window → most checks WARN/FAIL.

DB-only — no SFD xlsx. The DB URL is **auto-derived** from `quality-checks/project.yaml` + `DATABASE_PASSWORD` in `.env`.

## Usage via `qcheck`

```bash
# With Go-Live date (canonical reference)
qcheck run --tool post-golive-aml --start-date 2026-04-15

# Relative window (spot-check)
qcheck run --tool post-golive-aml --lookback-days 30
```

`--start-date` is **required by the manifest** — `qcheck run --tool post-golive-aml` with no flags will prompt:
```
Go-Live date (YYYY-MM-DD). The analysis window starts from this date.:
```

Excel report path auto-generated under `quality-checks/outputs/post-golive-aml/post_golive_aml_<ts>.xlsx`; pass `--out <path>` to override.

## Checks performed (10 checks across 5 criteria)

| ID | Severity | Description |
|----|----------|-------------|
| C1   | blocker | Post-MEP imports (contracts / transactions / operations in the window) |
| C2-A | major (WARN) | Latest batch jobs status |
| C2-B | major (WARN) | Failed batch jobs in the window |
| C3-A | informational | Alert volume in the window |
| C3-B | informational | Alert detail breakdown |
| C3-C | informational | Suspicious clients identified |
| C4-A | major | AML workflow triggers in the window |
| C4-B | informational | User tasks (DMLRO/MLRO) triggered/completed |
| C4-C | blocker | `mailTask` AML — none blocked |
| C4-D | blocker | Deadletter jobs (AML) — none accumulated |

The tool uses a richer status vocabulary internally — **PASS / FAIL / WARN / INFO** — mapped to the canonical JSON as:

| Internal | JSON `status` | Criticality |
|---|---|---|
| `PASS` | `OK` | n/a |
| `FAIL` | `KO` | `Majeur` |
| `WARN` | `KO` | `Mineur` *(C1 is `Majeur`)* |
| `INFO` | `NA` | descriptive count, not pass/fail |

## Output

- `quality-checks/outputs/post-golive-aml/run_<ts>.json` — canonical verdict (10 per-check entries + final `VERDICT`)
- `quality-checks/outputs/post-golive-aml/post_golive_aml_<ts>.xlsx` — Excel report with one row per check: ID / Description / Status / Detail / Tables touched / Corrective action
- `qcheck report --tool post-golive-aml` renders the latest JSON as HTML

## Reading C1 specifically

C1 looks for **new imports inside the monitoring window** (`created_on >= window_start` + `is_enabled = TRUE`). It is **not** a stock total — pre-existing rows older than the Go-Live date don't count. A FAIL here means "no AML data flowed in since Go-Live" — usually a broken connector or wrong `--start-date`.

## Edge cases

- **All counts zero** → either the connector hasn't run since Go-Live, or `--start-date` is later than the latest data.
- **`monitored IS NULL`** is treated as `≠ TRUE` (per RP_KYC_8) — counts towards C4a KO.
- **Zero alerts in the window** → C3-A reports informational `INFO` (descriptive only); C5-style "expected ≥1 alert" enforcement lives in `stock-check-aml` (pre-MEP), not here.
