---
name: config-risk
description: Configure the REIS risk model (levels, entities, graded values) from the Olfa SFD
plugin: reis-config
part: risk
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

# /config:risk

Configure the risk model — **risk levels**, **risk entities** (the scored factors) and
**risk values** (the grade of every possible value) — from the client's Olfa SFD.

Part **1 of 8** and the dependency root: the risk entity names are what forms bind their scored
fields to, and what LOV value codes must agree with. Get this wrong and forms score nothing.

The steps below are this part's worked version of **`commands/_lifecycle.md`** (0 → 8, including
the 1b discovery hard stop). Where they are silent, the lifecycle governs.

```
/config:risk                          # uses the SFD found for this project
/config:risk --sfd path/to/SFD.xlsx    # explicit SFD
```

You never pass the client name or the module. Both are read from `PROJECT.yaml`.

---

## Before you start

Read these, in this order. They are the contract:

1. `.claude/plugins/reis-config/_index.yaml` — the `risk` entry: sheets, artifacts, injector,
   `review.must_audit`, `depends_on`. **This file is the authority on wiring.**
2. `.claude/plugins/reis-config/schemas/db_mapping.yaml` — `risk_level`, `risk_entity`,
   `risk_value`. A CACHE, not the authority — step 1 below re-verifies it.
3. `.claude/plugins/reis-config/agents/risk-agent.yaml` — the domain rules.
4. `templates/risk_levels.yaml`, `risk_entities.yaml`, `risk_values.yaml` — shape only.

---

## Step 0 — PRECHECK (hard stop on failure)

Check, and stop with a plain explanation if any fails. **There is no override flag.**

| Check | How | If it fails |
|---|---|---|
| SFD exists | `--sfd`, else the newest `SFD-KYC-*.xlsx` under `docs/deliverables/03-specifications/kyc/` | Ask the consultant for the path |
| SFD is qcheck-clean | look for a clean verdict from `/to-sfd-template` | Stop: "run `/to-sfd-template` and fix the SFD first" |
| `PROJECT.yaml` has `reis.version` | read it | Stop: Confluence lookups cannot be version-scoped |
| module is enabled | resolve the module key from `PROJECT.yaml` — do not assume KYC | Stop: out of scope per `PROJECT.yaml` |
| module is implemented | it is in `_index.yaml` → `module_scope.implemented` | Stop: this part reads that module's SFD sheets and they exist in no other module's SFD |
| `DATABASE_URL` is set | env | Stop: injection and verification both need it |
| `depends_on` satisfied | `risk` has none — always passes | — |

Report the resolved values back before continuing: SFD path, CLIENT, module, REIS version,
target database.

## Step 1 — GROUND (never skip)

REIS changes between versions and the knowledge base goes stale. Establish the truth now:

1. **Live schema** — `mcp__delivery-db__get_table_schema` for `risk_level`, `risk_entity`,
   `risk_value`, plus `get_foreign_keys` on `risk_value`.
   Compare against `db_mapping.yaml`. **If they differ: STOP.** Report the difference and
   propose the `db_mapping.yaml` correction. Do not generate against an assumption —
   this file has been wrong before and it shipped.
2. **Confluence** — resolve spaces from `reis.version` via `config/reis-versions.yaml`, then
   `confluence_search` the `confluence_topics` for this part (risk scoring, risk matrix,
   risk level, risk entity). Note the page ids and versions you read.
   If `reis.version` is absent from the map, say so plainly and fall back to `search_all`.
3. Only now read `.claude/knowledge/` and the templates, as **format** anchors.

## Step 1b — DISCOVER (ask before you build; hard stop)

Grounding tells you what the install *is*. This step tells you what the client *wants* where the
SFD does not settle it. Skipping it is how a wrong artifact gets written — and a wrong artifact
injects perfectly, then silently scores nothing.

1. Read `agents/_discovery.md`, then run the `discovery.probes` in `agents/risk-agent.yaml`:
   the band probe (contiguity), the factor probe (`coef` is a coefficient, never a percentage)
   and the graded-value counts per factor.
2. Compare the live install against sheets 3.1 / 3.2 / RSK_Lists **in both directions** — a
   factor on the install that the SFD does not declare matters as much as the reverse.
