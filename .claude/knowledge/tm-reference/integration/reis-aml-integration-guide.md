# Reis AML -- Integration Guide

> Consolidated from: Reis AML Integration Mechanisms
> Source version: 1.0 (Feb 2024)

---

## 1. Integration Mechanisms

### 1.1 CSV File Import

1. The client generates two daily CSV files containing transaction data and associated accounts
2. Files are deposited in a shared location (local directory on Reis server or client SFTP server)
3. A Vneuron-managed process injects the data into the Reis AML database
4. Imported files are moved to an archive folder

### 1.2 Intermediate Tables Import

1. The client injects daily transaction data and associated accounts into intermediate tables in the Reis AML PostgreSQL database
2. A Vneuron-managed process transfers data from intermediate tables to the corresponding Reis AML tables

---

## 2. Data Schemas

> These schemas apply to both integration mechanisms (CSV and intermediate tables).

### 2.1 Contract/Account Data

**Intermediate table:** `aml_contract`
**CSV file naming:** `aml_contract_%yyyy%mm%dd.csv`
**CSV format:** Semicolon-separated (`;`)

| Field | Type | Required | Constraints | Description |
|-------|------|----------|-------------|-------------|
| `num_contract` | string | Yes | not null, unique | Account identifier |
| `customer_id` | string | Yes | not null | Customer identifier |
| `account_balance` | numeric | Yes | not null | Account balance |
| `opened_date` | string (YYYY-MM-DD) | Yes | not null | Account opening date |
| `due_date` | string (YYYY-MM-DD) | No | | Account closing date |
| `account_status` | string | No | | Account status |

### 2.2 Transaction Data

**Intermediate table:** `aml_transaction`
**CSV file naming:** `aml_transaction_%yyyy%mm%dd.csv`
**CSV format:** Semicolon-separated (`;`)

| Field | Type | Required | Constraints | Description |
|-------|------|----------|-------------|-------------|
| `transaction_id` | string | Yes | not null, unique | Unique transaction identifier |
| `amount_national_currency` | numeric | Yes | not null | Amount in local currency |
| `amount_original_currency` | numeric | No | | Amount in original currency |
| `currency` | string (ISO3) | No | | Transaction currency |
| `operation_nature` | string | Yes | not null | Nature: local, international, etc. |
| `transaction_type` | string | Yes | not null | Transaction type |
| `is_cash` | boolean | Yes | | Cash transaction flag |
| `operation_date` | string (YYYY-MM-DD) | Yes | not null | Transaction date |
| `customer_id` | string | Yes | not null | Customer identifier |
| `contract_id` | string | Yes | not null | Account identifier |
| `counterparty_id` | string | No | | Counterparty identifier (if client) |
| `counterparty_contract` | string | No | | Counterparty account identifier |
| `counterparty_name` | string | No | | Counterparty name |
| `counterparty_country` | string (ISO2) | No | | Counterparty country |

---

## 3. DSL Field Mapping

These fields map to the AML DSL engine as follows:

| CSV/Table Field | DSL Accessor |
|----------------|-------------|
| `amount_national_currency` | `transaction.amountNationalCurrency` |
| `amount_original_currency` | `transaction.amountOriginalCurrency` |
| `currency` | `transaction.currency` |
| `operation_nature` | `transaction.operationNature` |
| `transaction_type` | `transaction.transactionType` |
| `is_cash` | `transaction.is_cash` |
| `operation_date` | `transaction.operationDate` |
| `counterparty_country` | `transaction.counterpartyCountry` |
| `num_contract` | `contract.numContract` |
| `account_balance` | `contract.contractBalance` |
| `opened_date` | `contract.openedDate` |
| `account_status` | `contract.accountStatus` |
