# KYC Business Rules Management

> Source: [Confluence - UGK5 - Business rules management](https://vneuron.atlassian.net/wiki/spaces/UGK5/pages/1290767974/Business+rules+management)
> Last synced: 2026-03-31

KYC business rules are **distinct from AML DSL/SpEL rules**. They use a simplified
natural-language syntax (French keywords: `si`, `alors`, `sinon`, `est égal à`, etc.)
and are managed through the REIS KYC UI (editor or visual designer).

## Overview

Business rules in REIS KYC implement the risk-based approach for Customer Due Diligence.
They are applied during:
- Customer onboarding process
- KYC card update process

A business rule can: suspend onboarding, update risk levels, trigger multi-level approval,
launch workflows, send notifications, etc.

## Rule Structure

```
si [Condition] alors [Result 1] sinon [Result 2]
```

- **Condition**: simple (single fact) or compound (multiple facts joined by `et`/`ou`)
- **Result 1**: mandatory — executed when condition is met
- **Result 2**: optional — executed when condition is not met

### Result Types

A result can combine one or more of:

| Type | Keyword | Syntax | Description |
|------|---------|--------|-------------|
| Action | `ACTION` | `ACTION action-name` | Calls a predefined function or launches a workflow |
| Instruction | `INSTRUCTION` | `INSTRUCTION instruction-name` | Runs a predefined function; may block the process |
| Notification | `NOTIFICATION` | `NOTIFICATION notification-name` | Sends a notification via a predefined function |

## Prerequisites

Before creating business rules:
1. KYC risk map must be established (risk entities, risk levels, risk values)
2. Workflows for onboarding and KYC card updates must be designed
3. Predefined functions (Actions, Instructions, Notifications) and variables must be configured

## User Access

Default role with access: **Administrator**
(via side menu: **Screening parameters > Business rules**)

## Rule Entry Methods

1. **Editor**: enter formula as full text
2. **Designer**: build formula using graphical drag-and-drop components

Both methods include a **Validate the rule** button to check syntax before saving.

## General Information Fields

| Field | Description |
|-------|-------------|
| Name | Business rule name (unique identifier) |
| Start date | Activation date |
| End date | Deactivation date |
| Description | Optional text describing the rule's purpose |
| Priority | Numeric index — lower = higher priority (e.g., priority 2 runs before priority 5) |
| Score | Numeric score value assigned by the rule |

---

## Predefined Functions & Variables Reference

### Boolean Variables

| Variable | Description |
|----------|-------------|
| `isPEP` | `true` if customer has confirmed PEP match, forced PEP status, or PEP tag decision |
| `force_pep_status` | `true` if `isPEP` was forced by `set_pep()` action |
| `isSanctioned` | `true` if customer has confirmed sanction match or Sanctioned tag decision |
| `isAdverseMedia` | `true` if customer has confirmed adverse media match or AM tag decision |
| `hasRiskedCountry` | `true` if customer's nationality/residence is a high-risk country |
| `correspondancePEP` | `true` if at least one PEP match detected during screening |
| `correspondanceSanctioned` | `true` if at least one sanction match detected during screening |
| `correspondanceAM` | `true` if at least one adverse media match detected during screening |
| `isScanAlert` | `true` if the alert source is a scan instance (not onboarding/quick screening) |
| `alertSubStatus` | Returns the current state (sub-status) of the alert |

### String Variables

| Variable | Description |
|----------|-------------|
| `riskLevel` | Customer's current risk level label (e.g., `'RE'` for high risk) |

### Boolean Functions

| Function | Parameters | Description |
|----------|-----------|-------------|
| `kycIsPEP(id)` | `id`: customer KYC id | Checks if customer's relation matches a PEP list entry |
| `isSanctioned(id)` | `id`: customer KYC id | Checks if customer matches a sanctions list entry |
| `isSanctioned(id, 'List_Name')` | `id`, `'List_Name'` | Checks match against a specific named sanctions list |
| `isRiskedCountry('Field_API')` | `'Field_API'`: form field API key | Checks if the country in the specified field is high-risk |
| `isRelatedBy(id, 'RelationType_Name')` | `id`, `'RelationType_Name'` | Checks if customer has a relation of the specified type |
| `isBeneficialOwner(id)` | `id` | Checks if any of the customer's relations has Beneficial status |
| `isRelationSanctionned(id)` | `id` | Checks if any relation matches a sanctions list |
| `hasRelationVariable(id, 'Field_API', Field_value)` | `id`, `'Field_API'`, `Field_value` | Checks if a relation's form field matches a specific value |
| `hasRelationRiskedCountry(id)` | `id` | Checks if any relation has nationality/residence in high-risk country |
| `hasRelationRiskLevel(id, 'RL_Label', 'RiskEntity_Name')` | `id`, `'RL_Label'`, optional `'RiskEntity_Name'` | Checks if any relation has the specified risk level |
| `hasMatches(id)` | `id` | Checks if customer has confirmed PEP/sanctions matches |
| `hasRunningWF('Workflow_Name')` | optional `'Workflow_Name'` | Checks if customer has a running workflow process |
| `atLeastOneMatchHas(["tag"], ['action'])` | `["pep"/"sanctioned"/"adverse_media"]`, `['confirmed"/"declined"/"uncertain"/"not_treated"/"all"]` | Checks if alert has a match with specified status and action |
| `atLeastOneMatchFROM(["regex_value"], ['action'])` | `["regex"]`, `['action']` | Checks if alert has a match from a list matching the regex |
| `atLeastOneMatchIs(["regex_value"], ['action'])` | `["regex"]`, `['action']` | Checks if alert has a match in a Person category matching regex |

### Numeric Functions

| Function | Parameters | Description |
|----------|-----------|-------------|
| `getRiskLevel('RiskEntity_Name')` | `'RiskEntity_Name'` | Returns the risk level label for a specific risk entity |
| `previousRiskLevel(id)` | `id` | Returns the customer's previous risk level label |
| `numberOfDaysSinceLastmodification(id)` | `id` | Returns days since last KYC data change |

---

## Action Functions Reference

Actions are predefined functions used as results in business rules.
Called with syntax: `action function_name()`

### Status Actions

| Action | Description |
|--------|-------------|
| `set_pending_status()` | Sets customer status to *Pending* |
| `set_blocked_status()` | Sets customer status to *Blocked* |
| `set_beneficial_status()` | Sets customer status to *Beneficial* |
| `set_prospect_status()` | Sets customer status to *Prospect* |
| `set_customer_status()` | Sets customer status to *Customer* |
| `set_duplicate_status()` | Sets customer status to *Duplicate* |
| `set_waiting_status()` | Sets customer status to *Waiting* |
| `set_default_status()` | Sets customer status to *Default* |
| `set_search_result_status()` | Sets customer status to *Search-result* |
| `set_draft_status()` | Sets customer status to *Draft* |

### PEP Actions

| Action | Description |
|--------|-------------|
| `set_pep()` | Forces `isPEP` to `true`, sets `force_pep_status` to `true` |
| `unset_forced_pep_status()` | Cancels forced PEP status, sets `force_pep_status` to `false` |

### Risk Actions

| Action | Description |
|--------|-------------|
| `set_max_risk()` | Assigns maximum risk score (overload: max of default high value vs calculated) |
| `set_min_risk()` | Assigns minimum risk score (overload: min of default low value vs calculated) |
| `set_high_risk()` | Assigns high risk score (default value from config) |
| `set_low_risk()` | Assigns low risk score (default value from config) |
| `set_high_risk_country()` | Sets `hasRiskedCountry` to `true` |
| `set_risk('RL_Label')` | Assigns specific risk level + risk value; marks as "Overloaded value" |
| `override_risk('RL_Label')` | Assigns specific risk level + risk value; marks as "Manually forced value" |

### Workflow & Process Actions

| Action | Description |
|--------|-------------|
| `trigger_recertification("Event1",...,"EventN")` | Launches recertification due to triggering events (params optional) |

### Communication Actions

| Action | Parameters | Description |
|--------|-----------|-------------|
| `send_email(['role1','role2'], ['addr1','addr2'], 'subject', 'body')` | roles array, addresses array, subject string, body string | Sends email to users with specified roles and/or addresses |

### Alert Queue Actions

| Action | Parameters | Description |
|--------|-----------|-------------|
| `move_to("queue_name", ExcludeCurrent)` | queue name, boolean | Moves alert to a queue; optionally excludes current user |
| `set_status(newStatus)` | `"active"` or `"completed"` | Sets alert status |
| `set_alert_sub_status("sub_status")` | `"new"`, `"in_progress"`, `"for_verification"`, `"completed"`, or custom | Sets alert sub-status/state |
| `set_verified()` | none | Marks search query results as verified (prevents recurrence in scans) |

---

## Rule Examples

### Risk-based rules

```
si (isPEP est égal à true)
alors action set_high_risk()
```

```
si (isSanctioned est égal à true)
alors (instruction block)
```

```
si (getRiskLevel('Technique') est égal à 'RE')
alors action set_high_risk()
```

### Country risk rules

```
si (
  isRiskedCountry('ChampPays-10') est égal à true ou
  isRiskedCountry('ChampPays-11') est égal à true ou
  isRiskedCountry('ChampPays-20') est égal à true ou
  isRiskedCountry('ChampPays-30') est égal à true)
alors (action set_high_risk())
```

### Relation-based rules

```
si (isRelationSanctionned(id) est égal à true)
alors action set_high_risk()
```

```
si (hasRelationVariable(id, 'isObnl', oui) est égal à true)
alors action set_high_risk()
```

### Alert processing rules

```
si (correspondancePEP est égal à true)
alors action set_blocked_status()
```

```
si (isScanAlert est égal à true)
alors action move_to("ScanQueue", false)
```

```
si (atLeastOneMatchHas(["pep"], ['confirmed']) est égal à true)
alors action move_to("new")
```

### Recertification rules

```
si (numberOfDaysSinceLastmodification(id) supérieur à '30')
alors (action notif())
sinon (action cotunace())
```

### Email notification rules

```
si (isPEP est égal à true)
alors action send_email(null, ['Damien.Lareine@LGbank.com'], 'Notification email', 'PEP matches have been confirmed within daily scan')
```

---

## Key Differences: KYC Business Rules vs AML DSL Rules

| Aspect | KYC Business Rules | AML DSL/SpEL Rules |
|--------|-------------------|-------------------|
| **Syntax** | French natural language (`si`, `alors`, `sinon`) | SpEL expressions (`aggregate()`, `query()`, operators) |
| **Entry method** | UI editor or visual designer | Text file (`.dsl`) |
| **Validation** | "Validate the rule" button in UI | `validate-dsl.sh` script |
| **Scope** | Customer onboarding, KYC card updates, screening alerts | Transaction monitoring scenarios, thresholds |
| **Rule types** | Business rules, scan rules, assignment rules, queue rules | Scenarios, detection rules |
| **Managed via** | REIS KYC web interface (Administrator role) | Configuration files in repository |
| **Naming** | Free-text name with priority index | Coded: `KYC-RSK-NNN`, `SCN-NNN` |
