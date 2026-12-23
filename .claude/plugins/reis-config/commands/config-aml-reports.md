---
name: config-aml-reports
description: Configure REIS AML regulatory and operational reports (JRXML) from the Olfa AML SFD
plugin: reis-config
part: aml-reports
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
  - mcp__atlassian__confluence_get_page_children
---

# /config:aml-reports

Configure the client's **AML reports** — the regulatory and operational extracts compliance
actually hands to a regulator or a committee.

Fifth AML part, **after `/config:aml-queues`**. Follow **`commands/_lifecycle.md`** for steps 0–8.
Agent: `agents/aml-reports-agent.yaml`.

**Load `skills/aml-reports.md` first** — the platform behaviour governing this part: the traps that apply, each with its provenance and the check that settles it. It is generated from `schemas/platform-traps.yaml`; the agent holds the method, the skill holds what REIS does.

```
/config:aml-reports
/config:aml-reports --sfd path/to/SFD-AML.xlsx
```

Reads **6.1 Reports**, **6.2 Report_Fields** and **8.2 SectionsAccess**.

## The catalogue is the basis — do not re-author the SQL

`.claude/knowledge/tm-reference/reports/` holds **RP_AML_1..11**: a JRXML in `catalogue-fr/` and a
**bilingual FR/EN spec** in `specs/`. Each JRXML is 300–1000 lines of product-vetted SQL against
the REIS schema.

**That SQL is the judgement in a report; the labels are not.** So the catalogue file is the basis
and only the human-visible strings change:

1. `<staticText>`'s `<text><![CDATA[…]]></text>` — column and title labels
2. SQL `THEN '…'` / `ELSE '…'` literals — values the report **displays**

**Match whole strings, never substrings.** `Type`, `Nom` and `Client` appear inside column names,
field names and SQL identifiers; a loose replace rewrites the query silently. After translating,
**re-parse as XML and compare the queryString / field / staticText counts** against the source — a
translation that damaged the structure must fail there, not at injection.

A report with **no catalogue entry** means authoring new report SQL. Say so and ask: the
consultant must know which reports are product-vetted and which are yours.

## Four things that inject cleanly and are wrong

1. **`report.type` is the REIS module name, not the folder name.** This repo says `modules/tm`;
   REIS stores `'aml'`. Emitting the folder name puts `tm` in the manifest — it injects perfectly
   and the report is **invisible in the module**, because nothing in REIS answers to `tm`. The
   emitter maps `kyc→kyc, tm→aml, ts→tfs` and reports an unmapped module rather than passing the
   folder name through. **Confirm the value on the install** — it is undocumented, and an install
   holding only one module's reports cannot confirm it by example.
2. **A report with no role grant is invisible to everyone.** The injector writes `report_in_roles`
   alongside the body for exactly this reason.
3. **`Destinataire Export` is not an access grant** — it's the address a scheduled export is sent
   to. Access comes from the SectionsAccess matrix.
4. **JRXML is a Postgres large object** (`report.binary_content` is an oid), never text in
   `report.content`.

## The fields sheet may be boilerplate

If every report in 6.2 carries the **same** fields, the template default was never filled in — a
scan-status report and an indicator-statistics report cannot have identical columns. Build from
the catalogue specs and **offer to back-fill 6.2** from the same source, so the SFD ends up
describing what was delivered.

Leave `Source Données` / `Clé API Reis` **empty** for a JRXML report. These read SQL against the
schema; they do not resolve engine API keys, so a filled-in `customer.kycId` describes a mechanism
the report does not use.

## Step 2 — generate the manifest

```bash
python .claude/plugins/reis-config/scripts/sfd_to_csv.py reports <SFD> --module tm \
  -o modules/tm/generated/{CLIENT}
```

Emits `reports/reports-manifest.csv` only. **The JRXML are authored by the agent**, one per `file`.

## Step 3 — audit (blocking)

- every report mapped to a catalogue entry, and the mapping **stated** — a close-sounding title is
  not a match
- every JRXML re-parsed as XML with structural counts matching its source
- `type` confirmed against the install
- every report granted to at least one role, and **somebody holds that role**
- reports on the install that 6.1 does not mention, reported both ways

## Step 5 — dry run

```bash
python .claude/plugins/reis-config/scripts/inject-reports.py \
  modules/tm/generated/{CLIENT}/reports --dry-run
```

The dry run names each report that would land **ungranted**.

## Step 7 — verify

```sql
SELECT r.id, r.name, r.type, r.extension, r.is_enabled,
       (r.binary_content IS NOT NULL) AS has_body,
       string_agg(ro.name, ';') AS roles
  FROM report r
  LEFT JOIN report_in_roles ir ON ir.report_id = r.id
  LEFT JOIN roles ro ON ro.id = ir.role_id
 GROUP BY r.id, r.name, r.type, r.extension, r.is_enabled, r.binary_content
 ORDER BY r.type, r.id;
```

Then open one in the AML UI and generate it. A report that lists but returns nothing usually means
the SQL references a table the client's integration has not filled — which is a **stock** finding,
not a report defect. Say which it is.
