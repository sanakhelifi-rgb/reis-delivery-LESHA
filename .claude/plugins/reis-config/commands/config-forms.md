---
name: config-forms
description: Configure REIS customer and task forms (FormIO) and their calculated-value bindings
plugin: reis-config
part: forms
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

# /config:forms

Configure the **FormIO forms** — customer onboarding forms plus the workflow task forms —
and the **`calculated_form_value` bindings** that connect stored customer data to the names
the risk engine scores.

Part **4 of 8**. Depends on `risk` and `lov` already being injected: a form's scored field
must match a risk entity name, and its dropdowns fetch LOV tags that have to exist.

The steps below are this part's worked version of **`commands/_lifecycle.md`** (0 → 8, including
the 1b discovery hard stop). Where they are silent, the lifecycle governs.

```
/config:forms
/config:forms --sfd path/to/SFD.xlsx
```

This is the first **agent-authored** part. The two manifests are emitted deterministically;
the FormIO JSON is written by you, because panel layout, conditionals and select endpoints
are judgement, not transcription.

---

## The binding chain — understand this before writing anything

```
customers column (physical)  --calculated_form_value-->  logical name
                                                          == FormIO field key
                                                          == risk_entity.name (when scored)
```

- `calculated_form_value.name` is a **column on `customers`**, *not* a FormIO key.
  Verified: `nation`, `citizenship`, `profession`, `nid`, `tin`, `eai_id`,
  `additional_countries`, `fields0..3`, `fax1`, `fax2` are all real `customers` columns.
- `calculated_form_value.calculated_value` is the **logical** name — which is what the
  FormIO field is keyed on, and what `risk_entity.name` equals for scored fields.
- **A row is only needed when the two names differ.** `nationality` is itself a `customers`
  column, so it needs no row — which is why it is absent from sheet 4.3 despite being scored.
- REIS **spare columns are repurposed**: `fields0..3` carry party subtype/category/status/
  branch; `fax1`/`fax2` carry residence status/state. Never assume a column's original meaning.
- The same column means different things per form: `nation` → `country_of_residence` on the
  individual form but `country_of_registration` on the corporate one. Hence per-form mapping.

**What actually matters is reachability:** for every risk entity bound to a form, either
`customers` has a column of that exact name, or a row maps some column to it *for that form*.
If neither holds, the field is never populated and **silently scores nothing** — no error is
raised anywhere in REIS. This is the single most important thing to verify.

---

## Step 0 — PRECHECK (hard stop on failure)

As `/config:risk`, plus:

| Check | If it fails |
|---|---|
| `risk` part injected — `SELECT count(*) FROM risk_entity WHERE is_enabled` | Stop: run `/config:risk` first; fields would bind to nothing |
| `lov` part injected — `SELECT count(*) FROM lov_tags` | Stop: run `/config:lov` first; dropdowns would be empty |

## Step 1 — GROUND (never skip)

1. **Live schema** — `get_table_schema` for `forms`, `calculated_form_value`, **and
   `customers`** (you need its real column list to check reachability), plus `get_foreign_keys`
   on `calculated_form_value`. Compare with `db_mapping.yaml`; **on any difference, STOP** and
   report.
2. **Confluence** — spaces resolved from `reis.version`; topics: customer form, form builder,
   formio, customer card.
3. Then `templates/forms.yaml` and `.claude/knowledge/kyc-reference/forms/fiche-*.formio.json`
   as **format** anchors — never as content.

## Step 1b — DISCOVER (ask before you build; hard stop)

This is the part where discovery earns its keep: a form that renders perfectly and scores nothing
looks configured to everyone, including the client.

1. Read `agents/_discovery.md`, then run the `discovery.probes` in `agents/forms-agent.yaml`:
   the live-forms probe (`type` 8 vs 1 is a silent failure — an opinion form filed as a task form
   sits where the queue never looks), the **reachability probe** against `customers` columns, and
   the existing `calculated_form_value` rows.
2. Reconcile the live forms against sheet 4.2 in both directions, by `code` — `code` is the
   upsert key, so a code that differs from an existing form's **creates a duplicate** rather than
   updating it.
3. Put every `discovery.ask_about` trigger to the consultant with `AskUserQuestion`: a form
   enabled on the install but absent from 4.2, a form declared in 4.2 but disabled on the install
   (a real delivery had four declared-and-disabled EER forms alongside four different enabled
   ones — which set is intended is not yours to decide), and any scored field that is not
   reachable from `customers`.
4. Record answers in `_discovery.forms.json` next to the provenance file.

**HARD STOP:** `open` in `_discovery.forms.json` must be empty before you author any FormIO JSON.

## Step 2 — GENERATE

**2a. Manifests (deterministic):**

```bash
python .claude/plugins/reis-config/scripts/sfd_to_csv.py forms <SFD> -o modules/{module}/generated/{CLIENT}
```

Emits `forms/forms-manifest.csv` and `forms/form-calculated-values.csv`.

**2b. FormIO JSON (you author it)** — one file per `file` in the manifest, from that form's
sections and fields in sheet 4.2. Rules that are non-negotiable, all validated live:

