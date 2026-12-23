# /complete-task — Mark a Task as Done

Validate the artifact, request user confirmation, and update TODO.md.

## Arguments

- `$ARGUMENTS` — Required: task code (e.g., "KYC-CONFIG-06", "AML-SFD-01", "PM-START-02")

## Steps

1. Read `TODO.md` and find the task by ID
2. Verify the task is in-progress `[~]` or not started `[ ]`
3. Identify the artifact path from the task row
4. If the task produces an artifact:
   a. Check the artifact file exists at the expected path
   b. Run the matching validator:
      - `*.formio.json` → `.claude/validators/validate-formio.sh`
      - `*.bpmn20.xml` → `.claude/validators/validate-bpmn.sh`
      - `*.dsl` → `.claude/validators/validate-dsl.sh`
      - `*.jrxml` → `.claude/validators/validate-jrxml.sh`
      - `*.mapping.yaml` → `.claude/validators/validate-mapping.sh`
      - `*.yaml` / `*.yml` → `.claude/validators/validate-yaml.sh`
   c. If validation fails, report errors and stop — do NOT mark complete
   d. If validation passes, show the result to the user
5. If the task has no artifact (meetings, reviews), skip validation
6. Ask the user for explicit confirmation: "Mark task {id} as complete?"
7. Only on user confirmation:
   a. Update task status from `[~]` or `[ ]` to `[x]`
   b. Add an entry to the Completion Log at the bottom of TODO.md:
      ```
      | {timestamp} | {task_id} | {task_description} | {user_initials} | {validator_result} | — |
      ```
   c. Update the Progress Summary table (recalculate counts and percentages)

## Output Format

```
Task {id}: {description}
  Artifact: {path}
  Validation: PASSED ({validator} — {details})

Mark task {id} as complete? (yes/no)
```
