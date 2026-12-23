# /review-chantier — Audit Chantier Gate Readiness

Check whether a chantier's gate is ready to close. Audits task completion, verifies artifacts, and generates a readiness report.

## Arguments

- `$ARGUMENTS` — Required: chantier code (e.g., "KYC-CONFIG", "AML-RECETTE", "PM-START")
  - Optional flags: `--quick` (summary only), `--output <path>` (save report to file)

## Steps

1. Load skill `project-management`
2. Follow the workflow defined in `.claude/skills/project-management/commands/review-chantier.md`
3. Parse all tasks for the chantier from TODO.md
4. Audit completion status, verify artifacts exist, run validators
5. Assess gate readiness: READY / NOT READY / BLOCKED
6. Generate readiness report with blockers and recommendations
7. This is read-only — no changes to TODO.md or PROJECT.yaml
