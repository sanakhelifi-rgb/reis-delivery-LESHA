---
name: data-mapping
description: >
  Customer data integration mapping configuration for the Vneuron REIS platform.
  Use when creating ETL mappings for customer, account, or transaction data import.
argument-hint: "[entity] e.g., customer, account, transaction"
---

# Skill: Data Integration -- Customer Data Mapping

## Context

You are helping configure data mappings that transform client source data into the Vneuron REIS
platform's internal data model. Mappings are YAML-based and drive the ETL process.

## When This Skill Applies

- Creating new data mappings for customer/account/transaction data
- Analyzing client source schemas
- Defining field transformations and validations
- Troubleshooting data integration issues

## Mapping YAML Structure

```yaml
mapping:
  name: "entity-name-mapping"
  version: "1.0"
  source:
    type: "csv" | "database" | "api" | "xml"
    encoding: "UTF-8"
    delimiter: ","
    connection: "${source_connection}"

  target:
    entity: "customer" | "account" | "transaction"

  fields:
    - source: "source_field_name"
      target: "target_field_name"
      type: "STRING" | "INTEGER" | "DECIMAL" | "DATE" | "BOOLEAN"
      required: true | false
      transform: "transformation_expression"
      default: "default_value"
      validation: "validation_rule"

  deduplication:
    key: ["field1", "field2"]
    strategy: "UPDATE" | "SKIP" | "ERROR"
```

## Target Data Model -- Core Entities

### Customer
```
customer_id (STRING, PK)
customer_type (ENUM: INDIVIDUAL, CORPORATE)
first_name (STRING)
last_name (STRING)
full_name (STRING)
date_of_birth (DATE)
nationality (STRING, ISO 3166-1)
country_of_residence (STRING, ISO 3166-1)
id_document_type (ENUM: PASSPORT, ID_CARD, DRIVING_LICENSE)
id_document_number (STRING)
pep_status (ENUM: YES, NO, RCA)
risk_score (INTEGER, 0-100)
status (ENUM: ACTIVE, INACTIVE, BLOCKED)
created_date (DATETIME)
updated_date (DATETIME)
```

### Account
```
account_id (STRING, PK)
customer_id (STRING, FK -> customer)
account_number (STRING)
account_type (ENUM: CURRENT, SAVINGS, LOAN, INVESTMENT)
currency (STRING, ISO 4217)
opening_date (DATE)
status (ENUM: ACTIVE, DORMANT, CLOSED, BLOCKED)
balance (DECIMAL)
branch_code (STRING)
```

### Transaction
```
transaction_id (STRING, PK)
account_id (STRING, FK -> account)
transaction_date (DATETIME)
value_date (DATE)
amount (DECIMAL)
currency (STRING, ISO 4217)
transaction_type (ENUM: CASH_DEPOSIT, CASH_WITHDRAWAL, TRANSFER_IN, TRANSFER_OUT, ...)
direction (ENUM: CREDIT, DEBIT)
counterparty_name (STRING)
counterparty_account (STRING)
counterparty_bank (STRING)
counterparty_country (STRING, ISO 3166-1)
description (STRING)
channel (ENUM: BRANCH, ONLINE, ATM, MOBILE, SWIFT)
```

## Common Transformations

```yaml
# Date format conversion
transform: "DATE_FORMAT(source, 'dd/MM/yyyy', 'yyyy-MM-dd')"

# Country code normalization
transform: "COUNTRY_TO_ISO(source)"

# Currency code normalization
transform: "CURRENCY_TO_ISO(source)"

# String cleanup
transform: "UPPER(TRIM(source))"

# Concatenation
transform: "CONCAT(source.first_name, ' ', source.last_name)"

# Conditional mapping
transform: "IF(source == 'P', 'INDIVIDUAL', IF(source == 'M', 'CORPORATE', 'UNKNOWN'))"

# Lookup from reference table
transform: "LOOKUP('branch_mapping', source.branch_code)"
```

## Example Files

- `examples/customer-mapping.mapping.yaml` -- Customer entity mapping sample

