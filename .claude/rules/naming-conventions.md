---
description: File naming, field naming, and commit message conventions for all artifacts
globs:
  - "modules/*/config/**"
  - "*.formio.json"
  - "*.bpmn20.xml"
  - "*.dsl"
  - "*.mapping.yaml"
  - "*.jrxml"
---

# Naming Conventions

## File Naming

```
modules/{mod}/config/forms/          -> {form-name}.formio.json
modules/{mod}/config/workflows/      -> {workflow-name}.bpmn20.xml
modules/{mod}/config/scenarios/      -> {scenario-code}.scenario.dsl
modules/{mod}/config/rules/          -> {rule-name}.rule.dsl
modules/{mod}/config/reports/        -> {report-name}.jrxml
modules/{mod}/config/data-integration/mappings/ -> {entity-name}.mapping.yaml
```

Use lowercase kebab-case for all file names: `individual-onboarding.formio.json`

## Field Naming (FormIO)

- Field keys use **camelCase**: `firstName`, `dateOfBirth`, `riskScore`
- Risk-related fields use prefix `risk_`: `risk_country`, `risk_pep`, `risk_score`
- Document upload fields use prefix `doc_`: `doc_id_card`, `doc_proof_address`

## Rule & Scenario Naming (DSL)

- KYC risk rules: `KYC-RSK-{NNN}` (e.g., `KYC-RSK-001`)
- Business rules: `BIZ-{MODULE}-{NNN}` (e.g., `BIZ-TM-001`)
- Screening rules: `SCR-{NNN}` (e.g., `SCR-001`)
- TM scenarios: `SCN-{NNN}` (e.g., `SCN-001`)

## Commit Message Convention

```
[MODULE] ACTION: brief description

Modules:  KYC, AML, TFS, SETUP, PM
Actions:  ADD, UPDATE, FIX, REMOVE, REFACTOR

Examples:
[KYC] ADD: individual onboarding form v1
[AML] UPDATE: large cash transaction scenario threshold
[KYC] FIX: customer mapping date format
[GATE] APPROVE: KYC-CONFIG - Configuration review passed
[WBS] DONE: KYC-CONFIG-06 - Configure client forms
```

## Branch Naming

```
feature/{module}/{description}    -> feature/kyc/individual-onboarding
fix/{module}/{description}        -> fix/tm/scenario-threshold
gate/{phase}                      -> gate/phase-2-config-review
```
