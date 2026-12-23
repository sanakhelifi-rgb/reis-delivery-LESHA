---
name: config-rules
description: Draft REIS business, scan and queue rules from the Olfa SFD and reconcile them with the install
plugin: reis-config
part: rules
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
  - mcp__atlassian__confluence_search
  - mcp__atlassian__confluence_get_page
---

# /config:rules

Draft the **rules** — business, scan and queue — and reconcile them against what the install
actually runs.

Part **6 of 8**. Depends on `risk` (rules force risk levels) and `workflows` (rules launch them).
Must run **before** `queues`, because `batch_queues.exit_rule` is a foreign key into `rules`.
Follow **`commands/_lifecycle.md`** for steps 0–8; this file covers what is specific to rules.

```
/config:rules
/config:rules --sfd path/to/SFD.xlsx
```

## Two-step deployment — inject here, compile in REIS

```
1. INJECT   (this command)  the rule row: name, code, type, priority, score
                            seeded status=DRAFT, is_enabled=false,
                            parsed_rule and branch_id NULL
2. COMPILE  (in REIS)       the consultant opens the rule in the editor for its
                            family and saves. REIS compiles the formula into
                            `parsed_rule` and creates a `branch_version` baseline,
                            then it is deployed and enabled.
```

**A rule does not run until step 2.** The row exists and the formula is visible, but
`parsed_rule` is what the engine executes. `verify` lists exactly which rules are still waiting,
so a half-finished part cannot look complete. Say this plainly at the end — do not let the
consultant believe the rules are live because injection succeeded.

New rules are seeded **DRAFT and disabled** on purpose: an enabled rule with no compiled form is
one the engine is asked to run and cannot.

An **already-compiled** rule is **skipped**, not overwritten. Changing its `code` would leave the
engine running the old compiled form while the UI shows the new text — a divergence nothing
reports. `--force` overrides and also clears `parsed_rule`, so stale bytecode cannot run; only
use it when you will recompile immediately.

## The three families

Separate List pages in the REIS UI, different `rules.type` in the database. **A rule in the
wrong family never fires, and nothing reports it.**

| family | type | fires | SFD |
|---|---|---|---|
| `business` | 0 | customer onboarding and KYC card update | 3.3 BusinessRules |
| `scan_during` | 11 | during the scan, as matches are produced | 2.6 QueueRules |
| `scan_post` | 12 | after the scan, **before** alerts reach a queue | 2.6 QueueRules |
| `queue` | 13 | on exit from a queue (`batch_queues.exit_rule`) | 2.6 QueueRules |

2.6 carries three families because the template has no scan-rule sheet. The generator classifies
each row by what it does and **warns when the wording is ambiguous** — never accept a defaulted
classification without checking it against the live `rules.type` for that name.

## Step 2 — generate

```bash
python .claude/plugins/reis-config/scripts/sfd_to_csv.py rules <SFD> -o modules/{module}/generated/{CLIENT}
```

Emits `csv/11-rules.csv` — `name,family,type,priority,score,condition,action,code`, with `code`
left empty.

**You author `code`**: the DSL formula for each rule, from its plain-language Condition and
Action. Confirm the grammar against the install first rather than assuming it:

```sql
SELECT type, name, code FROM rules WHERE is_enabled ORDER BY type;
```

On this install the grammar is French (`grammar_version` 1.6): `si <cond> alors <action>`,
with `sinonsi` for else-if and `est égal à` / `différent de` / `et` / `ou`.

## Step 2b — ASK the consultant about anything the SFD leaves open

This part has more genuine ambiguity than any other: the SFD states rules in plain language and
REIS needs them exact. **Every wrong guess here fails silently** — a rule in the wrong family
never fires, a mis-named rule is never linked, a mis-read variable parses and does nothing. REIS
reports none of it.

So **stop and ask with `AskUserQuestion`**. Do not carry a guess forward.

