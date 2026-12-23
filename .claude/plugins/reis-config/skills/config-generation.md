# REIS configuration — how it actually works

Domain knowledge for configuring REIS from an Olfa SFD. Everything here was verified against a
live install; where a claim used to be wrong, that is called out, because those errors shipped.

> **Read `_index.yaml` first.** It is the authority on wiring: parts, SFD sheets, artifacts and
> their exact headers, injectors, audits, dependencies. This file explains *why*; the spine says
> *what*.

---

## The pipeline

```
client spec .xlsx
     │  /to-sfd-template   (separate skill, upstream of this plugin)
     ▼
Olfa SFD .xlsx  ──qcheck clean──►  THE SOURCE OF TRUTH
     │
     │  /config:<part>   one part at a time, in dependency order
     ▼
CSV · FormIO JSON · JRXML · BPMN      under modules/{module}/generated/{CLIENT}/
     │
     │  scripts/inject-<part>.py   (--dry-run first, always)
     ▼
REIS database        + BPMN deployed through the workflow engine
```

**There is no YAML intermediate.** The SFD is already structured, so a YAML staging layer was
pure copying — and it drifted from the CSVs the injectors actually read. Only `scripts/sfd_read.py`
parses the workbook; nothing else re-parses it.

**Input is XLSX, only.** Earlier versions of this file said "PDF recommended, XLSX planned". That
is inverted: the Olfa SFD is a spreadsheet with fixed numbered sheets, and narrative documents
are not read at all.

### Dependency order, and why

```
risk → lov → roles → forms → workflows → rules → queues → reports
```

- **risk** first: entity names are what form fields bind to
- **lov** before forms: dropdowns must have something to fetch
- **roles** before workflows and queues: both reference roles by name
- **forms** before workflows (task forms) and reports (input forms)
- **rules** before queues: `batch_queues.exit_rule` is a foreign key into `rules`, so a
  queue cannot be injected before the rule it exits on exists
- **reports** last: their SQL reads everything above

Each part verifies its dependencies **in the database**, not from a status file.

---

## Live truth over baked knowledge

REIS changes between versions. This plugin's own cached schema has been wrong **twice**, and both
errors reached a client. So every part grounds before generating:

1. **Live database** — real columns, enums, foreign keys, via the `delivery-db` MCP.
   On divergence from `schemas/db_mapping.yaml`: **stop**, report, propose the correction.
2. **Confluence, version-scoped** — `PROJECT.yaml → reis.version` resolved through
   `config/reis-versions.yaml`. Confluence keeps **one space per module per version**:
   KYC 5.3 is `RK6UG`, KYC 5.2 is `CBI`. Reading the wrong space answers confidently and wrongly.
3. **Only then** `.claude/knowledge/` and `templates/` — as *format* anchors, never as content.

Where Confluence and the database disagree, **the database wins** and the divergence is reported.
Each part records what it grounded on in `_provenance.<part>.json`.

> An install can be **ahead of its documentation**: this one runs Flyway migrations from a `6.0/`
> branch while Confluence documents up to 5.3. When that happens, use 5.3 as the closest published
> reference and say the documentation does not exist yet — never present it as authoritative.

---

## Deterministic generation, mandatory supervision

Mechanical parts are emitted by `scripts/sfd_to_csv.py` because routing ~1,600 graded values
through a model is slow and invites transcription errors. Judgement parts — FormIO JSON, report
SQL, BPMN, role composites — are authored by their agent.

**Scripted is not unsupervised.** A script can be pointed at the wrong sheet or silently drop
rows, and the consultant running it may not notice. Every part has a mandatory agent audit that
re-reads the SFD independently. **A discrepancy blocks** — it is never a warning to wave through.

Two rules that override convenience:

- **If the SFD is wrong, the SFD gets fixed** — stop, and have it corrected and qcheck re-run.
  Never patch around it, or the SFD stops matching what is in the database.
- **Never silently downgrade.** A removed privilege, a disabled item, or a populated value
  replaced by a blank must be stated and decided.

