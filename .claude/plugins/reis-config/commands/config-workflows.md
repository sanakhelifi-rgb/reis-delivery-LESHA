---
name: config-workflows
description: Configure the REIS decision workflow (BPMN) and recertification frequencies from the Olfa SFD
plugin: reis-config
part: workflows
version: "2.0"
allowed-tools:
  - Read
  - Write
  - Glob
  - Bash
  - AskUserQuestion
  - mcp__delivery-db__query_database
  - mcp__delivery-db__get_table_schema
  - mcp__atlassian__confluence_search
  - mcp__atlassian__confluence_get_page
---

# /config:workflows

Configure the **workflows** — the Activiti BPMN process definitions — and the
**recertification frequencies**.

Part **5 of 8**. Depends on `roles` (task assignees) and `forms` (task forms). Follow
**`commands/_lifecycle.md`** for steps 0–8.

```
/config:workflows
/config:workflows --sfd path/to/SFD.xlsx
```

## Two tracks, two very different deployment paths

This is the part most often got wrong, so be explicit about which track you are on:

| Track | Artifact | How it reaches REIS |
|---|---|---|
| **BPMN processes** | `workflows/*.bpmn20.xml` | `inject-workflows.py bpmn` adds it as a **new version** in `workflows_def`, then the consultant **deploys** it in the REIS editor |
| **Recertification frequencies** | `csv/08-recertification.csv` | `inject-workflows.py recertification` (it delegates to `inject-recertification.py`, which you never call directly) |

`inject-workflows.py all <dir>` runs both tracks in one pass — that is the normal invocation.

### Injecting is step 1 of 2 — it does not put a process into service

```
1. INJECT  (this command)  the BPMN as a NEW ROW in workflows_def, named
                           WF_<process>_<YYYY-MM-DD>_<HH:MM:SS>
2. DEPLOY  (in REIS)       the consultant deploys it so Activiti picks it up
```

The row is the definition; **deploying** is what makes the engine run it. Never let a successful
injection read as a finished workflow — say the deploy is outstanding until it is confirmed.

### Tenant, and which version is live

- **`tenancy_id` is the module being configured.** KYC config lives in tenant **`kyc`**. An
  earlier version of this file said `public` — that is wrong.
- **Each save is a new row, and the LATEST row is the working definition — always.** Do not read
  an older row and compare against it; it is history. `inject-workflows.py` therefore **appends a
  version** and never rewrites an existing row: rewriting an old row would neither take effect nor
  preserve history.
- **Do not compare BPMN by size.** A deployed workflow is often hand-built in the REIS editor
  while the file here is generated from the SFD — two different tools, two different structures, so
  a byte delta measures nothing. An earlier version of this script blocked on a "suspicious shrink"
  and was simply wrong.
- `workflow_config` is optional and frequently **empty**: an Onboarding-type workflow launched
  by a business rule has no row there. Its absence is not a bug. BPMN lives in `workflows_def`,
  not `workflow_config`.

## Step 2 — generate (mixed part)

```bash
python .claude/plugins/reis-config/scripts/sfd_to_csv.py workflows <SFD> -o modules/{module}/generated/{CLIENT}
```

Emits `csv/08-recertification.csv`. **One SFD rule becomes two rows** when it names no customer
type — REIS keys a frequency by (risk level, client_type), so a rule for everyone is materialised
once for individuals (`client_type 1`) and once for organizations (`2`).

The `risk_level` column says which customers a frequency applies to. The injector links the frequency
to that level; **without the link no customer ever becomes due, and REIS reports nothing**.

Time units are `smallint`; `3` = months, confirmed live. The SFD states the period in months, so
that is what is emitted — read from the sheet's semantics, never assumed. `first_recertification = 0`
and `reconciliation_time = 1` are REIS defaults rather than SFD values, and the generator flags
them for confirmation.

**You author the BPMN** from sheets 5.1 / 6.2 / 7.3 (states) and their transitions:
- one `userTask` per human state, `candidateGroups` = the assigned role **by name**
- `serviceTask` for system states
- gateways from the transition conditions in the SFD
- each task's `formKey` = a form that the `forms` part actually deployed

## Step 3 — audit (blocking)

- every `candidateGroups` role exists: `SELECT name FROM roles WHERE name = ...`
- every `formKey` exists: `SELECT code FROM forms WHERE code = ...`
- every SFD transition appears in the BPMN, and the BPMN adds none the SFD does not state
- no state is unreachable, and every path terminates
- recertification frequencies reference declared risk levels, and each (level, client_type)
  pair appears once
- `bash .claude/validators/validate-bpmn.sh <file>`

## Step 5 — dry run and confirm

```bash
python .claude/plugins/reis-config/scripts/inject-workflows.py all <generated-dir> --dry-run
```

This covers both tracks (`bpmn` and `recertification`; run either subcommand alone if you prefer).
The BPMN dry run names the version it would add and what is already in service:

```
would add version 'WF_<decision workflow key>_2026-07-29_14:03:11' [tenant kyc]
  current version is id 47 'WF_<decision workflow key>_2026-07-12_09:41:02' (18422 bytes) -> new 16880 bytes
  note: a version is already in service. Yours supersedes it once DEPLOYED — until then
        nothing changes. If that one was built by hand in the editor, deploying this
        replaces that work.
```

**Read that note out loud to the consultant.** The byte difference is not evidence of anything, but
"deploying this replaces work someone did in the editor" very much is.

Say plainly: how many frequencies are new versus updated, and that the BPMN still needs a **manual
deploy**. Changing a recertification period changes when real customers become due for review —
state the before and after. Four problems are reported here and stop the real run before
anything is written: a risk level that does not exist (run `/config:risk` first), a name
used twice, a frequency with no risk
level and no client segment, and two frequencies for the same risk level and client type.
If it shows `is_enabled: False -> True`, someone disabled that frequency in REIS: ask before switching it back on.

## Step 6 — inject, then deploy

1. `inject-workflows.py all <generated-dir>` — adds the BPMN version(s) and the frequencies
2. **Deploy each BPMN in the REIS workflow editor** (tenant `kyc`). This is manual, and until it
   is done the newly injected version is stored but **not running**. Report it as outstanding
   until the consultant confirms it.

## Step 7 — verify

```sql
SELECT name, client_type, periodic_recertification, periodic_recertification_unit
  FROM recertification_frequency WHERE is_enabled ORDER BY name;
-- the LATEST row per process is the working definition
SELECT id, name, tenancy_id, length(workflow) AS bytes
  FROM workflows_def WHERE tenancy_id = 'kyc' ORDER BY id DESC LIMIT 10;
```

Then run `checks/recertification-links.sql`: every row it returns is a frequency with no risk level.

The `workflows_def` row appears only after the engine deployment. Optional Playwright check:
start an onboarding and confirm the first task lands in the right role's queue.

Next part: `/config:queues`.
