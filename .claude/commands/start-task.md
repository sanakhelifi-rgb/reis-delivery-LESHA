# /start-task — Begin Working on a Task

Mark a task as in-progress and load the relevant skill for the artifact type.

## Arguments

- `$ARGUMENTS` — Required: task code (e.g., "KYC-CONFIG-06", "AML-SFD-01", "PM-START-02")

## Steps

1. Read `TODO.md` and find the task by ID
2. Verify the task exists and is not already completed `[x]`
3. Check all dependencies are met (status `[x]`)
4. If dependencies are not met, report which tasks are blocking and stop
5. Check the module is enabled in `PROJECT.yaml`
6. Update the task status from `[ ]` to `[~]` with the current user's initials
7. Identify the artifact type from the task's artifact path:
   - `*.formio.json` → Load skill `formio-config`
   - `*.bpmn20.xml` → Load skill `bpmn-workflow`
   - `*.dsl` (scenarios) → Load skill `tm-scenarios`
   - `*.dsl` (rules) → Load skill `dsl-rules`
   - `*.jrxml` → Load skill `jasper-reports`
   - `*.mapping.yaml` → Load skill `data-mapping`
   - Screening tasks → Load skill `ts-screening`
8. If a template exists for this artifact type, copy it to the target path
9. Report what was set up and guide the user to start working

## Output Format

```
Started task {id}: {description}
  Status: [~] In progress
  Artifact: {target_path}
  Template: Copied from {template_path}
  Skill loaded: {skill_name}

Ready to work. {Contextual guidance based on skill...}
```
