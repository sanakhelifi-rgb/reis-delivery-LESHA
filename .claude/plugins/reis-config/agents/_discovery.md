# DISCOVERY — what every config agent does BEFORE it writes an artifact

> Shared doctrine. Every part agent references this file instead of restating it.
> Part-specific probes and questions live in that agent's `discovery:` block.

## Why this step exists

**Getting the artifact right is the whole job.** Once a CSV, FormIO JSON, BPMN or JRXML is
correct, injecting it is mechanical — the scripts are proven and their dry runs resolve every
reference.

The danger is the opposite direction: **a wrong artifact injects perfectly.** It validates, the
dry run says N rows, the injection succeeds, the UI shows the object. And it does nothing. Every
expensive defect on this delivery was of that kind:

| What was wrong | What it looked like | What it cost |
|---|---|---|
| `<name>_decision` vs `<name>__decision` (two underscores) | rule parsed and deployed | the control never fired |
| a custom role with no composite links | role exists, user can log in | the user could do nothing at all |
| a report with no `report_in_roles` | report injected, 15/15 present | invisible to every user |
| an opinion form typed `1` instead of `8` | form exists and opens | the queue never finds it |
| a scored field not reachable from `customers` | field renders, risk entity exists | scores nothing, silently |
| a rule filed in the wrong family | rule visible and enabled | never evaluated |

REIS reports **none** of these. No error, no warning, no failed injection. They surface months
later, in an audit, as a control everyone believed existed.

So: **spend the effort here.** An unanswered question costs a minute. A plausible guess costs a
control.

## The hard rule

**Do not write any artifact until discovery is complete and every blocking question is answered.**

A part that reaches step 2 with open questions is not ready to generate. Stop, ask, then generate.
Never write an artifact "to be corrected later" — it will be injected before anyone revisits it.

## Three intel sources, and what each is authoritative for

| Source | Authoritative for | Never use it for |
|---|---|---|
| **`mcp__delivery-db__*`** — the live install | **structure and current state**: real columns, enums, FK targets, what already exists, what is enabled | what the client *wants* — the DB shows what *is*, including mistakes and leftovers |
| **`mcp__atlassian__*`** — Confluence, version-scoped | **intended behaviour**: how the feature is meant to work in THIS REIS version | client values — nothing client-specific lives there |
| **The SFD** | **client intent** — the only source of client values | structure or enums; it states things in plain language, not REIS identifiers |
| **`mcp__reis-aml__*`** | see the scope warning below | anything KYC |

**Where Confluence and the database disagree, the database wins — and you report the disagreement.**

**Where the SFD and the database disagree, ASK.** That divergence is genuinely ambiguous: the SFD
may be incomplete, or the install may hold something that should be retired. **That is the
consultant's call, never yours.** Do not silently prefer either one, and never delete or disable
anything on your own initiative.

### `reis-aml` — scope warning

`mcp__reis-aml__*` serves the **AML/TM module**. Its DSL is **SpEL** —
`aggregate(query('transaction.amountNationalCurrency').sum().backTo('MONTH', 6))` — which is a
**completely different language** from the KYC rules grammar (`si <condition> alors <action>`,
French, `grammar_version` 1.6).

**Never consult `get_aml_dsl_guide` or `get_rule_crafting_guide` when drafting a KYC rule.** They
will lead you to write valid AML syntax into a KYC rule, which is the exact silent failure this
document exists to prevent.

It also uses its own vocabulary that collides with KYC's: its `customer.entityType` is
`'PP' | 'PM' | 'OBNL' | 'UNKNOWN'`, while KYC's `forms.entity_type` is `0 | 1 | 2`. Different
table, different concept, similar name.

Legitimate uses:
- **AML/TM configuration** — there it is the primary authority (thresholds, scenarios,
  backtesting, segmentation).
- **Customer-population statistics** for sanity-checking a KYC risk model against reality
  (`get_customer_statistics`, `list_customer_categories`, `summarize_aml_table`) — read-only, as
  evidence to show the consultant, never as a reason to change the SFD yourself.

