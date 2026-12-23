---
description: Module activation awareness -- only work on enabled modules
globs:
  - "PROJECT.yaml"
  - "modules/**"
---

# Scope Awareness

Only work on modules that are **enabled** in `PROJECT.yaml`.

## Rules

- Before starting any module-specific work, check `PROJECT.yaml` -> `modules` -> `{MODULE}` -> `enabled`
- Tasks tagged with `📎 MODULE:name` in TODO.md only apply if that module is enabled
- If a user asks about an **inactive module**, inform them it's not in scope and suggest:
  - Updating `PROJECT.yaml` to enable it, OR
  - Confirming with the PM that scope has changed

## Module-to-Path Mapping

| Module Key | Path | TODO.md Code Prefix |
|-----------|------|---------------------|
| `KYC` | `modules/kyc/` | KYC-* |
| `AML` | `modules/tm/` | AML-* |
| `TFS` | `modules/ts/` | TFS-* |

Transverse modules (always enabled, no `enabled` flag):

| Module | TODO.md Code Prefix |
|--------|---------------------|
| PM | PM-START-*, PM-SUIVI-*, PM-CLOTURE-* |
| SETUP | SETUP-INSTALL-* |

## Component-Level Awareness

Modules have sub-components (e.g., `KYC.components.individual_onboarding`).
Check component-level flags before working on specific features within a module.

## Chantier Lifecycle Awareness

Each module tracks its lifecycle via chantiers in `PROJECT.yaml`:
```yaml
modules.KYC.chantiers.CONFIG.status: "in_progress"
```

Chantier status values: `not_started | in_progress | review | completed | blocked`

When working on a task, verify its chantier is not `completed` (avoid rework) or `blocked`.

## Cross-Module Dependencies

Some tasks depend on artifacts from other modules (e.g., AML scenarios depend on data integration mappings).
When encountering a cross-module dependency, verify both modules are enabled.

## Module Folder Generation

Module folders (`modules/kyc/`, `modules/tm/`, `modules/ts/`) do **not** exist in the template.
They are created by `scripts/run/init-project.sh` based on `PROJECT.yaml` module enablement.
If a module folder does not exist, the module has not been initialized yet.
