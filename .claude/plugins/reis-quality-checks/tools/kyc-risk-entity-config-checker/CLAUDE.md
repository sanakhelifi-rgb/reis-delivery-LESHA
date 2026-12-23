# CLAUDE.md — `kyc-risk-entity-config-checker`

Verifies risk_entity / risk_value (DB) vs the KYC SFD. 8 checks C1–C8 cover CQ-1 (conformity) + CQ-2 (no null weighting). 2-pass matching (code → label) with an optional human-review workflow.

## Help the user

- **Choose a workflow**: for a routine check, run direct (Pass 1 only with no `--emit-mapping`). For projects with naming-divergence between SFD (`country_pp`, `country_pm`) and DB (`country`, `nationality`), use Tier 1 (emit mapping → reviewer edits → re-run) — the validated mapping JSON becomes the audit trail.
- **Diagnose C5c (CODE DIVERGENT)**: the same business value has different codes in DB and SFD. Surface the pair, recommend renaming the DB code (changing the SFD invalidates the contractual spec).
- **Diagnose C2 KO**: the entity weight in DB doesn't match the SFD. Common cause: a draft SFD value got deployed before the final SFD was signed off.
- **Diagnose C6 KO**: the entity value's risk_level differs between DB and SFD. Check if it's actually a FR/EN alias (RF↔LR etc.) — those are tolerated, as are free-text names ("High risk", "Risque Élevé"). The risk_level_id↔SFD-code mapping is deterministic (code aliases → name keywords → numeric value); if the run printed a `[WARN] build_risk_level_map` line, the order-based fallback was used — review the mapping before trusting C6 KOs. If genuinely divergent, correct the DB `risk_level_id`.
- **Diagnose C8 (DÉSACTIVÉE EN DB)**: `risk_value` rows with `is_enabled=false` are excluded from the strict comparison and reported as a minor cleanup reserve — recommend deleting or re-enabling per the SFD. If the SFD expects a value whose only DB occurrence is disabled, C5a (MANQUANT EN DB) is still raised with an explicit note.
- **Walk through Tier 2 if requested**: `--interactive` gives a CLI prompt for each ambiguous entity. Each prompt shows auto-suggestion + candidate list; user types `1-N` / `a` / `n` / `s` / `q`. NOT exposed via dashboard.

## Don't

- Don't run any DML — read-only on the DB.
- Don't suggest "fixing" an FR↔EN risk_level mismatch (`RF` vs `LR`) — those are equivalent by design.
- Don't edit `lib/` or the runner_hook to change the matching strategy — the 2-pass code→label algorithm is contractual.
- Don't expose mapping JSON files containing reviewer names if they're shared externally.
