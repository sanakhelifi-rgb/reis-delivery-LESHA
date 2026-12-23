# /gate-check — Review Gate Readiness

Check if all prerequisites for a review gate are met.

## Arguments

- `$ARGUMENTS` — Required: gate task code (e.g., "KYC-CONFIG-13", "AML-RECETTE-05", "PM-START-09")
  - Can also pass a module-chantier prefix to find the gate automatically (e.g., "KYC-CONFIG", "AML-RECETTE")

## Steps

1. Read `PROJECT.yaml` to get gate definitions and required approvers
2. Read `TODO.md` and identify the gate task:
   - If a full code is given (e.g., `KYC-CONFIG-13`), find that exact task
   - If a prefix is given (e.g., `KYC-CONFIG`), find the `🔒 GATE` task in that chantier
3. Find all prerequisite tasks in the same chantier (tasks that must be `[x]` before the gate)
4. Also check cross-chantier dependencies from the Dependencies column
5. For each prerequisite:
   - Check status: `[x]` completed, `[~]` in progress, `[ ]` not started, `[!]` blocked
   - If the task has an artifact, verify the file exists
6. Check if the review checklist exists in `modules/{mod}/reviews/checklists/`
7. Identify the required approvers from `PROJECT.yaml`
8. Determine gate status:
   - **READY** — All prerequisites done, checklist exists
   - **NOT READY** — List what's missing
   - **BLOCKED** — One or more prerequisites are blocked

## Output Format

```
Gate: {code} — {gate_description}
Module: {module} | Chantier: {chantier}
Status: {READY / NOT READY / BLOCKED}

Prerequisites: {completed}/{total}
  [x] {code}: {description}
  [~] {code}: {description} ← in progress
  [ ] {code}: {description} ← not started
  [!] {code}: {description} ← blocked: {reason}

Checklist: {exists / missing}
Required approvers: {names/roles}

{If READY: "This gate can be submitted for approval."}
{If NOT READY: "Complete the remaining tasks before requesting approval."}
```
