# TM Reference (Transaction Monitoring)

Consolidated reference for the Transaction Monitoring module, including scenarios, schemas, referentials, thresholds, integration guides, reports, and workflows.

Formerly `aml-reference/`. Reorganized 2026-03-27 to module-based structure.

## Source

- **Authoritative document:** `docs/INDICATEURS CATALOGUE V3.xlsx` (43 sheets, 1,009 indicators)
- **Structured extraction:** This directory contains machine-readable YAML/CSV versions of the catalogue content
- **External project:** Originally developed at `/Users/mohamedmelliti/projects/aml-reference-framework/`

## Structure

| Directory | Content | Count |
|-----------|---------|-------|
| `scenarios/lot1_cash/` | Cash transaction monitoring scenarios | 16 |
| `scenarios/lot2_transactions/` | Large value transaction scenarios | 8 |
| `scenarios/specialized/` | International, sanctions, dormancy, investment banking | 9 |
| `schemas/` | Transaction & contract field definitions | 2 |
| `referentials/` | Codified lookup tables (currencies, products, channels, etc.) | 15 |
| `thresholds/` | Default threshold parameters | 1 (45 thresholds) |
| `integration/` | AML integration guide and intermediary table SQL | 2 |
| `reports/` | AML report specs, JRXML templates, catalogue, and examples | varies |
| `workflows/` | AML workflow specs (WF_AML_*) | varies |

## Usage

- **tm-scenarios skill:** Use scenarios as starting templates when configuring TM for a client
- **data-mapping skill:** Use schemas for field-level validation during ETL configuration
- **LOV generation:** Use referentials as baseline for client LOV configuration
- **Threshold tuning:** Use defaults as starting point, then optimize with `reis-aml` MCP tools
- **Integration:** Reference `integration/reis-aml-integration-guide.md` for data onboarding
- **Reports:** Reference `reports/` for report specs and JRXML templates
- **Workflows:** Reference `workflows/` for alert investigation workflow specs

## Governance

See `OWNERS.md` for approval matrix and `CHANGELOG.md` for version history.
