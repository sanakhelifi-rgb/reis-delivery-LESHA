# `scripts/`

Split by **who runs it**, so you can tell at a glance whether a script is yours.
Every one was audited by checking whether anything a consultant actually invokes
references it — commands, skills, rules, docs, or another script.

```
scripts/
  run/           you run these by hand
  internal/      a command or skill runs these for you
  maintenance/   framework upkeep — not delivery work
```

A script here finds the repo root by looking **upwards for `CLAUDE.md` + `.claude/`**,
not by counting directories, so these buckets can be reshuffled without breaking
anything. Run them from anywhere.

## `run/` — you run these by hand

| Script | When |
|---|---|
| `run/init-project.sh` | **First thing, once.** Writes `PROJECT.yaml`, creates `modules/` for the enabled modules, filters `TODO.md`, wires the git hooks. Manifest-driven (`project-manifest.json`, which `project-setup.html` generates) or interactive. |
| `run/verify-setup.sh` | After setup, and whenever something behaves oddly. Checks the environment is complete. |
| `run/rollback-risk.py` | Replaying a `/config:risk` injection — a demo, a training run, a botched first attempt. `risk_value` has no unique constraint, so re-running the injector would insert a *second* copy of every graded value instead of matching it; this empties the risk tables first. **Wholesale delete, not a diff-revert** — only correct when the install held no risk config before the run you are undoing. |

## `internal/` — a command or skill runs these for you

You should not need to invoke these directly; they are listed so an unfamiliar name in
output is not a mystery.

| Script | Driven by |
|---|---|
| `internal/generate-project-yaml.py` | `run/init-project.sh` |
| `internal/seed-data/*` | `init-project.sh` (optional seed load) |
| `internal/config-loader.py` | `internal/seed-data/load-seed.py` only — generic CSV→table loading. **Not for configuration:** it writes with no dry run and no reference resolution. Config goes through the per-part injectors in `.claude/plugins/reis-config/scripts/`. |
| `internal/generate-dashboard.py`, `internal/wbs_parser.py` | `/project-dashboard` |
| `internal/check-quality-gates.py` | `/gate-check`, `/review-chantier` |
| `internal/reporting-queries.py` | Reporting helpers referenced from `README.md` |

The real work lives in the plugins, not here:
`.claude/plugins/reis-config/scripts/` (one `inject-<part>.py` per config part, plus
`sfd_read.py` / `sfd_to_csv.py` / `aml_vocab.py`) and
`.claude/plugins/reis-quality-checks/` (the `qcheck` engine, run via `./qcheck`).
`.claude/validators/*.sh` run automatically on file write via the PostToolUse hook.

## `maintenance/` — framework upkeep, not delivery work

Kept because the alternative is worse, but a consultant delivering a project will
never touch them.

| Script | Why it is still here |
|---|---|
| `maintenance/make-transfer-bundle.sh` | Produces the **next** template from a finished project — how this template was made. Delete it and the next version has to be assembled by hand, which is exactly how client data leaks. |
| `maintenance/scan-for-client-data.sh` | Checks a template or bundle for anything belonging to an engagement — filenames, text, office documents, leftover project state, filled credentials. `make-transfer-bundle.sh` runs it automatically; run it by hand before handing anything over. Add a past client's tokens to its pattern list rather than replacing the previous ones. |
| `maintenance/build-setup-page.sh` | Rebuilds `project-setup.html` from `project-setup.html.tpl` + `reference-catalogue.yaml`. Only needed if you extend the catalogue; without it the `.tpl` is dead weight. |
| `.claude/plugins/reis-config/scripts/build-skills.py` | Regenerates `skills/aml-*.md` from `schemas/platform-traps.yaml`. **Re-run it after adding a platform trap**, or the plugin self-check fails on a stale checksum — and adding traps as you discover them on your install is the intended workflow. |
| `.claude/plugins/reis-config/tests/check_plugin.py` | The plugin's own regression check; needs no DB or SFD. `/config:status` calls it. Run it after editing the plugin. |
| `.claude/validators/run-tests.sh` | Exercises the validators against `test-samples/`. Run it if you modify a validator. |
