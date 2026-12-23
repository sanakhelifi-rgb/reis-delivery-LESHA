---
name: dsl-rules
description: >
  AML/TM business rules authoring using the Vneuron REIS DSL (SpEL-based).
  Use when creating transaction monitoring scenarios, customer segmentation rules,
  or threshold assignment rules. NOT for KYC business rules or TFS screening rules.
argument-hint: "[rule-type] e.g., transaction-monitoring, assignment, client-category"
---

# Skill: AML/TM Business Rules -- REIS DSL Authoring

> **IMPORTANT: REIS has three distinct rule engines. Make sure you are using the right one.**
>
> | Module | Rule Syntax | Skill to Use |
> |--------|------------|-------------|
> | **AML/TM** | SpEL DSL (`aggregate()`, `query()`, operators) — file-based `.dsl` | **This skill** |
> | **KYC** | French natural language (`si/alors/sinon`) — entered via platform UI | See `kyc-reference/business-rules/kyc-business-rules.md` |
> | **TFS** | Java/Spring expressions (`entity?.attr==value`) — entered via platform UI | See `ts-screening` skill |
>
> If the task involves KYC business rules or TFS screening rules, **stop here** and load the correct reference.

## Context

You are helping author business rules using the Vneuron REIS DSL, which is based on
**Spring Expression Language (SpEL)**. Rules govern transaction monitoring, customer
segmentation, and dynamic threshold assignment.

**Always start by calling `get_aml_dsl_guide` for the authoritative syntax reference.**
The guide from the engine is the single source of truth for DSL syntax.

## When This Skill Applies

- Creating or modifying AML detection rules (scenarios/indicators)
- Creating customer segmentation rules (CLIENT_CATEGORY)
- Creating assignment rules for dynamic thresholds
- Tuning rule thresholds and parameters
- Backtesting rules against historical data
- Optimizing thresholds statistically

## When This Skill Does NOT Apply

- **KYC business rules** (French syntax: `si`, `alors`, `sinon`) — these are managed in the REIS KYC UI, not as `.dsl` files
- **KYC scan-related / assignment / queue / expiration rules** — same French syntax, same UI
- **TFS transaction rules / search rules** — Java/Spring expression syntax, managed in REIS TFS UI

## Rule Types

| Type | Code | Entity | Returns | Purpose |
|------|------|--------|---------|---------|
| `TRANSACTION_MONITORING` | Type 3 | AmlTransaction | Boolean | Detect suspicious transaction patterns, generate alerts |
| `CLIENT_CATEGORY` | Type 5 | Customer | Boolean | Segment customers; rule name becomes segment label |
| `ASSIGNMENT` | Type 0 | Any | Value | Calculate and store variables/thresholds for other rules |

## DSL Syntax (SpEL-based)

### Core Pattern: Aggregate Queries
```spel
aggregate(
  query('fieldName')
  .operation()
  .backTo('TIMEUNIT', n)
  .where(conditions)
  .grouping()
)
```

### Available Entities and Key Fields

**Transaction:**
- `transaction.amountNationalCurrency` (BigDecimal)
- `transaction.amountOriginalCurrency` (BigDecimal)
- `transaction.transactionType` (String: 'CREDIT', 'DEBIT')
- `transaction.operationDate` (LocalDateTime)
- `transaction.currency` (String, ISO 4217)
- `transaction.counterpartyCountry` (String, ISO-2)
- `transaction.is_cash` (Boolean)
- `transaction.label` (String)
- `transaction.productType` (String)
- `transaction.transactionCode.code` (String)
- `transaction.operationNature` (String: 'CREDIT', 'DEBIT')

**Customer:**
- `customer.riskValue` (Integer)
- `customer.customerType` (CustomerType enum)
- `customer.customerStatus` (CustomerStatus enum)
- `customer.age` (Integer)
- `customer.nationality` (String)
- `customer.revenuTotalAnnee` (BigDecimal)
- `customer.entityType` ('PP', 'PM', 'OBNL', 'UNKNOWN')
- `customer.categories` (String array)
- `customer.profession` (String)

**Contract:**
- `contract.productType`, `contract.contractBalance`, `contract.contractLimit`
- `contract.currency`, `contract.accountStatus`, `contract.openedDate`

**Operation:**
- `operation.amountNationalCurrency`, `operation.currency`, `operation.operationDate`

### Operations
- Math: `abs()`, `sum()`, `count()`, `avg()`, `min()`, `max()`, `percentile(p)`
- Time: `backTo('YEAR'|'MONTH'|'DAY'|'HOUR', n)`, `from(date)`
- Filter: `where(condition)`
- Scope: `allCustomers()`, `perCategoryScope({'Cat1','Cat2'})`
- Group: `groupByTimeUnit('MONTH', 'AVG')`

### Filter Conditions
- `equal('field', 'value')`, `different('field', 'value')`
- `greater('field', value)`, `less('field', value)`
- `greaterOrEqual('field', value)`, `lessOrEqual('field', value)`
- `in('field', ['val1', 'val2'])`, `notIn('field', ['val1', 'val2'])`
- `and(cond1, cond2)`, `or(cond1, cond2)`

