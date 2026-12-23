# REIS Database Schema Reference -- Core Tables

> Standard REIS platform schema. For project-specific exploration, use
> `mcp__delivery-db__get_table_schema(table)` and `mcp__delivery-db__get_foreign_keys(table)`.

---

## Entity Relationship Overview

```
customers
  ├── aml_dm_contract ── 1:N via kyc_customer_id
  │     └── aml_dm_transaction ── 1:N via contract_id
  ├── risk_calculation_result ── risk scores per customer
  ├── kyc_files_record ── KYC dossiers
  ├── recertification ── periodic review schedule
  └── search_query ── screening queries (TS)

risk_level ── LOW / MEDIUM / HIGH
  └── risk_entity ── risk factors (nationality, profession, etc.)
        └── risk_value ── individual values per entity

forms ── FormIO definitions (KYC forms, alert forms)
  └── form_instance ── submitted form instances

lov ── Lists of Values (dropdowns, reference data)
roles ── user roles and permissions
rules ── AML DSL rules (scenarios, assignments, segmentation)
workflow_config ── Activiti workflow configuration
```

---

## customers

**Purpose:** Core customer/party entity (PP, PM, OBNL)

| Column | Type | Null | Description |
|--------|------|------|-------------|
| `id` | bigint | NO | PK, auto-increment |
| `eai_id` | varchar(50) | YES | External system identifier (unique per source) |
| `entity_type` | varchar(255) | YES | 'PP' (individual), 'PM' (corporate), 'OBNL', 'UNKNOWN' |
| `customer_type` | integer | YES | Customer type enum |
| `customer_status` | integer | YES | Status enum |
| `first_name` | varchar(255) | YES | Individual first name |
| `last_name` | varchar(255) | YES | Individual last name |
| `business_name` | varchar(255) | YES | Corporate name |
| `whole_name` | varchar(255) | YES | Full display name |
| `birth_date` | varchar(50) | YES | Date of birth (string format) |
| `birth_place` | varchar(255) | YES | Place of birth |
| `nationality` | varchar(50) | YES | ISO country code |
| `citizenship` | varchar(50) | YES | Citizenship country |
| `profession` | varchar(255) | YES | Profession/occupation |
| `activity` | varchar(255) | YES | Business activity |
| `activity_sector` | varchar(255) | YES | Business sector code |
| `age` | integer | YES | Calculated age |
| `gender` | varchar(255) | YES | Gender |
| `email` | varchar(255) | YES | Email address |
| `risk_value` | integer | YES | Current risk score (0-100) |
| `current_risk_rate` | real | YES | Risk rate (float) |
| `revenu_total_annee` | numeric | YES | Annual revenue |
| `customer_balance` | numeric | YES | Total balance across contracts |
| `force_pep_status` | boolean | YES | Manually flagged as PEP |
| `is_pep` | boolean | YES | PEP status (screening result) |
| `is_sanctioned` | boolean | YES | Sanctions match status |
| `is_adverse_media` | boolean | YES | Adverse media match |
| `us_person` | boolean | YES | US Person (FATCA) |
| `enhanced_vigilance` | boolean | YES | Enhanced due diligence required |
| `is_enabled` | boolean | YES | Active/soft-deleted |
| `is_duplicate` | boolean | YES | Duplicate flag |
| `monitored` | boolean | YES | Under AML monitoring |
| `alert_score` | double | YES | Cumulative alert score |
| `kyc_status` | integer | YES | KYC workflow status |
| `categories_name` | varchar(255) | YES | Customer category/segment name |
| `category_code` | varchar(255) | YES | Category code |
| `sector_code` | varchar(255) | YES | Sector classification |
| `fiscal_no` | varchar(255) | YES | Tax identification number |
| `nid` | varchar(50) | YES | National ID number |
| `passeport` | varchar(50) | YES | Passport number |
| `tin` | varchar(50) | YES | Tax ID (TIN) |
| `created_on` | timestamp | NO | Creation date |
| `modification_date` | timestamp | YES | Last modification |
| `recertification_date` | timestamp | YES | Next recertification due |
| `last_onboarding_date` | timestamp | YES | Last KYC onboarding |
| `user_id` | bigint | YES | FK to assigned user |
| `client_segment_id` | bigint | YES | FK to client_segment |
| `wf_id` | bigint | YES | Active workflow instance |
| `assignee` | varchar(255) | YES | Assigned analyst |
| `maximum_credit_transaction_amount` | numeric | YES | Declared max credit amount |
| `maximum_debit_transaction_amount` | numeric | YES | Declared max debit amount |
| `total_annual_cash_deposit` | numeric | YES | Declared annual cash deposits |
| `fields0..3` | varchar(250) | YES | Custom string fields |
| `fieldn0..3` | bigint | YES | Custom numeric fields |
| `fieldd0..3` | numeric | YES | Custom decimal fields |

