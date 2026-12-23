---
description: Template protection and safe configuration practices
globs:
  - ".claude/templates/**"
  - "modules/*/config/**"
  - "modules/*/generated/**"
---

# Configuration Safety

## Template Protection

Base templates in `.claude/templates/` are **read-only starting points**.

- **Never** modify files in `.claude/templates/` directly
- Always **copy** a template to the appropriate `modules/{mod}/config/` directory before customizing
- Document significant customizations from the base template in the artifact or a commit message

A PreToolUse hook (`protect-templates.sh`) blocks writes to `.claude/templates/` automatically.

## Copy Workflow

```
1. Identify the relevant template in .claude/templates/{type}/
2. Copy it to modules/{mod}/config/{type}/
3. Rename following naming conventions
4. Customize for the client's requirements
5. Validate with the appropriate validator
```

## Generated Output

The `/config:<part>` commands write output to `modules/{mod}/generated/{CLIENT}/`.

- Generated files are **staging artifacts** -- they require human review
- After review, promote approved files to `modules/{mod}/config/`
- Never reference generated/ files as final configuration

## Sensitive Data

- Never commit client PII or production credentials
- Sample data files (`*.sample-data.*`) are gitignored
- Environment-specific values (DB URLs, API keys) go in `.claude/settings.local.json`, not in config files
- All PII fields in FormIO forms must have `"encrypted": true` in custom properties
