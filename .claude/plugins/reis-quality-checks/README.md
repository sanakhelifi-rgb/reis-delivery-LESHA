# reis-quality-checks

The `qcheck` quality toolkit, **vendored** into this repo. Clone the repo and run it —
there is no `pip install reis-quality-toolkit`.

```bash
./qcheck doctor                     # self-check (Windows: qcheck.cmd)
./qcheck list                       # the 8 tools
./qcheck run --tool kyc-spec-checker --project <CLIENT> --sfd "<abs path>.xlsx"
./qcheck report --tool kyc-spec-checker
```

**Never call a bare `qcheck`.** That resolves off PATH to whatever version the machine
happens to have installed, which is not this code. Always go through the repo-root launcher.

First run on a new machine needs the third-party libraries only:

```bash
python -m pip install -r .claude/plugins/reis-quality-checks/requirements.txt
```

## Layout

| Path | What |
|---|---|
| `core/ tools/ reference/` | **Upstream code — do not hand-edit.** See `VENDORED.md`. |
| `qcheck.py` | Launcher target; puts this dir on `sys.path`, calls `core.cli:main`. |
| `requirements.txt` | Third-party deps. The toolkit itself is never pip-installed. |
| `sfd-templates/` | Blank Olfa SFD templates (KYC + AML). **Read-only** — copy, never edit. |
| `plugin.yaml` | Manifest: upstream version, entry points, tool set. |
| `VENDORED.md` | Upstream version/commit, local deltas, upgrade procedure. |

The split is product vs engagement. The blank **SFD templates ship here**, because every
engagement starts from the same two files. **Client data does not**: `reis-quality-toolkit/`
at the repo root holds `quality-checks/<CLIENT>/` (config + outputs) and `inputs/<CLIENT>/`
(SFDs, CSVs), and **it is not in a fresh clone** — `/to-sfd-template` creates it on the first
run for a client.

That data stays at the repo root rather than moving in here for a concrete reason:
`core/loader.py` finds a project by walking up from the current directory looking for
`<dir>/reis-quality-toolkit/quality-checks/` (`TOOLKIT_WRAPPER_NAME`), so leaving it there
means the loader needs no patch.

## Tools — the consultant 8

| Phase | Tools |
|---|---|
| DEF | `aml-spec-checker`, `kyc-spec-checker` |
| BUILD | `aml-indicators-config-checker`, `kyc-referentiels-lov-checker`, `kyc-risk-entity-config-checker` |
| PREGL | `stock-check`, `stock-check-aml` |
| POST | `post-golive-aml` |

Five upstream tools are deliberately not shipped (`spec-check`, `revue-sfd-kyc`,
`kyc-sfd-xlsx-checker`, `kyc-lov-risk-checker`, `check-reports`) — they are upstream's
`DEFAULT_EXCLUDED_TOOLS`, "not yet ready to ship to consultants".

## Replaces `reis-quality`

This plugin replaced `.claude/plugins/reis-quality/` (DPC-CQ V3.0, 73 criteria) on
2026-09-01. Its `/review-sfd`, `/verify-config`, `/validate-stock`, `/quick-check`,
`/gen-report` and `/smoke-test` commands were never wired into `.claude/commands/`, so
they were documentation rather than working entry points. Recover from git history if the
checklist content is ever wanted.
