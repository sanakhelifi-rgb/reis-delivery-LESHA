# Vendored REIS Quality Toolkit

The toolkit source lives **in this repo**, inside the `reis-quality-checks` plugin.
There is no `pip install reis-quality-toolkit` step any more — clone the repo and run
`./qcheck`.

| | |
|---|---|
| Upstream version | **1.2.2** (CHANGELOG dated 2026-08-07) |
| Upstream commit | `d50a3306436ee520b7b4eaa7055d092a37f7d549` |
| Upstream repo | `Reis-Quality-Checks/reis-quality-toolkit` |
| Vendored on | 2026-09-01 |
| Moved into the plugin | 2026-09-01 |
| Previously | pip-installed wheel **1.1** in the `qcheck-env` venv |

## Layout

```
qcheck / qcheck.cmd                        <- repo-root launchers (no install)
.claude/plugins/reis-quality-checks/       <- THE CODE
  qcheck.py                                <- launcher target; puts this dir on sys.path
  core/ tools/ reference/                  <- VENDORED upstream code
  sfd-templates/                           <- blank Olfa SFD templates (product)
  requirements.txt                         <- third-party deps (still pip-installed)
  plugin.yaml  README.md  VENDORED.md
reis-quality-toolkit/                      <- THE CLIENT DATA (repo root)
  quality-checks/<CLIENT>/                 <- config + outputs
  inputs/<CLIENT>/                         <- SFDs / CSVs
        NOT SHIPPED — /to-sfd-template creates this on the first run for a client
```

**Why the split.** `core/loader.py` hardcodes `TOOLKIT_WRAPPER_NAME = "reis-quality-toolkit"`
and discovers a project by walking up from CWD probing `<dir>/quality-checks/` and
`<dir>/reis-quality-toolkit/quality-checks/`. Leaving the data at the repo root under that
exact name means the loader needs **no patch** — the code can live anywhere. Moving the data
into the plugin would require patching `TOOLKIT_WRAPPER_NAME` and re-applying it on every
upgrade; that was considered and rejected.

Discovery is unchanged: `core.loader` walks up from CWD looking for
`quality-checks/` **or** `<dir>/reis-quality-toolkit/quality-checks/`
(`TOOLKIT_WRAPPER_NAME`), so running `./qcheck` from anywhere in the repo finds
the the reference client project exactly as the installed wheel did.

## Tool set — the consultant 8

Vendored deliberately as the **consultant edition**, matching upstream
`scripts/build_consultant_wheel.py`:

```
aml-spec-checker              kyc-spec-checker
aml-indicators-config-checker kyc-referentiels-lov-checker
kyc-risk-entity-config-checker
stock-check                   stock-check-aml               post-golive-aml
```

**Not vendored** (upstream `DEFAULT_EXCLUDED_TOOLS` — "not yet ready to ship to
consultants"): `spec-check`, `revue-sfd-kyc`, `kyc-sfd-xlsx-checker`
(superseded by `kyc-spec-checker`), `kyc-lov-risk-checker`, `check-reports`.
Also skipped: `aml-sfd-config-checker` — no `manifest.yaml`, so the catalogue
never saw it as a tool.

Dropping `check-reports` is why `requirements.txt` omits `google-genai` and
`cerebras_cloud_sdk`: they are that tool's LLM providers only.

## Local deltas from upstream

Re-vendoring? Re-apply these.

1. **`core/doctor.py` — vendored-mode branch.** Upstream assumes a pip install
   and, finding no `qcheck` script, prints
   `pip install reis-quality-toolkit` and exits 1 — wrong here. The added
   `_vendored_root()` / `_run_vendored()` pair detects the vendored layout
   (a `qcheck.py` beside `core/`), reports it, and checks third-party deps
   instead. Marked in-file with a `VENDORED DELTA` banner.
2. **`core/doctor.py` — launcher hint.** The vendored branch used to print
   `root.parent / 'qcheck'`, which was right when the code sat one level under
   the repo root. Now the code is three levels deep in `.claude/plugins/`, so
   `_repo_root()` walks up to the directory actually holding the `qcheck`
   launcher. Same `VENDORED DELTA` block.
3. **`core/CLAUDE.md` and `tools/*/CLAUDE.md` came along with the code.** They
   are upstream maintainer notes and still describe the wheel deployment
   ("they never edit core/ — it's inside their site-packages"), which is no
   longer true here. Kept because they document the engine contracts well.
   Their "do not modify" guidance still applies: change `core/` only for a
   vendoring delta, and record it in this file.
4. **`sfd-templates/` moved INTO the plugin** (2026-09-01), from
   `reis-quality-toolkit/sfd-templates/`. They are product — every engagement seeds from the
   same two files — so they belong with the shipped code, not in the client-data folder that a
   fresh clone does not even have. Not an upstream delta: upstream ships no SFD templates, so
   re-vendoring will not touch them. Referenced by the `to-sfd-template` skill.

## Upgrading

1. Pull upstream, re-copy `core/ tools/ reference/` into
   `.claude/plugins/reis-quality-checks/`, keeping the 8-tool filter.
2. Re-apply the deltas above.
3. Re-run the parity check: `kyc-spec-checker` and `aml-spec-checker` against
   the current the reference client SFDs, compared to the last known-good verdicts.
4. Update the version/commit table at the top of this file.

## AML template note

Upstream 1.2.2 moved the AML reference to `Config_Template_AML_V1.2.xlsx`
(sheet `5.2 WF_AML_Forms` -> `5.2 AML_Forms`, entity `WFAMLFormField` ->
`AMLFormField`, two new optional columns). The checker accepts **both** sheet-name
generations, so the existing the reference client AML SFD runs unchanged — a deliberate
decision to keep the current SFD rather than migrate. Upstream also ships
`scripts/generate_aml_sfd_template.py`, which generates a newer fillable
`SFD-AML-TEMPLATE-V1.5.xlsx`; that script is **not** vendored, and
`sfd-templates/SFD-AML-TEMPLATE.xlsx` (now in this plugin) is untouched.
