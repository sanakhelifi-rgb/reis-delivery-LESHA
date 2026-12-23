# REIS KYC Back Mode API Reference

> Source: Postman workspace "REIS KYC Integration Kit"
> Collection: "REIS KYC Back Mode Integration"
> Last synced: 2026-03-31
>
> Postman workspace ID: `09fee24a-83f7-47cd-808e-df8b38993fda`
> Collection file: `reis-kyc-api-collection.postman.json` (in this directory)
> DEV environment file: `reis-kyc-dev-environment.postman.json` (in this directory)

## Overview

The REIS KYC Back Mode API allows a core banking system to manage its own onboarding UI
while calling REIS for screening, risk calculation, and workflow decisions.

### Integration Flow

```
Authenticate -> Screen (PP/PM) -> Poll Decisions -> Upsert Connexions -> Onboard -> Get Risk -> Get Status
```

### Entity Types

- **PP** (Personne Physique) = Individual customer
- **PM** (Personne Morale) = Corporate / Legal entity

## Environments

| Environment | Base URL | Usage |
|-------------|----------|-------|
| DEV (localhost) | `http://localhost:8080/kyc-web-restful` | Local development |
| STAGING | Project-specific | Pre-production testing |
| PROD | Project-specific | Production |

### Required Environment Variables

| Variable | Description | Example |
|----------|-------------|---------|
| `base_url` | REIS backend URL | `http://localhost:8080/kyc-web-restful` |
| `username` | REIS admin username | `admin` |
| `password` | REIS admin password | |
| `tenant` | Tenant identifier | `default` |
| `system_id` | Customer ID in your system | `CUST-001` |
| `system_name` | Your system name | `core-banking` |
| `form_id_pp` | REIS form ID for individuals | Get from REIS admin |
| `form_id_pm` | REIS form ID for corporates | Get from REIS admin |

## API Endpoints

### 0. Authentication

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/xauth/authenticate` | Get auth token (JWT) |
| GET | `/xauth/refreshtoken` | Refresh expiring token |
| POST | `/xauth/logout` | Invalidate token |

**Auth header for all subsequent calls:** `Authorization: Bearer {{auth_token}}`
**Tenant header:** `x-auth-tenant: {{tenant}}`

### 1. Screening (Name Search)

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/search/v1/searchPersonCustomer` | Screen individual (PP) against sanctions/PEP |
| POST | `/search/v1/searchEntityCustomer` | Screen corporate (PM) against sanctions/PEP |
| GET | `/search/v1/getSearchDecisions/{{search_query_id}}` | Poll for screening decisions (async) |
| GET | `/search/v2/getsearchresult/{{search_query_id}}` | Get detailed search results |
| POST | `/search/v1/confirmSearchResults` | Clear a match (false positive) |
| POST | `/search/v1/disconfirmSearchResults` | Confirm a match (true positive) |

### 2. Customer Connections

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/customers/v1/upsert-connexions-customer` | Create/update customer connections (relations) |

### 3. Onboarding (KYC Submission)

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/onboarding/v1/onboardCustomer` | Submit individual or corporate onboarding |
| POST | `/onboarding/v2/searchOnboardCustomer` | Combined screen + onboard (shortcut) |

### 4. Risk & Decision

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/risk-calculation/risk-calculation-result/{{risk_calculation_id}}` | Get risk calculation result |
| GET | `/customers/v1/getstatuscustomer/{{system_id}}/{{system_name}}` | Get customer status by external ID |
| POST | `/customers/updatecustomerdecision` | Update customer decision |

### 5. Customer Lookup

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/customers/query` | Query existing customers |
| GET | `/customers/v1/getstatus/{{reis_customer_id}}` | Get status by REIS internal ID |
| GET | `/customers/v2/getentitytype/{{reis_customer_id}}` | Get entity type (PP/PM) |

### 7. Webhooks (Async Notifications)

REIS sends webhook callbacks to your system for async events:

| Webhook | Trigger | Payload |
|---------|---------|---------|
| Screening webhook | Screening decisions ready | Search query ID, decisions |
| Customer status webhook | Customer status changed | Customer ID, new status, risk info |

Configure webhook URLs in REIS admin settings.

## End-to-End Test Flow

The collection includes an E2E folder (folder "8") designed for Postman Collection Runner.
Variables chain automatically between requests:

1. **E2E-1. Authenticate** -> saves `auth_token`
2. **E2E-2. Screen Individual** -> saves `search_query_id`
3. **E2E-3. Poll Search Decisions** -> waits for decisions
4. **E2E-4. Confirm Search Results** -> clears matches
5. **E2E-5. Upsert Connexions** -> creates customer connections
6. **E2E-6. Onboard Customer** -> saves `risk_calculation_id`
7. **E2E-7. Get Risk Result** -> retrieves risk score
8. **E2E-8. Get Customer Status** -> final status check

## Negative Test Scenarios

The collection includes error scenarios (folder "6") for integration testing:
- Auth with invalid credentials (expect 401)
- Request with expired token (expect 401)
- Screen with missing required fields (expect 400)
- Onboard with invalid form ID (expect 400/404)
- Get status for non-existent customer (expect 404)

## Using in Delivery Projects

### Import into a new project
```bash
# The collection JSON is in the knowledge base:
# .claude/knowledge/kyc-reference/integration/reis-kyc-api-collection.postman.json
# Import it into Postman via File > Import
```

### Live access via MCP
When the Postman MCP server is configured with `POSTMAN_API_KEY`, Claude Code
can query the collection directly for endpoint details during integration tasks.

### Postman Workspace
- Workspace: "REIS KYC Integration Kit"
- Access: via Postman app or https://go.postman.co
