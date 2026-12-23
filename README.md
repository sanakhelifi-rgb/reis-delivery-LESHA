# Vneuron REIS -- Delivery Project Template

## Overview

Standard project template for AML/KYC solution delivery on the Vneuron REIS platform. Designed to work with **Claude Code** as an AI-assisted execution environment, enabling each team member to work on assigned tasks with full context awareness, artifact validation, and automated progress tracking.

### Which document do I read?

| | |
|---|---|
| **New here** | `docs/CONSULTANT-GUIDE.md` — orientation, MCP setup, the one workflow, cheat sheet |
| **Need detail on a mechanism** | `docs/HOWTO-framework-guide.md` |
| **Configuring REIS** | `.claude/plugins/reis-config/README.md`, then its `_index.yaml` |
| **Which script is mine to run** | `scripts/README.md` |
| **Claude** | reads `CLAUDE.md` automatically — you do not need to |

This README is the map. `CONSULTANT-GUIDE.md` is the one to actually read first.

## How It Works

```
┌─────────────────────────────────────────────────────────┐
│                    PROJECT LIFECYCLE                     │
│                                                         │
│  1. PM creates repo from this template                  │
│  2. PM runs ./scripts/run/init-project.sh to configure      │
│  3. PM activates required modules in PROJECT.yaml       │
│  4. Team members clone repo & open with Claude Code     │
│  5. Claude reads CLAUDE.md -> understands context       │
│  6. Each member works on assigned WBS tasks             │
│  7. Hooks validate artifacts automatically on write     │
│  8. Review gates enforce quality checkpoints            │
│  9. TODO.md is the single source of truth               │
└─────────────────────────────────────────────────────────┘
```

## Prerequisites

- **Claude Code CLI** -- Installed and authenticated (`claude --version`)
- **Python 3.11+** -- Required by validators and MCP server
- **GitHub access** -- To clone and push to the project repository
- **Delivery MCP server** (optional) -- Install `delivery_mcp_server-*.whl` for database access. Ask your SA for the package.
- **REIS AML MCP** (optional) -- Java JAR for AML engine access. Ask your SA for the JAR file.
- **Playwright** (optional) -- For UI testing: `npx playwright install chromium`

## GitHub Structure

```
Nerous-gh/                                 # GitHub organization
├── reis-delivery-template                 # This template repo
├── reis-delivery-clientA                  # Project for Client A
├── reis-delivery-clientB                  # Project for Client B
└── reis-delivery-clientC                  # ...
```

## Quick Start -- New Project

1. Go to `reis-delivery-template` → click **"Use this template"** → **"Create a new repository"**
2. Name it `reis-delivery-{client-code}` (e.g., `reis-delivery-bsic`)
3. Clone and initialize:

```bash
git clone git@github.com:Nerous-gh/reis-delivery-<client-code>.git
cd reis-delivery-<client-code>

# Initialize project (interactive -- sets client, modules, team)
./scripts/run/init-project.sh

# Configure MCP servers (see MCP Setup below)
cp .claude/settings.local.json.example .claude/settings.local.json
# Edit .claude/settings.local.json with your database URL and credentials

# Commit the initialized project
git add -A && git commit -m "[WBS] INIT: Project initialized"

# Open with Claude Code
claude .
```

4. Invite only the team assigned to that project (Settings → Collaborators)

After opening, Claude reads `CLAUDE.md` and understands your project. Ask it:
- *"What should I work on next?"* -- Shows your assigned tasks
- *"Show project status"* -- Summarizes progress by phase

## Template Updates

When the template is improved (new validators, skills, commands), existing projects can pull updates:

```bash
git remote add template git@github.com:Nerous-gh/reis-delivery-template.git
git fetch template
git merge template/main --allow-unrelated-histories
```

## MCP Setup

MCP servers give Claude access to the REIS database, AML engine, and Atlassian tools. Configuration is done in `.claude/settings.local.json` (gitignored, never committed).

**Steps:**

1. Copy the example: `cp .claude/settings.local.json.example .claude/settings.local.json`
2. Edit `.claude/settings.local.json` and fill in your values:

