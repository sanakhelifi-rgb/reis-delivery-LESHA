---
name: config-status
description: Show how far the REIS configuration has got, and whether the parts still agree
plugin: reis-config
version: "2.0"
allowed-tools:
  - Read
  - Glob
  - Bash
  - mcp__delivery-db__query_database
---

# /config:status

Two questions no single part can answer:

- **How far has this configuration got?** what is generated, what is injected, per part
- **Do the parts still agree?** the cross-part invariants

```
/config:status                # both, against the live install
/config:status --offline      # artifact checks only (no DATABASE_URL needed)
```

Client, module and REIS version all come from `PROJECT.yaml`.

---

## Run it

```bash
python .claude/plugins/reis-config/scripts/config_check.py status   --check-db
python .claude/plugins/reis-config/scripts/config_check.py validate --check-db
```

`--offline` simply means running the scripts below WITHOUT `--check-db`; there is no
`--files-only` flag on `config_check.py`. Exit codes: **0** clean · **1** a check failed ·
**2** could not run (no spine, no `PROJECT.yaml`, or `--check-db` without `DATABASE_URL`).

### Two more, when the answer is not in those

```bash
python .claude/plugins/reis-config/scripts/config_check.py drift     # artifacts vs the live rows
python .claude/plugins/reis-config/scripts/config_check.py mapping --check-db
```

**`drift`** answers *"the part ran clean, so why is nothing happening in REIS?"*. `status` says a
part is injected; `drift` says whether the rows still match the artifact and — the usual answer —
whether the **second step** was ever done: a form injected but not published, a BPMN stored but not
deployed, a rule seeded but not compiled. Run it whenever a part is reported done and the behaviour
is missing.

A `WARN` is not automatically an error. The REIS UI is a legitimate place to change configuration,
so a value difference means the artifact and the install disagree and someone must decide which is
right. A `FAIL` means the row never landed.

**`mapping`** answers *"is our cached schema still true?"*. `schemas/db_mapping.yaml` is a cache
every part grounds against; a column cached but absent from the install **fails**, because a part
grounding on it would generate against a phantom. Run it after a platform upgrade, before trusting
any part's grounding step.

### After editing the plugin itself

```bash
python .claude/plugins/reis-config/tests/check_plugin.py
```

Not a config check — the plugin's own invariants (spine vs reader, docs vs spine, no client names,
every declared header well-formed). Needs no database, no client and no SFD.

## Reading the status table

```
 #  part        generated          provenance   injected (live row counts)
 1  risk        yes (3 files)      yes          risk_level=4, risk_entity=12/18, risk_value=1316
 5  workflows   partial (1 of 2)   -            recertification_frequency=8
```

- **generated** — the artifacts the spine declares for that part exist on disk. `partial` names
  how many are missing; an `optional` artifact never counts as missing.
- **provenance** — `yes` means the part recorded `tables_verified` and `confluence_pages`.
  **`no-ground` means it was generated without the agent grounding step** — the artifacts may be
  built against stale assumptions. Treat it as unverified.
- **injected** — live row counts. `12/18` is **enabled/total**: they differ when disabled rows
  exist, which is normal — a retired risk factor stays as a disabled row rather than being
  deleted. Only the enabled figure should match the CSV.
- **`workflows: partial`** is a KNOWN GAP, not a norm: generated BPMN still lands under
  `config/workflows/` while every other artifact goes to `generated/{CLIENT}/`. Tracked as
  `bpmn-artifact-location` in `_index.yaml`; the decision is to move it. Deployment through the
  REIS engine is separate and is what `config_check.py drift` checks.

## Reading the validation

Each cross-part invariant reports PASS / FAIL / skip. A **skip** is informative, not a pass —
it names what was not checked and why, most often "needs `--check-db`" or "that part is not
generated yet".

| Check | Why it matters |
|---|---|
| artifact headers match the spine | the header *is* the contract with the injector |
| risk bands contiguous | a gap means a score in the gap gets no level |
| risk values resolve | a value pointing at an undeclared entity or level is dead weight |
| **1** scored-field reachability | a field neither named as a `customers` column nor mapped **silently scores nothing** |
| **2** LOV codes == risk value codes | a dropdown offers a code the risk engine cannot grade |
| **3** form LOV tags exist | the dropdown renders empty |
| **5** queue chain resolves | cases stop moving, with no error |
| **6** composite children resolve | the injector skips the link silently, so the role grants nothing |

Every one of these fails **silently** in REIS. Nothing in the product complains — the
configuration simply does not work. That is the whole reason this command exists.

## When to run it

- after any `/config:<part>`, to confirm that part did not break an earlier one
- before a review gate, as the evidence that the configuration is coherent
- after a platform upgrade — if `reis.version` moved, the schema may have too
- when something "isn't working" in the app and the config looks right

## What it does not do

It does not fix anything, and it does not inject. A FAIL means go back to the part that owns the
artifact and re-run its `/config:<part>`. It also cannot tell you whether a report's SQL is
*correct* — only that its tables exist; run the report to know that.

## Reporting back

Summarise for the consultant in plain language: which parts are done, which are outstanding,
which have no provenance, and what each FAIL means for the running system. If everything passes,
say so plainly and name the next part in dependency order.
