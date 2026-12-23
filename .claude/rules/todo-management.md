---
description: Rules for reading, updating, and managing TODO.md as the project's single source of truth
globs:
  - "TODO.md"
---

# TODO.md Management

`TODO.md` is the **single source of truth** for project progress. Follow these rules strictly.

## WBS Format

TODO.md is organized by **Phase > Section > Chantier > Tasks**.

Task table format (7 columns):
```
| # | Code | Task | Assignee | Status | Dependencies | Artifact |
```

- **Code**: `[MODULE-CHANTIER-NN]` format (e.g., `KYC-CONFIG-03`, `PM-START-07`). Some codes have a B/C suffix for added tasks (e.g., `KYC-CONFIG-09B`).
- **Status**: `[ ]`, `[~]`, `[x]`, or `[!]` optionally followed by text (e.g., `[x] AB — done`, `[ ] DISABLED`).
- **Dependencies**: Task codes or ranges (e.g., `KYC-SFD-01..KYC-SFD-10`).
- **Artifact**: Path to the config file produced (or `--` if none).

## Reading

- Always read `TODO.md` before starting any work
- Check task dependencies before suggesting a task (don't suggest B if A isn't done)
- Only suggest tasks for modules enabled in `PROJECT.yaml`
- When parsing status, extract only the marker character `[ ]`, `[~]`, `[x]`, `[!]` — ignore any text after it

## Updating

- **Never** mark a task as `[x]` without the user's explicit confirmation
- Before requesting confirmation, ensure validation has passed (see `validation-workflow.md`)
- When marking done, update the status and add a timestamp entry to the Completion Log:

```
| 2026-04-09 14:30 | KYC-CONFIG-06 | Configuration fiches clients | FC | validate-formio.sh PASS | — |
```

## Status Indicators

- `[ ]` -- Not started
- `[~]` -- In progress (include assignee initials and context, e.g., `[~] AB — awaiting client`)
- `[x]` -- Completed (include who completed, e.g., `[x] AB — done`)
- `[!]` -- Blocked (include reason, e.g., `[!] Waiting on client data`)
- `[ ] DISABLED` -- Task for a disabled module (TFS)

## Progress Summary

After updating any task status, also update the Progress Summary table at the bottom of `TODO.md`:
- Recalculate completed/in-progress/blocked counts per phase
- Update the percentage
- Set "Last updated" timestamp and "Updated by" field

## When Asked "What's the project status?"

- Parse TODO.md and summarize by phase, then by module/chantier within each phase
- Highlight blocked tasks, upcoming gates, and overdue items
- Calculate completion percentage per module

## When Asked "What should I work on next?"

- Check the user's assigned uncompleted tasks
- Respect task dependencies
- Prioritize tasks on the critical path
