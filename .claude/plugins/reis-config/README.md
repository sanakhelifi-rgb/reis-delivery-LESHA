# REIS Config

Configure a REIS installation from the client's SFD — one part at a time, with a review and a
dry run before anything touches the database.

**If you have never used this before, read this page top to bottom. It is short.**

---

## What you need before you start

| | |
|---|---|
| A **filled Olfa SFD** (`.xlsx`) that passes qcheck | produced by `/to-sfd-template` — see below |
| `PROJECT.yaml` with `project.short_code` and `reis.version` | tells the plugin where artifacts go and which docs to read |
| `DATABASE_URL` pointing at the target REIS database | in `.claude/settings.local.json`, never committed |
| `pip install -r .claude/plugins/reis-config/requirements.txt` | openpyxl, PyYAML, psycopg2-binary. Python >= 3.9 |

The SFD is **the only input** and the source of truth. If it is wrong, fix the SFD and re-run
qcheck — never work around it in the configuration, or the two stop matching.

```
client spec .xlsx   ──/to-sfd-template──►   Olfa SFD .xlsx   ──qcheck──►   ready to configure
```

## Configure, in this order

Run one at a time. Each asks before it writes anything.

**KYC** — reads the KYC SFD. All 8 parts:

```
/config:risk        1   risk levels, factors, graded values
/config:lov         2   dropdown values
/config:roles       3   custom roles and what they aggregate
/config:forms       4   customer + task forms, and risk-field bindings
/config:workflows   5   decision workflow, recertification
/config:rules       6   business, scan and queue rules
/config:queues      7   alert queues and routing
/config:reports     8   Jasper reports
```

**AML** — reads the **AML** SFD, a different document with different sheets. Five parts so far:

```
/config:aml-roles        1   AML custom roles and the AML defaults they aggregate
/config:aml-segments     2   customer segments (a segment IS a CLIENT_CATEGORY rule)
/config:aml-indicators   3   ML-TF indicators, assignment rules, segment thresholds
/config:aml-queues       4   alert queues, case types, task forms, access modes
/config:aml-reports      5   regulatory and operational reports
```

```
/config:status          how far you have got, and whether the parts still agree
                        --module kyc | tm   on a multi-module delivery
```

**The two sets are not interchangeable.** A KYC part pointed at an AML SFD finds none of its
sheets; the AML parts are a separate list (`parts_tm`) precisely so a KYC delivery does not
report itself incomplete. AML has **no** risk, lov, forms, workflows or rules part — see
*Which parts exist* below.

The order is not a preference — later parts reference earlier ones by name, and each checks its
dependencies **in the database** before starting. You can stop after any part and resume later.

`/config:rules` must run before `/config:queues`: `batch_queues.exit_rule` is a foreign key into
`rules`, so a queue cannot be injected before the rule it exits on exists.

## What each command does

```
0 precheck    SFD present and qcheck-clean, version set, dependencies injected
1 ground      read the real database schema + version-scoped Confluence
1b discover   probe the install, then ASK YOU what the SFD does not settle
2 generate    write artifacts to modules/{module}/generated/{SHORT_CODE}/
3 review      an agent re-reads the SFD and audits the artifacts
4 validate    shapes, headers, syntax
5 dry run     show exactly what would change — then ASK YOU
6 inject      write to the database
7 verify      read it back and compare
8 record      update status
```

You are asked twice, every time: at **1b** before anything is written, and at **5** before
anything is injected. There is no unattended mode.

Step 1b exists because a wrong artifact injects perfectly — it validates, it lands, it shows up in
the UI, and it does nothing. So the questions get asked before the file is written, not after.

## Things that will stop you, on purpose

- **A failed precheck is a hard stop.** No override flag. If a dependency is missing, the message
  names the part to run first.
- **A review discrepancy blocks.** It is not a warning you can accept — something does not match
  the SFD and needs a decision.
- **A wrong SFD is not worked around.** You will be asked to fix the SFD and re-run qcheck.

