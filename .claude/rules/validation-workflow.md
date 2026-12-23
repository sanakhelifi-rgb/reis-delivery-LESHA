---
description: Validation-before-completion workflow for all configuration artifacts
globs:
  - "modules/*/config/**"
---

# Validation Workflow

Every configuration artifact must be validated before a task can be marked complete.

## Validation Flow

```
1. Identify the artifact(s) produced by the task
2. Run the matching validator script from .claude/validators/
3. Report validation results to the user
4. Only if validation passes -> ask "Should I mark this task as complete?"
5. On user confirmation -> update TODO.md with [x] and timestamp
```

## Validator Mapping

| Artifact Pattern | Validator |
|-----------------|-----------|
| `*.formio.json` | `.claude/validators/validate-formio.sh` |
| `*.bpmn20.xml` | `.claude/validators/validate-bpmn.sh` |
| `*.dsl` (rules and scenarios) | `.claude/validators/validate-dsl.sh` |
| `*.jrxml` | `.claude/validators/validate-jrxml.sh` |
| `*.mapping.yaml` | `.claude/validators/validate-mapping.sh` |
| `*.yaml` / `*.yml` (generic) | `.claude/validators/validate-yaml.sh` |

## Automatic Validation via Hooks

Validators also run automatically via PostToolUse hooks when you write config files.
If the hook reports a validation failure, fix the issue before proceeding.

## If Validation Fails

1. Parse the error output from the validator
2. Identify and fix the issue in the artifact
3. Re-run the validator
4. Only proceed to user confirmation once all checks pass

## Tasks Without Artifacts

Some tasks (meetings, reviews, training) produce no validatable artifact.
For these, skip validation and ask the user directly for confirmation.
