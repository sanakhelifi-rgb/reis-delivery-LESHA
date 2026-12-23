---
name: tm-scenarios
description: >
  AML transaction monitoring scenario configuration using Vneuron REIS DSL (SpEL-based).
  Use when creating, tuning, backtesting, or reviewing AML detection scenarios
  for suspicious transaction patterns, with full MCP engine integration.
argument-hint: "[scenario] e.g., large-cash, structuring, rapid-movement, cross-border"
---

# Skill: Transaction Monitoring -- AML Scenario Configuration

## Context

You are helping author and tune AML transaction monitoring scenarios using the Vneuron REIS
DSL engine. Scenarios are `TRANSACTION_MONITORING` rules (Type 3) that evaluate to boolean
and generate alerts when suspicious patterns are detected.

**Always call `get_aml_dsl_guide()` first for the authoritative syntax reference.**

## When This Skill Applies

- Creating new AML monitoring scenarios
- Tuning scenario thresholds and parameters
- Backtesting scenarios against historical data
- Optimizing thresholds using statistical methods
- Analyzing segment-specific scenario performance
- Reviewing scenario logic for regulatory compliance

## Scenario Catalogue

A structured library of 33 reference scenarios is available at `.claude/knowledge/tm-reference/scenarios/`:

| Directory | Scenarios | Focus |
|-----------|-----------|-------|
| `lot1_cash/` | 22 | Cash deposits/withdrawals: daily, weekly, monthly aggregations, multi-agency, regulatory thresholds, new customers |
| `lot2_transactions/` | 8 | Large value transactions, new customer/account, profile deviation, rapid fund movement |
| `specialized/investment_banking/` | 3 | Investment banking specific patterns |

Each scenario YAML includes: metadata, business definition, thresholds with types, DSL expressions (indicators + rule condition), alert config, and test customer IDs.

**Always start from a reference scenario** when configuring TM for a client. Copy the relevant YAML, adjust thresholds to the client's context, and convert to DSL rules.

## Threshold Baseline

Default thresholds are defined in `.claude/knowledge/tm-reference/thresholds/THRESHOLDS_DEFAULT.yaml` (45 parameters).

Use these as starting values before client-specific tuning with `optimize_thresholds()` MCP tool. Key defaults:
- Cash weekly (Esp_CH_*): 500k
- Cash monthly (Esp_CM_DR): 2,000k
- Single large transaction (Grd_U_CD): 1,000k
- New customer period (Esp_CM_DR_New): 6 months
- Profile deviation ratio (Grd_U_PTH): 150%
- Weekly large transaction (Grd_CH_CD): 2,000k
- International transfers (Int_U_*): 500k
- Dormant account (Dorm_U): 500k, lookback 6 months

Thresholds are segmented by type: AMOUNT, RATIO, PERIOD, COUNT.

## Scenario Selection Guide

Choose scenarios based on the client's product portfolio and regulatory jurisdiction:

| Client Profile | Recommended Scenarios | Priority |
|---------------|----------------------|----------|
| Retail banking | Esp_* (cash), Grd_CH/CM (large tx), Dorm_U | HIGH |
| Corporate banking | Esp_CJ_* (daily), Grd_* (all), Int_* (international) | HIGH |
| Private banking | Esp_CH_DR_PTH (wealth), Esp_CM_DR (monthly), Grd_U_PTH (profile) | HIGH |
| Islamic finance | IB_* (investment banking), Grd_* | MEDIUM |
| Cross-border focus | Int_* (all), Esp_*_Reg (regulatory), SuiviS (sanctions) | HIGH |
| Microfinance/e-wallet | MvmtRapidGrd_Depot_C, Esp_U_DR | MEDIUM |

### Data Dependency Check

Before deploying a scenario, verify that all required data fields are mapped:
- Check `SCHEMA_TRANSACTION.yaml` and `SCHEMA_CONTRACT.yaml` in `.claude/knowledge/tm-reference/schemas/`
- Key mandatory fields: `amount_national_currency`, `is_cash`, `operation_date`, `operation_nature`, `currency`
- International scenarios additionally require: `counterparty_country`, `counterparty_name`
- Profile-based scenarios require sufficient historical data (check `backTo` lookback periods)

## Scenario Architecture

A complete scenario typically consists of:

1. **Assignment rules** (Type 0) -- Calculate thresholds per segment
2. **Monitoring rule** (Type 3) -- Boolean detection logic referencing thresholds
3. **Segmentation rules** (Type 5) -- Optional, for segment-aware thresholds

### Example: Cash Deposit Weekly Monitoring (Esp_CH_D)

Reference: `.claude/knowledge/tm-reference/scenarios/lot1_cash/Esp_CH_D.yaml`

This scenario detects customers whose weekly cash deposits exceed a fixed threshold (default: 500k).

**Indicator (aggregation):**
```spel
aggregate(
    query('transaction.amountNationalCurrency')
    .abs()
    .sum()
    .backTo('WEEK', 1)
    .where(
        equal('transaction.is_cash', true)
        .and(equal(upper('transaction.field0'), 'CREDIT'))
    )
)
```

