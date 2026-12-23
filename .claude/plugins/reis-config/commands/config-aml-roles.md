---
name: config-aml-roles
description: Configure REIS AML custom roles and the default roles they aggregate, from the Olfa AML SFD
plugin: reis-config
part: roles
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
  - mcp__atlassian__confluence_search
  - mcp__atlassian__confluence_get_page
---

# /config:aml-roles

Configure the client's **AML custom roles** and which REIS **default roles** each aggregates.

First AML part. No dependencies. Follow **`commands/_lifecycle.md`** for steps 0–8.
Agent: `agents/aml-roles-agent.yaml`.

**Load `skills/aml-roles.md` first** — the platform behaviour governing this part: the traps that apply, each with its provenance and the check that settles it. It is generated from `schemas/platform-traps.yaml`; the agent holds the method, the skill holds what REIS does.

```
/config:aml-roles
/config:aml-roles --sfd path/to/SFD-AML.xlsx
```

Reads sheets **8.1 Roles** and **8.2 SectionsAccess** — the AML template's numbering.
The KYC part reads 10.1 / 10.2; pointing one at the other's SFD is a hard stop, not a fallback.

## Step 0 — the question that comes before everything

AML is normally configured **after** KYC, so the install usually already carries custom roles
for the same humans under different names.

```sql
SELECT id, name, type, technical, data_admin, application_type, priorite
  FROM roles WHERE type = 'Custom' ORDER BY name;
```

Reconcile that list against 8.1 **by person, not by name**, then ask the consultant:

- **reuse** — extend the existing roles with the AML sections. One role per human.
- **separate** — a distinct AML role set. Cleaner module separation; the same human then holds
  two roles and their permissions are split across both.

There is no safe default. Injecting *separate* when the client wanted *reuse* leaves a parallel
set that has to be unpicked by hand — re-running does not undo it. Record the answer in
`_discovery.roles.json` and make sure the SFD matches the decision **before** generating.

### Greenfield install — the common case on a new engagement

If that query returns **nothing**, skip the question: there is nothing to reuse, so the roles get
created. The part still works on a completely empty install — the Default roles it aggregates are
**product-seeded**, not client data (a fresh install ships the whole `RCS_*` / `SUBMENU_*` /
`TECHNICAL_*` / `AgentAML` catalogue). Verified against an install with 0 transactions, 0
thresholds and 0 customer categories.

Two things then work the **opposite** way to a reuse delivery:

| | reuse (roles exist) | greenfield (no roles) |
|---|---|---|
| `05-roles.csv` | **do not inject** — it would overwrite `priorite` from row order and coerce blank `data_admin` to false | **must inject** — nothing creates the roles otherwise |
| blank field | *preserve* the installed value | becomes **false / NULL / 0** |

So on greenfield, set `technical`, `data_admin`, `home_page` and `priorite` deliberately for every
role. And if no user account holds the role yet, the UI check cannot be run — verify the composite
links in the database and **say the UI check was not performed**.

## The default-vs-custom rule

REIS ships **hundreds** of `type = 'Default'` roles. They are product, not client configuration:

- **never recreate, export, or modify a Default role**
- client configuration is: the **Custom** roles, plus **which Defaults each one aggregates**

For AML, aggregate the **AML** defaults — `AgentAML`, `AnalystAML`, `SUBMENU_*_AML`,
`TECHNICAL_*_AML`, `RCS_Aml*`. A KYC persona on an AML role is a silent over-grant.

```sql
SELECT name FROM roles WHERE type='Default' AND name ILIKE '%AML%' ORDER BY name;
```

## Step 2 — generate (mixed part)

```bash
python .claude/plugins/reis-config/scripts/sfd_to_csv.py roles <SFD> --module tm \
  -o modules/tm/generated/{CLIENT}
```

Emits `csv/05-roles.csv` from sheet 8.1 only.

**You author `csv/06-role-composites.csv`** (and `07-role-denied.csv` if the SFD states any).
Mapping 8.2 onto REIS's privilege catalogue needs the live role list:

1. read 8.2 — each row is a section/sub-section plus the roles that may use it
2. find the AML Default roles granting exactly that access
3. emit one `composite,child_role` row per (custom role → Default role), by **name**
4. grant the minimum that satisfies the sheet — over-granting is a compliance finding, and
   nothing in REIS will flag it

## Step 3 — audit (blocking)

- **only Custom roles are emitted.** A Default role in `05-roles.csv` is a hard stop.
- every `child_role` resolves by name on this install. A missing child is skipped by the
  injector with a warning — an unnoticed typo silently grants nothing.
- **8.1 has no `Actif` column.** Absent means active; `sfd_read` defaults it to `True`. Before
  that fix every AML role parsed as disabled and nothing complained, because the injector always
  writes `is_enabled = true`.
- **`technical` / `data_admin` / `home_page` / `application_type` are not in the SFD.** Emitted
  **blank**, and blank means *preserve what the install has* — not false. For a **new** role
  blank becomes false/NULL, so decide each deliberately.
- **`priorite`** comes from SFD row order (10, 20, 30…). Confirm the intended ordering.
- **cross-entity check:** every role named in `5.1 WF_AML`, `5.4 Queues` and `6.1 Reports`
  (Destinataire Export) must exist in 8.1. A workflow step routed to an actor the SFD never
  declares has no owner — report it, do not invent the role or reassign the step.
- **roles on the install but absent from the SFD** are *not* deleted. List them and say whether
  the SFD is incomplete or they are legitimately out of scope.

## Step 5 — dry run

```bash
python .claude/plugins/reis-config/scripts/inject-roles.py all \
  modules/tm/generated/{CLIENT}/csv --dry-run
```

Say plainly which roles are **new** versus **updated**, how many composite links are added, and
**anything a person loses access to**.

## Step 7 — verify

```sql
SELECT r.name, count(c.child_role) AS aggregates FROM roles r
  LEFT JOIN composite_roles c ON c.composite = r.id
  WHERE r.type = 'Custom' GROUP BY r.name ORDER BY r.name;
```

Counts must match `06-role-composites.csv`. Optional Playwright check: sign in as a user holding
the role and confirm the expected AML menus appear — and that nothing unexpected does.
