# Knowledge Base

Reference documents and guides for REIS delivery projects, organized by module.
Claude Code reads these to provide context-aware assistance.

## Structure

| Directory | Description |
|-----------|-------------|
| [db-reference/](db-reference/) | Database schema, table documentation |
| [kyc-reference/](kyc-reference/) | KYC module reference implementations |
| [tm-reference/](tm-reference/) | TM/AML module reference catalogue and implementations |
| [ts-reference/](ts-reference/) | TFS (Transaction Screening) module reference implementations |

## Confluence User Guides

| Module | Space | URL |
|--------|-------|-----|
| **Transaction Monitoring (AML)** | RA5UG | https://vneuron.atlassian.net/wiki/spaces/RA5UG/overview |
| **KYC** | UGK5 | https://vneuron.atlassian.net/wiki/spaces/UGK5/overview |
| **Transaction Filtering/Screening (TFS)** | RTUG | https://vneuron.atlassian.net/wiki/spaces/RTUG/overview |

## Sample Documents

| Document | Path | Purpose |
|----------|------|---------|
| Sample KYC Specification | `kyc-reference/specs/SAMPLE-KYC-SPEC.pdf` | Reference SFD for KYC configuration |
| Sample AML Specification | `tm-reference/specs/SAMPLE-AML-SPEC.pdf` | Reference SFD for TM/AML configuration |
| Sample Config Template | `kyc-reference/specs/SAMPLE-Config-Template.xlsx` | Configuration template format (XLSX) |

---

## db-reference/

Core REIS platform database schema.

| File | Content |
|------|---------|
| `database-schema.md` | Table schemas: customers, contracts, transactions, forms, LOV, risk, rules, roles |

---

## kyc-reference/

KYC reference implementations from past projects.

| Subdirectory | Content |
|-------------|---------|
| `forms/` | 6 FormIO JSON reference schemas (PP/PM, Simple/Complex, Relations) |
| `integration/` | KYC integration guide, batch job XML (SGI_KYC.xml) |
| `reports/catalogue-fr/` | 16 JRXML catalogue report templates |
| `reports/post-golive-{en,fr}/` | 4 post-golive monitoring reports per language |
| `reports/specs/` | 18 bilingual markdown report specifications |
| `specs/` | Sample SFD (PDF) and config template (XLSX) |
| `workflows/` | Workflow specs organized by type: wf-init, wf-eer, wf-post-validation, wf-post-verification, wf-recertification |

### Key FormIO JSON Files (copy-ready examples)

| File | Description |
|------|-------------|
| `forms/fiche-pp-s.formio.json` | Individual KYC form -- Simple |
| `forms/fiche-pp-c.formio.json` | Individual KYC form -- Complex |
| `forms/fiche-pm-s.formio.json` | Corporate KYC form -- Simple |
| `forms/fiche-pm-c.formio.json` | Corporate KYC form -- Complex |
| `forms/fiche-relation-pp-s.formio.json` | Individual relation form |
| `forms/fiche-relation-pm-s.formio.json` | Corporate relation form |

---

## tm-reference/

Structured AML/TM reference catalogue plus implementation references.

| Subdirectory | Content |
|-------------|---------|
| `scenarios/` | 33 YAML scenario definitions (Lot 1 cash, Lot 2 transactions, specialized/investment banking) |
| `schemas/` | SCHEMA_TRANSACTION.yaml (29 fields), SCHEMA_CONTRACT.yaml (32 fields) |
| `referentials/` | 14+ CSV files (currencies, product types, transaction types, channels, instruments, etc.) |
| `thresholds/` | THRESHOLDS_DEFAULT.yaml (45 baseline thresholds) |
| `integration/` | AML integration guide, intermediate table SQL |
| `reports/catalogue-fr/` | 10 JRXML catalogue report templates |
| `reports/post-golive-{en,fr}/` | 4 post-golive monitoring reports per language |
| `reports/specs/` | 12 bilingual markdown report specifications |
| `workflows/` | AML workflow specs: SDS, ADS |

> The YAML files are a structured extraction from the indicators catalogue (V3.1, Dec 2025).

---

## ts-reference/

TFS (Transaction Screening) reference implementations.

| Subdirectory | Content |
|-------------|---------|
| `indicators/` | 7 TFS indicator specs (IND_TFS_1 to 7) |
| `integration/` | TFS integration guide |
| `reports/post-golive-{en,fr}/` | 4 post-golive monitoring reports per language |
| `workflows/` | TFS workflow specs |

---

## Integration Guides

| Document | Path | Content |
|----------|------|---------|
| KYC Integration Mechanisms | `kyc-reference/integration/` | Deployment modes (Standalone, Front, Back, Batch), Reis Broker |
| KYC API -- OnboardCustomer | `kyc-reference/integration/` | Full REST API (11 endpoints + 2 webhooks) |
| AML Integration Mechanisms | `tm-reference/integration/` | CSV import, intermediate tables, data schemas |
| TFS Integration Mechanisms | `ts-reference/integration/` | API, Standalone, TFS Agent (SWIFT/SICA) |
| TFS API | `ts-reference/integration/` | REST API (scan endpoint, 44 params, webhooks) |

## MCP-Embedded Guides (Available at Runtime)

| Guide | MCP Tool | Content |
|-------|----------|---------|
| AML DSL Syntax | `mcp__reis-aml__get_aml_dsl_guide()` | SpEL syntax, entities, operations, examples |
| Rule Crafting Guide | `mcp__reis-aml__get_rule_crafting_guide()` | Statistical methodology, backtesting, thresholds |
| Anomaly Detection Guide | `mcp__reis-aml__get_anomaly_detection_guide()` | ML-based anomaly detection models |
| Engine API Reference | `mcp__reis-aml__get_engine_api_reference()` | Time, Risk, Client, Math, Variable APIs |