| Ask when | What to put in the question |
|---|---|
| a business rule has **no name** (always — 3.3 has no `Nom` column) | its Condition and Action, plus any plainly-matching name from `SELECT id, name, code FROM rules WHERE type = 0` |
| the generator left **`family` blank** | the Condition and Action, and the three options: during-scan (11), post-scan (12), queue exit (13). Include the live `rules.type` for that name if it exists |
| two rules are **near-duplicates** | both conditions side by side — ask which is intended, keep neither by default |
| a **variable or action cannot be verified** anywhere | where you looked, and what you found instead |
| the install and the SFD **diverge** | whether the SFD is incomplete or the rule should be retired — the consultant's call, never yours |

Put the real candidates in the options rather than asking open questions, and batch related
decisions into one exchange so the consultant is not interrupted five times.

**Never** pick the most likely family, invent a name, or write an assumption into the CSV as if
it were fact. An unanswered question costs a minute; a plausible guess costs a control everyone
believes exists.

## Step 3 — audit (blocking)

```bash
python .claude/plugins/reis-config/scripts/check-rule-vocab.py
```

Lists every identifier used by exactly one rule and flags near-matches to an
established name — the `<name>_decision` vs `<name>__decision` class of defect.
A singleton is not proof of a typo; it is the shortlist worth a human glance.


- **every variable name is spelled exactly right.** The most expensive defect on this project was
  a rule testing `<name>_decision` where the process variable is `<name>__decision` — two
  underscores. It parsed, deployed, and never fired. Check each variable against the workflow or
  form that *sets* it, never against another rule that may carry the same typo.
- every action is valid **for that family** — `move_to()` in a business rule is not
- every queue, risk level and workflow key the formula names exists
- rule **names are unique**; other config resolves them by name
- priorities unique **within** a family
- **near-duplicates**: two rules with nearly the same condition usually means one is dead. Report
  the pair rather than keeping both quietly.

## Step 5 — dry run, confirm, inject

```bash
python .claude/plugins/reis-config/scripts/inject-rules.py all <csv-dir> --dry-run
python .claude/plugins/reis-config/scripts/inject-rules.py all <csv-dir>
```

Rows with no name, no family or no formula are **skipped with the reason** — settle those with
the consultant first (step 2b) rather than injecting partial rules.

Then reconcile:

```bash
python .claude/plugins/reis-config/scripts/inject-rules.py verify <csv-dir>
python .claude/plugins/reis-config/scripts/inject-rules.py verify <csv-dir> --strict
```

`verify` reports five kinds of drift, each needing a different response:

| finding | what it means |
|---|---|
| **not on this install** | create it in the REIS editor for that family |
| **wrong family** | the install has a different `type` — it never fires |
| **disabled** | specified in the SFD but `is_enabled = false` |
| **awaiting compilation** | injected but no `parsed_rule`/baseline — open it in the REIS editor for its family and save |
| **on the install, not in the SFD** | either the SFD is incomplete or the rule should be retired. **Never delete it here** — report it and let the consultant decide |

## Step 6 — the consultant compiles them in REIS

Injection put the rules in the database. For each one, tell them: the **family** (so they open
the right List page), the **name**, and that they must **save it to compile, then deploy and
enable**. Re-run `verify` until nothing is awaiting compilation.

## Step 7 — verify

```sql
SELECT id, name, type, is_enabled, status,
       parsed_rule IS NOT NULL AS compiled, branch_id
  FROM rules ORDER BY type, id;
```

Every specified rule should be present, in the right `type`, enabled, compiled, with a baseline.
Then confirm the queue link survived: `SELECT name, exit_rule FROM batch_queues WHERE exit_rule IS NOT NULL;`

## Known SFD gap

**Sheet 3.3 has no `Nom` column**, so business rules arrive unnamed. REIS requires a name and
other config resolves rules by name, so they cannot be reconciled against the install by name.

**Do not add the column.** It was tried on 2026-07-28 and qcheck rejects it:

```
C2:RegleForçage   Partiel — Structure conforme. Colonnes supplémentaires : ['Nom'].
VERDICT           Bloquant        score 26/27 (was 27/27)
```

The checker's contract for 3.3 forbids extra columns, so this can only be fixed in **Olfa's
template**. Until then the agent proposes a name per business rule and confirms it against the
live `rules` table — and `verify` will keep reporting those rules as unmatched, which is honest
rather than wrong.

Next part: `/config:queues`.
