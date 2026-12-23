---
name: config-aml-queues
description: Configure the REIS AML queue-based alert handling chain — queues, case type versions, task forms and access modes — from the Olfa AML SFD
plugin: reis-config
part: aml-queues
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
  - mcp__atlassian__confluence_get_page_children
---

# /config:aml-queues

Configure the client's **queue-based alert handling chain** — how an AML alert reaches a human,
who may act on it, and what they can edit.

Fourth AML part, **after `/config:aml-indicators`**. Follow **`commands/_lifecycle.md`** for
steps 0–8. Agent: `agents/aml-queues-agent.yaml`.

**Load `skills/aml-queues.md` first** — the platform behaviour governing this part: the traps that apply, each with its provenance and the check that settles it. It is generated from `schemas/platform-traps.yaml`; the agent holds the method, the skill holds what REIS does.

```
/config:aml-queues
/config:aml-queues --sfd path/to/SFD-AML.xlsx
```

Reads **5.4 Queues**, **5.5 QueueRules**, **5.6 CaseConfigurations**,
**5.7 CaseTaskAccessModes** and **5.2 AML_Forms** (older SFDs: `5.2 WF_AML_Forms`) — all five
through `sfd_read`, so they all appear in the run's `_provenance.sheets_read`.

## A queue chain is a maker-checker control with no workflow

```
analyst queue  --next_queue-->  director queue  --> archived on completion
```

No BPMN. Four settings carry the whole control, and **each fails silently**:

| setting | when it is wrong |
|---|---|
| `next_queue` | the case never moves |
| `exclude_user` | one person can be maker *and* checker — the control does not exist |
| `exit_access_mode` | the case hops but keeps the **previous** mode, so the checker gets EDIT on the maker's form and VIEW on their own |
| roles | a queue with no role is invisible to **everyone**, administrators included |

**If `5.1 WF_AML` and `5.5 QueueRules` are empty, that is the queue-based model** — not an
incomplete SFD. Do not offer to fill them in.

## Six tables, in dependency order

| # | table | what it is |
|---|---|---|
| 1 | `batch_queues` | the queue |
| 2 | `batch_queue_in_roles` | who may work it |
| 3 | `case_config` | a case type **version** |
| 4 | `forms` | task forms (`type = 8`) |
| 5 | `case_config_task` | the task list of **one** version |
| 6 | `case_access_mode` + `case_config_task_permission_level` | EDIT/VIEW per (mode, task) |

`batch_queues.exit_access_mode` is an FK into `case_access_mode`, so the injector sets it in a
**final stage** that runs after those rows exist.

## The five failures this part actually produces

Every one injected cleanly, reported success, and was wrong in the UI.

1. **Queue names are not unique.** A REIS install seeds one queue called `Default` **per case
   type**. Resolving by name alone returns the lowest id — configuring the DS `Default` once
   rewrote the **TFS** one, `case_type` and `type` overwritten, every diff line plausible.
   Always resolve by `(name, case_type)`.
2. **A `case_config` row is a version**, and task rows belong to **one** version. Creating a new
   version and retiring the old leaves the new one with **no tasks** unless they are copied
   forward. The UI's "create a draft copy" duplicates the task list; injecting a bare row does not.
3. **Permissions are per (mode, task), not per mode.** An existing mode still needs new tasks
   granted. Adding a task to a live case config is the *normal* way this config grows, and a task
   with no permission row is invisible to that role.
4. **A DS case lands in the seeded `Default` queue for its case type.** **There is no setting
   that redirects it** — `initial_queue` exists in no table. Either that `Default` queue becomes
   the first step of the DS chain, or new DS cases never reach a custom queue. **Ask.**

   The hop **is** automatic, but not on "the director confirmed". Per Confluence *About a DS
   case* (UGA5 `1704591388` v5), **two** conditions must both hold:

   1. the **AML case is finalized** (completed), **and**
   2. at least one linked alert carries the status **`Requires-ds`**

   Then: if an **unactioned DS case already exists for that customer** the alerts are **merged**
   into it; otherwise a **new** DS case is generated with those alerts, and the documents
   justifying `Requires-ds` are attached automatically.

   Either condition alone raises nothing. Alerts sitting at `Requires-ds` in a case nobody
   finalized produce no DS — which reads exactly like a broken chain and is correct behaviour.
   **Check both halves before calling it a fault.** And because of the merge step, a second
   finalized case does not reliably produce a second DS — never size DS volumes one-per-TM-case.
5. **`batch_queues.description` is `varchar(255)`.** Over-long text raises at write time only, so
   a dry run passes and the real run aborts the stage part-way — after later stages have applied.
   Shorten the SFD; never truncate silently.

## Two things the schema cannot show you

**An exit rule overrides the queue.** If a queue rule calls `set_status`, `set_alert_sub_status`
or `move_to`, that value is used **instead of** the queue's *Exiting alert status*, *sub-status*
or *Next queue* (RKYC5 `993263648` v22). A queue whose configured `next_queue` is contradicted by
its own exit rule is not a conflict any database read will reveal.

**`exit_access_mode` is undocumented.** It appears in no Confluence page found — not the queue
properties table, not the access-modes tab — yet the column exists, the seeded KYC analyst queue
uses it, and leaving it unset inverts the checker's permissions. Treat it as **install-verified
only**, and say so at handover: an undocumented setting the configuration depends on is a support
risk the client should hear about rather than discover.

## The SFD and the product use different words

Confluence and the SFD label the same three settings differently. The injector's maps are
install-derived and produce working queues, but the two audiences read different words:

