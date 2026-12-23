---
name: config-reports
description: Configure REIS Jasper reports (JRXML) from the Olfa SFD
plugin: reis-config
part: reports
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

# /config:reports

Configure the **Jasper reports** — one JRXML per report the SFD declares.

Part **8 of 8**, the last. Depends on `risk` and `forms`. Follow **`commands/_lifecycle.md`**
for steps 0–8.

```
/config:reports
/config:reports --sfd path/to/SFD.xlsx
```

## JRXML is a large object, not text

`report.binary_content` holds a **Postgres large object oid**, not the XML. `inject-reports.py`
creates a new large object, repoints `binary_content`, and **unlinks the old one** — without
that last step orphaned objects accumulate in `pg_largeobject`.

This is why an earlier loader appeared to work while deploying nothing: it wrote only `name` and
`type` and never stored a body.

## The input form is resolved by name

`reports-manifest.csv` carries **`form_code`**, not a raw id. A literal `form_id` is
install-specific — `<date-range input form code>` is id 13 on one database and could be anything on the
next — so the manifest names the form and the injector resolves it per install, the same way
queues resolve `next_queue` and roles resolve `child_role`. A legacy `form_id` column is still
honoured but warns.

A date-filtered report needs an input form; a snapshot report (a distribution, a current list)
needs none and leaves `form_code` blank.

## Step 2 — generate (mixed part)

```bash
python .claude/plugins/reis-config/scripts/sfd_to_csv.py reports <SFD> -o modules/{module}/generated/{CLIENT}
```

Emits `reports/reports-manifest.csv` (`file,name,type,form_code,roles`) from sheet 9.1, with
`roles` derived from 10.2 SectionsAccess. A report whose `roles` is blank injects cleanly and is
then **invisible to every user** — the dry run names those, and it is a blocking finding.

**You author the JRXML** — one file per manifest `file`, using sheet 9.2 `Report_Fields` for the
columns. Use `templates/jasper/*.jrxml` and
`.claude/knowledge/kyc-reference/reports/catalogue-fr/RP_KYC_*.jrxml` as **syntax** anchors only.

### SQL conventions — verified against the real schema

```
customer name     COALESCE(NULLIF(TRIM(CONCAT_WS(' ', first_name, last_name)),''),
                           NULLIF(business_name,''), whole_name, '')
current risk      join the LATEST risk_calculation_result -> risk_level
                  (there is NO customers.risk_level_id)
post-scan only    search_query.search_query_source = 'BATCH'
match score       search_query_result.score
block reason      subquery on watchlist_matches
alert status      CASE over the status column
```

**Do not invent tables.** `customer_relations`, `relation_type`, `watchlist` and
`search_history` do **not** exist here — earlier drafts referenced them and failed. Verify every
table and column with `get_table_schema` before writing the query, not after.

## Step 3 — audit (blocking)

- **every table and column in every report query exists.** This is the check that fails most
  often. Run each query's `FROM`/`JOIN` targets past the live schema.
- each query executes. A report that compiles but throws at run time is worse than a missing
  one, because it looks configured:
  ```sql
  SELECT * FROM ( <report query> ) t LIMIT 1;
  ```
- fields declared in the JRXML match the query's output columns
- date-filtered reports have a `form_code`; snapshot reports do not
- report names are unique — `report` is upserted **by name**, so a duplicate name silently
  overwrites
- `bash .claude/validators/validate-jrxml.sh <file>`

## Step 5 — dry run

```bash
python .claude/plugins/reis-config/scripts/inject-reports.py <reports-dir> --dry-run
```

The dry run also resolves each `form_code`, so a missing input form surfaces here. Report new
versus updated, and name any report whose query changed — a changed query changes what
compliance sees.

## Step 7 — verify

```sql
SELECT name, type, extension, binary_content IS NOT NULL AS has_body, form_id
  FROM report ORDER BY name;
```

`has_body` must be true for every report — that is the check the old loader would have failed.
Then **run at least one report in the UI** and confirm it returns rows: JRXML that injects
cleanly can still fail against real data.

## Storing the JRXML is the whole job — there is no compile step

`inject-reports.py` stores the JRXML **source**, and that is complete. **REIS compiles it at run
time.** Every report on a working install stores source only.

Do not add a `.jrxml` → `.jasper` compile step, and do not report the part as incomplete for
lacking one. An earlier version of this file called it a gap; it never was.

## A report nobody can see is the real failure

`report_in_roles` decides who sees a report. A report with no grants injects perfectly, appears in
`report`, and is **invisible to every user** — REIS does not warn, and the dry run is the only
place it surfaces:

```
! 'Updated KYC Records': no roles in the manifest — the report would be INVISIBLE to every user
```

Take that seriously. Derive the roles from **10.2 SectionsAccess** and put them in the manifest
before injecting. If the SFD genuinely does not say who should see a report, **ask** — do not grant
it to everyone, and do not leave it ungranted on the assumption someone will notice.

## Prefer `form_code` over a literal `form_id`

```
note: report 'User Audit' uses a literal form_id=13; prefer form_code so the manifest stays
      portable across installs
```

A numeric `form_id` is install-specific and points at a different form — or nothing — on the next
one. Resolve by code so the manifest survives being reused.

---

This is the last part. Once verified, run `/config:status` for the full picture across all seven.