This is deliberate. Every mistake this plugin guards against **fails silently in REIS** — a
mistyped code, an unreachable field, a broken queue chain. Nothing in the product complains; the
configuration just does not work, while looking configured.

## If something looks wrong

```
/config:status
```

Shows per part what is generated, what is injected, and whether the cross-part bindings still
hold. Read `provenance: no-ground` as *unverified* — the artifacts exist but were produced without
the grounding step.

Four checks sit behind it, and you can run any of them directly:

```
python .claude/plugins/reis-config/scripts/config_check.py status              # generated / injected
python .claude/plugins/reis-config/scripts/config_check.py validate --check-db  # headers + invariants
python .claude/plugins/reis-config/scripts/config_check.py drift                # artifacts vs the install
python .claude/plugins/reis-config/scripts/config_check.py mapping --check-db   # cached schema vs real schema
```

**`drift`** is the one to reach for when a part "worked" but nothing happens in REIS. It compares
every artifact against the live rows and — importantly — checks the *second half* of the two-step
parts: a form injected but never **published**, a BPMN stored but never **deployed**, a rule seeded
but never **compiled**. All three look complete and do nothing.

A `WARN` from `drift` is not automatically wrong. The REIS UI is a legitimate place to change
configuration, so it means the artifact and the install disagree and somebody has to decide which
is right. A `FAIL` means a row never landed at all.

```
python .claude/plugins/reis-config/scripts/sfd_read.py <SFD> --sheets
```

Lists every SFD sheet, its row count, and which part reads it. A sheet you filled that no part
reads shows up here — that is usually the answer.

---

## Two things injection does not do

1. **Forms are not live until published.** Injecting writes the form; publishing `forms` → `form_def`
   is a separate action in REIS. A changed form will not appear until you do it.
2. **BPMN is not injected at all.** Workflow definitions are deployed through the REIS workflow
   editor. `/config:workflows` writes the file and tells you; it cannot deploy it for you.

Both are called out at the relevant step. Neither is a bug.

---

## For maintainers

| Path | What it is |
|---|---|
| **`ARCHITECTURE.md`** | **start here if you are new to the plugin** — the layers, big to small, and why it is shaped this way |
| **`_index.yaml`** | **the wiring authority** — parts, sheets, artifacts + exact headers, injectors, audits, dependencies, invariants |
| `commands/_lifecycle.md` | the shared step contract every part command follows: 0 → 8, with the **1b discovery hard stop** |
| `commands/config-*.md` | one per part. `config-risk` and `config-forms` are the fullest worked examples |
| `skills/config-generation.md` | the doctrine: how REIS actually behaves, and what was previously documented wrong |
| `agents/*.yaml` | per-part grounding + audit duties; `validator-agent` is cross-part |
| `agents/_discovery.md` | the shared discovery doctrine every part agent references — why a part probes the install and asks before writing |
| `scripts/sfd_read.py` | the only thing that parses the SFD; serves one part at a time |
| `scripts/sfd_to_csv.py` | SFD → injector inputs, for the mechanical parts |
| `scripts/inject-*.py` | one injector per part, `--dry-run` on all of them |
| `scripts/config_check.py` | `status`, `validate`, `drift`, `mapping` — the cross-part checks. `--module` on a multi-module delivery |
| `schemas/platform-traps.yaml` | measured platform behaviour, each entry with a `check` and a **provenance tier**. `observed-elsewhere` means measured on *another* 5.3.0 install: a thing to verify, never a thing to assert to a client |
| `scripts/build-skills.py` | regenerates `skills/aml-*.md` from that register. **Re-run after editing it** — the self-check fails on a stale checksum. Prose above the `BEGIN GENERATED` marker is authored and never touched |
| `scripts/sanitize-workflow.py` | turns an install export into a shareable catalogue entry, and **refuses to write** while anything client-shaped survives. Use it before any artefact leaves the engagement |
| `tests/check_plugin.py` | **the plugin's own regression check.** No DB, no client, no SFD needed. Run it after editing anything in here |
| `schemas/db_mapping.yaml` | cached column truth. **The database is the authority**; this is checked against it |
| `config/reis-versions.yaml` | REIS version → Confluence spaces (one space per module *per version*) |
| `templates/*.yaml` | shape contracts and verified DB column truth. **No client values, not even in examples** |