**Detection rule (TRANSACTION_MONITORING):**
```spel
(#MaxTotalAmount_Esp_CH_D != null) and (#MaxTotalAmount_Esp_CH_D > 0)
    and (#Sum_Control_Esp_CH_D != null) and (#Sum_Control_Esp_CH_D > 0)
    and (#Sum_Control_Esp_CH_D >= #MaxTotalAmount_Esp_CH_D)
```

### Example: Monthly Credit Profile Deviation (Grd_CM_C)

Reference: `.claude/knowledge/tm-reference/scenarios/lot2_transactions/Grd_CM_C.yaml`

This scenario detects customers whose monthly credit operations exceed a multiple of their historical average (default: 8x over 12-month baseline).

**Indicator (aggregation):**
```spel
aggregate(
    query('transaction.amountNationalCurrency')
    .abs()
    .sum()
    .backTo('MONTH', 1)
    .where(
        equal(upper('transaction.field0'), 'CREDIT')
    )
)
```

**Detection rule (compares current month vs historical average):**
```spel
#Rate_Grd_CM_C != null and #Rate_Grd_CM_C > 0
and #Sum_Control_Grd_CM_C != null and #Sum_Control_Grd_CM_C > 0
and (
    #Sum_Control_Grd_CM_C >=
    aggregate(
        query('transaction.amountNationalCurrency')
        .abs()
        .avg()
        .from(minusMonths(#today, 1))
        .backTo('MONTH', #MinPeriodMonths_Grd_CM_C)
        .where(
            equal(upper('transaction.field0'), 'CREDIT')
        )
        .groupByTimeUnit('MONTH', 'SUM')
    ) * #Rate_Grd_CM_C
)
```

### Example: Segment-Specific Threshold (advanced)

For segment-aware detection, use percentile-based assignment rules:

**Step 1: Segment-specific threshold (ASSIGNMENT rule)**
```spel
seg_4 = aggregate(
  query('transaction.amountNationalCurrency')
  .percentile(0.95)
  .backTo('YEAR', 1)
  .where(equal('transaction.transactionType', 'CREDIT'))
  .perCategoryScope({'Professionnels'})
)
```

**Step 2: Detection rule (TRANSACTION_MONITORING)**
```spel
(#seg_4 != null) and (#seg_4 > 0)
and (#transac_amount != null) and (#transac_amount > 0)
and (#transac_amount >= #seg_4)
and {'CREDIT'}.contains(transaction.operationNature)
and {'161','9042','9052','9043'}.contains(transaction.transactionCode.code)
```

## Standard Scenario Library

| Code | Pattern | DSL Approach |
|------|---------|-------------|
| SCN-001 | Large Cash Transactions | `transaction.amountNationalCurrency > #threshold` with `is_cash == true` |
| SCN-002 | Structuring / Smurfing | `count()` of transactions just below threshold in short period |
| SCN-003 | Rapid Movement of Funds | Credit followed by debit within `backTo('HOUR', 48)` |
| SCN-004 | Round Amount Transactions | Modulo check on `amountNationalCurrency` |
| SCN-005 | High Frequency | `count().backTo('DAY', n)` exceeds threshold |
| SCN-006 | Dormant Account Activity | Activity after long inactivity period |
| SCN-007 | Cross-Border High Risk | `counterpartyCountry` + `getRiskEntityValue('nationality_customer', country) == 'RE'` |
| SCN-008 | Unusual Pattern | Amount exceeds customer-specific percentile |
| SCN-009 | Cash Intensive Business | Cash ratio via `sum()` with `is_cash` filter vs total |
| SCN-010 | Third Party Transfers | Counterparty mismatch analysis |

## Workflow: Creating a New Scenario

### Step 1: Data Exploration
```
list_unique_transaction_types()              -- What transaction types exist
list_customer_categories()                   -- Existing customer segments
list_thresholds()                            -- Current thresholds in use
list_rules_by_type("TRANSACTION_MONITORING", "AmlTransaction")  -- Existing scenarios
list_rules_by_type("ASSIGNMENT", "AmlTransaction")              -- Existing thresholds
calculate_transaction_histogram(             -- Data distribution
  customerId=null, transactionType="CREDIT",
  bucketCount=20, daysBack=365
)
```

### Step 2: Threshold Design
Use statistical methods to determine optimal thresholds:
```
optimize_thresholds(
  daysBack=365,
  minSamples=100,
  transactionType="CREDIT",
  isCash=false
)
```
Methods provided: percentile-based, sigma rules (2/3/4 sigma), IQR, adaptive cohesion.

### Step 3: Draft the Rule
Write the SpEL expression following DSL syntax. Always:
- Check null safety: `(#threshold != null) and (#threshold > 0)`
- Filter by transaction code: `{'code1','code2'}.contains(transaction.transactionCode.code)`
- Filter by nature: `{'CREDIT'}.contains(transaction.operationNature)`
- Reference thresholds: `#seg_N` for segment-specific values

