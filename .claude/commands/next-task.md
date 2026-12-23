# /next-task — Suggest Next Task

Recommend the next task to work on based on role, dependencies, and priority.

## Arguments

- `$ARGUMENTS` — Optional: team member name or role (e.g., "FC", "SA", "Mohamed")

## Steps

1. Read `PROJECT.yaml` to get team assignments and enabled modules
2. Read `TODO.md` and parse all task statuses
3. If a name or role is provided, filter to that person's assigned tasks. Otherwise, show all available tasks.
4. Find tasks that are:
   - Status `[ ]` (not started) or `[~]` (in progress)
   - All dependencies are `[x]` (completed)
   - Module is enabled in `PROJECT.yaml`
5. Prioritize by:
   - Tasks blocking a review gate (critical path)
   - Tasks with the most dependents
   - Earlier chantier tasks before later ones (SFD before STD before Config before Recette, etc.)
6. Present the top 3 recommendations with reasoning

## Output Format

```
Recommended next tasks{for {name/role}}:

1. Task {id}: {description}
   Module: {module} | Assignee: {role} | Dependencies: all met
   Why: Blocks gate {gate_id} — {N} tasks depend on this

2. Task {id}: {description}
   ...

To start working: /start-task {id}
```