| Variable | Description | Required |
|----------|-------------|:--------:|
| `DATABASE_URL` | PostgreSQL connection string (e.g., `postgresql://user:pass@host:5432/reis_db`) | For delivery-db |
| `REIS_AML_MCP_JAR_PATH` | Absolute path to the REIS AML MCP JAR file | For reis-aml |
| `REIS_AML_DATASOURCE_URL` | JDBC connection string for the AML engine | For reis-aml |
| `REIS_AML_DATASOURCE_USERNAME` | Database username for AML engine | For reis-aml |
| `REIS_AML_DATASOURCE_PASSWORD` | Database password for AML engine | For reis-aml |
| `ATLASSIAN_USERNAME` | Your Atlassian email | For atlassian |
| `ATLASSIAN_API_TOKEN` | Your Atlassian API token | For atlassian |
| `REIS_KYC_URL` | REIS KYC frontend URL (e.g., `http://localhost:8081`) | For playwright |
| `REIS_AML_URL` | REIS AML frontend URL (e.g., `http://localhost:8082`) | For playwright |
| `REIS_BACKEND_URL` | REIS backend API (e.g., `http://localhost:8080/kyc-web-restful`) | For playwright |
| `REIS_TEST_USERNAME` | Test user login | For playwright |
| `REIS_TEST_PASSWORD` | Test user password | For playwright |