### Step 4: Test on a Single Entity
```
execute_rule(
  customerId=462,
  rule="aggregate(query('transaction.amountNationalCurrency').abs().sum().backTo('MONTH', 3).where(equal('transaction.transactionType', 'CREDIT')))",
  operationId=0,
  transactionId=0,
  contractId=0
)
```
**Important:** Set irrelevant entity IDs to 0.

### Step 5: Backtest Against History
```
backtest_rule(
  rule="your_rule",
  entityType="AmlTransaction",
  startDate="2025-01-01",
  endDate="2025-12-31",
  sampleSize=1000,
  includeDetails=true
)
```
Review: alert rate, precision, recall, F1-score, FP rate, confidence intervals.

### Step 6: Segment Validation
Ensure the scenario performs well across all customer segments:
```
analyze_all_segments_cohesion(sampleSize=200, daysBack=365)
compare_segments("Segment_A", "Segment_B", sampleSize=100, daysBack=365)
```

### Step 7: Period Comparison
Compare rule behavior across time periods to check stability:
```
compare_aml_periods(...)
```

## DSL Patterns for Common Scenarios

### Large Value Detection
```spel
(#transac_amount != null) and (#transac_amount > 0)
and (#transac_amount >= #threshold)
and {'CREDIT'}.contains(transaction.operationNature)
```

### Structuring Detection (count near threshold)
```spel
aggregate(
  query('transaction.amountNationalCurrency')
  .count()
  .backTo('DAY', 7)
  .where(and(
    equal('transaction.transactionType', 'CREDIT'),
    and(
      greaterOrEqual('transaction.amountNationalCurrency', 9000),
      less('transaction.amountNationalCurrency', 10000)
    )
  ))
) > 3
```

### Cross-Border with Risk Entity Lookup
```spel
(transaction.counterpartyCountry != null)
and (#seg_5 != null) and (#seg_5 >= 0)
and getRiskEntityValue('nationality_customer', transaction.counterpartyCountry) == 'RE'
and (#transac_amount) > #seg_5
and {'161','9042','9043','9041','9051','9052'}.contains(transaction.transactionCode.code)
```

### Velocity Check (frequency in period)
```spel
aggregate(
  query('transaction.amountNationalCurrency')
  .count()
  .backTo('HOUR', 24)
  .where(equal('transaction.transactionType', 'DEBIT'))
) > #velocity_threshold
```

### Cash-Specific with Profession Risk
```spel
(#transac_amount != null) and (#transac_amount > 0)
and (#seg_9 != null) and (#seg_9 >= 0)
and (#transac_amount >= #seg_9)
and getRiskEntityValue('profession', customer.profession) == 'RE'
and (
  ({'CREDIT'}.contains(transaction.operationNature)
    and (transaction.is_cash == true)
    and ({'10','11','400','401','403'}.contains(transaction.transactionCode.code)))
  or ({'161','9042','9043','9052'}.contains(transaction.transactionCode.code))
)
```

## Performance Targets by Segment

| Segment | Max FP Rate | Min Recall | Recommended Threshold Method |
|---------|-------------|------------|------------------------------|
| Retail | 2.0% | 75% | 97th percentile |
| Corporate | 5.0% | 80% | 95th percentile |
| Private Banking | 8.0% | 85% | 90th percentile |
| SME | 3.0% | 78% | 96th percentile |

## Validation Checklist

1. Scenario code follows `SCN-{NNN}` convention
2. SpEL syntax is valid (tested with `execute_rule`)
3. Null safety checks on all threshold references
4. Transaction code filters match actual codes (`list_unique_transaction_types`)
5. Thresholds are defined as ASSIGNMENT rules
6. Backtesting completed with `backtest_rule` -- metrics acceptable
7. Segment-specific performance validated
8. FP rate within target per segment
9. Statistical justification documented (method, data period, sample size)
10. Regulatory reference documented

## Quick Reference: MCP Tools

| Task | Tool |
|------|------|
| DSL syntax guide | `get_aml_dsl_guide()` |
| Rule crafting methodology | `get_rule_crafting_guide()` |
| List existing scenarios | `list_rules_by_type("TRANSACTION_MONITORING", "AmlTransaction")` |
| List assignment rules | `list_rules_by_type("ASSIGNMENT", "AmlTransaction")` |
| Test rule on entity | `execute_rule(customerId, rule, ...)` |
| Backtest rule | `backtest_rule(rule, entityType, startDate, endDate, ...)` |
| Optimize thresholds | `optimize_thresholds(daysBack, minSamples, ...)` |
| Data distribution | `calculate_transaction_histogram(...)` |
| Segment analysis | `analyze_segment_cohesion(segment)` |
| Compare segments | `compare_segments(s1, s2)` |
| Compare periods | `compare_aml_periods(...)` |
| Customer profile | `get_customer_statistics(customerId)` |
| Transaction types | `list_unique_transaction_types()` |
| Current thresholds | `list_thresholds()` |
