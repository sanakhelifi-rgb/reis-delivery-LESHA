# REIS Delivery Repo — Consultant Guide

> How to use this repo, what it does for you, and where the time goes.
> Read top to bottom the first time. After that, use the cheat sheet at the end.
>
> This is the **one** orientation document. For depth on a specific mechanism see
> `docs/HOWTO-framework-guide.md`. Claude reads `CLAUDE.md` on its own.

---

## 1. What this repo is

**A REIS delivery, run as a repository.** Every artifact a client engagement produces —
specifications, configuration, test plans, sign-offs — lives here, in one place, versioned.
From the first kickoff meeting to the final handover. Not a config tool: **the delivery itself.**

It is **not** a software project. We do not write REIS. We *configure* it: forms, workflows,
risk models, rules, queues, reports. This repo is the machine that turns a client's
specification into that configuration, and proves it landed correctly.

Three things live side by side:

| | What it holds |
|---|---|
| **The work** | `modules/{kyc,tm,ts}/` — specs, config, UAT, reviews, per module |
| **The machine** | `.claude/` — the plugins, skills, rules and knowledge that do the work |
| **The paperwork** | `docs/`, `TODO.md`, `PROJECT.yaml` — deliverables, the 215-task plan, project identity |

---

## 2. Why you want it (the honest pitch)

**One document in, a configured platform out.**

You fill in Olfa's SFD template. The repo turns it into every artifact REIS needs, injects them,
and verifies them. On a recent delivery that meant:

| From the SFD | Produced |
|---|---|
| sheet `RSK_Lists` | **1,316** graded risk values |
| sheets 3.1 / 3.2 | 4 risk levels, 12 risk factors |
| sheet 10.1 / 10.2 | 6 roles, 64 permission links |
| sheet 4.2 / 4.3 | FormIO forms + 19 scoring bindings |
| sheet 9.1 | 15 Jasper reports with visibility grants |

Nobody typed 1,316 rows. Nobody hand-wrote an INSERT.

**But the real saving is not the typing.** It is the errors you never have to hunt.

REIS fails *quietly*. A rule in the wrong family never fires. A report granted to no role is
invisible. A scored field pointed at the wrong endpoint renders an empty dropdown. None of these
raise an error — they surface months later, in an audit. This repo checks for exactly those,
before you inject.

> Real example from a past delivery: the **High-Risk Clients List** was returning
> **8 customers**. The correct answer was **64** — 56 customers a compliance officer had
> manually escalated were missing, because the report ranked by date instead of respecting the
> manual override. The report ran fine. It just quietly under-reported. The tooling found it.

---

## 3. Your first ten minutes

```bash
# 1. Set the project up (once, on a fresh clone)
bash scripts/run/init-project.sh      # writes PROJECT.yaml, creates modules/

# 2. Install the toolkit's third-party libraries (once, per machine)
python -m pip install -r .claude/plugins/reis-quality-checks/requirements.txt

# 3. Is my machine set up?
bash scripts/run/verify-setup.sh      # expect: N passed, 0 failures
./qcheck doctor                       # must exit 0

# 4. Where are we, and what next?
/project-status                       # progress per module and chantier
/next-task                            # respects dependencies and your role
```

Fill in your credentials before step 3 — see §4. If `verify-setup.sh` reports failures, fix
those first; everything else assumes it passes.

**Two things `PROJECT.yaml` must have** before any configuration:
- `project.short_code` — names your artifact folder. Keep it short and stable (`ACMEBANK`, not
  `ACME_BANK_INTERNATIONAL`); it must not change once artifacts exist
- `reis.version` — decides which Confluence space gets read (5.3 and 5.2 are *different spaces*).
  `init-project.sh` sets it from the manifest; if you wrote `PROJECT.yaml` by hand, check it —
  a blank `reis.version` hard-stops the first `/config:` command

---

## 4. The five connections (MCP)

The repo does not work alone. It talks to five live systems.

```
                        ┌──────────────────┐
                        │    THE REPO      │
                        └────────┬─────────┘
                                 │
        ┌──────────────┬─────────┼─────────┬──────────────┐
        ▼              ▼         ▼         ▼              ▼
  ┌───────────┐  ┌──────────┐ ┌──────┐ ┌────────┐  ┌───────────┐
  │ REIS      │  │ Confluence│ │ REIS │ │ REIS   │  │  Postman  │
  │ DATABASE  │  │  + Jira   │ │ AML  │ │  UI    │  │           │
  └───────────┘  └──────────┘ └──────┘ └────────┘  └───────────┘
   delivery-db     atlassian   reis-aml  playwright    postman
```

