---
name: config-lov
description: Configure REIS lists of values (dropdown options) from the Olfa SFD
plugin: reis-config
part: lov
version: "2.0"
allowed-tools:
  - Read
  - Write
  - Glob
  - Bash
  - AskUserQuestion
  - mcp__delivery-db__query_database
  - mcp__delivery-db__get_table_schema
  - mcp__delivery-db__get_foreign_keys
  - mcp__atlassian__confluence_search
  - mcp__atlassian__confluence_get_page
---

# /config:lov

Configure the **lists of values** that populate dropdowns on the forms.

Part **2 of 8**. Depends on `risk`. Follow **`commands/_lifecycle.md`** for steps 0–8; this file
covers only what is specific to LOV.

```
/config:lov
/config:lov --sfd path/to/SFD.xlsx
```

## What this part is, and what it is not

REIS fills a dropdown from one of two different endpoints, and which one applies is decided by
whether the field is scored:

| Field | Endpoint | Needs |
|---|---|---|
| **not** scored | `/lov/fetch/<tag>` | a LOV tag — **this part** |
| scored (`is_risk_entity`) | `/risk-value-items/items-key-value/<entity>` | a risk entity — the `risk` part |

So a scored field must **not** appear in `LOV_Lists`, and a plain select **must**. Both
directions are checked in step 3. Getting this backwards produces an empty dropdown with no
error anywhere.

Three tables, one logical list: `lov_tags` (the category), `lov` (the values),
`lov_in_tag` (a composite link, **no id column**, join key `tags_id` — not `lov_tag_id`).

## Step 2 — generate

```bash
python .claude/plugins/reis-config/scripts/sfd_to_csv.py lov <SFD> -o modules/{module}/generated/{CLIENT}
```

Flattens `LOV_Lists` into `csv/04-lov.csv` — one row per (tag, value):
`tag,name,value,translate`. `name` is the display label; `translate` is an optional second
language and may be blank.

## Step 3 — audit (blocking)

- **tag reachability** — every tag a non-scored select fetches exists (invariant 3). The
  generator reports a form field whose `lov_reference` is missing from `LOV_Lists`.
- **shared code space with risk** — where an enumeration is *also* a risk entity, the `lov.value`
  codes and that entity's `risk_value.value` codes must be **the same strings** (invariant 2).
  Verify against the injected risk values:
  ```sql
  SELECT DISTINCT value FROM risk_value v
    JOIN risk_entity e ON e.id = v.risk_entity_id WHERE e.name = '<entity>';
  ```
  A mismatch means a scored dropdown selects a code the risk engine cannot grade.
- no duplicate value within a tag; no tag with zero values
- **no hierarchy** — LOV has no parent/child concept. If the SFD implies nesting, that is an
  SFD problem: stop and ask.
- codes are literal. Watch for the classic drift (`ALERTE` vs `ALERT`) — the code must match
  what the form and the risk values use, not what reads better.

## Step 5 — dry run

```bash
python .claude/plugins/reis-config/scripts/inject-lov.py <csv-dir> --dry-run
```

Get-or-create on tag, value and link, so re-running is safe. Report tags **added** versus
values **added to an existing tag** — the second is the one that changes behaviour for users
already working.

## Step 7 — verify

```sql
SELECT t.name AS tag, count(*) AS values FROM lov_tags t
  JOIN lov_in_tag lt ON lt.tags_id = t.id
  GROUP BY t.name ORDER BY t.name;
```

Per-tag counts must match `04-lov.csv`. Optional Playwright check: open a form and confirm the
dropdown populates and shows labels (not raw codes).

Next part: `/config:roles`.