**DSL mapping:** `customer.riskValue`, `customer.nationality`, `customer.age`, `customer.entityType`, `customer.profession`, `customer.revenuTotalAnnee`, `customer.forcePepStatus`, `customer.usPerson`, `customer.categories`

---

## aml_dm_contract

**Purpose:** Customer accounts/contracts

| Column | Type | Null | Description |
|--------|------|------|-------------|
| `id` | bigint | NO | PK |
| `customer_id` | varchar(255) | NO | External customer reference |
| `kyc_customer_id` | bigint | YES | FK to customers.id |
| `num_contract` | varchar(255) | NO | Contract number (unique) |
| `product_type` | varchar(250) | YES | Product type code |
| `account_status` | varchar(255) | YES | Account status |
| `contract_balance` | numeric | YES | Current balance |
| `contract_limit` | numeric | YES | Credit limit |
| `contract_value` | numeric | YES | Contract value |
| `currency` | varchar(250) | YES | Account currency (ISO 4217) |
| `opened_date` | timestamp | YES | Account opening date |
| `due_date` | timestamp | YES | Due date |
| `effective_date` | timestamp | YES | Effective date |
| `maturity_date` | timestamp | YES | Maturity date |
| `termination_date` | timestamp | YES | Closing date |
| `is_dormant` | boolean | YES | Dormant account flag |
| `suspect` | boolean | NO | Suspicious flag |
| `monitored` | boolean | YES | Under monitoring |
| `branch_id` | bigint | YES | FK to branch |
| `loan_amount` | numeric | YES | Loan principal |
| `loan_repayment` | numeric | YES | Loan repayment amount |
| `field0..3` | varchar(250) | YES | Custom fields |

**DSL mapping:** `contract.productType`, `contract.contractBalance`, `contract.contractLimit`, `contract.currency`, `contract.accountStatus`, `contract.openedDate`

---

## aml_dm_transaction

**Purpose:** Financial transactions

