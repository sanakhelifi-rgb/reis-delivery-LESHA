# CLAUDE.md — `aml-spec-checker`

Verifies the conformity of an AML SFD Config Excel: C1–C6 (template) + CQ1–CQ6 (DPS10-DEF-AML-F quality).

## Help the user

- **Configure expected values** in the consumer's `quality-checks/expected-values.yaml` under
  `checks_by_tool.aml-spec-checker:`. The defaults in this tool's
  `checks.yaml` set every check's `expected: OK`. Override only when a project
  has a documented derogation.
- **Run a check**: explain that `qcheck run --tool aml-spec-checker --sfd <path>.xlsx` produces both a JSON verdict (under `quality-checks/outputs/aml-spec-checker/`) and a detailed Excel report alongside. If `--sfd` is omitted, the engine prompts for it.
- **Diagnose a KO**: in the run JSON, find the failing check by `id`, read its `ecart`. The Excel report has one sheet per check ID (e.g. sheet `C3` for missing required fields) with row-by-row anomaly lists. The user typically fixes those rows in the SFD and re-runs.
- **Choose a mode**: if the user only wants a quick template check, suggest `--dry` (skips quality CQ1–CQ6); if they want only the quality review, suggest `--quality`. Default is the full pass.
- **Interpret severity**: C1–C5 + CQ2–CQ6 are *major* / *blocker* — a single KO blocks the gate. C6 is *major*. CQ1 is *minor* (informational).

## Don't

- Don't modify `runner_hook.py` or anything in `lib/` — internal logic is read-only for consultants.
- Don't expose the SFD content or DB credentials in chat. The tool runs locally and writes locally; nothing should be uploaded.
- Don't suggest re-using check IDs from this tool in other tools' `checks.yaml` — IDs are tool-scoped.
- Don't bypass a blocker KO. If the user wants to mark a criterion as not-applicable, the right move is to set the project's `expected-values.yaml` accordingly *with a documented PM justification*, not to silence the check.

## Reference assets

`tools/aml-spec-checker/data/Config_Template_AML_V1.2.xlsx` is the **bundled V1.2 spec template** (delivered by the Quality Director 2026-07 — key rename `Code KYC FORM`→`Code AML FORM`, new `Code Formulaire` FK, 4 new Stock fields, DS in Queues.Type) — read at module import time by `runner_hook.py` via `core/extractors/aml_config_template.py` and `lib/template_schema.py`. The 7 module-level dicts (`SHEET_LOOKUP`, `EXPECTED_COLUMNS`, `REQUIRED_FIELDS`, `LOV_VALUES`, `MULTI_VALUE_FIELDS`, `CROSS_REFS`, `TYPES_MAP`) are derived from it — *do not* hand-edit them in `runner_hook.py`. To change a rule, edit the template and rebuild. If the template is missing or unreadable, the module raises `ImportError` (hard cutover, no V1.0/V1.1 fallback).