## Validation Checklist

1. All required target fields have a source mapping
2. Data types match between source and target (or have transforms)
3. Date formats are explicitly specified
4. Country and currency codes are normalized to ISO
5. Deduplication key is defined and unique
6. Character encoding is correct
7. Null handling is defined for optional fields
8. Sample data has been tested against the mapping
9. Foreign key relationships are valid (customer -> account -> transaction)
10. YAML syntax is valid

## AML Data Schema Reference

Canonical field definitions for AML entities are available at `.claude/knowledge/tm-reference/schemas/`:

### Transaction Fields (SCHEMA_TRANSACTION.yaml - 29 fields)

**Mandatory fields** (must always be mapped):
- `transaction_id`, `contract_id`, `customer_id`
- `amount_national_currency`, `currency`
- `operation_date`, `operation_nature` (DOMESTIC/INTERNATIONAL)
- `is_cash` (boolean), `product_type`, `transaction_code`

**Conditionally mandatory** (for international transactions):
- `counterparty_country`, `counterparty_name`, `counterparty_bank_country`

**Legacy field mapping** (critical for DSL compatibility):
- `field0` → direction (CREDIT/DEBIT)
- `field1` → channel (ONLINE, BRANCH, ATM, MOBILE, etc.)
- `field2` → instrument type (WIRE, CASH, CHEQUE, CARD, WALLET, etc.)

### Contract Fields (SCHEMA_CONTRACT.yaml - 32 fields)

**Core fields:** `num_contract`, `customer_id`, `contract_type`, `contract_status`, `currency`
**Financial:** `contract_value`, `contract_balance`, `contract_limit`
**Product-specific:** Loan (amount, repayment), Insurance (premiums, capital), Investment (subscription/termination dates)
**Status flags:** `is_dormant` (boolean, used by dormancy scenarios)

Always validate client source data against these schemas before creating mapping files.

## Referential Data for LOV Alignment

Codified lookup tables are available at `.claude/knowledge/tm-reference/referentials/`:

| File | Values | Use In Mapping |
|------|--------|----------------|
| `core/REF_CURRENCIES.csv` | 121 ISO currencies | Currency code normalization |
| `core/REF_DIRECTION.csv` | CREDIT, DEBIT | field0 mapping |
| `core/REF_OPERATION_NATURE.csv` | DOMESTIC, INTERNATIONAL | operation_nature mapping |
| `business/REF_PRODUCT_TYPE.csv` | 80 product types | product_type alignment |
| `business/REF_CHANNEL.csv` | 8 channels | field1 mapping |
| `business/REF_INSTRUMENT_TYPE.csv` | 11 instruments | field2 mapping |
| `business/REF_TRANSACTION_TYPE.csv` | 63+ transaction types | transaction_code alignment |
| `business/REF_CONTRACT_TYPE.csv` | 11 types | contract_type mapping |
| `business/REF_ACCOUNT_STATUS.csv` | 5 statuses | account_status mapping |

When creating data mappings, use these referentials to:
1. Validate that client source values can map to REIS-expected codes
2. Create LOOKUP() transformations for code conversion
3. Identify unmapped values that need new LOV entries

## Field Dependency Awareness

Different AML scenarios require different data fields. Before deploying TM scenarios, verify the mapping covers all required fields:

| Scenario Type | Required Fields Beyond Mandatory |
|--------------|----------------------------------|
| Cash scenarios (Esp_*) | `is_cash`, `field0` (direction) |
| International (Int_*) | `counterparty_country`, `counterparty_name`, `operation_nature` |
| Profile-based (PTH_*, Grd_U_PTH) | Sufficient historical data (3-12 months) |
| Multi-agency (Esp_*_agences) | `branch_id` |
| Dormancy (Dorm_U) | `is_dormant` on contract |
| Investment banking (IB_*) | `financial_instruments`, product-specific contract fields |

Cross-reference with `.claude/knowledge/tm-reference/scenarios/` to identify exact field requirements per scenario.
