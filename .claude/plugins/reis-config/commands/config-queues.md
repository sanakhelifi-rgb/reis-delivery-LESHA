---
name: config-queues
description: Configure REIS post-scan alert queues and their routing chain from the Olfa SFD
plugin: reis-config
part: queues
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

# /config:queues

Configure the **alert queues** and the chain that routes a case between them.

Part **7 of 8**. Depends on `roles` and `rules` — `batch_queues.exit_rule`
is a foreign key into `rules`, so `/config:rules` must have run. Follow **`commands/_lifecycle.md`** for steps 0–8.

```
/config:queues
/config:queues --sfd path/to/SFD.xlsx
```

## What is config and what is product

REIS **seeds one `Default` queue per `case_type`** — verified live: four of them, at
`type` 0/1/2/4. They hold alerts not routed to a named queue. They are product:

- **never emit or recreate a `Default` queue** — the generator skips it by name
- client configuration is the **custom chain** on top

```sql
SELECT name, case_type, type, next_queue, exit_rule, finish_button_mode
  FROM batch_queues ORDER BY case_type, name;
```

## Enums — grounded, and never guessed

`type` follows `case_type` (verified against the seeded Defaults):

| case_type | type |
|---|---|
| `KYC_SCREENING_ALERT` | 0 |
| `TRANSACTION_MONITORING_ALERT` | 1 |
| `TFS_ALERT` | 2 |
| `DS_ALERT` | 4 |

`finish_button_mode` is **derived, not read**: a queue that hands off (`next_queue` set) is
`2` = move-to-next; a terminal queue is `1` = finish. This matches every live row.

`exiting_alert_status` (`Active` 0, `Completed` 1), `exiting_alert_sub_status`
(`for verification` 2, `completed` 4) and `finish_action_confirmation` (optional comment 0,
mandatory comment 1) were inferred from the live table. **An unmapped label is reported, never
guessed** — if the SFD uses a label not in the map, confirm the integer against the UI or
Confluence and extend `_QUEUE_*` in `sfd_to_csv.py`, recording where the value came from.

Sheets 2.5/2.6 arrive with accented French headers (`Nom`, `File suivante`,
`Exclure l'utilisateur`, `Règles de sortie`, …) — the generator maps them explicitly.

## Step 2 — generate

```bash
python .claude/plugins/reis-config/scripts/sfd_to_csv.py queues <SFD> -o modules/{module}/generated/{CLIENT}
```

Emits `csv/09-queues.csv` and `csv/10-queue-roles.csv`.

## Step 3 — audit (blocking)

- **chain integrity** — every `next_queue` names a queue that exists (in this SFD or already on
  the install). A dead-end leaves cases stuck with no error (invariant 5).
- **`exit_rule` resolves by name** to a row in `rules`. The rule itself is **not** created by
  this part — if it is missing, the injector stores NULL and the queue cannot decide a case:
  ```sql
  SELECT id, name FROM rules WHERE name = '<exit_rule>';
  ```
- every queue names a role, and that role exists — a queue nobody can work is invisible work
- no `Default` queue among the emitted rows
- **`validity` (days)**: if the SFD does not state it, REIS leaves NULL. The generator flags
  this. Confirm rather than inventing a number.
- maker–checker shape: the first queue should hand off (`finish_button_mode 2`,
  `exclude_user true` so the raiser cannot approve their own work) and the last should finish
  with an `exit_rule`. If the SFD describes maker–checker but the flags do not, say so.

## Step 5 — dry run

```bash
python .claude/plugins/reis-config/scripts/inject-queues.py all <csv-dir> --dry-run
```

Upsert key is `(name, case_type)`. Describe the chain in words — *"alerts land with X, who
passes them to Y, who decides using rule Z"* — because that is what the consultant can actually
check. Flag any change to an **existing** chain: re-routing moves live work between teams.

## Step 7 — verify

```sql
SELECT q.name, q.next_queue, q.exit_rule, r.name AS role
  FROM batch_queues q
  LEFT JOIN batch_queue_in_roles qr ON qr.queue_id = q.id
  LEFT JOIN roles r ON r.id = qr.role_id
  WHERE q.name <> 'Default' ORDER BY q.case_type, q.name;
```

Confirm the chain and role links match the CSVs, and that `exit_rule` resolved to an id rather
than NULL. Optional Playwright check: a scan alert appears in the first queue for a user holding
that role.

Next part: `/config:reports`.