| Connection | What it is for |
|---|---|
| **delivery-db** | reads and writes the REIS database — the platform we configure |
| **atlassian** | REIS product documentation in Confluence, and Jira tickets |
| **reis-aml** | the AML engine — rule testing, thresholds, transaction analysis |
| **playwright** | drives the REIS screens in a real browser, for testing |
| **postman** | the REIS API collections, for integration work |

**Why it matters:** the repo never guesses what REIS looks like. It asks the real database and
the real documentation *for your version*, every time.

### Setting them up

All five are declared in `.mcp.json` — **you do not edit that file.** You supply your own
credentials, once, in `.claude/settings.local.json`, which ships blank and ready to fill:

```jsonc
{
  "env": {
    "DATABASE_URL":                 "postgresql://user:pass@host:5432/dbname",
    "REIS_AML_MCP_JAR_PATH":        "C:/MCPs/reis-aml-mcp-x.y.z.jar",
    "REIS_AML_DATASOURCE_URL":      "jdbc:postgresql://host:5432/dbname",
    "REIS_AML_DATASOURCE_USERNAME": "user",
    "REIS_AML_DATASOURCE_PASSWORD": "...",
    "ATLASSIAN_USERNAME":           "you@vneuron.com",
    "ATLASSIAN_API_TOKEN":          "...",
    "REIS_KYC_URL":                 "http://host:port/kyc",
    "REIS_AML_URL":                 "http://host:port/aml",
    "POSTMAN_API_KEY":              ""
  },
  "enabledMcpjsonServers": ["delivery-db", "reis-aml", "atlassian", "playwright"]
}
```

`enabledMcpjsonServers` is the on/off switch. `postman` ships declared but **not** enabled —
add it to that list, and fill `POSTMAN_API_KEY`, only if you are doing API integration work.

**Use exactly these names.** `.mcp.json` maps them onto whatever each server expects — it feeds
`REIS_AML_DATASOURCE_URL` into the JAR's `SPRING_DATASOURCE_URL`, for instance. Set
`SPRING_DATASOURCE_URL` here instead and it resolves to nothing: `reis-aml` fails to start with
no useful error. The authoritative list is the `${...}` names inside `.mcp.json`.

```
   .mcp.json                    shared, committed    ← never put a secret here
   .claude/settings.local.json  yours, git-ignored   ← your credentials live here
```

**Never put a credential in `.mcp.json`.** It is committed, so anything in it is shared with
everyone and stays in the history. Leave a key blank to disable that server.

Not every connection is needed for every job. Configuration needs **delivery-db** and
**atlassian**; testing adds **playwright**.

---

## 5. The one workflow that matters

```
   client spec (their format, any shape)
        │
        │   /to-sfd-template          ← you fill Olfa's SFD, guided
        ▼
   SFD .xlsx  ──► qcheck must be clean ──►  THE SOURCE OF TRUTH
        │
        │   /config:<part>            ← one part at a time, in order
        ▼
   artifacts under modules/{module}/generated/{CLIENT}/
        │
        │   inject-<part>.py --dry-run, then for real
        ▼
   REIS database
```

**The SFD is the only input.** If something is wrong in the config, it gets fixed *in the SFD*
and regenerated — never patched downstream. That is what keeps the specification and the platform
telling the same story at go-live.

`/to-sfd-template` also creates `reis-quality-toolkit/` on its first run for a client — that
folder holds your qcheck workspace and inputs, and is not in a fresh clone.

### Run the parts in this order

```
/config:risk   /config:lov   /config:roles   /config:forms
/config:workflows   /config:rules   /config:queues   /config:reports
/config:status        ← after any part: checks the parts still agree
```

The order is not a suggestion — later parts reference earlier ones by name. Rules must precede
queues because a queue's exit rule is a foreign key into `rules`.

AML has its own set, in its own order:

```
/config:aml-roles   /config:aml-segments   /config:aml-indicators
/config:aml-queues  /config:aml-reports
```

### What every `/config:<part>` does