| Column | Type | Null | Description |
|--------|------|------|-------------|
| `id` | bigint | NO | PK |
| `contract_id` | varchar(255) | NO | FK to contract |
| `customer_id` | varchar(255) | YES | External customer reference |
| `kyc_customer_id` | bigint | YES | FK to customers.id |
| `transaction_id` | varchar(255) | YES | External transaction reference |
| `transaction_code` | varchar(255) | YES | Transaction type code (FK to aml_dm_transaction_type) |
| `transaction_type` | varchar(250) | YES | 'CREDIT' or 'DEBIT' |
| `operation_nature` | varchar(250) | YES | 'CREDIT' or 'DEBIT' |
| `amount_national_currency` | numeric | NO | Amount in local currency |
| `amount_original_currency` | numeric | YES | Amount in original currency |
| `currency` | varchar(250) | YES | Transaction currency (ISO 4217) |
| `operation_date` | timestamp | NO | Transaction date |
| `value_date` | timestamp | YES | Value date |
| `is_cash` | boolean | NO | Cash transaction flag |
| `label` | varchar(250) | YES | Transaction description |
| `product_type` | varchar(250) | YES | Product type |
| `counterparty_country` | varchar(250) | YES | Counterparty country (ISO-2) |
| `counterparty_name` | varchar(255) | YES | Counterparty name |
| `counterparty_bank` | varchar(250) | YES | Counterparty bank |
| `counterparty_contract` | varchar(255) | YES | Counterparty account |
| `counterparty_id` | bigint | YES | FK to counterparty customer |
| `branch` | varchar(250) | YES | Branch code |
| `branch_id` | bigint | YES | FK to branch |
| `suspect` | boolean | NO | Suspicious flag |
| `monitored` | boolean | NO | Monitoring flag |
| `account_balance` | numeric | YES | Account balance after transaction |
| `employee_login` | varchar(250) | YES | Employee who processed |
| `field0..3` | varchar(250) | YES | Custom fields |

**DSL mapping:** `transaction.amountNationalCurrency`, `transaction.transactionType`, `transaction.operationNature`, `transaction.operationDate`, `transaction.counterpartyCountry`, `transaction.is_cash`, `transaction.label`, `transaction.currency`, `transaction.productType`, `transaction.transactionCode.code`

---

## forms

**Purpose:** FormIO form definitions (KYC, alert investigation)

| Column | Type | Null | Description |
|--------|------|------|-------------|
| `id` | bigint | NO | PK |
| `code` | varchar(255) | YES | Form code (unique identifier) |
| `name` | varchar(255) | YES | Display name |
| `description` | text | YES | Form description |
| `content` | text | YES | FormIO JSON (legacy) |
| `jsonbcontent` | jsonb | YES | FormIO JSON (current, queryable) |
| `entity_type` | integer | YES | 0=Customer, 1=Alert, etc. |
| `type` | integer | YES | Form type |
| `status` | integer | YES | Form status |
| `is_enabled` | boolean | YES | Active flag |
| `user_id` | bigint | YES | Creator |
| `restricted_values` | varchar(255) | YES | Access restriction |

---

## lov (Lists of Values)

**Purpose:** Reference data for dropdowns and lookups

| Column | Type | Null | Description |
|--------|------|------|-------------|
| `id` | bigint | NO | PK |
| `name` | varchar(255) | NO | LOV key (e.g., 'nationality', 'profession') |
| `value` | varchar(255) | NO | LOV value code |
| `translate` | varchar(255) | YES | Display label (translatable) |
| `is_enabled` | boolean | YES | Active flag |

**Related tables:** `lov_tags` (categories), `lov_in_tag` (tag assignments), `lov_childs` (hierarchical LOV)

---

## risk_level

**Purpose:** Risk classification levels

| Column | Type | Null | Description |
|--------|------|------|-------------|
| `id` | bigint | NO | PK |
| `name` | varchar(255) | NO | Level key (e.g., 'LOW', 'MEDIUM', 'HIGH') |
| `label` | varchar(255) | NO | Display label |
| `color` | varchar(255) | YES | UI color code |
| `risk_level_start` | integer | YES | Score range start |
| `risk_level_end` | integer | YES | Score range end |
| `risk_level_value` | integer | YES | Numeric level value |
| `comment` | varchar(10000) | YES | Description |

---

## risk_entity

**Purpose:** Risk factor types (nationality, profession, product, etc.)

| Column | Type | Null | Description |
|--------|------|------|-------------|
| `id` | bigint | NO | PK |
| `name` | varchar(255) | YES | Entity key (e.g., 'nationality_customer', 'profession') |
| `label` | text | YES | Display label |
| `coef` | double | YES | Weight coefficient (used in risk calculation) |
| `min_interval` | double | YES | Min score range |
| `max_interval` | double | YES | Max score range |
| `format` | varchar(255) | YES | Value format |
| `is_enabled` | boolean | YES | Active flag |

