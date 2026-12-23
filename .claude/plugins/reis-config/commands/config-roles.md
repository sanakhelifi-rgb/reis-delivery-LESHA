---
name: config-roles
description: Configure REIS custom roles and the default roles they aggregate, from the Olfa SFD
plugin: reis-config
part: roles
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

# /config:roles

Configure the client's **custom roles** and which REIS **default roles** each one aggregates.

Part **3 of 8**. No dependencies. Follow **`commands/_lifecycle.md`** for steps 0–8.

```
/config:roles
/config:roles --sfd path/to/SFD.xlsx
```

## The default-vs-custom rule — read this first

REIS ships **hundreds** of `type = 'Default'` roles (`RCS_*`, `SUBMENU_*`, `TECHNICAL_*`,
`AgentKYC`, …). They are product, not client configuration:

- **never recreate, export, or modify a Default role**
- client configuration is: the **Custom** roles, plus **which Defaults each one aggregates**

```sql
SELECT count(*) FROM roles WHERE type = 'Default';   -- expect hundreds
SELECT name, technical, data_admin, priorite FROM roles WHERE type = 'Custom' ORDER BY name;
```

`composite_roles(composite, child_role)` is the aggregation. `denied_roles` is separation of
duties and uses **the same two column names** — `(composite, child_role)`, **not**
`(role_id, denied_role_id)`. That was documented wrong and the injector shared the error;
verified against the live schema 2026-07-28.

## Step 2 — generate (mixed part)

```bash
python .claude/plugins/reis-config/scripts/sfd_to_csv.py roles <SFD> -o modules/{module}/generated/{CLIENT}
```

Emits `csv/05-roles.csv` from sheet 10.1 only.

**You author `csv/06-role-composites.csv`** (and `07-role-denied.csv` if the SFD states any).
Mapping sheet 10.2 `SectionsAccess` onto REIS's privilege catalogue needs the live role list, so
it cannot be derived from the SFD alone:

1. read 10.2 — each row is a section/sub-section plus the roles that may use it
2. find the Default roles that grant exactly that access:
   ```sql
   SELECT name FROM roles WHERE type='Default' AND name ILIKE '%<area>%' ORDER BY name;
   ```
3. emit one `composite,child_role` row per (custom role → Default role), by **name**
4. grant the minimum that satisfies the sheet. Do not add a broad `RCS_*_ALL` because it is
   convenient — over-granting is a compliance finding, and nothing in REIS will flag it.

## Step 3 — audit (blocking)

- **only Custom roles are emitted.** A Default role in `05-roles.csv` is a hard stop.
- every `child_role` resolves by name on this install (invariant 6). A missing child is skipped
  by the injector with a warning — so an unnoticed typo silently grants nothing.
- roles are injected before composites.
- **`technical` / `data_admin` / `home_page` are not in the SFD.** The generator leaves them
  **blank**, and blank means *preserve what the install already has* — it does not mean false.
  For a **new** role blank becomes false/NULL, so decide each one deliberately: a system actor
  is normally `technical = true`; a role administering reference data needs `data_admin = true`.
- **`priorite`** is assigned from SFD row order (10, 20, 30…). Confirm the intended ordering —
  it decides which role wins when a user holds several.
- **roles present on the install but absent from the SFD** are *not* deleted, and should not be.
  List them, and say whether the SFD is incomplete or they are legitimately out of scope.

## Step 5 — dry run

```bash
python .claude/plugins/reis-config/scripts/inject-roles.py all <csv-dir> --dry-run
```

Say plainly which roles are **new** versus **updated**, how many composite links are added, and
**anything a person loses access to**. A privilege removal must never be a side effect the
consultant discovers later.

## Step 7 — verify

```sql
SELECT r.name, count(c.child_role) AS aggregates FROM roles r
  LEFT JOIN composite_roles c ON c.composite = r.id
  WHERE r.type = 'Custom' GROUP BY r.name ORDER BY r.name;
```

Counts must match `06-role-composites.csv`. Optional Playwright check: sign in as a user holding
the role and confirm the expected menus appear — and that nothing unexpected does.

Next part: `/config:forms`.