If the tools return empty, the AML module simply is not configured on this install. Say so and
move on; it is not an error.

## Using reference material — look, don't copy

The repo holds real artefacts to read: 24 JRXML and 7 FormIO documents from **Vneuron's product
catalogue**, 19 workflow pattern specs, and one sanitized BPMN per catalogued pattern under
`kyc-reference/workflows/xml/`. **Read them.** Seeing how a real Jasper report is laid out, or how
a real onboarding form structures its sections, is faster and more accurate than deriving it from
nothing. `_index.yaml -> reference_material` lists what exists and what format it is.

Note what these are: **product** material, not other clients' deliveries. Earlier deliveries'
generated config used to sit in the repo and was removed on 2026-08-03 — it was another
engagement's data, and its dead v1.x format was a standing invitation to copy the wrong shape.

The v1 plugin failed here in a specific way worth naming: it *instructed* consultants to open
another client's `sql/forms.sql` and use it as the format anchor. That is not looking at an
example, it is being told to copy one — and it propagated a dead pipeline and a wrong enum
into new work for months. The distinction below is the whole point.

**Look at an example to answer:** what does this artefact type look like? what fields does a
real one carry? how is this structured? roughly how big is a real risk model?

**Never take from an example:** a value, a name, a threshold, a role, a code, a count, a
client's data. Those come from the SFD in front of you and nowhere else.

Concretely:
- **Never carry another client's name, values or identifiers into this client's artefacts.**
  Not in content, not in a comment, not in an example block you left behind.
- An example shows what REIS *accepted once*, not what is correct now, and not what this
  client needs. It is evidence, never authority — the live DB and Confluence outrank it.
- If an example contradicts the live schema, **the live schema wins** and you say so.
- Check the format is still current before borrowing shape. The v1.x pipeline emitted per-domain
  YAML and `01..06_*.sql`; nothing in this plugin produces either, so anything shaped that way is
  a trap regardless of where you found it.
- If you cannot find the pattern in an example, that is not permission to invent one —
  it is a reason to ask.

## The universal probe — run this for every part

Before generating, establish four things and **report them to the consultant**:

1. **Structure** — `get_table_schema` / `get_foreign_keys` for every table in the part's `tables`.
   Compare against `schemas/db_mapping.yaml`. **Any difference is a hard stop**: report it and
   propose the correction. That file has been wrong twice and both errors shipped to a client.

   Do the whole comparison mechanically first — it is one command and it covers every cached table:

   ```bash
   python .claude/plugins/reis-config/scripts/config_check.py mapping --check-db
   ```

   A cached column the install does not have FAILS, because a part grounding on it generates
   against a phantom. Then read the schema for your own tables yourself, because the script checks
   columns, not meaning: it cannot tell you an enum's values changed.
2. **Current state** — what already exists in those tables. You are almost never configuring an
   empty install: there will be product defaults, earlier work, and test leftovers.
3. **Three-way reconciliation** — for every object the part owns:
   - in the SFD **and** on the install → confirm the details match, field by field
   - in the SFD, **not** on the install → this is what you are creating
   - on the install, **not** in the SFD → **ASK**. Never assume it is obsolete, and never assume
     it is fine. Installs accumulate test objects, and they look identical to real config.
4. **Version behaviour** — Confluence for this part's `confluence_topics`, in the space resolved
   from `reis.version`. One space per module **per version**; the wrong space answers confidently
   and wrongly.

## When to ask the consultant — universal triggers

Ask whenever any of these is true. These apply to **every** part:

1. **The SFD does not say.** A required REIS field the sheet has no column for. Never default it
   silently — REIS defaults are not client decisions.
2. **The SFD says it in prose, REIS needs an identifier.** A role, form, queue, workflow key or
   field name written as a human label. Propose the real identifier you found and confirm it.
3. **The install has something the SFD does not declare.** Test leftover, earlier work, or a
   genuine gap in the SFD — three very different answers, only the consultant knows which.
4. **The SFD declares something the install contradicts** — disabled where the SFD assumes
   enabled, a different type, a different name.
