# The `/config:<part>` lifecycle — shared contract

Not a command. Every `/config:<part>` command follows these steps — the KYC parts and the AML
parts alike; each one documents only what is *specific* to its part and refers here for the rest.

Worked examples with full part-specific detail: **`config-risk.md`** (deterministic part) and
**`config-forms.md`** (agent-authored part). Read one of those alongside this file the first time.

`_index.yaml` is the authority on wiring: sheets, artifacts and their exact headers, injector,
`review.must_audit`, `depends_on`, `tables`, `confluence_topics`, `wbs_task`.

`{module}` and `{CLIENT}` are always resolved from `PROJECT.yaml` — never typed by a consultant,
never hardcoded in this plugin.

---

## Step 0 — PRECHECK · hard stop, no override flag

| Check | If it fails |
|---|---|
| SFD exists (`--sfd`, else newest under `docs/deliverables/03-specifications/{module}/`) | ask for the path |
| SFD is qcheck-clean | stop: run `/to-sfd-template` and fix the SFD first |
| `PROJECT.yaml` has `reis.version` | stop: Confluence lookups cannot be version-scoped |
| module enabled in `PROJECT.yaml` (resolve the key — do not assume KYC) | stop: out of scope |
| **this part** is implemented for that module — `module_scope.implemented` covers it, **or** `module_scope.partially_implemented.<module>.parts` lists this part by id | **stop**: a part reads one module's SFD sheets, and they do not exist in another module's SFD. Check the *part*, not just the module: `tm` is partially implemented, so `/config:aml-segments` is available on it and `/config:forms` is not. See `module_scope.what_adding_a_module_takes`. Never point a KYC part at an AML sheet |
| `DATABASE_URL` set | stop: injection and verification both need it |
| every `depends_on` part present **in the database** (query it — do not trust a status file) | stop: name the part to run first, and why this one would bind to nothing |

Echo back what you resolved: SFD path, CLIENT, module, REIS version, target database.

## Step 1 — GROUND · never skip

1. **Live database** — `get_table_schema` for every table in this part's `tables`, plus
   `get_foreign_keys` where it has them. Compare against `schemas/db_mapping.yaml`.
   **On any difference: STOP**, report it, propose the correction. That file has been wrong
   twice and both errors shipped.
2. **Confluence, version-scoped** — resolve spaces from `reis.version` via
   `config/reis-versions.yaml`; search this part's `confluence_topics`. One space per module
   **per version** — the wrong space answers confidently and wrongly. If the version is
   unmapped, fall back to `search_all` and say so.
   Where Confluence and the database disagree, **the database wins** and you report it.
3. **Only then** reference material — `templates/`, `.claude/knowledge/`, and the delivered
   examples catalogued in `_index.yaml -> reference_material`. Read them freely to see how a
   real artefact of this type is shaped. **Take no value, name or identifier from them**, and
   never carry another client's data into this client's artefacts. Check the format is current
   first: the v1.x YAML/SQL examples are marked dead format because their shape misleads.
   Where an example and the live schema disagree, the schema wins and you say so.

## Step 1b — DISCOVER · ask before you build · hard stop

**Read `agents/_discovery.md`, then this part's `discovery:` block.**

Getting the artifact right is the whole job — injection is mechanical, and its dry run resolves
every reference. The danger runs the other way: **a wrong artifact injects perfectly.** It
validates, injects, appears in the UI, and does nothing. A rule in the wrong family, a role with
no permissions, a report granted to nobody, a scored field unreachable from `customers` — REIS
reports none of it.

So before writing anything:

1. **Run this part's `probes`** against the live install and report what they return.
2. **Reconcile three ways** — in the SFD *and* installed · in the SFD only · **installed only**.
   That third bucket is never self-explanatory: it is a test leftover, earlier work, or a real gap
   in the SFD, and only the consultant knows which.
3. **Ask about every `ask_about` trigger that fired**, with `AskUserQuestion` — evidence in the
   question, the real candidates you found as options, related decisions batched into one
   exchange.
4. **Tell them what you found** that they did not ask about: undeclared objects, disabled forms
   the SFD assumes are live, over-granted roles, and what will still be manual afterwards.
5. **Write `_discovery.<part>.json`** recording probes, reconciliation, questions and answers.

