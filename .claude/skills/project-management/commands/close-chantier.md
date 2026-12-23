---
name: close-chantier
description: Verify completion, create signoff document, and close a module chantier
skill: project-management
version: "2.1"
---

# /close-chantier [MODULE-CHANTIER]

Verify all chantier tasks are complete, create a formal signoff document,
update TODO.md, and prepare the team for the next chantier.

## Usage

```
/close-chantier <module-chantier>
```

## Arguments

| Argument | Description | Required |
|----------|-------------|----------|
| module-chantier | Chantier to close (e.g., KYC-SFD, AML-CONFIG, TFS-RECETTE) | Yes |

## Examples

```
/close-chantier PM-START
/close-chantier KYC-SFD
/close-chantier AML-CONFIG
```

## Chantier Lifecycle Order

Each module follows this sequence:
```
SFD -> STD -> Stock -> Config -> Recette -> Formations -> DeplProd -> GoLive -> Handover
```

## Workflow

### Step 1: Pre-Close Verification

Run the equivalent of `/review-chantier MODULE-CHANTIER` internally:
1. Parse TODO.md for all tasks in the chantier (match by `MODULE-CHANTIER-` prefix in Code column)
2. Verify ALL tasks are `[x]` (completed) — ignore any text after the `[x]` marker
3. Verify all artifacts exist at expected paths (check the Artifact column)
4. Check review checklists are present in `modules/{mod}/reviews/checklists/`

**If ANY task is not `[x]`:** STOP immediately. Display what remains incomplete
and suggest running `/review-chantier {MODULE-CHANTIER}` to see the full picture.

### Step 2: Artifact Validation (Config chantiers)

For Config chantiers (KYC-CONFIG, AML-CONFIG, TFS-CONFIG), run validators on all config artifacts:
- `validate-formio.sh` on all `*.formio.json` in `modules/{mod}/config/forms/`
- `validate-bpmn.sh` on all `*.bpmn20.xml` in `modules/{mod}/config/workflows/`
- `validate-dsl.sh` on all `*.dsl` in `modules/{mod}/config/rules/` and `modules/{mod}/config/scenarios/`
- `validate-mapping.sh` on all `*.mapping.yaml` in `modules/{mod}/config/data-integration/`

**If any validation fails:** STOP. Report the failures. Do not proceed until all
artifacts pass validation.

For other chantiers, skip full validation (artifacts were validated during Config).

### Step 3: Identify Approver

1. Identify the gate task in TODO.md and its required approver roles (QA, PM, Client)
2. Display: "This gate requires approval from: {list of required roles}"
3. ASK USER: "Who is approving this chantier closure? (Enter name and role)"
4. Validate the approver:
   - Name must match a team member in PROJECT.yaml
   - Role must be one of the required approvers for this gate
5. If not a valid approver: warn and ask to provide a correct approver
   - Per `review-gates.md`: a gate CANNOT be approved by the person who did the work

### Step 4: Collect Notes

ASK USER: "Any notes or observations for the signoff document? (Enter text or 'none')"

### Step 5: Create Signoff Document

Generate the signoff document:

```markdown
# {Module} - {Chantier} Gate Approval

**Date:** {YYYY-MM-DD}
**Reviewer:** {Name} ({Role})
**Decision:** APPROVED

## Chantier Summary
- Module: {Module}
- Chantier: {Chantier Name}
- Tasks completed: {N}/{N}
- Artifacts produced: {count}

## Deliverables
{list of artifact files from the Artifact column}

## Checklist Summary
- Total checks: {N}
- Passed: {N}
- Failed: 0

## Notes
{user-provided notes or "No issues noted."}
```

Save to:
- Module chantiers: `modules/{mod}/reviews/signoffs/{module}-{chantier}-signoff-{YYYY-MM-DD}.md`
- Transverse chantiers (PM-START, PM-CLOTURE, SETUP-INSTALL): `docs/deliverables/{chantier}-signoff-{YYYY-MM-DD}.md`

ASK USER: "Signoff document ready. Confirm to save and close the chantier?"

### Step 6: Update TODO.md and PROJECT.yaml

After user confirmation:
1. Mark the GATE task as `[x] {approver initials} -- approved`
2. Update `PROJECT.yaml` chantier status from `in_progress` or `review` to `completed`
3. Add entry to Completion Log:
   ```
   | {date} {time} | {gate-code} | {gate description} | {approver initials} | -- | {reviewer name} |
   ```
4. Update Progress Summary table:
   - Recalculate completed/in-progress/blocked counts for this phase
   - Update percentage
   - Update "Last updated" timestamp and "Updated by"

### Step 7: Prepare Next Chantier

Determine the next chantier in the lifecycle sequence:
- SFD -> STD
- STD -> Stock + Config (can start in parallel, Config depends on SFD gate, Stock depends on STD gate)
- Config -> Recette
- Recette -> Formations + DeplProd
- DeplProd -> GoLive
- GoLive -> Handover

Display a brief for the next chantier(s):
- Tasks, assignments, key deliverables, gates
- Suggest: "Run `/start-chantier {NEXT}` when ready to begin."

**If Handover is being closed (last chantier):**
- Check if all modules have completed their Handover
- If yes: suggest closing the project with `/close-chantier PM-CLOTURE`

## Integration Rules

- **review-gates.md**: Gate cannot be approved by the worker; must be a required_approver
- **todo-management.md**: Never mark task `[x]` without user confirmation; update Completion Log
- **validation-workflow.md**: Run validators before closing Config chantiers
- **scope-awareness.md**: Only count tasks for enabled modules
- **config-safety.md**: All writes require explicit user confirmation
