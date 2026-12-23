---
name: deploy-config
description: (Superseded) Deploy module configuration — use the per-part /config:<part> commands
---

# /deploy-config — superseded

> **This command no longer deploys anything.** It used the per-part injectors in `.claude/plugins/reis-config/scripts/`, which has been
> replaced by one injector per config part inside the `reis-config` plugin. The loader is not
> present in this repo.

## What to run instead

Configuration is now done **one part at a time**, in dependency order, from the client's SFD:

**KYC** — 8 parts, in this order:

```
/config:risk        1   risk levels, factors, graded values
/config:lov         2   dropdown values
/config:roles       3   custom roles and what they aggregate
/config:forms       4   customer + task forms, and risk-field bindings
/config:workflows   5   decision workflow, recertification
/config:rules       6   business, scan and queue rules
/config:queues      7   alert queues and routing
/config:reports     8   Jasper reports
```

**AML** — 5 parts, reading the AML SFD:

```
/config:aml-roles        1   AML roles and the AML defaults they aggregate
/config:aml-segments     2   customer segments (a segment IS a rule)
/config:aml-indicators   3   indicators, assignment rules, segment thresholds
/config:aml-queues       4   queues, case types, task forms, access modes
/config:aml-reports      5   regulatory and operational reports
```

```
/config:status          how far you have got, and whether the parts still agree
                        --module kyc | tm   on a multi-module delivery
```

`/config:rules` must run before `/config:queues` — `batch_queues.exit_rule` is a foreign key
into `rules`, so a queue cannot be injected before the rule it exits on exists.

Start at `.claude/plugins/reis-config/README.md`.

## Why it changed

Each command now grounds on the live database and version-scoped Confluence before generating,
has an agent audit that **blocks** on a discrepancy, shows a dry-run diff, and asks before
writing. The old single-shot deploy had none of that.

The loader also had real gaps that shipped as working deployments:

- it never wrote `calculated_form_value`, so scored form fields silently scored nothing
- it never wired `composite_roles`, so a custom role granted no permissions
- it wrote a report's `name` and `type` but **not the JRXML body** (a Postgres large object),
  so reports deployed empty while appearing successful
- it had no queue handler at all
- it hardcoded recertification time units
- it auto-detected `entity_type` as `corporate → 1, else → 0`. The real enum is
  **`0` = non-customer, `1` = individual, `2` = organization** — so every organization form was
  written with the wrong type

## If you are looking for the deploy-and-verify loop

That is now steps 5–7 of every part command (dry-run → confirm → inject → read back and compare).
For FormIO drift specifically:

```bash
python .claude/plugins/reis-config/scripts/verify-forms.py <forms-dir> --check-db
```

Two things injection still does not do, by design:

1. **Publishing `forms` → `form_def`** (making a changed form live) is a separate REIS action.
2. **BPMN is deployed through the REIS workflow editor**, never by SQL.