- field `key` = the SFD field key, which for scored fields **is** the risk entity name
- a fetching `select` needs `dataSrc: "url"` and `valueProperty: "value"`
  - LOV endpoint `/lov/fetch/<tag>` → include `template: "<span>{{ item.name }}</span>"`
  - risk-value endpoint `/risk-value-items/items-key-value/<entity>` → **omit** `template`
- panels mirror the SFD sections, in the SFD's order
- `required` comes from the sheet; never invent stricter validation than the SFD states
- PII fields carry `"encrypted": true` in custom properties (project rule)

Write `_meta` provenance into each JSON, then append `confluence_pages` and `tables_verified`
to `_provenance.forms.json`.

## Step 3 — REVIEW (agent audit; a discrepancy BLOCKS)

Read the SFD yourself and audit independently:

```bash
python .claude/plugins/reis-config/scripts/sfd_read.py <SFD> --part forms --format json
```

**a. Enums.** `entity_type` is `0`=non-customer, `1`=individual, `2`=organization — **not**
the old `0=PP/1=PM`.

`type` is `0` onboarding, `1` workflow task, `2` report input, **`8` alert-queue opinion form**.

Type `8` is easy to get wrong: an opinion form attached to a screening queue (the analyst and
director decision forms) is **not** a workflow task form. Filing one as type `1` puts it where the
queue will never find it, and nothing reports the mismatch. Confirm against the live install
rather than inferring from the SFD's wording:

```sql
SELECT id, code, name, type, entity_type, is_enabled FROM forms ORDER BY type, id;
```

**b. Reachability of every scored field** — the check that matters most. For each field with
`is_risk_entity`, confirm one of:
- `customers` has a column named exactly like the logical name, **or**
- `form-calculated-values.csv` has a row for that form mapping a column to it.

Anything failing this **silently scores nothing**. Report it as blocking.

**c. Form codes vs what is already deployed.** `code` is the DB upsert key, so a code that
differs from an existing form **creates a second form** instead of updating it:

```sql
SELECT code, entity_type, type, status, is_enabled FROM forms ORDER BY code;
```

For every manifest code, classify and report:
- **exists, enums match** → will update. Fine.
- **exists, enums differ** → say exactly what changes.
- **absent, but a form clearly serves the same purpose under another code** → STOP. This
  would duplicate. Ask whether to align the manifest code to the existing one or retire the
  old form. Do not guess.
- **absent entirely** → a genuinely new form. Confirm that is intended.

**d. Coverage.** Forms declared in 4.2 but never built are a real gap — list them.

**e. Resolve every generator warning** (duplicate codes, unknown category, a 4.3 mapping for a
form 4.2 does not declare, a column mapped twice on one form). None may be left unexplained.

If the SFD itself is inconsistent, **stop and ask the consultant to fix the SFD and re-run
qcheck.** Do not patch around it here.

## Step 4 — VALIDATE

- `bash .claude/validators/validate-formio.sh <each .formio.json>`
- manifest headers exactly match `_index.yaml` → `artifacts[].header`
- every `file` in the manifest exists on disk, and every JSON is listed in the manifest
- each JSON parses, has `display: "form"` and a non-empty `components`
- no duplicate field `key` within a form

## Step 5 — DRY RUN, then CONFIRM

```bash
python .claude/plugins/reis-config/scripts/inject-forms.py all modules/{module}/generated/{CLIENT} --dry-run
```

Plain-language summary — say which forms are **new** versus **updated**, because that is the
consequence a consultant most needs to see:

```
Forms for <CLIENT>, from <SFD file>

  Updated (already in the system)     6
  NEW (will be created)               3   scan-process, scan-validate, update-info
  Field bindings for risk scoring    19

  Careful: "update-info" does not exist, but "recert" does and serves the same
  purpose. Injecting as-is leaves TWO recertification forms.
  -> align the code, or retire the old form first.

After injecting, check in the app: the form opens, dropdowns load, and a scored
field shows a risk contribution.
```

Then ask for explicit confirmation. **Never inject without it. No `--auto-approve`.**

## Step 6 — INJECT

```bash
python .claude/plugins/reis-config/scripts/inject-forms.py all modules/{module}/generated/{CLIENT}
```

Writes `forms` (both `content` and `jsonbcontent`, `status = 1`) and `calculated_form_value`.

**Publishing `forms` → `form_def` (the runtime copy) is a SEPARATE REIS action.** Injection
alone does not make a changed form live. Say so explicitly — this surprises people.

## Step 7 — VERIFY

```bash
python .claude/plugins/reis-config/scripts/verify-forms.py modules/{module}/generated/{CLIENT}/forms --check-db
```

Then read back and confirm:

```sql
SELECT code, entity_type, type, status FROM forms ORDER BY code;
SELECT f.code, c.name, c.calculated_value FROM calculated_form_value c
  JOIN forms f ON f.id = c.form_id ORDER BY f.code, c.name;
```

`calculated_form_value` row count must equal `form-calculated-values.csv`. Optional Playwright
check: the form renders, a LOV dropdown populates, a scored select offers its risk values.

## Step 8 — RECORD

Update `.config-status.json`. Report new-vs-updated forms and any unbuilt form from 4.2.
Name `/config:workflows` as the next part.

**`TODO.md` only on explicit confirmation** — WBS task from
`_index.yaml` → `parts[forms].wbs_task`.
