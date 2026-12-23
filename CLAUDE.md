# CLAUDE.md -- Vneuron REIS Delivery Project

> Auto-read by Claude Code on project open. Provides essential context.

## Project Identity

Read `PROJECT.yaml` for client name, active modules (KYC, AML, TFS), team assignments, and chantier statuses.

## Your Role

You are an AI assistant in a **Vneuron REIS AML/KYC solution delivery project**.
This is a configuration project, NOT a software development project. The team
configures an existing platform through:

- **FormIO JSON** for KYC forms
- **Activiti BPMN XML** for onboarding and alert workflows
- **DSL rules** for AML business logic and transaction monitoring
- **Jasper JRXML** for regulatory and operational reports
- **YAML mappings** for customer data integration

## Key Files

- `PROJECT.yaml` -- Active modules (KYC/AML/TFS), team, chantier statuses
- `reference-catalogue.yaml` -- Index of all selectable reference implementations
- `TODO.md` -- WBS task tracker (single source of truth for progress)
- `.claude/commands/` -- Slash commands for common workflows
- `.claude/rules/` -- Detailed behavioral rules (loaded contextually)
- `.claude/skills/` -- Domain skills loaded per task type
- `.claude/validators/` -- Artifact validation scripts
- `.claude/templates/` -- Base config starting points (read-only, copy before use)
- `reis-quality-toolkit/` -- Quality-toolkit **client data only**, and **not present in a fresh
  clone**: `/to-sfd-template` creates it on the first run for a client. Holds
  `quality-checks/<CLIENT>/` (config + outputs) and `inputs/<CLIENT>/` (SFDs, CSVs). It lives at
  the repo root because `core/loader.py` finds a project by walking up from CWD looking for
  `<dir>/reis-quality-toolkit/quality-checks/`. The code and the blank SFD templates ship in the
  `reis-quality-checks` plugin.
- `.claude/plugins/` -- REIS delivery plugins (generation + quality assurance)
  - **`reis-config/` -- all configuration work.** One `/config:<part>` command per part
    (risk, lov, roles, forms, workflows, rules, queues, reports) plus `/config:status`.
    Start at its `README.md`; `_index.yaml` is the wiring authority.
  - `reis-quality-checks/` -- Vendored `qcheck` quality toolkit (upstream 1.2.2,
    consultant 8 tools). Replaced the dormant `reis-quality` plugin on 2026-09-01.
- `.claude/knowledge/` -- Reference documents and database schema (module-based structure)
  - `db-reference/` -- Database schema, table documentation. Useful for the ER overview,
    but its enum VALUE tables are wrong in places -- take enums from the live DB only.
  - `kyc-reference/` -- KYC reference implementations. Includes two PRODUCT CATALOGUES
    worth checking before authoring anything bespoke: `workflows/` (WF_KYC_EER/INIT/PVAL/
    PVER/RECRT, graded by decision level) and `reports/` (RP_KYC_1..18, JRXML + spec each).
  - `tm-reference/` -- TM/AML reference catalogue (scenarios, schemas, referentials, thresholds, integration, reports, workflows)
  - `ts-reference/` -- TFS reference implementations (indicators, integration, reports, workflows)

## Module Structure

Module folders are **generated at init time** by `scripts/run/init-project.sh` based on `PROJECT.yaml`.
They do NOT exist at `modules/` in the template repository — only in initialized projects.
The structure each module gets is shown below.

Each enabled module gets this structure under `modules/{kyc,tm,ts}/`:

```
specs/          -- Functional and technical specifications
config/         -- Configuration artifacts (forms, workflows, rules, reports, data-integration)
uat/            -- Test plans and results
reviews/        -- Checklists and signoffs
generated/      -- MCP plugin output (staging, review before promoting to config/)
```

Module keys in `PROJECT.yaml`: `KYC`, `AML` (path: modules/tm), `TFS` (path: modules/ts).
Only work on modules enabled in `PROJECT.yaml`.

## Slash Commands

Team members can use these commands directly:

| Command | Description |
|---------|-------------|
| `/onboard-project` | Guided onboarding for existing in-progress projects (conversational setup) |
| `/project-status` | Project status report (progress per module/chantier, blockers, next gates) |
| `/next-task` | Suggest next task based on role, dependencies, and chantier order |
| `/start-task <code>` | Begin a task (load skill, copy template, mark in-progress). Code: e.g., `KYC-CONFIG-06` |
| `/complete-task <code>` | Validate artifact, mark done, update completion log |
| `/gate-check <code>` | Check review gate readiness. Code: e.g., `KYC-CONFIG` or `KYC-CONFIG-13` |
| `/validate <file>` | Run the matching validator on a file |
| `browser-testing` skill | Browser smoke tests against the REIS app (was `/smoke-test`, removed with the `reis-quality` plugin) |
| `/deploy-config <module>` | Deploy config artifacts to REIS DB and verify in UI |
| `/verify-forms <module>` | Compare FormIO config files vs DB vs UI (drift detection) |