**To change a part**, change it in `_index.yaml`. Commands, agents and the checker all read from
there, so nothing needs updating in two places.

**Client-agnostic by construction.** No client value lives in this plugin — values come from the
SFD and land in the generated artifacts. `PROJECT.yaml` supplies the client short code, the module
and the REIS version. If you find a client name in here, that is a bug — and `tests/check_plugin.py`
fails on one, including inside a commented example or a "that is one example, not a default" note.
Those read as instructions on the next client.

**Which parts exist.** KYC is complete (8 parts). AML is being built **part by part** — the five
above exist; there is no AML risk, lov, forms, workflows or rules part, and the KYC commands of
those names read KYC sheets that an AML SFD does not have. TFS is path-parameterised only: zero
parts.

The authority is `_index.yaml -> module_scope` (`implemented`, and
`partially_implemented.<mod>.parts`), and every part's Step 0 hard-stops if its module has no
implementation for that part. Adding a module means authoring new parts, not renaming sheets —
`module_scope.what_adding_a_module_takes` says what that involves, and
`what_reuse_actually_looks_like` records how much of KYC was actually reusable for the first AML
part (the parser, emitter and injector; not the agent).

**After editing the plugin, run its own check:**

```
python .claude/plugins/reis-config/tests/check_plugin.py
python .claude/plugins/reis-config/tests/check_plugin.py --sfd path/to/SFD.xlsx    # + reader smoke
```

It verifies the things no diff review catches: the spine agrees with the reader, the docs agree
with the spine, `plugin.yaml` ships what exists, `db_mapping.yaml` covers every table a part
writes, every declared header is well-formed, the discovery hard stop is documented in every
command, and no client name has crept in. Every one of those has been broken by an ordinary edit.

**The v1.x plugin is gone**, removed on 2026-07-30. It read PDF/DOCX, emitted per-domain YAML then
`01..06_*.sql`, and expected a human to run `psql`. No file from that era remains in the tree —
`removed_with_v1:` at the bottom of `_index.yaml` records what existed and what replaced each item,
so an old run still makes sense. Recover from git history if you ever need the originals; do not
resurrect that pipeline.

## Adding a new part

1. add the part to `_index.yaml` (`order`, sheets, artifacts + headers, injector, `depends_on`,
   `review.must_audit`, `tables`, `confluence_topics`) — and `verify:` on each artifact, or it
   gets no drift detection. A part for a module other than KYC goes in that module's own list
   (`parts_tm`, …), never in `parts`
2. add its reader slice to `PARTS` in `sfd_read.py`, and remove the sheets from `KNOWN_GAPS`
3. write the emitter in `sfd_to_csv.py`, or mark the artifact `authored_by: agent`
4. write `scripts/inject-<part>.py` using `reis_inject_common.py`
5. write `commands/config-<part>.md` referencing `_lifecycle.md`
6. **add the thin pointer at `.claude/commands/config/<part-id>.md`** — the plugin file is
   documentation; the pointer is what makes `/config:<part-id>` typeable. Five AML command files
   were written, reviewed and committed before anyone noticed none of them could be invoked
7. add the grounding + audit block to its agent, including its `discovery:` probes
8. add its tables to `schemas/db_mapping.yaml` — `config_check.py mapping` fails without them
9. list it in `plugin.yaml` (command, agent, skill, injector, and the module under
   `modules_implemented`)
10. if it carries platform traps, cite them in `traps:` and run `scripts/build-skills.py`
11. `python tests/check_plugin.py`, which enforces steps 1–10 agreeing with each other
12. regression-check against a known-good client, then `config_check.py validate --check-db`
