# Reis TFS -- Integration Guide

> Consolidated from: Reis TFS Integration Mechanisms + Reis TFS API
> Source version: 1.0 (Feb 2024)

---

## 1. Integration Modes

### 1.1 Reis TFS API (Real-Time)

Reis TFS exposes a REST API that allows a third-party application to transmit transaction data in real time. Reis TFS screens the transaction parties against embedded watchlists, executes the corresponding TFS indicators, and returns a status (`CLEAN` or `HOLD`).

When a user makes a decision on a `HOLD` transaction in Reis TFS, a webhook notifies the client system of the final status (`BLOCKED` or `CLEAN`).

### 1.2 Standalone (Disconnected)

Transaction data is entered manually via a form in the Reis TFS application.

**Integration effort:** None.

### 1.3 Reis TFS Agent (File-Based)

Applicable when communication between the client system and the interbank operations system uses file exchange. TFS Agent supports **SWIFT** and **SICA** file formats.

**Processing steps:**

1. **File reading:** TFS Agent monitors the Watch Path folder for SWIFT/SICA files deposited by the client system
2. **Structure validation:** If valid, the transaction is created in Reis TFS. If invalid, the file is moved to the `INVALID` folder
3. **Rule execution:** Reis TFS automatically screens transaction data against embedded lists and executes TFS indicators
4. **Status assignment:** `CLEAN` or `HOLD` status is assigned
5. **Decision-making (HOLD):** User is notified to analyze the transaction and assign final status (`BLOCKED` or `CLEAN`)
6. **File classification:**
   - `CLEAN` transactions -> `CLEAN` folder
   - `BLOCKED` transactions -> `BLOCK` folder
   - `HOLD` transactions -> `HOLD` folder
7. **File release:** Files with final `CLEAN` status are available in the `CLEAN` directory for the client system

---

## 2. TFS API Reference

### 2.1 Variables

| Variable | Description |
|----------|-------------|
| `{tenant_name}` | Default: `public`. For multi-tenancy deployments, use the tenant identifier |
| `{access_token}` | `Bearer` + space + token from authenticate endpoint |
| `{username}` | Reis access username |
| `{password}` | Reis access password |
| `{base_url}` | TFS API URL |

### 2.2 Endpoints

#### 2.2.1 Authenticate

| | |
|---|---|
| **URL** | `{base_url}/xauth/authenticate/` |
| **Method** | POST |
| **Headers** | `content-type: application/json`, `x-auth-tenant: {tenant_name}` |

**Request:**
```json
{
  "user_name": "user",
  "password": "password"
}
```

#### 2.2.2 Scan Transaction

Real-time filtering of transactions against sanction lists.

| | |
|---|---|
| **URL** | `{base_url}/tfs/v1/scan` |
| **Method** | POST |
| **Headers** | `x-auth-tenant: {tenant_name}`, `content-type: application/json`, `Authorization: {access_token}` |

**Key parameters (44 total):**

| Parameter | Description |
|-----------|-------------|
| `code` | Transaction code |
| `reference` | Transaction reference |
| `narrativetext` | Transaction description/reason |
| `amount.balance` | Transaction amount (number) |
| `amount.currencyIso` | Currency ISO3 code |
| `senderFirstName` | Sender first name |
| `senderLastName` | Sender last name |
| `senderBirthDate` | Sender birth date |
| `senderCountryIso` | Sender country ISO2 |
| `senderAddress` | Sender address |
| `senderBankName` | Sender bank name |
| `senderBankCountryIso` | Sender bank country |
| `senderBankSwift` | Sender bank SWIFT code |
| `senderAccountNo` | Sender account number |
| `receiverFirstName` | Receiver first name |
| `receiverLastName` | Receiver last name |
| `receiverBirthDate` | Receiver birth date |
| `receiverCountryIso` | Receiver country ISO2 |
| `receiverAddress` | Receiver address |
| `receiverBankName` | Receiver bank name |
| `receiverBankCountryIso` | Receiver bank country |
| `receiverBankSwift` | Receiver bank SWIFT code |
| `receiverAccountNo` | Receiver account number |

**Response:**
```json
{
  "id": 3,
  "status": "HOLD",
  "description": "Sender or Receiver Sanctioned",
  "queryId": 3,
  "reference": "1233"
}
```

| Field | Description |
|-------|-------------|
| `id` | Transaction ID |
| `status` | `CLEAN` or `HOLD` |
| `description` | TFS indicator name that triggered |
| `queryId` | Query ID |
| `reference` | Query reference |

---

## 3. Decision-Making

- **Status = `CLEAN`:** Transaction is automatically authorized
- **Status = `HOLD`:** Third-party application must block the transaction
  - The compliance team is notified by email
  - They access TFS to decide: `BLOCK` or authorize (`CLEAN`)
  - Once decided, Reis TFS invokes the scan webhook with the final status

---

## 4. TFS Webhooks

### 4.1 Scan Webhook (Filtering Decision)

Triggered when a decision is made on a `HOLD` transaction. Notifies the third-party application of the final status.

| | |
|---|---|
| **URL** | `/scanWebhook` (implemented by third-party) |
| **Method** | POST |
| **Headers** | `content-type: application/json` |

**Payload:**
```json
{
  "_hash": "TFS_-1637794357",
  "scanId": 18,
  "receiver": "217534",
  "systemName": "SYSTEM",
  "decision": "CLEAN",
  "sender": "217489",
  "transactionCode": "1233",
  "status": "HOLD"
}
```

| Attribute | Type | Description |
|-----------|------|-------------|
| `receiver` | string | Beneficiary's KYC identifier |
| `systemName` | string | System name |
| `decision` | string | Final decision: `CLEAN` or `BLOCK` |
| `sender` | string | Sender's KYC identifier |
| `scanId` | int | Scan request identifier |
| `transactionCode` | string | Transaction reference |
| `status` | string | Initial transaction status |
