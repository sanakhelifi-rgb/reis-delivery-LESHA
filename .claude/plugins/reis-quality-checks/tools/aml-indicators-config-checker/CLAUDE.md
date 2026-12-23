# CLAUDE.md — `aml-indicators-config-checker`

Compares the AML configuration deployed in the Reis database against the extracted AML SFD: 6 criteria C1 (segmentation) to C6 (selection_code on aggregation indicators).

## Help the user

- **Extract the spec first** — this tool needs a JSON spec built from the AML SFD (PDF or Excel) with `segments`, `indicators`, `thresholds`, `scoring_levels`. Help the user build that JSON if they don't have it yet.
- **Pick a mode**: `db` mode is preferred (live DB via `core.db_connector`); `csv` mode is for environments where direct DB access isn't possible (the user provides 4 CSV exports).
- **Map a KO** to a corrective action:
  - C1 / C2 KO → fix names / codes / dates / `is_enabled` of the affected rules in the DB.
  - C3 KO EXTRA → delete or disable in the DB; C3 KO MISSING → create in the DB.
  - C4 KO → update `threshold_entity` / `threshold_entity_value`.
  - C5 KO (range) → adjust `score` so it falls within `[min_score, max_score]` of the scoring_level.
  - C6 KO → set a valid `selection_code` on aggregation indicators.

## Don't

- Don't run any DML — this tool is **read-only on the DB**. Corrections are applied by the delivery team, not by the toolkit.
- Don't hardcode tool-specific table prefixes — the schema is per-project (`db-schema`).
- Don't suggest editing `runner_hook.py` or `lib/` to "fix" a check — those are pinned to the tool version.
- Don't expose the database password (it's loaded from env, never from yaml).