```
0 PRECHECK   SFD present, qcheck-clean, DB reachable, earlier parts injected
1 GROUND     read the LIVE database schema + version-scoped Confluence
1b DISCOVER  probe the install, compare with the SFD, ASK you about anything unclear
2 GENERATE   write artifacts (CSV / FormIO JSON / BPMN / JRXML)
3 REVIEW     an agent re-reads the SFD and audits the output — a discrepancy BLOCKS
4 VALIDATE   artifact shape + validators
5 DRY RUN    show exactly what would change, field by field
6 CONFIRM    you approve, explicitly
7 INJECT     write to the database
8 VERIFY     read it back and prove it landed
```

**Step 1b is where the time is saved.** It asks *before* generating — "this role exists on the
install but your SFD does not declare it, which is it?" — instead of you discovering it in UAT.

**Step 5 never lies to you.** The dry run shows real differences:

```
~ would update  country_of_registration
    label: 'Country of registration' -> 'Country of Registration'
NOTE: 1 row(s) already exist and WOULD BE CHANGED on the live install.
```

Not "12 rows processed". The actual change, before it happens.

---

## 6. The eight parts

| # | Command | Produces | You author? |
|---|---|---|---|
| 1 | `/config:risk` | risk levels, factors, graded values | no — script |
| 2 | `/config:lov` | dropdown lists | no — script |
| 3 | `/config:roles` | roles + permission composites | composites: yes |
| 4 | `/config:forms` | FormIO JSON + scoring bindings | **yes** |
| 5 | `/config:workflows` | BPMN + recertification cadence | **yes** |
| 6 | `/config:rules` | business / scan / queue rules | **yes** (formulas) |
| 7 | `/config:queues` | alert queues and chaining | no — script |
| 8 | `/config:reports` | Jasper reports + who can see them | **yes** (SQL) |

**Before you author anything, check the catalogue.** Vneuron ships standard patterns, and the
repo knows about them:

- **Workflows** — `WF_KYC_EER_1/2/3/5`, `INIT`, `PVAL`, `PVER`, `RECRT`, graded by how many
  decision levels the client wants. A two-level chain is `EER_2` (analyst opinion → director decision).
- **Reports** — `RP_KYC_1..18`, each with a JRXML *and* a written spec. On one delivery, 14 of the 15
  reports map onto it almost one-to-one.

Ask "which catalogue item is this?" before writing anything bespoke. A custom process nobody else
at Vneuron recognises is a support problem for the next three years.

---

## 7. What it catches so you do not have to

These are all real, all silent in REIS, all checked here:

| Failure | Why you would never notice |
|---|---|
| Rule in the wrong family | it is visible and enabled, and simply never evaluates |
| Report granted to no role | injects fine, appears in the DB, invisible in the UI |
| Scored field on the wrong endpoint | dropdown renders **empty**; the risk factor can never be set |
| Custom role with no permissions | user signs in successfully and can do nothing |
| Task form typed `1` instead of `8` | the queue never finds it |
| `director_decision` vs `director__decision` | parses, deploys, never fires |
| Blank CSV cell overwriting a live setting | a configured value silently becomes NULL |
| A hand-off queue exiting `COMPLETED` | the case closes in place; four-eyes never happens |

Three checks worth knowing by name:

```bash
# every declared report field actually comes back from its SQL
python .claude/plugins/reis-config/scripts/check-report-sql.py "modules/kyc/generated/<CLIENT>/reports/*.jrxml"

# variables used by exactly ONE rule — where typos hide
python .claude/plugins/reis-config/scripts/check-rule-vocab.py

# do the parts still agree with each other?
/config:status
```

---

## 8. The wider map

Configuration is one box inside Phase 2. The repo covers the whole lifecycle — **215 tasks**,
all tracked in `TODO.md`.

```
   PHASE 1   KICKOFF & REQUIREMENTS   kickoff, install, SFD (what), STD (how)
                    │
   PHASE 2   BUILD                    stock import, then CONFIGURATION
                    │
   PHASE 3   TESTING & UAT            internal recette, then client validation
                    │
   PHASE 4   TRAINING                 materials and sessions, per module
                    │
   PHASE 5   PRODUCTION & GO-LIVE     deploy, then verify it arrived intact
                    │
   PHASE 6   HANDOVER & CLOSURE       documentation, transfer, close
   ────────────────────────────────────────────────────────────────────
   ONGOING   MONITORING               status, gates, progress
```