---

## Things that are true about REIS, and easy to get wrong

### Risk

- Columns are `name`, `label`, `risk_level_start`, `risk_level_end`, `risk_level_value`, `coef` —
  **not** `code`, `min_rate`, `max_rate`, `weight`.
- Score is a **weighted average**: `SUM(coef_i × value_score_i) / SUM(coef_i)`.
  `coef` is a **coefficient, not a percentage** — do not normalise to 100. Default `1.0`.
  Earlier versions of this file prescribed percentages summing to 100. That was wrong.
- Bands are **contiguous half-open**: `end[N] == start[N+1]`. A forcing-only level may have
  `start == end` and sits outside the ladder.
- **Retire, never delete.** `is_enabled = false`, then recalculate, purge, and only then remove
  matrix rows. Disabling a factor that was still referenced blanked ~90 customer cards on one
  delivery. A retired factor keeps its value list in `RSK_Lists`, unreferenced.
- `risk_value` has **no unique constraint** — re-running plain inserts duplicates rows.

### Forms

- `entity_type` is **`0` = non-customer, `1` = individual, `2` = organization**.
  It is **not** `0=PP, 1=PM` — that was documented for a long time and is wrong. Verified: 12
  forms sit at 0 (workflow task and report input forms), 1 at 1, 1 at 2.
- `type`: `0` onboarding · `1` workflow task · `2` report input · `8` analyst/opinion.
- Populate **both** `content` and `jsonbcontent` with the same JSON, and set `status = 1` or the
  form does not appear.
- A fetching `select` needs `dataSrc: "url"` + `valueProperty: "value"`. Include
  `template: "<span>{{ item.name }}</span>"` for `/lov/fetch/<tag>`; **omit** it for
  `/risk-value-items/items-key-value/<entity>`.
- Publishing `forms` → `form_def` (the runtime copy) is a **separate REIS action**. Injection
  alone does not make a changed form live.
- `code` is the upsert key. A different code does not rename a form — it **creates a second one**.

### The binding chain

```
customers column (physical) --calculated_form_value--> logical name
                                                       == FormIO field key
                                                       == risk_entity.name (when scored)
```

- `calculated_form_value.name` is a **column on `customers`**, not a FormIO key. `nation`,
  `citizenship`, `profession`, `nid`, `tin`, `eai_id`, `additional_countries`, `fields0..3`,
  `fax1`, `fax2` are all real columns; `country_of_residence` and `party_subtype` are logical only.
- **A row exists only where the two names differ.** `nationality` is itself a `customers` column,
  which is why it is absent from the mappings despite being scored. Absence is correct.
- **Spare columns are repurposed**: `fields0..3` carry party subtype/category/status/branch;
  `fax1`/`fax2` carry residence status/state. Never reason from a column's original name.
- **Per-form**, because one column means different things per entity type: `nation` is
  `country_of_residence` on the individual form and `country_of_registration` on the corporate one.
- **Reachability is what matters**: for every scored field, either `customers` has a column of
  that logical name, or a row maps one for that form. Otherwise the field is never populated and
  **scores nothing, with no error anywhere**.

### LOV

- Three tables: `lov_tags` (category), `lov` (values), `lov_in_tag` (composite link, **no id**,
  join key `tags_id` — not `lov_tag_id`).
- `lov.name` is the display label, `lov.value` the code, `translate` an optional second language.
- Which endpoint a dropdown uses depends on whether the field is scored: non-scored →
  `/lov/fetch/<tag>` (needs a LOV tag); scored → risk-value endpoint (needs a risk entity). A
  scored field must **not** be expected in `LOV_Lists`.
- Where an enumeration is both, the `lov.value` and `risk_value.value` codes must be **the same
  strings**.
- **No parent/child hierarchy exists.** Do not model one.

### Roles

- REIS ships **hundreds** of `type='Default'` roles (`RCS_*`, `SUBMENU_*`, `TECHNICAL_*`,
  `AgentKYC`…). Product, not client config — never recreate, export or modify one. Client config
  is the **Custom** roles plus which Defaults each aggregates.
