---
name: config-aml-segments
description: Configure REIS AML customer segments (CLIENT_CATEGORY rules) from the Olfa AML SFD
plugin: reis-config
part: segments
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
  - mcp__delivery-db__get_foreign_keys
  - mcp__reis-aml__execute_rule
  - mcp__reis-aml__get_aml_dsl_guide
  - mcp__reis-aml__list_rules_by_type
  - mcp__atlassian__confluence_search
  - mcp__atlassian__confluence_get_page_children
---

# /config:aml-segments

Configure the client's **customer segments** — the populations that carry their own AML
thresholds.

Second AML part, after `/config:aml-roles`. **Before thresholds.** Follow
**`commands/_lifecycle.md`** for steps 0–8. Agent: `agents/aml-segments-agent.yaml`.

**Load `skills/aml-segments.md` first** — the platform behaviour governing this part: the traps that apply, each with its provenance and the check that settles it. It is generated from `schemas/platform-traps.yaml`; the agent holds the method, the skill holds what REIS does.

```
/config:aml-segments
/config:aml-segments --sfd path/to/SFD-AML.xlsx
```

Reads **2.1 Segments** and **2.2 SegmentCriteria** — as **one** part, because they are two
halves of a single database row.

## A segment is a rule — read this first

REIS has **no standalone segment entity**. There is no "create a category" screen. The
segmentation rule's **Name is the segment name**, and `customers_categories` rows appear only
once a segmentation **scan** has assigned customers.

Three things share the word "category". They are not interchangeable:

| table | what it is |
|---|---|
| `customers_categories` | the AML segment a customer belongs to — **this part** |
| `client_segment` | one-per-customer, `customers.client_segment_id`, used by recertification — **KYC** |
| `rule_category` | a folder for organising rules in the UI list — cosmetic, optional |

## Why it must run before thresholds

`threshold_entity_value.category` is a **plain varchar holding the segment name, with no
foreign key**. A threshold naming a segment that does not exist injects cleanly and applies to
nobody. Renaming a segment later silently detaches every threshold pointing at it.

## Step 2 — generate

```bash
python .claude/plugins/reis-config/scripts/sfd_to_csv.py segments <SFD> --module tm \
  -o modules/tm/generated/{CLIENT}
```

Emits `csv/20-segments.csv` — `name`, `description`, `code` (the formula), `status`, dates.

Product constants (`type`, `aml_entity_type`, `is_expression_language`, `builder_type`) are
**not** in the CSV: they are identical on every install and live in the injector.

## Step 3 — audit (blocking)

- **Every formula must have been executed.** SpEL **short-circuits**, so a bad field returns a
  clean `false` on every customer whose earlier clause fails, and only errors on the ones it was
  meant to match. A formula that matches nobody is this part's signature failure — it does not
  announce itself.
  Test each formula on a customer that **should** match and one that should not. A lone `false`
  proves nothing.
- **`customer.riskLevel` does not exist.** Risk level comes from the function `getRiskLevel()`,
  returning the `risk_level` **name**. Read the real values from `risk_level` rather than
  assuming `LR/MR/HR/UR`.
- **`customer.riskValue` is a trap.** It reads `customers.risk_value`, which may be NULL for the
  whole base and then evaluates to `0` — indistinguishable from a genuinely low score.
- **Every segment in 2.1 needs a formula in 2.2**, and vice versa. Either orphan is an SFD
  defect: get the SFD fixed, never invent the missing half.
- **Coverage:** compare the `entityType` and risk levels the formulas assume against what the
  base actually holds. A customer in no segment gets no threshold and is unmonitored.
- **`rules.type` for CLIENT_CATEGORY is `2`.** The cached schema doc says `5` and is wrong — the
  same table claims `type=0` is ASSIGNMENT while the live type-0 rows are KYC business rules.
  Confirm from the install; the UI's `/rules/create/<n>` route carries the type.

## Step 5 — dry run

```bash
python .claude/plugins/reis-config/scripts/inject-segments.py all \
  modules/tm/generated/{CLIENT}/csv --dry-run
```

## Step 6 — inject

Segments are written as **DEPLOYED**, so they are operational immediately. REIS moves rules
through `DRAFT → PENDING → DEPLOYED`, and in the UI only a user holding
**`TECHNICAL_CONFIG_VALIDATOR`** can reach that status.

Two consequences to state to the consultant rather than leave implicit:

- `validated_by` and `validation_date` stay **NULL** — the audit trail shows an active rule with
  no named approver.
- If the client requires a recorded human validation of AML configuration, this default is wrong
  for them: set `status=PENDING` in the CSV and have a validator deploy in the UI instead.

If you go the PENDING route, check somebody can actually deploy *before* injecting:

```sql
SELECT r.name, count(ur.user_id) AS holders FROM roles r
  LEFT JOIN users_in_roles ur ON ur.role_id = r.id
  WHERE r.name IN ('TECHNICAL_CONFIG_VALIDATOR','BUSINESS_CONFIG_VALIDATOR')
  GROUP BY r.name;
```

Confluence calls the role `TECHNICAL_VALIDATOR`; the installed name is
`TECHNICAL_CONFIG_VALIDATOR`. Go by the install.

## Step 7 — run the scan

Injecting assigns **nobody**. One manual step remains and it is **not optional**:

*AML profiling → On-request profiling* → **Dynamic segmentation** → **Launch**.
Use *Dynamic modified segmentation* later for incremental runs.

(If you injected as `PENDING` instead, deploy each rule first: *Indicator / Category →
Segmentation rules* → edit → Status → **Deployed**. A segment that is not deployed exists but
is not operational, and the scan will skip it.)

Verify in *Analytical tools → Distribution of segments*, or:

```sql
SELECT c.name, count(cic.customer_id) AS customers
  FROM customers_categories c
  LEFT JOIN customers_in_categories cic ON cic.category_id = c.id
  GROUP BY c.name ORDER BY c.name;
```

## On an empty install

This part works on a base with no customers — segments are configuration, not data. But:

- **matching is unverifiable.** No customer means no positive Assess result. Say so plainly;
  do not imply the segments work.
- **coverage is unverifiable** for the same reason. Re-check after the stock import
  (`AML-STOCK`).
- the UI's **Validate** button needs the rule engine reachable. If it returns
  `Retries exhausted: 0/0` / *"Check general information"*, the cause is usually
  `external.rcs-engine.url` in `kyc-web-restful/WEB-INF/classes/application.properties` pointing
  somewhere without the engine — an install issue, not a form error.

## Known trap: expiry dates

The REIS UI **prefills both validation dates to today**, which expires a rule the day it is
created; scans then skip it silently. The injector defaults a blank end date to `2099-12-31`.
Check for hand-made rules that expired on creation:

```sql
SELECT name, validation_end_date FROM rules
  WHERE type = 2 AND validation_end_date <= CURRENT_DATE;
```

Next part: thresholds (`4.1 Thresholds`, `4.2 IndicatorParameters`).