**DSL usage:** `getRiskEntityValue('nationality_customer', customer.nationality)` returns the risk classification ('RE' = high risk)

---

## risk_value

**Purpose:** Individual risk values per entity

| Column | Type | Null | Description |
|--------|------|------|-------------|
| `id` | bigint | NO | PK |
| `risk_entity_id` | bigint | NO | FK to risk_entity |
| `risk_entity_type` | varchar(31) | NO | Discriminator |
| `name` | varchar(255) | YES | Value name |
| `value` | varchar(255) | YES | Value code |
| `risk_name` | varchar(255) | YES | Risk classification name |
| `risk_score` | numeric | YES | Score for this value |
| `risk_formula` | text | YES | Custom formula |
| `has_risk_score` | boolean | YES | Has explicit score |
| `start_interval` | double | YES | Interval range start |
| `end_interval` | double | YES | Interval range end |
| `risk_level_id` | bigint | YES | FK to risk_level |
| `risk_entity_category_id` | bigint | YES | FK to category |

---

## rules

**Purpose:** AML DSL rules (scenarios, assignments, segmentation)

| Column | Type | Null | Description |
|--------|------|------|-------------|
| `id` | bigint | NO | PK |
| `name` | text | YES | Rule name/identifier |
| `description` | text | YES | Rule description |
| `code` | text | YES | SpEL expression (DSL rule body) |
| `type` | integer | YES | 0=ASSIGNMENT, 3=TRANSACTION_MONITORING, 5=CLIENT_CATEGORY |
| `aml_entity_type` | varchar(255) | YES | Target entity: Customer, AmlTransaction, etc. |
| `is_enabled` | boolean | YES | Active flag |
| `is_expression_language` | boolean | YES | True = SpEL, False = legacy grammar |
| `score` | double | YES | Alert score when rule fires |
| `rule_priority` | integer | YES | Execution priority |
| `selection_code` | text | YES | Pre-filter expression |
| `window_code` | text | YES | Time window expression |
| `window_aml_entity_type` | varchar(255) | YES | Window entity type |
| `validation_start_date` | date | YES | Rule effective from |
| `validation_end_date` | date | YES | Rule effective until |
| `scoring_level_id` | bigint | YES | FK to scoring level |
| `created_by` | bigint | NO | FK to user |

**Rule type mapping:**
- `type=0` → ASSIGNMENT (threshold/variable calculation)
- `type=3` → TRANSACTION_MONITORING (alert generation)
- `type=5` → CLIENT_CATEGORY (customer segmentation)

---

## roles

**Purpose:** User roles and permissions

| Column | Type | Null | Description |
|--------|------|------|-------------|
| `id` | bigint | NO | PK |
| `name` | varchar(255) | NO | Role name (unique) |
| `type` | varchar(10) | NO | 'Default', 'Composite' |
| `application_type` | varchar(255) | YES | Module: 'KYC', 'AML', 'TFS' |
| `home_page` | varchar(255) | YES | Default landing page |
| `priorite` | integer | YES | Priority order |
| `data_admin` | boolean | YES | Data admin flag |
| `technical` | boolean | YES | Technical/system role |

**Related tables:** `users_in_roles`, `composite_roles`, `report_in_roles`

---

## workflow_config

**Purpose:** Activiti workflow configuration

| Column | Type | Null | Description |
|--------|------|------|-------------|
| `id` | bigint | NO | PK |
| `workflow_key` | varchar(255) | YES | BPMN process key |
| `workflow_name` | varchar(255) | YES | Display name |
| `wf_type` | integer | YES | Workflow type |
| `default_config` | boolean | YES | Is default configuration |
| `form_id` | bigint | YES | FK to associated form |
| `tenant` | varchar(255) | YES | Tenant identifier |
