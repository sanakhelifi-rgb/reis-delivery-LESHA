# /close-chantier — Close a Module Chantier

Verify all tasks are complete, create a signoff document, update TODO.md and PROJECT.yaml, and prepare the next chantier.

## Arguments

- `$ARGUMENTS` — Required: chantier code (e.g., "KYC-SFD", "AML-CONFIG", "PM-START")

## Steps

1. Load skill `project-management`
2. Follow the workflow defined in `.claude/skills/project-management/commands/close-chantier.md`
3. Pre-close verification: all tasks `[x]`, all artifacts exist
4. Run validators on Config chantier artifacts
5. Identify approver (must have required role, cannot be the worker)
6. Create signoff document in `modules/{mod}/reviews/signoffs/` (or `docs/deliverables/` for transverse)
7. On user confirmation: mark gate `[x]`, update PROJECT.yaml chantier status to `completed`, update completion log
8. Brief the next chantier in the lifecycle