## WBS Structure

The WBS is **module-centric** with task codes `[MODULE-CHANTIER-NN]` (e.g., `KYC-CONFIG-03`).
Each module follows this chantier lifecycle:
```
SFD → STD → Stock → Config → Recette → Formations → DeplProd → GoLive → Handover
```
Transverse chantiers: `PM-START`, `PM-SUIVI`, `PM-CLOTURE`, `SETUP-INSTALL`.

## Workflow

1. Read `TODO.md` to understand current state
2. Identify the user's next task based on assignments, dependencies, and chantier order
3. Load the relevant skill from `.claude/skills/{skill-name}/SKILL.md`
4. Guide through configuration using templates from `.claude/templates/`
5. Validation runs automatically via hooks on file write
6. On user confirmation, update `TODO.md`

## MCP Tools Available

When connected, these MCP tools provide database access and automation:
- `mcp__delivery-db__*` -- Query/validate REIS database (schema, quality checks, stock validation, config injection)
- `mcp__reis-aml__*` -- AML engine (DSL rule execution, backtesting, threshold optimization, anomaly detection, segmentation)
- `mcp__playwright__*` -- Browser automation for UI testing, smoke tests, and UAT validation

## Plugins (Local)

Generation and quality assurance plugins, co-located in `.claude/plugins/`:

**Configuration -- `reis-config`.** From a qcheck-clean Olfa SFD, one part at a time in
dependency order. Each command runs: precheck -> ground on the live DB + version-scoped
Confluence -> **discover** (probe the install, ask the consultant, hard-stop while any
question is open) -> generate -> agent audit (blocks on a discrepancy) -> validate ->
dry-run (field-level diff) -> explicit confirmation -> inject -> verify.

```
/config:risk  /config:lov  /config:roles  /config:forms
/config:workflows  /config:rules  /config:queues  /config:reports   <- run in this order
/config:status                                     <- cross-part invariants, after any part
```

Rules must run before queues: `batch_queues.exit_rule` is a foreign key into `rules`.

The SFD comes from `/to-sfd-template` and is the only input. `PROJECT.yaml` must carry
`project.short_code` (names the artifact folder) and `reis.version` (decides which Confluence
space is read).

- Quality assurance is the vendored `qcheck` toolkit (`reis-quality-checks`), not slash commands:
  `./qcheck run --tool <tool> --project <CLIENT> --sfd "<abs path>"`. SFD review =
  `kyc-spec-checker` / `aml-spec-checker`; deployed config = `kyc-referentiels-lov-checker`,
  `kyc-risk-entity-config-checker`, `aml-indicators-config-checker`; stock = `stock-check`,
  `stock-check-aml`; post-go-live = `post-golive-aml`. `./qcheck list` shows all 8.

The v1.x plugin was removed on 2026-07-30. Its `/generate-*` commands emitted per-domain YAML
and `01..06_*.sql` for a `psql` step that no longer exists, and it taught several enums that
are wrong (`entity_type 0=PP/1=PM`, workflow tenant `public`, `denied_roles(role_id, ...)`).
Recover it from git history if ever needed; do not resurrect its pipeline. Its generated
examples are NOT kept in the tree: they were another client's output, and reference material
for this plugin never carries another engagement's data. Recover from history if needed.

## Quick Reference

- File naming: see `.claude/rules/naming-conventions.md`
- Commit format: `[MODULE] ACTION: brief description`
- Review gates: tasks marked with `🔒 GATE` require multi-person approval
- Template usage: always copy to `modules/{mod}/config/`, never edit originals

## Workplan Management

The complete chantier-based WBS (215 tasks) lives in `TODO.md`.
Source data: `docs/WBS_REIS.xlsx` (sheets: Transverse, KYC, AML, TFS).

### Structure
- `TODO.md` -- Complete 215-task WBS organized by phase, section, and chantier
- `docs/workplan/task-ecosystem-map.md` -- Maps every task to its skill, knowledge, plugin, template, validator, and MCP tools
- `docs/WBS_REIS.xlsx` -- Original WBS source (read-only)

### Rules
- Task codes follow `[MODULE-CHANTIER-NN]` format (uppercase, no spaces)
- `scripts/internal/check-quality-gates.py` validates gate prerequisites from TODO.md
- Task counts: Transverse=27, KYC=77, AML=62, TFS=49, Cross-module=1, Total=215