| setting | Confluence | SFD / injector |
|---|---|---|
| Exiting alert status | `Active` \| `Completed` | `Pending` \| `Completed` |
| Exiting alert sub-status | `new` \| `in progress` \| `for verification` \| `completed` \| `escalated` | `pending` \| `completed` |
| Finish button mode | `During Processing` \| `After Processing Completion` | `After Processing All Alerts` \| `After Processing One Alert` |

Report it; don't silently "correct" either side. Confirm which integer each documented label maps
to **on the install** before touching a map.

## Where the documentation actually lives

Queue and case-type configuration are documented in the **KYC** space, not the AML one — both are
managed from the Reis KYC module ("in order to manage case types in Reis AML, installing Reis KYC
is required"). Searching only the AML space finds the pages that *use* queues and none of the
pages that *configure* them.

## Decision options that do nothing

A decision list on a task form (*Confirm / Reject / Require additional information*) is **data**.
Selecting an option moves, reopens and reassigns nothing — a queue chain runs one way and there
is no back-route.

Whenever the SFD names an option implying an action, **ask what it should do**:

- record it only, and the checker re-assigns by hand
- an exit rule that routes on it — but the rule must read a **form field key**, which is the
  fragile construct, not a product variable
- drop the option

Then state the answer in the handover, so nobody trains users to expect a case to move by itself.

## Step 2 — generate

```bash
python .claude/plugins/reis-config/scripts/sfd_to_csv.py aml-queues <SFD> --module tm \
  -o modules/tm/generated/{CLIENT}
```

Emits `csv/40-queues.csv` and `csv/46-task-forms-sfd.csv` (the 5.2 slice — the agent's
worksheet, not injectable: a field list is not a FormIO form). **5.6 and 5.7 are authored by the
agent**, because resolving a task label needs the live `case_task` catalogue — task types cannot
be created, only used.

### Vocabulary

Queue and access-mode labels resolve through `scripts/aml_vocab.py`, keyed on the **Olfa
template's own LOV** — the same list `aml-spec-checker` validates against, so a qcheck-clean SFD
is one the injector accepts. Generation reports every problem in one pass; injection refuses to
write:

| Outcome | Generation | Injection |
|---|---|---|
| `verified` | silent | writes |
| `legacy` | reports the template equivalent | writes, and reports it every run until the SFD is fixed |
| `ungrounded` (valid label, integer never confirmed) | reports | **stops** — or keeps the installed value on a queue that already exists |
| `unknown` (not a template value) | reports | **stops** — fix the SFD, never add a mapping |

Do not add a label map anywhere else. One table, provenance on every entry.

## Step 3 — audit (blocking)

- **Every queue resolved by `(name, case_type)`.** Report any name that collides with a seeded one.
- **Every chained queue has an exit access mode and an excluded user** — or is reported as not
  having them, with what that means.
- **Every task label in 5.7 resolves** to a task type on the install. An unresolved label blocks;
  a *wrong* match is worse, because no match is reported and a wrong one is not.
- **Exactly one enabled `case_config` per case type**, and it has its full task list.
- **The access-mode matrix is stated in full**, mode by task, before injection. An inverted grant
  is invisible afterwards.
- **Somebody holds the checker role.** If nobody does, the chain cannot be exercised at all — and
  it looks like a queue bug rather than a user-administration gap.
- **Form codes match** what the tasks reference. A mismatch injects fine and the task opens nothing.

## Step 5 — dry run

```bash
python .claude/plugins/reis-config/scripts/inject-aml-queues.py all \
  modules/tm/generated/{CLIENT}/csv --dry-run
```

Stages run in order: `queues → queue-roles → case-configs → forms → case-tasks → access-modes →
queue-exit-modes`. Read the field diffs — a `case_type` change on a queue means the wrong row was
matched, and that is destructive.

## Step 6 — inject

`--skip-existing` leaves anything already on the install untouched.

## Step 7 — verify

```sql
SELECT q.name, q.case_type, q.is_enabled, q.next_queue, q.exclude_user,
       am.name AS exit_mode, string_agg(r.name, ';') AS roles
  FROM batch_queues q
  LEFT JOIN case_access_mode am ON am.id = q.exit_access_mode
  LEFT JOIN batch_queue_in_roles br ON br.queue_id = q.id
  LEFT JOIN roles r ON r.id = br.role_id
 GROUP BY q.id, q.name, q.case_type, q.is_enabled, q.next_queue, q.exclude_user, am.name
 ORDER BY q.case_type, q.id;

SELECT c.case_type, am.name AS mode, t.display_order, ct.task_type,
       p.permission_level, t.parameters
  FROM case_config c
  JOIN case_config_task t ON t.config_id = c.id
  JOIN case_task ct ON ct.id = t.task_id
  JOIN case_access_mode am ON am.config_id = c.id
  LEFT JOIN case_config_task_permission_level p
         ON p.case_access_mode_id = am.id AND p.case_config_task_id = t.id
 WHERE c.is_enabled = true
 ORDER BY c.case_type, am.name, t.display_order;
```

A NULL `permission_level` is a task **invisible** to that role.

Then walk one case end to end: create it, complete the maker step, and confirm it arrives in the
checker queue **carrying the checker's access mode** — not the maker's.

## Testing the chain with one account

`exclude_user` bars whoever handled a case from seeing it in the next queue — so a single tester
cannot walk a case end to end. Two things to know:

- the exclusion is **also stamped on the case** as `cases.excluded_user` when it hops, and that
  stamp **persists** after the queue flag changes; turning the flag off does not free cases that
  already moved
- turning it off **removes the four-eyes control**. Restore it by re-running the `queues` stage —
  the SFD still says `true`, so the injector puts it back with nothing to hand-edit

Prefer two accounts. If the checker role has no holder, that is a user-administration task, not a
configuration one.

Next part: reports (`6.1 Reports`).