3. Put every `discovery.ask_about` trigger to the consultant with `AskUserQuestion`. Never
   resolve one yourself, and never disable or delete anything on your own initiative —
   **retiring a referenced factor is destructive** (the safe order is disable → recalculate →
   purge → delete the matrix, and starting it is the consultant's call).
4. Record answers in `_discovery.risk.json` next to the provenance file.

**HARD STOP:** `open` in `_discovery.risk.json` must be empty before you generate. A part with
an unanswered question is not ready — never write an artifact intending to fix it later, because
it will be injected before anyone revisits it.

## Step 2 — GENERATE

```bash
python .claude/plugins/reis-config/scripts/sfd_to_csv.py risk <SFD> -o modules/{module}/generated/{CLIENT}
```

Produces `csv/01-risk-levels.csv`, `csv/02-risk-entities.csv`, `csv/03-risk-values.csv`
and `_provenance.risk.json`.

**Exit codes:** `0` clean · `2` not implemented · `3` written **but items need review** —
treat 3 as "must be explained in step 3", never as a pass.

Then append to `_provenance.risk.json` what step 1 established: `confluence_pages`
(id + version) and `tables_verified`.

## Step 3 — REVIEW (agent audit; a discrepancy BLOCKS)

The generator is deterministic, which does **not** mean it is right — it can be pointed at the
wrong sheet, or silently drop rows. Audit it **independently**: read the SFD sheets yourself via

```bash
python .claude/plugins/reis-config/scripts/sfd_read.py <SFD> --part risk --format tsv
```

and confirm every item in `_index.yaml` → `parts[risk].review.must_audit`:

- level count == sheet 3.1 row count; entity count == **distinct `form_field_key`** in 3.2
  (3.2 has one row per entity×form, so raw row count is expected to be higher)
- bands contiguous half-open: `end[N] == start[N+1]`, ignoring any forcing-only level
  where `start == end`
- every `risk_value.risk_level` is declared in 3.1
- every entity `name` equals the form field key it binds to (**invariant 1**) — this is what
  makes scoring work at all
- `coef` is a **coefficient, not a percentage**. Do not normalise to 100.

Then resolve **every** warning the generator emitted. The common one:

> `RSK_Lists list 'X' is referenced by no entity in 3.2`

Two very different causes, and you must decide which:
- **retired factor** — intended; the value list stays in the pool unused. Say so.
- **missing entity row in 3.2** — a consultant omitted it and that factor will silently not be
  scored. **This is a defect in the SFD.** Stop and ask them to fix the SFD and re-run
  qcheck. Do not work around it here.

Also compare against what is already deployed (`SELECT name,label,coef,format FROM risk_entity`)
so step 5 can state what actually changes.

## Step 4 — VALIDATE

- headers exactly match `_index.yaml` → `artifacts[].header`
- no empty `name` / `value` / `entity`; no duplicate `(entity, value)`
- `risk_value.entity` values all appear in `02-risk-entities.csv` (no orphans)
- every enumerated entity has at least one value

## Step 5 — DRY RUN, then CONFIRM

```bash
python .claude/plugins/reis-config/scripts/inject-risk.py all <csv-dir> --dry-run
```

Show the consultant a **plain-language** summary — no jargon, no table names:

```
Risk model for <CLIENT>, from <SFD file>

  Risk levels        4   (LR, MR, HR, UR)
  Risk factors      12   scored on the customer forms
  Graded values   1316   e.g. 247 countries x 5 country factors

  Changes to the live system:
    - 2 factor labels updated to match the SFD wording
    - everything else already matches

  Not configured (no factor uses them): account_type, business_activity
    -> confirmed retired, so this is expected

After injecting, check in the app: Administration > Risk > factors and levels.
```

Then ask for explicit confirmation. **Never inject without it. Never use `--auto-approve`.**

Re-running is **safe**: `risk_value` carries `UNIQUE (value, risk_entity_id)` and the injector
inserts `ON CONFLICT DO NOTHING`, so a second run reports everything unchanged. Say so — a
consultant who believes re-runs duplicate rows will reach for `--reset`, which is for repairing
levels renamed in the UI and nothing else.

> CORRECTED 2026-07-30. This section previously stated the opposite — "no unique constraint,
> re-running inserts duplicates unless `--reset`" — and `db_mapping.yaml` carried the same
> error. Verified against a live 5.22 install: 1332 rows injected twice gave
> "0 to apply, 1332 unchanged" on the second pass.

## Step 6 — INJECT

```bash
python .claude/plugins/reis-config/scripts/inject-risk.py all <csv-dir>
```

Dependency order is handled inside the injector: levels → entities → values.

## Step 7 — VERIFY

Read the database back and compare to the CSVs — do not trust the injector's own report:

```sql
SELECT count(*) FROM risk_level  WHERE is_enabled;
SELECT count(*) FROM risk_entity WHERE is_enabled;
SELECT e.name, count(v.id) FROM risk_entity e
  LEFT JOIN risk_value v ON v.risk_entity_id = e.id
  GROUP BY e.name ORDER BY e.name;
```

Per-entity counts must match `03-risk-values.csv`. Report any mismatch.

Optional UI check with Playwright: risk levels render with their colours, and a factor's value
list loads.

## Step 8 — RECORD

Update `.config-status.json` (part, when, artifact row counts, provenance path, verify result).
Report what changed and name `/config:lov` as the next part.

**Do not touch `TODO.md` unless the consultant explicitly confirms it** — per project rules a
task is only marked `[x]` on explicit confirmation. If confirmed, the WBS task is
`_index.yaml` → `parts[risk].wbs_task`, attributed to the consultant.

---

## Retiring a risk factor

Removing a factor is **not** a delete. Disabling one that is still referenced blanked ~90
customer cards on this project. The order is:

1. `is_enabled = false`
2. recalculate risk for affected customers
3. purge the stale calculations
4. only then remove its matrix rows

In the SFD, retiring is expressed by **removing the entity's row from sheet 3.2** — its value
list stays in `RSK_Lists`, unused, and step 3 reports it. Never delete a referenced factor.