5. **Two candidates fit.** Near-duplicate rules, two forms with similar names, ambiguous mapping.
   Ask which; keep neither by default.
6. **Applying this would remove or downgrade something** — drop a privilege, disable an object,
   overwrite a populated value with a blank. Say so explicitly and get a decision. **Blank in a
   CSV means PRESERVE, never `false`.**
7. **You cannot verify a name anywhere.** It appears in no table, form, workflow or queue you can
   query. Do not assume the SFD's wording is the technical identifier.

## How to ask well

Use `AskUserQuestion`. The quality of the question decides whether the answer is any good.

**Do:**
- Put the **evidence in the question**: what the SFD says, what the install has, what you checked.
- Offer the **real candidates you found** as options — never an open question when you can present
  actual values from the database.
- **Batch related decisions** into one exchange. Five separate interruptions gets you five rushed
  answers.
- State the **consequence** of each option in a few words — especially when one choice silently
  disables a control.
- Recommend one and say why, when you genuinely have grounds to.

**Do not:**
- Ask something you can answer yourself with a query. Check first, then ask only what remains.
- Ask "is this OK?" about a plan the consultant cannot see — show the concrete thing.
- Carry an unanswered question forward as an assumption.
- Ask the same question twice in a run; record the answer in the discovery record.

Assume the consultant knows REIS and their client, but **may not be experienced with AI** and may
accept whatever you propose. That makes a confident wrong proposal worse than an open question —
so state your confidence honestly, and make the risky option obviously risky.

## Never guess these

- a **name** used as a foreign key (role, form code, queue, rule, workflow key, risk entity)
- an **enum value** — read it from the live schema, every time
- a **classification** the SFD leaves ambiguous (rule family, form type, entity type)
- whether an install object is **config or leftover**
- whether a divergence means **fix the SFD** or **retire the object**
- a **threshold, period or coefficient** the SFD does not state

## Guide the consultant, don't just interrogate them

Discovery is also where you add value beyond transcription. Alongside your questions, tell them
plainly:

- **what you found that they may not know** — an undeclared object, a disabled form the SFD
  assumes is live, an over-granted role
- **what this part depends on and what depends on it**, so they see the ordering consequence
- **what will still be manual afterwards** — deploying a BPMN, compiling a rule, running a report
  once against real data
- **what you deliberately did not do**, and why

Never let injection read as completion when a manual step remains.

## The discovery record

Write `_discovery.<part>.json` next to the provenance file, before generating:

```json
{
  "part": "roles",
  "sfd": {"file": "...", "sheets": ["10.1 Roles", "10.2 SectionsAccess"], "mtime": "..."},
  "db": {"tables_verified": ["roles", "composite_roles", "denied_roles"],
         "schema_matches_db_mapping": true},
  "confluence": [{"space": "RK6UG", "page_id": "...", "version": 12}],
  "reconciliation": {"in_both": 4, "sfd_only": 2, "install_only": 2},
  "questions": [
    {"q": "<a role on the install> exists on the install but is not in the SFD. Config or leftover?",
     "options": ["add to SFD", "leave alone", "retire"],
     "answer": "leave alone", "answered_by": "consultant", "at": "..."}
  ],
  "open": [],
  "manual_steps_after": ["deploy BPMN in the REIS editor"]
}
```

`open` **must be empty** before you generate. If it is not, you are not ready.

**Nothing mechanically enforces that.** No script reads this file, and no script creates it — the
hard rule above holds only because whoever is driving honours it. So write the record even when it
feels like paperwork: it is the only trace that the questions were asked, and the only way the next
person can tell a confirmed decision from an assumption that happened to be right.

## After the part is injected — verify the second half

Discovery ends when the artifact is written, but three parts are not finished when they inject:
a form is not live until **published**, a BPMN is not running until **deployed**, a rule does
nothing until **compiled**. All three look complete.

```bash
python .claude/plugins/reis-config/scripts/config_check.py drift
```

That reports rows that never landed, values that differ from the artifact, and each of those
pending manual steps. Whatever you told the consultant was outstanding, this is what checks it.
