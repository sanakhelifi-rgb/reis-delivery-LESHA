---
name: start-chantier
description: Validate prerequisites and activate a module chantier
skill: project-management
version: "2.1"
---

# /start-chantier [MODULE-CHANTIER]

Validate that a module chantier is ready to begin, brief the team on what's ahead,
and mark the chantier as active.

## Usage

```
/start-chantier <module-chantier>
```

## Arguments

| Argument | Description | Required |
|----------|-------------|----------|
| module-chantier | Chantier to start (e.g., KYC-SFD, AML-CONFIG, TFS-RECETTE, PM-START) | Yes |

## Examples

```
/start-chantier PM-START
/start-chantier KYC-CONFIG
/start-chantier AML-RECETTE
```

## Chantier Lifecycle Order

Each module follows this sequence:
```
SFD -> STD -> Stock -> Config -> Recette -> Formations -> DeplProd -> GoLive -> Handover
```
Transverse chantiers: `PM-START -> PM-SUIVI (ongoing) -> PM-CLOTURE` and `SETUP-INSTALL`.

## Workflow

### Step 1: Validate Prerequisites

1. Read `PROJECT.yaml` for current project status, enabled modules, and team
2. Read `TODO.md` for task statuses
3. Parse the module and chantier from the argument (e.g., `KYC-CONFIG` -> module=KYC, chantier=CONFIG)
4. Verify the module is enabled in `PROJECT.yaml`
5. **For PM-START:** Verify PROJECT.yaml is configured (client name not `${CLIENT_NAME}`, at least one module enabled, team members assigned)
6. **For other chantiers:** Verify the prerequisite chantier's gate task is marked `[x]`:
   - STD requires SFD gate `[x]`
   - STOCK requires STD gate `[x]`
   - CONFIG requires SFD gate `[x]` (and STD gate for integration tasks)
   - RECETTE requires CONFIG gate `[x]` (and XMOD-CONFIG-01 cross-module gate)
   - FORMATIONS can start in parallel with RECETTE (no gate dependency)
   - DeplProd requires RECETTE GO-for-production gate `[x]`
   - GoLive requires DeplProd tasks complete
   - Handover requires GoLive gate `[x]`
7. If prerequisites not met: STOP, report what's missing

### Step 2: Check Team Readiness

1. Extract all tasks for this chantier from TODO.md (match by `MODULE-CHANTIER-` prefix in Code column)
2. For each task, identify the assigned role from the Assignee column (PM, SA, FC, IE, QA)
3. Cross-reference with PROJECT.yaml team section:
   - Flag any roles with tasks but no named team member assigned
4. Only show tasks for enabled modules (per `scope-awareness.md` rule)

### Step 3: Generate Chantier Brief

Display to user:

```
## {Module} - {Chantier Name}

**Status:** READY TO START
**Prerequisites:** All met

### Tasks ({count})

| # | Code | Task | Assignee | Status | Dependencies | Artifact |
|---|------|------|----------|--------|--------------|----------|
{tasks from TODO.md for this chantier}

### Key Deliverables
- {list artifacts from the Artifact column}

### Gates to Pass
- {gate code}: {description} -- Requires: {approver roles from PROJECT.yaml}

### Team Assignments
| Role | Team Member | Tasks |
|------|------------|-------|
| SA | {name} | {count} tasks |
| FC | {name} | {count} tasks |
| IE | {name} | {count} tasks |
```

### Step 4: Activate Chantier (requires user confirmation)

1. ASK USER: "Ready to mark {MODULE-CHANTIER} as active?"
2. On confirmation:
   - Update `PROJECT.yaml` chantier status from `not_started` to `in_progress`
   - Update TODO.md "Last updated" timestamp in Progress Summary
   - Add a note: `{MODULE-CHANTIER} started on {date}`
3. On rejection: no changes made

## Integration Rules

- **scope-awareness.md**: Only show tasks for enabled modules
- **review-gates.md**: Verify prerequisite chantier gate is `[x]`
- **todo-management.md**: Read TODO.md before any work; never update without user confirmation
- **config-safety.md**: No writes without explicit confirmation
