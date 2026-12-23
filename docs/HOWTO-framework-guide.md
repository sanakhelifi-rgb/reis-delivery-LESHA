# HOWTO: Using the REIS Delivery Framework with Claude Code

> A step-by-step guide for the delivery team.
> Last updated: 2026-03-30

---

## Table of Contents

1. [Prerequisites & Setup](#1-prerequisites--setup)
2. [First Steps: Project Initialization](#2-first-steps-project-initialization)
3. [Understanding the Framework](#3-understanding-the-framework)
4. [Phase-by-Phase Guide](#4-phase-by-phase-guide)
5. [Configuration Recipes](#5-configuration-recipes)
6. [Quality Assurance](#6-quality-assurance)
7. [Seed Data & Config Deployment](#7-seed-data--config-deployment)
8. [UI Testing with Playwright](#8-ui-testing-with-playwright)
9. [Phase Management](#9-phase-management)
10. [Troubleshooting](#10-troubleshooting)
11. [Quick Reference Card](#11-quick-reference-card)

---

## 1. Prerequisites & Setup

### What You Need

| Requirement | Details |
|-------------|---------|
| **Claude Code CLI** | Install via `npm install -g @anthropic-ai/claude-code` |
| **Node.js** | v18+ (for npx — used by Playwright and Postman MCP servers) |
| **Python 3.10+** | For scripts and delivery-db MCP server |
| **Java 17+** | For reis-aml MCP server |
| **PostgreSQL** | REIS database access |
| **Atlassian Account** | For Confluence/Jira access (API token) |
| **Playwright** | For UI testing: `npx playwright install chromium` (optional) |
| **Git** | Repository management |

### MCP Server Installation

The template uses 5 MCP servers. Here's how to install each:

| Server | Install Command | Notes |
|--------|----------------|-------|
| **delivery-db** | `pip install delivery-mcp-server` | Requires Python 3.10+. Provides PostgreSQL access for config validation/injection. |
| **reis-aml** | Included in `.claude/bin/reis-aml-mcp-*.jar` | Requires Java 17+. No separate install needed — JAR ships with the template. |
| **atlassian** | `pip install mcp-atlassian` (or use `uvx mcp-atlassian`) | Provides Confluence + Jira access. Requires API token. |
| **postman** | Auto-installed via `npx @postman/postman-mcp-server@latest` | Requires Node.js 18+. Downloads on first use. |
| **playwright** | Auto-installed via `npx @playwright/mcp@latest` | Requires Node.js 18+. Run `npx playwright install chromium` for browser binary. |

Run `scripts/run/verify-setup.sh` to check all prerequisites are in place.

### Environment Variables

Create `.claude/settings.local.json` (never committed -- in .gitignore):

```json
{
  "env": {
    "DATABASE_URL": "postgresql://user:password@host:5432/reis_db",
    "REIS_AML_MCP_JAR_PATH": ".claude/bin/reis-aml-mcp-0.95.1.jar",
    "REIS_AML_DATASOURCE_URL": "jdbc:postgresql://host:5432/reis_db",
    "REIS_AML_DATASOURCE_USERNAME": "user",
    "REIS_AML_DATASOURCE_PASSWORD": "password",
    "ATLASSIAN_USERNAME": "your.email@vneuron.com",
    "ATLASSIAN_API_TOKEN": "your-api-token",
    "REIS_KYC_URL": "http://localhost:8081",
    "REIS_AML_URL": "http://localhost:8082",
    "REIS_BACKEND_URL": "http://localhost:8080/kyc-web-restful",
    "REIS_TEST_USERNAME": "admin",
    "REIS_TEST_PASSWORD": "your-admin-password"
  }
}
```

Get your Atlassian API token at: https://id.atlassian.com/manage-profile/security/api-tokens

### Verify Setup

```bash
# Open the project with Claude Code
cd /path/to/project-repository
claude .

# Ask Claude to verify
> check if the MCP servers are connected
```

You should see 4 MCP servers: `delivery-db`, `reis-aml`, `atlassian`, `playwright`.

---

## 2. First Steps: Project Initialization

### Step 1: Clone the Template

```bash
git clone <template-url> <client-name>-reis-delivery
cd <client-name>-reis-delivery
```

### Step 2: Configure the Project

Edit `PROJECT.yaml`:

```yaml
project:
  name: "Client ABC"
  code: "ABC"
  client:
    name: "Client ABC"
    country: "TN"
    industry: "banking"
    jurisdiction: "MENA"
  status: "in_progress"       # not_started | in_progress | on_hold | completed | cancelled
  start_date: "2026-04-01"
  target_go_live: "2026-09-01"
```

> **Important:** Keep `project.status` up to date. Claude Code uses this field for status reports.
> Set it to `in_progress` once work begins (e.g., after sales handover). If omitted,
> reports may incorrectly show the project as `not_started`.

Enable the modules you need:

```yaml
modules:
  KYC:
    enabled: true
    components:
      individual_onboarding: true
      corporate_onboarding: true
      risk_scoring: true
  AML:
    enabled: true
    components:
      scenarios: true
      alert_workflows: true
```

Fill in the team:

```yaml
team:
  - name: "Ahmed Ben Ali"
    role: "PM"
    modules: ["all"]
  - name: "Sara Mansouri"
    role: "SA"
    modules: ["KYC", "AML"]
  - name: "Karim Dridi"
    role: "FC"
    modules: ["KYC"]
  - name: "Nour Saidi"
    role: "IE"
    modules: ["AML"]
```

### Step 3: Verify with Claude

```
> What's the project status?
```

Claude reads `PROJECT.yaml` and `TODO.md` and shows your starting position.

### Step 4: Start the First Chantier

```
> /start-chantier PM-START
```

---

## 2b. Onboarding an Existing Project

If your project is already in progress (e.g., you're in Config phase and want to start using the template), you don't need to backfill everything. Use the guided onboarding command:

```
> /onboard-project
```

Claude will ask you a few questions:
1. Client name, project code
2. Which modules are active (KYC, AML, TFS)
3. **What phase each module is currently in** (SFD, STD, Config, Recette, etc.)
4. Team members and roles
5. Target go-live date

It then:
- Creates `PROJECT.yaml` with the right chantier statuses
- Generates module folders
- Marks all prior phases as complete in `TODO.md`
- Leaves the current phase ready to track

**You only track forward from here.** No need to import old specs or backfill completed deliverables. Just copy your current working artifacts (forms, workflows, rules) into `modules/{mod}/config/` and start using `/start-task` for your next piece of work.

---

## 3. Understanding the Framework

### How Claude Reads Context

When you open the project, Claude automatically loads:

1. **CLAUDE.md** -- Project identity, workflow, key files
2. **Rules** (`.claude/rules/`) -- Behavioral constraints (scope, validation, naming, safety)
3. **Skills** (`.claude/skills/`) -- Domain expertise loaded per task type
4. **Plugins** (`.claude/plugins/`) -- Generation and quality assurance pipelines
5. **Knowledge** (`.claude/knowledge/`) -- Database schema, external references

You don't need to tell Claude which skill to use -- it selects automatically based on your request.

### The 9 Skills

| Skill | Triggered When You Ask About... |
|-------|---------------------------------|
| **formio-config** | KYC forms, onboarding forms, form fields, FormIO JSON |
| **bpmn-workflow** | Workflows, BPMN, user tasks, process design, Activiti |
| **dsl-rules** | Risk rules, business rules, DSL, SpEL, thresholds |
| **tm-scenarios** | Transaction monitoring, AML scenarios, detection rules |
| **ts-screening** | Sanctions screening, PEP, list management, matching |
| **data-mapping** | Data integration, ETL, customer mapping, import |
| **jasper-reports** | Reports, JRXML, STR/SAR, dashboards |
| **browser-testing** | UI testing, smoke tests, form verification, UAT |
| **project-management** | Status, next task, gate check, phase management |

### The 15 Slash Commands

#### Config Generation (from SFD)

One command per config part, run in dependency order. The input is a
qcheck-clean Olfa SFD (`.xlsx`) — not a PDF spec.

| Command | What It Does |
|---------|-------------|
| `/config:risk` | Risk levels, entities, and graded values |
| `/config:lov` | Lists of Values |
| `/config:roles` | Business roles and their permission composites |
| `/config:forms` | FormIO forms + calculated_form_value bindings |
| `/config:workflows` | BPMN process versions + recertification frequencies |
| `/config:rules` | Business / scan / queue rules |
| `/config:queues` | Alert queues, chaining and role assignment |
| `/config:reports` | Jasper reports + visibility grants |
| `/config:status` | Cross-part invariants — run after any part |

#### Quality Assurance

| Command | What It Does |
|---------|-------------|
| `./qcheck run --tool kyc-spec-checker` | Full KYC SFD conformity review (C1-C12 + LOV/risk suites) |
| `./qcheck run --tool aml-spec-checker` | Full AML SFD conformity review (C1-C7 + CQ1-CQ8) |
| `./qcheck run --tool kyc-referentiels-lov-checker` | Compare deployed LOVs in the DB against the SFD |
| `./qcheck run --tool kyc-risk-entity-config-checker` | Compare deployed risk entities against the SFD |
| `./qcheck run --tool aml-indicators-config-checker` | Compare deployed AML indicators/thresholds against the SFD |
| `./qcheck run --tool stock-check` / `stock-check-aml` | Customer / AML data quality for go-live |
| `./qcheck run --tool post-golive-aml` | Post-go-live AML monitoring |
| `./qcheck report --tool <tool>` | Render the HTML report for the last run |

> The former `/review-sfd`, `/quick-check`, `/verify-config`, `/validate-stock` and
> `/gen-report` commands belonged to the `reis-quality` plugin, removed on 2026-09-01.
> They were never wired into `.claude/commands/`, so they never ran.

#### Phase Management

| Command | What It Does |
|---------|-------------|
| `/start-chantier [MOD-CHANTIER]` | Validate prerequisites and activate a chantier (e.g., `KYC-CONFIG`) |
| `/review-chantier [MOD-CHANTIER]` | Check gate readiness, identify blockers |
| `/close-chantier [MOD-CHANTIER]` | Create signoff, close chantier, prepare next |

### The 4 MCP Servers

| Server | Tools | Use For |
|--------|-------|---------|
| **delivery-db** | 7 tools | Query DB schema, validate stock, run quality checks |
| **reis-aml** | 44 tools | Execute DSL rules, backtest scenarios, optimize thresholds, detect anomalies |
| **atlassian** | 45 tools | Search Confluence docs, read user guides, manage Jira tickets |
| **playwright** | 22 tools | Browse REIS UI, smoke tests, form verification, UAT evidence |

### Automatic Validation

Every time you write a configuration file, hooks automatically validate it:

| File Type | Validator | Checks |
|-----------|-----------|--------|
| `*.formio.json` | validate-formio.sh | JSON syntax, components array, duplicate keys, camelCase |
| `*.bpmn20.xml` | validate-bpmn.sh | XML syntax, start/end events, formKey, gateways |
| `*.dsl` | validate-dsl.sh | Rule structure, naming convention |
| `*.mapping.yaml` | validate-mapping.sh | YAML syntax, required fields, entity types |
| `*.jrxml` | validate-jrxml.sh | XML syntax, jasperReport root, bands, queryString |

If validation fails, Claude reports the issue and helps fix it before proceeding.

---

## 4. Chantier Lifecycle Guide

Each module (KYC, AML, TFS) follows this chantier sequence:
```
SFD → STD → Stock → Config → Recette → Formations → DeplProd → GoLive → Handover
```

### SFD: Functional Specifications

**Lead:** SA | **Gate:** Internal QA review + client PV signature

- Gather and validate functional requirements
- Place SFD documents in `modules/{mod}/specs/`
- Define workflows, risk matrix, forms, reports, permissions

| Role | Action | How |
|------|--------|-----|
| **SA** | Define AML scenarios | Reference `.claude/knowledge/tm-reference/scenarios/` for 33 standard scenarios |
| **SA** | Define risk scoring model | Ask Claude: "What risk entities does the KYC spec define?" |
| **FC** | Identify form requirements | Ask Claude: "List all forms needed based on the KYC spec" |

```
> /start-task KYC-SFD-01
> /gate-check KYC-SFD
> /close-chantier KYC-SFD
```

### STD: Technical Specifications

**Lead:** IE + SA | **Gate:** Internal QA review + client PV signature

- Define integration mechanism and data mapping
- Place technical specs in `modules/{mod}/specs/`

### Stock: Data Import & Scanning

**Lead:** IE | **No formal gate** (report deliverable)

- Import client stock data, run screening and risk scans
- Analyze scan impact, fine-tune thresholds (AML)

### Config: Build & Configuration

**Lead:** SA + FC | **Gate:** Technical QA review

The main configuration chantier. Use generation pipelines or manual work:

**Forms:**
```
> /config:forms
```
Or manually:
```
> Create the individual onboarding form based on the KYC specification
```

**Risk Scoring:**
```
> /config:risk
```

**Data Integration:**
```
> Create the customer data mapping from the SFD's integration sheets
```
Claude uses the `data-mapping` skill to create `modules/kyc/config/data-integration/mappings/customer.mapping.yaml`.

**AML Scenarios (SA):**
```
> Create a large cash transaction scenario using the AML DSL
```
Claude uses `tm-scenarios` skill with MCP tools:
1. `get_aml_dsl_guide()` -- loads DSL syntax
2. Drafts the SpEL rule
3. `execute_rule()` -- tests on a real customer
4. `backtest_rule()` -- validates against history
5. `optimize_thresholds()` -- finds optimal threshold

**Close chantier:**
```
> /gate-check KYC-CONFIG
> /close-chantier KYC-CONFIG
```

### Recette: Validation & UAT

**Lead:** FC + SA | **Gates:** GO for validation, GO for client UAT, client PV, GO for production

Multi-stage validation with 4 quality gates:

```
> ./qcheck run --tool stock-check --project <CLIENT>
```
Runs the ~104 SQL stock-integrity checks against the REIS database (read-only).

```
> ./qcheck run --tool kyc-referentiels-lov-checker --project <CLIENT>
> ./qcheck run --tool kyc-risk-entity-config-checker --project <CLIENT>
```
Compares deployed configuration against the SFD specification.

```
> ./qcheck run --tool post-golive-aml --project <CLIENT>
```
Post-go-live AML monitoring (10 SQL checks, aligned with RP_KYC_8).

Document UAT results in `modules/{mod}/uat/test-results/`.

### Formations: Training

**Lead:** FC + SA | **Gate:** Internal QA review of training materials

- Elaborate training materials: pre-UAT, key-user, end-user, admin
- Deliver training sessions

### DeplProd: Production Deployment

**Lead:** IE | **No formal gate** (operational)

- Deploy config to production, sanity check, create user accounts
- Update production parameters, execute cleanup scripts

### GoLive: Go-Live

**Lead:** PM | **Gate:** Go-Live PV signature

```
> ./qcheck run --tool stock-check --project <CLIENT>
> ./qcheck run --tool stock-check-aml --project <CLIENT>
```

Final validation before production deployment.

### Handover: Support Transfer

**Lead:** SA + IE | **No formal gate** (handover meeting)

- Delivery quality handover, support handover, handover meeting
- After all modules complete Handover, close the project:
```
> /close-chantier PM-CLOTURE
```

---

## 5. Configuration Recipes

### Recipe: Creating a KYC Form

```
> Create the individual onboarding form with these sections:
> - Personal information (name, date of birth, nationality)
> - Identification (ID type, ID number, expiry date)
> - Address (street, city, country)
> - Risk assessment (source of funds, PEP status)
```

Claude creates a FormIO JSON file in `modules/kyc/config/forms/individual-onboarding.formio.json` with wizard panels, proper field keys (camelCase), and validation rules.

### Recipe: Designing a Workflow

```
> Design the alert investigation workflow with:
> - Analyst review (first level)
> - Manager approval (second level)
> - 2-day SLA with escalation
> - Risk-based routing (high risk goes directly to manager)
```

Claude creates a BPMN 2.0 XML file with Activiti service tasks, timer events, and exclusive gateways.

### Recipe: Writing a DSL Rule

```
> Create a large cash transaction detection rule:
> - Trigger on cash credits above the segment threshold
> - Use the 95th percentile as threshold
> - Apply to transaction codes 10, 11, 400, 401, 403
```

Claude:
1. Creates an ASSIGNMENT rule for the threshold using `aggregate(query(...).percentile(0.95)...)`
2. Creates a TRANSACTION_MONITORING rule referencing `#threshold`
3. Tests with `execute_rule()` on a sample customer
4. Backtests with `backtest_rule()` for precision/recall metrics

### Recipe: Backtesting a Scenario

```
> Backtest the structuring detection rule against the last 12 months
```

Claude runs:
```
backtest_rule(
  rule="...",
  entityType="AmlTransaction",
  startDate="2025-03-01",
  endDate="2026-03-01",
  sampleSize=1000,
  includeDetails=true
)
```

And reports: alert rate, precision, recall, F1-score, false positive rate with confidence intervals.

### Recipe: Setting Up Data Mappings

```
> Create the customer data mapping based on the source schema in the specs folder
```

Claude reads the source schema, creates a YAML mapping file with field-by-field transformations, and validates against the REIS target data model.

---

## 6. Quality Assurance

### Full SFD Review (2-4 hours)

```
> ./qcheck run --tool kyc-spec-checker --project <CLIENT> --sfd "<abs path to SFD>.xlsx"
```

Runs the unified KYC SFD review: template conformity C1-C12 across 32 entities, plus the
LOV / risk-entity cohesion suite (A0-A7, B1, C1a/C1b, C2, C3, D1-D3). Writes an Excel
workbook and a JSON verdict under
`reis-quality-toolkit/quality-checks/<CLIENT>/outputs/kyc-spec-checker/`.

The AML equivalent is `aml-spec-checker` (C1-C7 template conformity + CQ1-CQ8 quality
criteria).

### Config vs SFD Verification

```
> ./qcheck run --tool kyc-referentiels-lov-checker --project <CLIENT>
> ./qcheck run --tool kyc-risk-entity-config-checker --project <CLIENT>
> ./qcheck run --tool aml-indicators-config-checker --project <CLIENT>
```

Queries the database and compares deployed configuration against the SFD. Read-only.

### Stock Validation (Pre Go-Live)

```
> ./qcheck run --tool stock-check --project <CLIENT>
> ./qcheck run --tool stock-check-aml --project <CLIENT>
```

Runs 12 DPC-CQ database checks:
- No test clients in production
- All customers mapped in EAI output
- Unique customer identifiers
- Risk levels and entities defined
- No scan history before stock import
- No reports before go-live date

---

## 7. Seed Data & Config Deployment

### Loading Seed Data

A fresh REIS installation has only an admin account. Before any delivery work, load baseline configuration:

```bash
# During project init (prompted automatically)
./scripts/run/init-project.sh
# → "Load seed data? (y/n): y"

# Or manually anytime
./scripts/internal/seed-data/load-seed.sh                # Load config + test data
./scripts/internal/seed-data/load-seed.sh --config-only  # Config only (no test customers)
```

Seed data includes two tiers:

| Tier | Content | When to Use |
|------|---------|-------------|
| **Tier 1: Reference Config** | Risk levels, entities, values, LOV items, high-risk countries, org structure, roles, reports | Always — baseline for every project |
| **Tier 2: Test Data** | Synthetic customers, contracts, transactions, AML rules, sanctions list | For testing and demos — never production |

**Customizing seed data:** Edit the CSV files in `scripts/internal/seed-data/data/tier1/` and `tier2/`. Re-run the loader — it's idempotent (skips existing records).

### Deploying Configuration Artifacts

After generating or authoring config files, deploy them to the REIS database:

```
> /deploy-config kyc
```

Or deploy a single form:

```
> /deploy-config modules/kyc/config/forms/individual-onboarding.formio.json
```

The pipeline:
1. Reads `.formio.json` files from `modules/{mod}/config/forms/`
2. Injects into the `forms` table (content + jsonbcontent)
3. Existing forms with the same code are updated, not duplicated
4. Optionally verifies deployment in the UI via Playwright

> **Do not use `scripts/internal/config-loader.py` for this.** Its own header says it is no longer for
> configuration: it writes without a field-level dry run and without resolving references, which is
> how a plausible-looking injection ends up wrong. It survives only because `scripts/internal/seed-data/`
> imports it for generic CSV loading during project setup. Forms go through
> `/config:forms` → `.claude/plugins/reis-config/scripts/inject-forms.py`, which dry-runs with a
> diff and requires your confirmation before writing.

### Verifying Deployed Forms

After deployment, verify forms match your config files:

```
> /verify-forms kyc
```

Or run the script directly:

```bash
python .claude/plugins/reis-config/scripts/verify-forms.py modules/kyc/config/forms/
python .claude/plugins/reis-config/scripts/verify-forms.py --check-db      # List all forms in DB
```

Output example:
```
| Form | File Fields | DB Fields | Status |
|------|-------------|-----------|--------|
| individual-onboarding | 15 | 15 | IN_SYNC |
| corporate-onboarding | 16 | 16 | IN_SYNC |
| alert-investigation | 9 | 0 | NOT_DEPLOYED |
```

Statuses:
- **IN_SYNC** — File and DB match (same field keys)
- **DRIFT** — File has fields not in DB (needs redeployment) or DB has extra fields
- **NOT_DEPLOYED** — File exists but form is not in the database

---

## 8. UI Testing with Playwright

Claude Code can browse the REIS web application using the Playwright MCP server. This enables automated smoke tests, form verification, workflow testing, and UAT evidence capture.

### REIS Application Architecture

The platform runs as **2 frontends + 1 shared backend**:

| Component | Default URL | Purpose |
|-----------|-------------|---------|
| KYC Frontend | `http://localhost:8081` | KYC onboarding, risk, screening, case management |
| AML Frontend | `http://localhost:8082` | Transaction monitoring, alerts, scenarios |
| Backend API | `http://localhost:8080/kyc-web-restful` | Shared REST API (Tomcat) |

Configure URLs in `.claude/settings.local.json` (`REIS_KYC_URL`, `REIS_AML_URL`).

### Running a Smoke Test

After deploying configuration to the REIS platform:

```
> Use the `browser-testing` skill (Playwright MCP) to drive the KYC screens
```

This runs 5 automated checks against the KYC frontend:
1. **Login** — navigates to login page, enters credentials, verifies dashboard
2. **Navigation** — clicks each menu section, checks for errors
3. **Config pages** — verifies risk levels and forms are loaded
4. **Data pages** — checks customer list loads
5. **API health** — confirms backend is responding

Results are saved to `modules/kyc/uat/test-results/smoke-test-{date}.md` with screenshots.

### Testing Forms in the UI

To verify a deployed FormIO form renders correctly:

```
> I need to verify the individual onboarding form renders correctly in the KYC UI
```

Claude will:
1. Log in to the KYC frontend
2. Navigate to Paramètres de workflow → Formulaires
3. Snapshot the form list and verify your form appears
4. Open the form and verify fields match your FormIO JSON
5. Take a screenshot for evidence

### Verifying Risk Configuration

```
> Verify that risk entities and levels are correctly deployed
```

Claude will:
1. Navigate to Paramètres de risques → Niveaux de risques
2. Check risk levels match your `kyc-risk-scoring.rule.dsl`
3. Navigate to Entités de risques, verify entities and weights
4. Navigate to Pays à risque élevé, verify high-risk country list

### Capturing UAT Evidence

During UAT sessions, use Playwright to capture screenshots as evidence:

```
> Take a screenshot of the customer onboarding form for UAT evidence
```

Screenshots are saved to `modules/{mod}/uat/test-results/screenshots/`.

### UAT Test Plan Templates

Copy a test plan template before starting UAT:

```bash
cp .claude/templates/uat/kyc-uat-plan.md modules/kyc/uat/test-plans/uat-plan.md
```

Available templates:
- `smoke-test-plan.md` — Quick post-deployment checks (all modules)
- `kyc-uat-plan.md` — 7 KYC test cases (forms, risk, workflow, screening, reports)
- `tm-uat-plan.md` — 6 TM test cases (alerts, investigation, scenarios, scans)
- `ts-uat-plan.md` — 4 TS test cases (rules, lists, alert workflow)

### Troubleshooting Browser Tests

**"npx not found"** — If using nvm, update `.mcp.json` to use the absolute npx path and set PATH in env. See the comment in `.claude/settings.local.json.example`.

**Login fails** — Verify `REIS_TEST_USERNAME` and `REIS_TEST_PASSWORD` in settings.local.json. The backend and MCP must use the same database.

**Page loads but shows errors** — The "Une erreur est survenue." banner usually means a backend API call failed. Check Tomcat logs at `{catalina.home}/logs/reis.log`.

**Headed vs headless** — Playwright runs headless by default (no visible browser). For demos or UAT sessions where the client needs to see the browser, ask Claude to run in headed mode.

---

## 9. Phase Management

### Starting a Chantier

```
> /start-chantier KYC-CONFIG
```

What it does:
1. Validates prerequisite chantier gate is closed (e.g., KYC-SFD gate for CONFIG)
2. Checks team assignments for chantier tasks
3. Shows a chantier brief (tasks, deliverables, gates)
4. Updates the chantier status in PROJECT.yaml (after confirmation)

### Reviewing Chantier Readiness

```
> /review-chantier KYC-CONFIG
```

What it does:
1. Lists all chantier tasks with current status
2. Checks if artifacts exist and pass validation
3. Identifies blockers preventing gate closure
4. Generates a readiness report with recommendations

Use `--quick` for a summary without artifact verification:
```
> /review-chantier KYC-CONFIG --quick
```

### Closing a Chantier

```
> /close-chantier KYC-CONFIG
```

What it does:
1. Verifies ALL tasks in the chantier are complete
2. Runs validators on all configuration artifacts (Config chantiers)
3. Asks for the approver's name and role
4. Creates a signoff document in `modules/{mod}/reviews/signoffs/`
5. Updates TODO.md (gate marked [x], completion log updated)
6. Prepares a brief for the next chantier

---

## 10. Troubleshooting

| Problem | Cause | Solution |
|---------|-------|----------|
| "Claude doesn't know about the project" | CLAUDE.md missing or not loaded | Verify `CLAUDE.md` exists in repo root |
| "MCP tools not available" | Settings not configured | Check `.claude/settings.local.json` has correct env vars |
| "reis-aml not connecting" | Java not found or JAR missing | Run `java -version`, verify JAR path |
| "Confluence 403 error" | Invalid API token | Regenerate at https://id.atlassian.com/manage-profile/security/api-tokens |
| "Validation fails on every write" | Hook permission issue | Run `chmod +x .claude/validators/*.sh` |
| "Slash command not recognized" | Plugin not loaded | Verify `.claude/plugins/` directory exists with plugin files |
| "Can't work on module X" | Module disabled | Set `enabled: true` in PROJECT.yaml |
| "Gate won't close" | Prerequisites incomplete | Run `/review-chantier MOD-CHANTIER` to see blockers |
| "Template protection error" | Tried to edit a template directly | Copy template to `modules/{mod}/config/` first |
| "DSL rule rejected by validator" | Rule contains invalid SpEL syntax | Check parentheses balance, threshold references (`#name`), and SpEL patterns |
| "Seed data loader fails" | psycopg2 not installed | Run `pip install psycopg2-binary` |
| "Form deployed but not in UI" | Browser cache or app not restarted | Clear browser cache or restart Tomcat |
| "verify-forms shows DRIFT" | Config file updated but not redeployed | Run `/deploy-config` to sync DB with file |
| "Playwright can't connect" | nvm lazy loading issue | Use absolute npx path in `.mcp.json` (see settings example) |

### Getting Help

- Ask Claude: "What should I work on next?" -- gets role-based task suggestions
- Ask Claude: "Check the Confluence user guide for [topic]" -- searches product docs
- Ask Claude: "Show me the database schema for [table]" -- queries live DB

---

## 11. Quick Reference Card

### All Slash Commands

| Command | Plugin | What It Does | Typical User |
|---------|--------|-------------|--------------|
| `/config:risk` .. `/config:reports` | reis-config | One command per config part, in dependency order | SA / FC |
| `/config:status` | reis-config | Cross-part invariants after any part | SA |
| `./qcheck run --tool kyc-spec-checker` | reis-quality-checks | Full KYC SFD conformity review | SA/PM |
| `./qcheck run --tool aml-spec-checker` | reis-quality-checks | Full AML SFD conformity review | SA/PM |
| `./qcheck run --tool kyc-referentiels-lov-checker` | reis-quality-checks | DB vs SFD verification | IE |
| `./qcheck run --tool stock-check` | reis-quality-checks | Stock data validation | IE |
| `./qcheck report --tool <tool>` | reis-quality-checks | Render the HTML report | SA/PM |
| `/deploy-config` | config-loader | Deploy config artifacts to DB + verify UI | SA/FC |
| `/verify-forms` | config-loader | Compare FormIO files vs DB (drift detection) | SA/FC |
| `browser-testing` skill | -- | Browser smoke test against REIS app (Playwright MCP) | FC/IE |
| `/start-chantier` | project-mgmt | Activate a module chantier | PM |
| `/review-chantier` | project-mgmt | Check gate readiness | PM/SA |
| `/close-chantier` | project-mgmt | Close chantier with signoff | PM |

### Natural Language Queries

| Ask Claude... | Skill Used |
|---------------|-----------|
| "What's the project status?" | project-management |
| "What should I work on next?" | project-management |
| "Is the KYC-CONFIG gate ready?" | project-management |
| "Create an individual onboarding form" | formio-config |
| "Design the alert investigation workflow" | bpmn-workflow |
| "Write a large cash transaction scenario" | tm-scenarios + dsl-rules |
| "Backtest this rule against last year" | tm-scenarios (MCP: reis-aml) |
| "Optimize thresholds for credit transactions" | dsl-rules (MCP: reis-aml) |
| "Set up customer data mapping" | data-mapping |
| "Configure screening list sources" | ts-screening |
| "Customize the STR report template" | jasper-reports |
| "Check the user guide for risk scoring" | (MCP: atlassian) |
| "Query the customers table schema" | (MCP: delivery-db) |
| "How many rules are deployed in the DB?" | (MCP: delivery-db) |
| "Deploy the KYC forms to the database" | deploy-config |
| "Verify the forms are correctly deployed" | verify-forms |
| "Run a smoke test on the KYC app" | browser-testing |
| "Load seed data into the database" | (scripts/internal/seed-data) |

### Role Quick Guide

| Role | Primary Phases | Key Skills | Key Commands |
|------|---------------|------------|--------------|
| **PM** | PM, all GoLive | project-management | `/start-chantier`, `/close-chantier`, `/review-chantier` |
| **SA** | 1, 2, 3, 5 | dsl-rules, tm-scenarios, bpmn-workflow, ts-screening | `/config:risk`, `/config:rules`, `./qcheck run` |
| **FC** | 1, 2, 4 | formio-config, jasper-reports | `/config:forms`, `/config:reports` |
| **IE** | 1, 2, 3, 5 | data-mapping | `./qcheck run --tool stock-check`, `./qcheck run --tool kyc-referentiels-lov-checker` |

### Key File Locations

| File | Purpose |
|------|---------|
| `PROJECT.yaml` | Project scope, modules, team, gates |
| `TODO.md` | WBS task tracker (single source of truth) |
| `CLAUDE.md` | Claude Code entry point and context |
| `.claude/settings.local.json` | Local MCP credentials (never committed) |
| `.mcp.json` | MCP server definitions |
| `modules/{mod}/config/` | Configuration artifacts |
| `modules/{mod}/specs/` | Functional specifications |
| `modules/{mod}/reviews/` | Gate checklists and signoffs |
| `scripts/internal/config-loader.py` | Generic config injection engine (19 types) |
| `scripts/internal/seed-data/` | Seed data CSV files + loader |
| `.claude/plugins/reis-config/scripts/verify-forms.py` | FormIO config drift detection |
| `.claude/knowledge/tm-reference/` | AML scenario catalogue, data schemas, referentials, thresholds |
| `.claude/knowledge/kyc-reference/` | KYC forms, integration guides, reports, workflows |
| `.claude/knowledge/ts-reference/` | TFS indicators, integration guides, reports, workflows |
| `.claude/plugins/` | Generation and QA plugins |
| `.claude/skills/` | Domain skills |
| `.claude/templates/` | Read-only config starting points |