**HARD STOP: `open` must be empty before step 2.** A part with unanswered questions is not ready
to generate. Never write an artifact "to be fixed later" — it will be injected first.

Never guess a name used as a foreign key, an enum, a classification the SFD leaves ambiguous, or
whether an install object is config or leftover.

## Step 2 — GENERATE

```bash
python .claude/plugins/reis-config/scripts/sfd_to_csv.py <part> <SFD> -o modules/{module}/generated/{CLIENT}
```

Exit codes: **0** clean · **2** not implemented · **3** written but items need review — treat 3
as "must be explained in step 3", never as a pass.

For a `mixed` or `agent` part, also author what `generator.agent_does` names. Then append
`confluence_pages` (id + version) and `tables_verified` to `_provenance.<part>.json`.

## Step 3 — REVIEW · agent audit; a discrepancy BLOCKS

Deterministic is not the same as correct: a script can read the wrong sheet or silently drop
rows, and the consultant may not notice. Audit **independently** — read the SFD yourself:

```bash
python .claude/plugins/reis-config/scripts/sfd_read.py <SFD> --part <part> --format tsv
```

Then work through every entry in `_index.yaml` → `parts[<part>].review.must_audit`, and
**resolve every warning the generator emitted**. Not one may be left unexplained.

Compare against what is already deployed, so step 5 can state what actually changes.

Two rules that override convenience:

- **If the SFD is wrong, the SFD gets fixed.** Stop and ask the consultant to correct it and
  re-run qcheck. Never patch around it here — the SFD must stay the source of truth and stay
  in sync with what lands in the database.
- **Never silently downgrade.** If injecting would remove a privilege, disable something, or
  replace a populated value with a blank, say so explicitly and get a decision.

## Step 4 — VALIDATE

- headers exactly match `_index.yaml` → `artifacts[].header`
- no empty required key; no duplicate on the part's natural key
- every name-based reference resolves (that is what the invariants are for)
- run the matching `.claude/validators/*.sh` for any FormIO / BPMN / JRXML artifact

## Step 5 — DRY RUN, then CONFIRM

```bash
python .claude/plugins/reis-config/scripts/inject-<part>.py ... --dry-run
```

Show a **plain-language** summary — no table names, no jargon. Always distinguish **new** from
**updated**, and name anything that will be *removed or downgraded*. Close with what to eyeball
in the app afterwards.

Then ask for explicit confirmation. **Never inject without it. No `--auto-approve`.**

## Step 6 — INJECT

```bash
python .claude/plugins/reis-config/scripts/inject-<part>.py ...
```

Never hand-write an INSERT. If the injector cannot express it, fix the injector.

## Step 7 — VERIFY

Read the database back and compare to the artifacts — do **not** trust the injector's own
count.

```bash
python .claude/plugins/reis-config/scripts/config_check.py drift
```

This compares every artifact that declares `verify` against the live rows, and checks the
**second half** of a two-step part: a form injected but not published, a BPMN stored but not
deployed, a rule seeded but not compiled. Each of those looks complete and does nothing, so the
part is **not** finished while `drift` still reports one for it.

Report any mismatch. Add a Playwright check where the part is visible in the UI.

## Step 8 — RECORD

Update `.config-status.json` (part, timestamp, row counts, provenance path, verify result).
Report what changed and name the next part in `order`.

**`TODO.md` only on the consultant's explicit confirmation** — WBS task from
`_index.yaml` → `parts[<part>].wbs_task`, attributed to the consultant.

---

## Dependency order

**KYC** (`_index.yaml -> parts`):

```
risk → lov → roles → forms → workflows → rules → queues → reports
```

`rules` before `queues` is not stylistic: `batch_queues.exit_rule` is a foreign key into `rules`.

**AML** (`_index.yaml -> parts_tm`) is a separate chain, not a continuation of the one above:

```
aml-roles → aml-segments → aml-indicators → aml-queues → aml-reports
```

`aml-segments` before `aml-indicators` is a hard requirement with no database constraint behind it:
`threshold_entity_value.category` is a plain varchar holding the segment *name* with no foreign
key, so a threshold naming a segment that does not exist injects cleanly and applies to nobody.

`depends_on` is enforced per part in step 0 by querying the database.
