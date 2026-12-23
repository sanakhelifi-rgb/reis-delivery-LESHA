# reis-config — architecture, big to small

Orientation for someone meeting this plugin for the first time, or coming back to it after a
while. Read top to bottom; each level assumes the one above it.

`README.md` is the consultant's entry point ("how do I configure a client?"). This file is the
map ("what is this thing made of, and why is it shaped like that?").

---

## Level 0 — What it is

A **configuration compiler for one REIS installation**. One spec document goes in, database rows
come out, with a human approving at two points.

```
client's filled spec .xlsx
        │
        │  /to-sfd-template          ← a SEPARATE skill, upstream. Not this plugin.
        ▼
   Olfa SFD .xlsx  (qcheck-clean)    ← THE ONLY INPUT. The source of truth.
        │
        │  /config:<part>            ← this plugin, one part at a time
        ▼
   artifacts on disk                 ← CSV · FormIO JSON · JRXML · BPMN
   modules/{module}/generated/{CLIENT}/
        │
        │  scripts/inject-<part>.py --dry-run, then for real
        ▼
   REIS database
        │
        │  for 3 parts only: a manual step IN REIS (publish / deploy / compile)
        ▼
   working configuration
```

Two things to hold onto, because the whole design follows from them:

1. **There is no YAML intermediate.** The SFD is already structured. Only `sfd_read.py` parses it.
2. **A wrong artifact injects perfectly.** It validates, lands, appears in the UI, and does
   nothing — REIS raises no error. Every guardrail in this plugin exists for that single failure
   mode.

---

## Level 1 — Six kinds of file, and who reads whom

```
                        ┌─────────────────┐
                        │   _index.yaml   │  THE SPINE — the wiring authority
                        │                 │  parts, sheets, artifacts+headers,
                        └────────┬────────┘  injectors, deps, invariants, gaps
                                 │  everything below READS this
          ┌──────────────┬───────┴───────┬──────────────┐
          ▼              ▼               ▼              ▼
    ┌──────────┐  ┌──────────┐   ┌──────────┐   ┌──────────────┐
    │ commands │  │  agents  │   │ scripts  │   │  reference   │
    │          │  │          │   │          │   │ templates/   │
    │ WHAT the │  │ HOW to   │   │ the      │   │ schemas/     │
    │ operator │  │ judge it │   │ mechanics│   │ config/      │
    │ does     │  │          │   │          │   │ format only  │
    └──────────┘  └──────────┘   └──────────┘   └──────────────┘
          │                              │
          └──────► skills/config-generation.md
                   the DOCTRINE: how REIS actually behaves
```

| Layer | Answers | Authority over |
|---|---|---|
| `_index.yaml` | "what are the parts and how are they wired?" | **everything structural** |
| `commands/` | "what do I, the consultant, do next?" | the operator's sequence |
| `agents/` | "what must be judged, probed, and asked?" | domain judgement |
| `scripts/` | "how does it actually happen?" | the mechanics |
| `templates/`, `schemas/`, `config/` | "what shape / which columns / which Confluence space?" | format, never values |
| `skills/config-generation.md` | "how does REIS really behave?" | doctrine |

The rule that keeps this from rotting: **a fact lives in exactly one place.** Headers live in the
spine, not in the agent that writes them. Invariants live in the spine, not in the checker. When
you find the same fact stated twice, one copy is already wrong — that has been true every single
time it has happened here.

---

## Level 2 — The parts

There are two part lists, one per module, and they are **separate on purpose**. `config_check.py`
iterates one module's list; folding AML entries into `parts` would make every KYC delivery report
itself incomplete, and pointing a KYC part at an AML sheet would inject perfectly and mean nothing.

### KYC — spine `parts`, 8 parts

Run in this order. Not a preference: each part references earlier ones **by name**, and each
verifies its dependencies **in the database** before starting.

| # | Part | Depends on | Mode | Writes to |
|---|---|---|---|---|
| 1 | **risk** | — | script | `risk_level`, `risk_entity`, `risk_value` |
| 2 | **lov** | risk | script | `lov_tags`, `lov`, `lov_in_tag` |
| 3 | **roles** | — | mixed | `roles`, `composite_roles`, `denied_roles` |
| 4 | **forms** | risk, lov | mixed | `forms`, `calculated_form_value` |
| 5 | **workflows** | roles, forms | mixed | `workflows_def`, `recertification_frequency` |
| 6 | **rules** | risk, workflows | mixed | `rules` |
| 7 | **queues** | roles, rules | script | `batch_queues`, `batch_queue_in_roles` |
| 8 | **reports** | risk, forms | mixed | `report`, `report_in_roles` |

