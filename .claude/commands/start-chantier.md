# /start-chantier — Activate a Module Chantier

Validate prerequisites, brief the team, and mark a chantier as active.

## Arguments

- `$ARGUMENTS` — Required: chantier code (e.g., "KYC-SFD", "AML-CONFIG", "PM-START", "SETUP-INSTALL")

## Steps

1. Load skill `project-management`
2. Follow the workflow defined in `.claude/skills/project-management/commands/start-chantier.md`
3. Validate prerequisites (previous chantier gate must be `[x]`)
4. Check team readiness (all required roles assigned)
5. Generate chantier brief (tasks, deliverables, gates, team)
6. On user confirmation: update `PROJECT.yaml` chantier status to `in_progress` and update TODO.md timestamp
