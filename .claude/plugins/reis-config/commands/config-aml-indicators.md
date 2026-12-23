---
name: config-aml-indicators
description: Configure REIS AML ML-TF indicators, their assignment rules and thresholds, from the Olfa AML SFD
plugin: reis-config
part: indicators
module: tm
version: "1.0"
allowed-tools:
  - Read
  - Write
  - Glob
  - Bash
  - AskUserQuestion
  - mcp__delivery-db__query_database
  - mcp__delivery-db__get_table_schema
  - mcp__reis-aml__execute_rule
  - mcp__reis-aml__get_aml_dsl_guide
  - mcp__reis-aml__get_rule_crafting_guide
  - mcp__reis-aml__get_aml_table_columns
  - mcp__reis-aml__list_rules_by_type
  - mcp__reis-aml__backtest_rule
  - mcp__atlassian__confluence_get_page_children
---

# /config:aml-indicators

Configure the client's **ML-TF indicators** — the rules that generate AML alerts.

Third AML part, **after `/config:aml-segments`**. Follow **`commands/_lifecycle.md`** for
steps 0–8. Agent: `agents/aml-indicators-agent.yaml`.

**Load `skills/aml-indicators.md` first** — the platform behaviour governing this part: the traps that apply, each with its provenance and the check that settles it. It is generated from `schemas/platform-traps.yaml`; the agent holds the method, the skill holds what REIS does.

```
/config:aml-indicators
/config:aml-indicators --sfd path/to/SFD-AML.xlsx
```

Reads **3.1 Indicators** and **4.1 Thresholds**.

## An indicator is four objects

| # | object | table | type |
|---|---|---|---|
| 1 | threshold | `threshold_entity` | — |
| 2 | per-segment value | `threshold_entity_value` | — |
| 3 | assignment rule | `rules` | **5** |
| 4 | atomic indicator | `rules` | **3** |

The assignment rule **measures** (returns a number), the threshold is **the bar** (a named
constant, retunable per segment without touching DSL), the indicator **compares** them and
carries the alert score.

**Dependency order is load-bearing.** REIS does **not** error on an unresolved `#name` — the
rule simply never fires. The injector enforces the order.

`rules.type` — **5 = ASSIGNMENT, 3 = TRANSACTION_MONITORING, 2 = CLIENT_CATEGORY**, verified on
a live install. The cached schema doc says `0=ASSIGNMENT, 5=CLIENT_CATEGORY`; **both are wrong**.

## Why this part is agent-authored

`sfd_to_csv.py indicators` emits only `csv/34-indicators-sfd.csv` — a worksheet. The four
injector CSVs are written by the agent, because the SFD does not contain:

- the threshold **parameter name** the DSL references (`#MaxTotalAmount_<RuleName>`). `4.1`'s
  `Code Seuil` (`S_01_PP_LR`) is a sheet-local code, not the REIS name.
- the **default value** — `4.1` holds per-segment values only
- the **DSL**, for either the assignment rule or the indicator

**The agent proposes each parameter name and default, and the consultant confirms.** It does not
derive them silently, and it does not modify the SFD.

## Step 2 — generate the worksheet

```bash
python .claude/plugins/reis-config/scripts/sfd_to_csv.py indicators <SFD> --module tm \
  -o modules/tm/generated/{CLIENT}
```

## Step 3 — audit (blocking)

- **Every formula must have been executed** via `mcp__reis-aml__execute_rule`. An unexecuted
  formula does not go in a CSV.
- **Every field must be checked against the client's data mapping.** The transaction entity
  carries named columns *and* generic `field0…field7` spares. The catalogue assumes some values
  land in `field0`; if this client's integration fills a named column instead, the rule
  **parses and returns 0 forever** with no error. This is the failure mode of this part.
- **`upper()` does not exist** in this engine. Catalogue formulas use it and will be rejected.
  Removing it makes comparisons **case-sensitive** — confirm the integration's casing.
- **PERCENTAGE thresholds are 0–100, not 0–1.** A catalogue ratio of `0.8` is `80`.
- **Exactly one** of long/int/decimal/percentage carries a threshold's value. LONG for money.
- **Every segment named in a threshold value must exist** as a CLIENT_CATEGORY rule —
  `category` is a plain varchar with no FK.
- **Report which segments have no override** and therefore fall back to the default.
- **If `aml_dm_transaction` is empty**, every aggregation returns `0`. That proves the formula
  parses and resolves; it proves **nothing** about whether it measures the right thing. Say so.

## Step 5 — dry run

```bash
python .claude/plugins/reis-config/scripts/inject-indicators.py all \
  modules/tm/generated/{CLIENT}/csv --dry-run
```

`--skip-existing` leaves anything already on the install untouched.

## Step 6 — inject

Written as **DEPLOYED**, so operational on landing. `validated_by` / `validation_date` stay
NULL — no named approver in the audit trail. Use `status=PENDING` in the CSV where the client
requires recorded validation.

## Step 7 — verify

```sql
SELECT r.name, r.type, r.status, r.scoring_level_id, left(r.code, 60)
  FROM rules r WHERE r.type IN (3,5) ORDER BY r.type, r.name;

SELECT t.name, t.long_threshold,
       (SELECT count(*) FROM threshold_entity_value v
         WHERE v.threshold_entity_name = t.name) AS overrides
  FROM threshold_entity t ORDER BY t.name;
```

Then run a monitoring scan (**AML profiling → On-request profiling**). **No indicator can fire
until the stock import has landed** — with no transactions, every aggregation is 0.

## On an empty install

Everything here is configuration and can be built with no data. What cannot be done is
**tuning**: thresholds cannot be validated, `backtest_rule` and `optimize_thresholds` have
nothing to work with, and false-positive rates are unknown. Say that plainly rather than
implying the indicators are ready — that is `AML-STOCK` work.

Next part: workflows (`5.1 WF_AML`).