**Mode** is the important column:

- **script** — `sfd_to_csv.py` emits the CSV deterministically. The agent only *audits* it.
- **mixed** — the script emits the manifest; **the agent authors the content** (FormIO JSON, BPMN,
  JRXML, DSL formulas), because layout, conditionals and formulas are judgement, not transcription.

**Why the order matters, concretely:** risk entity names *are* the FormIO field keys, so risk
before forms. `batch_queues.exit_rule` is a foreign key into `rules`, so rules before queues.

### AML — spine `parts_tm`, 5 parts so far

Reads the **AML** SFD. Built part by part; a part appears here only once it has its sheets, a
parser, an emitter slice, an injector, an agent with real probes, and a command.

| # | Part | Depends on | Mode | Writes to |
|---|---|---|---|---|
| 1 | **aml-roles** | — | mixed | `roles`, `composite_roles`, `denied_roles` |
| 2 | **aml-segments** | — | script | `rules` (type 2, CLIENT_CATEGORY) |
| 3 | **aml-indicators** | aml-segments | mixed | `threshold_entity`, `threshold_entity_value`, `rules` (types 5 and 3) |
| 4 | **aml-queues** | aml-roles | mixed | `batch_queues`, `case_config`, `case_access_mode`, `forms` |
| 5 | **aml-reports** | aml-roles | mixed | `report`, `report_in_roles` |

Three things about this list that are not obvious:

- **There is no AML risk, lov, forms, workflows or rules part.** The KYC commands of those names
  read KYC sheets an AML SFD does not have. AML rules are a *different language* — SpEL
  (`aggregate`/`query`/`backTo`) against the KYC parts' French `si … alors …` grammar.
- **A segment is a rule.** REIS has no standalone segment entity; the rule's name *is* the segment
  name, and `customers_categories` rows appear only after a segmentation scan. Injecting assigns
  nobody.
- **An indicator is four objects**, in dependency order: `threshold_entity` → `threshold_entity_value`
  → assignment rule → atomic indicator. REIS does not error on an unresolved `#name`; the rule
  simply never fires.

Each AML part also carries a **platform layer**: `skills/aml-<part>.md`, generated by
`scripts/build-skills.py` from `schemas/platform-traps.yaml`. The agent holds the *method*, the
skill holds *what REIS does* — different axes, so neither repeats nor drifts from the other.

**Scan scheduling is configured by no part** (`known_gaps[aml-sweeps-not-implemented]`). The AML
config this plugin produces is inert until somebody schedules a scan by hand in the UI.

---

## Level 3 — The lifecycle every part follows

`commands/_lifecycle.md` is the shared contract; each `config-<part>.md` documents only what
differs for its part.

```
0  PRECHECK   SFD present + qcheck-clean, version set, module implemented,
              dependencies present IN THE DATABASE          → HARD STOP, no override
1  GROUND     live schema (MCP) → version-scoped Confluence → then reference material
1b DISCOVER   probe the install, then ASK THE CONSULTANT     → HARD STOP while open
2  GENERATE   script emits CSV; agent authors JSON/BPMN/JRXML
3  REVIEW     agent re-reads the SFD and audits the output   → a discrepancy BLOCKS
4  VALIDATE   headers against the spine, syntax
5  DRY RUN    field-level diff, then ASK THE CONSULTANT      ← you are asked here
6  INJECT     inject-<part>.py
7  VERIFY     read back + drift check (incl. publish/deploy/compile state)
8  RECORD     status, provenance
```

The consultant is asked twice: **1b** before anything is written, **5** before anything is
injected. Steps 1b and 3 are where the "wrong artifact injects perfectly" problem is actually
caught — everything after step 4 is mechanical.

---

## Level 4 — File inventory

