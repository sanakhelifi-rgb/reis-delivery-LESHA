---
name: review-chantier
description: Check chantier gate readiness and identify blockers
skill: project-management
version: "2.1"
---

# /review-chantier [MODULE-CHANTIER]

Check whether a chantier's gate is ready to close. Audits task completion,
verifies artifacts, and generates a readiness report with blocker analysis.

## Usage

```
/review-chantier <module-chantier> [--quick] [--output <path>]
```

## Arguments

| Argument | Description | Required |
|----------|-------------|----------|
| module-chantier | Chantier to review (e.g., KYC-SFD, AML-CONFIG, TFS-RECETTE) | Yes |

## Options

| Option | Description | Default |
|--------|-------------|---------|
| --quick | Summary only, skip artifact verification | false |
| --output `<path>` | Write report to file | display only |

## Examples

```
/review-chantier KYC-CONFIG
/review-chantier AML-RECETTE --quick
/review-chantier PM-START --output docs/deliverables/pm-start-readiness.md
```

## Workflow

### Step 1: Parse Chantier Structure

1. Read `TODO.md` and extract all tasks for the given module-chantier (match by `MODULE-CHANTIER-` prefix in Code column)
2. Identify the GATE task(s) for this chantier (marked with `🔒 GATE` in Task column)
3. Read `PROJECT.yaml` for review gate configuration and required approvers
4. Verify module is enabled (per `scope-awareness.md`). Skip TFS tasks marked `DISABLED`.

### Step 2: Task Completion Audit

For each task in the chantier, parse the Status column. Extract only the marker character `[x]`, `[~]`, `[ ]`, `[!]` — ignore any text after it (e.g., `[x] AB — done` counts as completed).

- `[x]` Completed -- verify claimed artifact file exists (Glob for the path in Artifact column)
- `[~]` In progress -- note assignee and expected artifact
- `[ ]` Not started -- flag as pending
- `[!]` Blocked -- extract blocker reason from status text

Note: Some task codes have B/C suffixes (e.g., `KYC-CONFIG-09B`). Include these in the count.

Calculate:
- Completion percentage
- Count by status
- Blocked task list with reasons

### Step 3: Artifact Verification (skip if --quick)

For each artifact listed in the Artifact column of completed tasks (skip `--` entries):
1. Verify file exists at the expected path under `modules/{mod}/config/`
2. Run the matching validator from `.claude/validators/`:
   - `*.formio.json` -> `validate-formio.sh`
   - `*.bpmn20.xml` -> `validate-bpmn.sh`
   - `*.dsl` -> `validate-dsl.sh`
   - `*.jrxml` -> `validate-jrxml.sh`
   - `*.mapping.yaml` -> `validate-mapping.sh`
   - `*.yaml` -> `validate-yaml.sh`
3. Check review checklists exist in `modules/{mod}/reviews/checklists/`
4. Report per artifact: Present + Valid / Present + Invalid / Missing

For transverse chantiers (PM-START, PM-SUIVI, PM-CLOTURE, SETUP-INSTALL), check deliverables in `docs/deliverables/` instead.

### Step 4: Gate Readiness Assessment

Check against `review-gates.md` rules:
- All preceding tasks in chantier are `[x]`?
- Review checklist exists?
- Required approvers are named in PROJECT.yaml team?
- Cross-chantier dependencies satisfied (e.g., CONFIG depends on SFD gate)?

Determine gate status: **READY** / **NOT READY** / **BLOCKED**

### Step 5: Generate Readiness Report

```
## {Module} - {Chantier} Readiness Report

**Date:** {today}
**Module:** {module} | **Chantier:** {chantier name}
**Gate Status:** {READY / NOT READY}

### Task Status

| # | Code | Task | Assignee | Status | Artifact | Valid |
|---|------|------|----------|--------|----------|-------|
{per-task breakdown from TODO.md}

### Summary
- Total tasks: {N}
- Completed: {N} ({pct}%)
- In progress: {N}
- Not started: {N}
- Blocked: {N}

### Gate: {gate code}
- Status: {READY / NOT READY}
- Required approvers: {list from PROJECT.yaml}
- Missing prerequisites: {list if any}

### Blockers
{for each blocked or incomplete task that blocks the gate}
1. **{code}**: {description}
   - Status: {current status}
   - Blocker: {reason}
   - Action needed: {suggested resolution}

### Recommendations
{prioritized list of actions to reach gate readiness}
1. {most impactful action first}
2. ...
```

### Step 6: Save Report (if --output specified)

Write the readiness report to the specified path.

## Integration Rules

- **Read-only** -- this command makes no changes to TODO.md or PROJECT.yaml
- **scope-awareness.md**: Only review tasks for enabled modules
- **review-gates.md**: Gate prerequisites and approver requirements
- **validation-workflow.md**: Artifact validation via validators