### Threshold References
Thresholds defined by ASSIGNMENT rules are referenced with `#` prefix:
```spel
// Define (assignment rule):
th1 = aggregate(query('transaction.amountNationalCurrency').percentile(0.95).backTo('YEAR', 10).allCustomers())

// Use (in monitoring rule):
transaction.amountNationalCurrency > #th1
```

### Helper Functions
- `getRiskEntityValue('entityName', fieldValue)` -- Lookup risk entity value (returns e.g. 'RE')
- `getVariable('variableName')` -- Get stored variable value
- `{values}.contains(field)` -- Check if field value is in a set

## Rule Examples from Production

### Transaction Monitoring (BOOLEAN_EXPRESSION)
```spel
// High-value credit with threshold by segment
(#seg_4 != null) and (#seg_4 > 0)
and (#transac_amount != null) and (#transac_amount > 0)
and (#transac_amount >= #seg_4)
and {'CREDIT'}.contains(transaction.operationNature)
and {'161','9042','9052','9043'}.contains(transaction.transactionCode.code)
```

### Customer Segmentation (CLIENT_CATEGORY)
```spel
// Rule name becomes the segment label
customer.riskValue > 80 && customer.entityType == 'PM'
```

### Assignment Rule (threshold calculation)
```spel
th1 = aggregate(
  query('transaction.amountNationalCurrency')
  .percentile(0.95)
  .backTo('YEAR', 10)
  .allCustomers()
)
```

## Workflow: Creating a New Rule

### Step 1: Explore Data
Use MCP tools to understand the data before writing rules:
```
get_aml_dsl_guide()                          -- Syntax reference
list_rules_by_type(ruleType, entityType)     -- See existing rules
list_unique_transaction_types()              -- Available transaction types
list_customer_categories()                   -- Existing segments
list_thresholds()                            -- Existing thresholds
get_customer_statistics(customerId)          -- Customer behavior profile
calculate_transaction_histogram(...)         -- Data distribution
```

### Step 2: Draft the Rule
Write the rule using SpEL syntax following the DSL guide.

### Step 3: Test the Rule
Execute against a specific entity to verify it works:
```
execute_rule(
  customerId=123,
  rule="aggregate(query('transaction.amountNationalCurrency').abs().sum().backTo('MONTH', 3))",
  operationId=0,
  transactionId=0,
  contractId=0
)
```
**Important:** Only provide the relevant entity ID; set others to 0.

### Step 4: Backtest the Rule
Validate against historical data:
```
backtest_rule(
  rule="your_rule_here",
  entityType="AmlTransaction",
  startDate="2025-01-01",
  endDate="2025-12-31",
  sampleSize=1000,
  includeDetails=true
)
```
Review: alert rate, precision, recall, F1-score, false positive rate.

### Step 5: Optimize Thresholds
Use statistical methods for threshold determination:
```
optimize_thresholds(
  daysBack=365,
  minSamples=100,
  transactionType="CREDIT",
  isCash=false
)
```
Methods: percentile-based, sigma rules, IQR, adaptive cohesion.

### Step 6: Segment Analysis
Validate rule performance across customer segments:
```
analyze_all_segments_cohesion(sampleSize=200, daysBack=365)
compare_segments("RETAIL", "CORPORATE", sampleSize=100, daysBack=365)
```

## Rule Naming Convention

- Transaction monitoring scenarios: `SCN-{NNN}` (e.g., `SCN-001`)
- AML business rules: `BIZ-TM-{NNN}` (e.g., `BIZ-TM-001`)
- Segmentation rules: Descriptive name (becomes segment label, e.g., `High_Risk_Cash_Intensive`)

## Validation Checklist

1. Rule name follows naming convention
2. SpEL syntax is valid (test with `execute_rule`)
3. All referenced fields exist (check with `get_aml_dsl_guide`)
4. All referenced thresholds (`#name`) are defined as ASSIGNMENT rules
5. Entity type matches rule type (transactions for TM, customers for CLIENT_CATEGORY)
6. Backtesting shows acceptable performance metrics
7. False positive rate is within target for each segment
8. Threshold methodology is documented (percentile, sigma, IQR)
9. No conflicting rules with overlapping conditions
10. Statistical justification is documented with supporting data

## Quick Reference: MCP Tool Usage

| Task | Tool |
|------|------|
| Get DSL syntax guide | `get_aml_dsl_guide()` |
| Get rule crafting methodology | `get_rule_crafting_guide()` |
| List existing rules | `list_rules_by_type(ruleType, entityType)` |
| Test a rule on one entity | `execute_rule(customerId, rule, ...)` |
| Backtest against history | `backtest_rule(rule, entityType, startDate, endDate, ...)` |
| Optimize thresholds | `optimize_thresholds(daysBack, minSamples, ...)` |
| Explore data schema | `get_aml_table_metadata()`, `get_aml_table_columns(table)` |
| Data distributions | `calculate_transaction_histogram(...)` |
| Segment analysis | `analyze_segment_cohesion(segment)`, `compare_segments(s1, s2)` |
| Customer profile | `get_customer_statistics(customerId)` |
| Available thresholds | `list_thresholds()` |
| Transaction types | `list_unique_transaction_types()` |
| Period comparison | `compare_aml_periods(...)` |