```
_index.yaml                THE SPINE
plugin.yaml                manifest: identity, what ships
README.md                  the consultant's entry point
ARCHITECTURE.md            this file

commands/                  ×14 + the shared contract
  _lifecycle.md            the shared 0→8 contract  ← read this first
  config-risk.md           worked example, deterministic part
  config-forms.md          worked example, agent-authored part
  config-{lov,roles,workflows,rules,queues,reports}.md
                           abbreviated; they delegate to _lifecycle
  config-aml-{roles,segments,indicators,queues,reports}.md
                           the AML parts; same contract, AML SFD
  config-status.md         cross-part checks

  NOTE: these files are DOCUMENTATION. What makes a command typeable is the thin
  pointer at .claude/commands/config/<part-id>.md — the directory is a namespace,
  so the command is /config:<part-id>. Enforced by tests/check_plugin.py.

agents/                    ×14
  _discovery.md            shared discovery doctrine, referenced by every part
  {risk,lov,roles,forms,workflows,rules,queues,reports}-agent.yaml
  aml-{roles,segments,indicators,queues,reports}-agent.yaml
  validator-agent.yaml     cross-part, not tied to one part

skills/
  config-generation.md     the doctrine: how REIS config actually works
  aml-*.md           ×5    per-AML-part PLATFORM layer, GENERATED from the traps
                           register. Authored prose above the marker, traps below.

scripts/
  sfd_read.py              the ONLY SFD parser; serves one part at a time
  sfd_to_csv.py            SFD → CSV, for the deterministic parts
  config_check.py          status | validate | drift | mapping, --module per module
  reis_inject_common.py    shared injector helpers
  inject-*.py       ×12    one per part (some shared across modules), all --dry-run
  check-report-sql.py      executes each report's SQL
  check-rule-vocab.py      rule identifiers vs the install
  verify-forms.py          field-level FormIO drift
  export-workflows.py      live BPMN out of workflows_def (read-only)
  build-skills.py          traps register → skills/aml-*.md. Re-run after editing
                           the register, or the self-check fails on the checksum.
  sanitize-workflow.py     install export → shareable catalogue entry; REFUSES to
                           write while anything client-shaped survives

schemas/db_mapping.yaml    cached column truth (the live DB is the authority)
schemas/platform-traps.yaml measured platform behaviour + a `check` each, with a
                           provenance tier. `observed-elsewhere` = verify, never assert.
config/settings.yaml       defaults and guardrails
config/reis-versions.yaml  REIS version → Confluence space
templates/                 shape contracts + 3 JRXML syntax anchors
tests/check_plugin.py      the plugin checking itself — run after editing anything here
```

---

## The one scope limit worth knowing up front

**KYC is complete; AML is partial; TFS is not started.** The paths and lifecycle are
module-*parameterised* (`kyc | tm | ts`), which is not the same as module-agnostic — a part
encodes one module's sheets, tables and semantics. So:

- **KYC** — all 8 parts.
- **AML** (`tm`) — the 5 parts in `parts_tm`. Every *other* `/config:*` command still reads KYC
  sheets and will find nothing in an AML SFD. Scan scheduling has no part at all.
- **TFS** (`ts`) — parameterised only; zero parts.

Every part's Step 0 hard-stops if its module has no implementation *for that part*. The authority
is `_index.yaml → module_scope`: `implemented`, plus `partially_implemented.<mod>.parts`, which is
the list to check before telling a consultant a part is available.

---

## Reading order

For the agents layer, which is where the domain judgement lives, each of these builds on the one
before:

1. **`agents/_discovery.md`** — the shared doctrine every part agent references. Explains *why* an
   agent probes the install and asks the consultant before writing anything.
2. **`agents/risk-agent.yaml`** — the dependency root, and the simplest shape: the CSV is
   script-generated, so the agent's whole job is grounding, discovery and audit.
3. **`agents/forms-agent.yaml`** — the first agent-*authored* part; introduces the reachability
   problem, which is the single most consequential check in the plugin.
4. Then **lov, roles, workflows, rules, queues, reports**, and **validator-agent** last, since it
   reasons across all of them.

For AML, read the part's generated **`skills/aml-<part>.md`** alongside its agent: the agent is the
method, the skill is the platform. `aml-segments` is the smallest and `aml-queues` the one that
repays the most reading — the queue chain, the access-mode matrix and the four-eyes control are all
silent when wrong.