Per module those phases run as nine chantiers:

```
SFD → STD → Stock → Config → Recette → Formations → DeplProd → GoLive → Handover
```

### Every phase works the same way

```
   /next-task        what should I do?
        │
   /start-task       the repo loads the skill, template and reference for that job
        │
     YOU WORK        validators run as you save
        │
   /complete-task    marked done, logged
        │
   /gate-check       can we move on?
```

You never have to remember what comes next, or what a task needs.

| Need | Use |
|---|---|
| Turn a client spec into an SFD | `/to-sfd-template` |
| Check an SFD before configuring | `./qcheck run --tool kyc-spec-checker\|aml-spec-checker` (must be clean) |
| Track the 215-task plan | `TODO.md`, `/project-status`, `/next-task` |
| Start / finish a task | `/start-task <code>`, `/complete-task <code>` |
| Pass a review gate | `/gate-check <code>` |
| Verify config against the UI | `/verify-forms`, `browser-testing` skill |
| Client-facing status | `/project-dashboard` |

**Skills** load automatically for the work you are doing — `formio-config`, `bpmn-workflow`,
`jasper-reports`, `dsl-rules`, `data-mapping`, `tm-scenarios`, `ts-screening`.

**Knowledge** (`.claude/knowledge/`) holds real reference material: Jasper reports, FormIO forms,
the workflow catalogue, the KYC business-rules vocabulary, and 247 countries pre-graded for risk.
Look at it freely — but take **no value** from it. Client values come from the SFD and nowhere
else.

---

## 9. Three rules that will save you pain

1. **The SFD is the source of truth.** Wrong config → fix the SFD → regenerate. Never patch the
   database and move on, or the spec and the platform drift apart and go-live gets ugly.

2. **Never skip the dry run.** It is the only place a change is shown to you before it happens.
   `--dry-run` costs seconds.

3. **When the agent asks, answer properly.** It asks because the SFD is genuinely ambiguous. An
   unanswered question costs a minute; a plausible guess costs a control everyone believes exists.

---

## 10. Cheat sheet

```bash
# setup & orientation
bash scripts/run/init-project.sh    bash scripts/run/verify-setup.sh    ./qcheck doctor
/project-status            /next-task            /project-dashboard

# spec → SFD → config
/to-sfd-template           ./qcheck run --tool kyc-spec-checker|aml-spec-checker
/config:risk  /config:lov  /config:roles  /config:forms
/config:workflows  /config:rules  /config:queues  /config:reports
/config:status

# AML
/config:aml-roles  /config:aml-segments  /config:aml-indicators
/config:aml-queues /config:aml-reports

# task tracking
/start-task KYC-CONFIG-06     /complete-task KYC-CONFIG-06     /gate-check KYC-CONFIG

# verification
/validate <file>    /verify-forms kyc    browser-testing skill
```

**Where things are**

```
PROJECT.yaml                          client, modules, REIS version  (init-project.sh writes it)
TODO.md                               215-task plan, single source of progress truth
.mcp.json                             the five MCP servers           (committed; no secrets)
.claude/settings.local.json           your credentials               (git-ignored)
modules/{kyc,tm,ts}/                  the actual work
  ├── specs/                          SFD, STD
  ├── config/                         deployed artifacts
  ├── generated/{CLIENT}/             plugin output — review before promoting
  ├── uat/                            test plans and results
  └── reviews/                        checklists and sign-offs
docs/deliverables/                    what the client receives
reis-quality-toolkit/                 your qcheck workspace  (/to-sfd-template creates it)
.claude/plugins/reis-config/          the configuration machine
.claude/plugins/reis-quality-checks/  the qcheck toolkit — run via ./qcheck
.claude/knowledge/                    reference material and catalogues
scripts/README.md                     which script is yours to run
```

**Going deeper:** `docs/HOWTO-framework-guide.md` for mechanisms, then
`.claude/plugins/reis-config/README.md` and its `_index.yaml` — the wiring authority for every
configuration part.

---

## In short

```
   ┌────────────────────────────────────────────────────────┐
   │   The repo carries the whole delivery.                 │
   │                                                        │
   │   It knows the plan, holds the work,                   │
   │   does the heavy lifting, and checks the result.       │
   │                                                        │
   │   You stay in control of every decision.               │
   └────────────────────────────────────────────────────────┘
```