3. Enable only the servers you need in `enabledMcpjsonServers` (remove entries you don't use)
4. Restart Claude Code to pick up the changes

**Install MCP servers:**

```bash
# Delivery DB server (Python package)
pip install delivery_mcp_server-0.1.0-py3-none-any.whl

# REIS AML server (Java JAR -- place anywhere, set path in settings)
# No install needed, just set REIS_AML_MCP_JAR_PATH

# Atlassian (auto-installed via uvx on first use)
# No install needed

# Playwright (for UI testing -- install browser binaries)
npx playwright install chromium
```

## Repository Structure

```
├── CLAUDE.md                    # Claude Code entry point (auto-read)
├── PROJECT.yaml                 # Project configuration & module activation
├── TODO.md                      # WBS with live task tracking
├── .mcp.json                    # MCP server references (external)
├── .github/workflows/            # GitHub Actions CI/CD
│
├── .claude/
│   ├── settings.json            # Project defaults
│   ├── rules/                   # Behavioral rules (contextually loaded)
│   ├── skills/                  # Domain skills (SKILL.md format)
│   ├── agents/                  # Custom subagent definitions
│   ├── hooks/                   # Automated validation hooks
│   ├── validators/              # Artifact validation scripts
│   └── templates/               # Base config templates (read-only)
│
├── modules/                     # Module-first: full lifecycle per module
│   ├── kyc/                     # KYC module
│   │   ├── specs/               # Functional specifications
│   │   ├── config/              # Forms, workflows, rules, reports, data-integration
│   │   ├── uat/                 # Test plans & results
│   │   ├── reviews/             # Checklists & signoffs
│   │   └── generated/           # MCP plugin output (staging)
│   ├── tm/                      # Transaction Monitoring module
│   │   └── (same structure)
│   └── ts/                      # Transaction Screening module
│       └── (same structure)
│
├── docs/                        # Cross-module project docs
│   ├── CONSULTANT-GUIDE.md      # START HERE -- orientation, MCP setup, the workflow
│   ├── HOWTO-framework-guide.md # Deep reference for a specific mechanism
│   ├── workplan/                # task -> skill/knowledge/validator map (machine-read)
│   ├── WBS_REIS.xlsx            # the 215-task WBS source (read-only)
│   ├── integration-guides/
│   ├── deliverables/            # what the client receives (structure ships empty)
│   ├── drafts/
│   └── dashboards/              # /project-dashboard output
│
└── scripts/                     # split by WHO RUNS IT -- see scripts/README.md
    ├── README.md                # which script is yours to run
    ├── requirements.txt         # Python dependencies
    ├── run/                     # you run these by hand
    │   ├── init-project.sh      #   project initialization -- first thing, once
    │   ├── verify-setup.sh      #   is my machine set up
    │   └── rollback-risk.py     #   undo a /config:risk injection to replay it
    ├── internal/                # a command or skill runs these for you
    │   ├── generate-project-yaml.py
    │   ├── check-quality-gates.py
    │   ├── generate-dashboard.py + wbs_parser.py
    │   ├── reporting-queries.py
    │   ├── config-loader.py     #   generic CSV loading -- NOT for configuration
    │   └── seed-data/           #   seed toolkit (tier1 reference, tier2 test data)
    └── maintenance/             # framework upkeep, not delivery work
        ├── make-transfer-bundle.sh  # produce the next template from this project
        └── build-setup-page.sh      # rebuild project-setup.html from the catalogue
```

## Modules

Each project activates only the needed modules in `PROJECT.yaml`. Each module owns its full lifecycle:

| Module | Path | Description | Key Artifacts |
|--------|------|-------------|---------------|
| KYC | `modules/kyc/` | KYC forms & onboarding | FormIO JSONs, BPMN workflows, risk rules |
| TM | `modules/tm/` | Transaction monitoring | AML scenario DSL, alert workflows |
| TS | `modules/ts/` | Transaction screening | Screening rules, list configs, alert workflows |

Cross-cutting concerns (business rules, reporting, data integration) live within each module's `config/` directory.

## Claude Code Integration

### Skills (`.claude/skills/`)

Domain-specific guidance loaded per task type:

| Skill | Trigger |
|-------|---------|
| `formio-config` | KYC form configuration |
| `bpmn-workflow` | Workflow design |
| `dsl-rules` | Business rules authoring |
| `tm-scenarios` | AML scenario configuration |
| `jasper-reports` | Report customization |
| `data-mapping` | Data integration mapping |
| `ts-screening` | Screening configuration |
| `project-management` | WBS, status, gate management |
| `browser-testing` | UI testing, smoke tests, UAT automation |

### Validators (`.claude/validators/`)

Automated artifact validation via hooks:

| Validator | Artifact Type |
|-----------|--------------|
| `validate-formio.sh` | FormIO JSON (`*.formio.json`) |
| `validate-bpmn.sh` | BPMN XML (`*.bpmn20.xml`) |
| `validate-dsl.sh` | DSL rules (`*.dsl`) |
| `validate-jrxml.sh` | Jasper reports (`*.jrxml`) |
| `validate-mapping.sh` | YAML mappings (`*.mapping.yaml`) |
| `validate-yaml.sh` | Generic YAML syntax |

### MCP Tools

When MCP servers are configured (via `.claude/settings.local.json`), Claude can:
- Query the REIS database directly
- Generate configuration from SFD documents
- Run quality checks against 73 criteria
- Validate stock data for go-live readiness
- Browse the REIS web application for UI testing and UAT validation

## Review Gates

Quality is enforced at multiple levels:

1. **Hooks** -- Validators run automatically on every config file write
2. **Peer Review** -- Assigned reviewer checks the work
3. **Gate Approval** -- `🔒 GATE` tasks require multi-person sign-off
4. **CI/CD** -- GitHub Actions validates all configs on push

## Team Usage

Each team member opens the repo in Claude Code. Claude automatically:
- Reads `CLAUDE.md` for project context
- Understands active modules from `PROJECT.yaml`
- Shows assigned tasks from `TODO.md`
- Loads relevant skills for the task type
- Validates artifacts via hooks before allowing task completion

## First Task Walkthrough

Once the project is initialized:

1. **PM assigns tasks** -- Edit `TODO.md` to assign team members to PM-START tasks
2. **FC starts a KYC form** -- Opens Claude Code, asks *"I need to configure the individual onboarding form"*
3. Claude loads the `formio-config` skill, copies the template from `.claude/templates/formio/individual-onboarding.formio.json` to `modules/kyc/config/forms/`, and guides the FC through customization
4. On save, the `auto-validate` hook runs `validate-formio.sh` -- if it fails, Claude fixes the issue
5. When done, the FC asks Claude to mark the task complete -- Claude updates `TODO.md` with timestamp and validator result

## Plugins

Two embedded plugins provide advanced automation:

| Plugin | Commands | Description |
|--------|----------|-------------|
| `reis-config` | `/config:risk`, `/config:lov`, `/config:roles`, `/config:forms`, `/config:workflows`, `/config:rules`, `/config:queues`, `/config:reports`, `/config:status` | Configure REIS from a qcheck-clean Olfa SFD, one part at a time |
| `reis-quality-checks` | `./qcheck run --tool <tool>` (8 tools; `./qcheck list`) | Vendored `qcheck` quality toolkit 1.2.2 — SFD conformity, deployed-config vs SFD, stock and post-go-live checks. No pip install. |

Plugin output is staged in `modules/{mod}/generated/` -- review before promoting to `modules/{mod}/config/`.

## Knowledge Base

Reference material lives in `.claude/knowledge/` and is used by Claude and plugins:

| Directory | Content |
|-----------|---------|
| `kyc-reference/` | FormIO form examples, workflow specs, integration guide, report templates |
| `tm-reference/` | 33 AML scenario definitions, data schemas, referential CSVs, threshold defaults |
| `ts-reference/` | Screening indicators, integration guide, report templates |
| `db-reference/` | Core REIS database schema and table documentation |
