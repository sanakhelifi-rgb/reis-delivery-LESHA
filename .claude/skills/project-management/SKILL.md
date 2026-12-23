---
name: project-management
description: >
  Project management for REIS delivery projects. Use when the user asks about
  project status, task assignment, next steps, quality gates, WBS management,
  or chantier lifecycle management (start, review, close chantiers).
argument-hint: "[action] e.g., status, next-task, gate-check, start-chantier, review-chantier, close-chantier"
---

# Skill: Project Management

## Context

You are helping manage a Vneuron REIS delivery project. This skill covers WBS tracking,
status reporting, gate management, and team coordination.

The WBS is organized **module-centric**: each module (KYC, AML, TFS) owns its full
delivery lifecycle through a sequence of chantiers (workstreams).

## When This Skill Applies

- User asks "What's the project status?"
- User asks "What should I work on next?"
- User wants to check gate readiness
- User wants a progress report
- User needs to understand task dependencies

## WBS Structure

### Modules
- **PM** -- Project Management (transverse)
- **SETUP** -- Environment & REIS Installation (transverse)
- **KYC** -- Know Your Customer
- **AML** -- Anti-Money Laundering (Transaction Monitoring)
- **TFS** -- Transaction Filtering/Screening

### Chantier Lifecycle (per module)

Each module follows this sequence:
```
SFD -> STD -> Stock -> Config -> Recette -> Formations -> DeplProd -> GoLive -> Handover
```

| Chantier | Description | Key Deliverables |
|----------|-------------|-----------------|
| SFD | Functional Specifications | SFD document, PV signature |
| STD | Technical Specifications | STD document, data mapping spec, PV signature |
| Stock | Data Import & Scanning | Import jobs, stock data, scan reports |
| Config | Build & Configuration | Forms, workflows, rules, reports, permissions |
| Recette | Validation & UAT | Test book (CDR), internal tests, client UAT, PV |
| Formations | Training | Training materials (pre-UAT, key-user, end-user, admin) |
| DeplProd | Production Deployment | Prod config, user accounts, cleanup |
| GoLive | Go-Live & Post-Assistance | Delta import, final scans, PV, post-support |
| Handover | Support Transfer | Delivery QA doc, support doc, handover meeting |

### Task Codes

Format: `[MODULE-CHANTIER-NN]` (e.g., `KYC-CONFIG-03`, `AML-SFD-01`, `PM-START-07`)

Some tasks added from the original WBS have a B/C suffix: `KYC-CONFIG-09B`, `AML-CONFIG-03C`.
These are supplementary tasks inserted within a chantier sequence.

### TODO.md Task Table (7 columns)

```
| # | Code | Task | Assignee | Status | Dependencies | Artifact |
|---|------|------|----------|--------|--------------|----------|
| 68 | KYC-CONFIG-01 | Configuration listes de surveillance | FC | [ ] | -- | `modules/kyc/config/lists/watchlists.yaml` |
| 69 | KYC-CONFIG-02 | Configuration matrice des risques | SA | [ ] | KYC-CONFIG-01 | `modules/kyc/config/rules/kyc-risk-scoring.rule.dsl` |
```

Status column may include text after the marker: `[x] AB -- done`, `[~] AB -- awaiting client`, `[ ] DISABLED`.

## Project Status Report

When asked for status, parse `TODO.md` and produce:

```
## Project Status: {Client Name} ({Project Code})

**Overall Progress:** {X}% ({N}/{Total} tasks)

| Module | Chantier | Tasks | Done | In Progress | Blocked | Progress |
|--------|----------|-------|------|-------------|---------|----------|
| KYC    | SFD      |   12  |  10  |      2      |    0    |   83%    |
| KYC    | Config   |   15  |   0  |      0      |    0    |    0%    |
| AML    | SFD      |    8  |   0  |      8      |    0    |    0%    |
| ...    | ...      |  ...  | ...  |    ...      |   ...   |   ...    |

### Upcoming Gates
- {gate code}: {description} -- {status: ready / N tasks remaining}

### Blocked Tasks
- {code}: {reason}

### Next Actions
1. {most critical next task}
2. {second priority}
```

## Next Task Recommendation

When asked "what should I work on next?":

1. Read `PROJECT.yaml` to identify the user's role and assigned modules
2. Read `TODO.md` for uncompleted tasks assigned to their role
3. Filter by enabled modules only (skip tasks marked `DISABLED`)
4. Check dependencies -- only suggest tasks whose prerequisites are `[x]`
5. Prioritize: blocked unblockers > critical path > gate prerequisites > other
6. Respect chantier order: SFD before STD before Config, etc.

## Gate Readiness Check

When checking if a gate is ready:

1. Identify the gate task in `TODO.md` (marked with `🔒 GATE`)
2. List all preceding tasks in that chantier
3. Check cross-chantier dependencies from the Dependencies column
4. Check each: `[x]` = done, anything else = not ready
5. Check that required review checklist exists in `modules/{mod}/reviews/checklists/`
6. Report: "Gate {code} is {READY / NOT READY}: {N}/{M} tasks complete"

## Team Coordination

Use `PROJECT.yaml` `team` section to understand:
- Who is assigned to which modules
- Role-based task filtering (PM, SA, FC, IE, QA)
- Approver eligibility for gates

## Key Files

- `PROJECT.yaml` -- Module activation, team, gates
- `TODO.md` -- Task status, dependencies, completion log
- `docs/workplan/task-ecosystem-map.md` -- Maps tasks to skills, knowledge, plugins, templates, validators, MCP tools
- `modules/{mod}/reviews/checklists/` -- Gate review artifacts
- `modules/{mod}/reviews/signoffs/` -- Approval records

## Chantier Lifecycle Commands

Three commands manage the formal chantier lifecycle:

| Command | Purpose | When to Use |
|---------|---------|-------------|
| `/start-chantier [MOD-CHANTIER]` | Validate prerequisites, brief team, activate chantier | Beginning of each chantier |
| `/review-chantier [MOD-CHANTIER]` | Audit task completion, check gate readiness | Before attempting gate closure |
| `/close-chantier [MOD-CHANTIER]` | Verify completion, create signoff, close chantier | After gate approval |

**Workflow:** `/start-chantier KYC-SFD` -> work on tasks -> `/review-chantier KYC-SFD` -> fix blockers -> `/close-chantier KYC-SFD`

See command definitions in `commands/start-chantier.md`, `commands/review-chantier.md`, `commands/close-chantier.md`.