- `composite_roles(composite, child_role)` is the aggregation. **`denied_roles` uses the same two
  column names** — not `(role_id, denied_role_id)`, which was documented *and implemented* wrong
  and would have thrown on the first non-empty denied CSV.
- Children resolve **by name**, and a missing child is **skipped silently** — so a typo grants
  nothing and says nothing.
- `technical` / `data_admin` are not in the SFD. Blank means **preserve**, never `false`, or a
  re-run strips privileges from live roles.
- Grant the **minimum**. A broad `RCS_*_ALL` satisfies the sheet and is a compliance finding.

### Workflows

Two tracks, and conflating them is the classic error:

- **BPMN** → **injected** by `inject-workflows.py` into `workflows_def`, **then deployed** by the
  consultant in the REIS editor. Two steps: injecting stores the definition, deploying is what
  makes the engine run it — never report an injected workflow as live.
  `tenancy_id` is **the module being configured** (`kyc`, not `public`), every save is a **new
  row** and **the latest row is the working definition**. Never compare BPMN by size: the deployed
  process is usually hand-built in the editor while yours comes from the SFD.
- **Recertification frequencies** → injectable. Keyed by (risk level, `client_type`), so one SFD
  rule with no customer type becomes **two rows** (1 = individual, 2 = organization). Units are
  `smallint`; `3` = months. Read the unit from the sheet — never default it.
- `workflow_config` is optional and often **empty**: an Onboarding workflow launched by a business
  rule has no row. Its absence is not a bug. `wf_type 3` = Recertification.

### Queues

- REIS **seeds one `Default` queue per `case_type`** (four of them, `type` 0/1/2/4). Product, not
  config — never recreate one.
- `type` follows `case_type`: `KYC_SCREENING_ALERT` 0 · `TRANSACTION_MONITORING_ALERT` 1 ·
  `TFS_ALERT` 2 · `DS_ALERT` 4.
- `finish_button_mode` is **derived**: hands off (`next_queue` set) = `2` move-to-next; terminal
  = `1` finish.
- `next_queue` is the next queue's **name** (text); `exit_rule` is a **rule name** resolved to
  `rules.id`. A dead-end chain or an unresolved rule leaves cases stuck **with no error**.
- Maker–checker shape: first queue hands off with `exclude_user = true` so the raiser cannot
  approve their own work; the last finishes with an `exit_rule`.

### Reports

- JRXML is stored as a **Postgres large object**: `report.binary_content` is an **oid**, not text.
  The injector creates a new LO, repoints it, and **unlinks the old one**. An earlier loader wrote
  only `name`/`type` and so deployed no body at all — it looked successful and shipped nothing.
- The manifest names the input form by **`form_code`**, resolved per install. A literal `form_id`
  is not portable (`<date-range input form code>` is id 13 on one database and anything on the next).
- SQL conventions, verified against the real schema:
  - customer name — `COALESCE(NULLIF(TRIM(CONCAT_WS(' ', first_name, last_name)),''), NULLIF(business_name,''), whole_name, '')`
  - current risk — join the **latest** `risk_calculation_result` → `risk_level`. There is **no**
    `customers.risk_level_id`.
  - post-scan only — `search_query.search_query_source = 'BATCH'`
  - match score — `search_query_result.score` · block reason — `watchlist_matches`
- **Do not invent tables.** `customer_relations`, `relation_type`, `watchlist` and
  `search_history` do not exist here; earlier drafts used them and failed.
- `report` is upserted **by name**, so a duplicate name silently overwrites.

---

## Everything above fails silently

Not one of these raises an error in REIS. A wrong enum, an unreachable field, a mismatched code, a
dead-ended queue — the configuration simply does not work, and looks configured. That is why every
part has an audit, why the cross-part invariants are checked after any change
(`/config:status`), and why nothing is injected without a dry run and an explicit confirmation.
