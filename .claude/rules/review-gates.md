---
description: Rules for review gate approval process -- tasks marked with GATE emoji
globs:
  - "TODO.md"
  - "modules/*/reviews/**"
---

# Review Gates

Tasks marked with `🔒 GATE` in TODO.md are quality checkpoints that enforce approval before proceeding.

## Gate Prerequisites

Before a gate can be approved:

1. **All preceding tasks** in that chantier must be `[x]` (completed)
2. **Cross-chantier dependencies** listed in the Dependencies column must also be `[x]`
3. **A review checklist** must exist in the module's `reviews/checklists/` directory

## Gate Types

Gates in the WBS follow a consistent pattern per chantier:

| Gate Pattern | Example | Approver |
|-------------|---------|----------|
| SFD internal QA | KYC-SFD-11 | QA |
| SFD client validation (PV) | KYC-SFD-12 | PM, Client |
| STD internal QA | KYC-STD-04 | QA |
| STD client validation (PV) | KYC-STD-05 | PM, Client |
| Config technical review | KYC-CONFIG-13 | QA |
| Recette test book QA | KYC-RECETTE-02 | QA |
| Recette GO for client UAT | KYC-RECETTE-05 | QA |
| Recette client validation (PV) | KYC-RECETTE-08 | PM, Client |
| Recette GO for production | KYC-RECETTE-09 | QA |
| Training materials QA | KYC-FORMATIONS-09 | QA |
| Go-Live validation (PV) | KYC-GOLIVE-06 | PM, Client |

## Approval Rules

- A gate **cannot** be marked complete by the person who did the work -- only by a reviewer
- The reviewer must have one of the required roles for that gate (QA, PM, or Client)
- When approving, create a signoff document in `modules/{mod}/reviews/signoffs/`

## Signoff Document Format

```markdown
# {Module} - {Chantier} Gate Approval

**Date:** YYYY-MM-DD
**Gate:** {code} -- {description}
**Reviewer:** {Name} ({Role})
**Decision:** APPROVED / APPROVED WITH RESERVES / REJECTED

## Checklist Summary
- Total checks: N
- Passed: N
- Failed: N

## Notes
{Any observations or conditions}
```

Save to: `modules/{mod}/reviews/signoffs/{module}-{chantier}-signoff-{YYYY-MM-DD}.md`

## If a Gate Is Blocked

- Identify which preceding tasks are incomplete or blocked
- Report the blocker to the user
- Suggest the next actionable task to unblock the gate
