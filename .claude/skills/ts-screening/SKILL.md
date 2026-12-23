---
name: ts-screening
description: >
  Transaction screening (sanctions & PEP) configuration for the Vneuron REIS platform.
  Use when configuring TFS transaction rules, search rules, list sources, matching algorithms,
  or screening alert workflows. NOT for AML DSL rules or KYC business rules.
argument-hint: "[config-type] e.g., transaction-rules, search-rules, list-sources, matching"
---

# Skill: Transaction Screening (TFS) Configuration

> **IMPORTANT: TFS rules use Java/Spring expression syntax, NOT AML SpEL DSL or KYC French syntax.**
>
> | Module | Rule Syntax | Skill |
> |--------|------------|-------|
> | **TFS** | Java/Spring expressions (`entity?.attr==value`, `&&`, `\|\|`) | **This skill** |
> | **AML/TM** | SpEL DSL (`aggregate()`, `query()`, operators) | `dsl-rules` skill |
> | **KYC** | French natural language (`si/alors/sinon`) | `kyc-reference/business-rules/kyc-business-rules.md` |

## Context

You are helping configure transaction screening (TFS) for the Vneuron REIS platform.
TFS filters financial transactions in real-time against sanctions/PEP lists and regulatory criteria.
Rules are managed through the REIS TFS web interface.

## When This Skill Applies

- Creating or modifying TFS transaction rules
- Creating or modifying TFS search rules
- Configuring sanctions/PEP list sources
- Configuring real-time vs batch screening
- Tuning fuzzy matching parameters
- Setting up custom scan variables

## TFS Transaction Rules

Transaction rules analyze transactions for potential money laundering or terrorist financing.
Two types exist:

### 1. Generic Transaction Rules

Evaluate standard transaction payload fields using three segments: **Beneficiary**, **Ordering Customer**, and **Transaction Conditions**.

```
beneficiaryCustomer?.isPEP==true && amount>=10000000 && currency=='USD'
```

#### Available Attributes

**Beneficiary/Ordering Customer:**

| Attribute Pattern | Description | Example |
|-------------------|-------------|---------|
| `{type}Customer?.isPEP==true\|false` | Customer is a PEP | `beneficiaryCustomer?.isPEP==true` |
| `{type}Customer?.isSanctioned==true\|false` | Customer is sanctioned | `orderingCustomer?.isSanctioned==true` |
| `{type}Customer?.maxPEPScore>=value` | Max PEP match score | `beneficiaryCustomer?.maxPEPScore>=0.80` |
| `{type}Customer?.maxSanctionedScore>=value` | Max sanctions match score | `beneficiaryCustomer?.maxSanctionedScore>=0.75` |
| `{type}Customer?.customer?.nationality?.name?.matches('...')` | Nationality check | `orderingCustomer?.customer?.nationality?.name?.matches('AF\|BY\|CD')!=true` |
| `{type}Customer?.customer?.bank?.country?.name?.matches('...')` | Bank country check | `beneficiaryCustomer?.customer?.bank?.country?.name?.matches('AO\|AS\|BB')==true` |
| `{type}Customer?.customer?.address?.countryCode?.name?.matches('...')` | Address country check | `orderingCustomer?.customer?.address?.countryCode?.name?.matches('TG\|TJ')==true` |

Where `{type}` is `beneficiary` or `ordering`.

**Transaction:**

| Attribute | Description | Example |
|-----------|-------------|---------|
| `amount>=threshold` | Transaction amount check | `amount>=10000000` |
| `currency=='CODE'` | Currency check (ISO 4217) | `currency=='USD'` |

#### Operators

- `&&` — Logical AND (combine conditions within or across segments)
- `||` — Logical OR
- `==`, `!=` — Equality / inequality
- `>=`, `<=`, `>`, `<` — Comparison
- `?.` — Safe navigation (prevents null pointer errors)
- `.matches('regex')` — Regex pattern matching for country lists

### 2. Custom Variable Transaction Rules

Evaluate user-defined fields in the transaction payload using `#variable_name?.function` syntax:

```
#shipping_company?.maxSLScore >= 80
#investor_name?.isSanctionned
#city_name?.hasRiskedCountry
#supplier_location?.matchedListNames.contains('EUNCJ-TAX')
```

#### Custom Variable Functions

| Function | Returns | Description |
|----------|---------|-------------|
| `maxSLScore` | Number | Max sanctions list match score (0 if no match) |
| `maxPEPScore` | Number | Max PEP match score (0 if no match) |
| `isSanctionned` | Boolean | True if matched with at least one sanctioned entity |
| `isPEP` | Boolean | True if matched with at least one PEP entry |
| `hasRiskedCountry` | Boolean | True if variable value corresponds to a high-risk country |
| `matchedListNames` | List | Names of sanctions lists where match was detected |
| `matchedSubListNames` | List | Names of sublists where match was detected |

Custom scan variables are configured separately in the TFS Configuration UI.

## TFS Search Rules

Search rules evaluate screening results of transaction counterparties after screening is performed.

### Components

- **Conditions**: criteria applied to counterparty data (list names, attributes, statuses)
- **Logical operators**: `&&` (AND), `||` (OR)
- **Functions**: `contains()`, `isHighRiskCountry()`, comparisons (`==`, `!=`)

### Search Rule Examples

**List/Sub-list matching:**
```
matchedListNames.contains('LexisNexis') || matchedSubListNames.contains('Warcrime')
```

**Attribute verification:**
```
isHighRiskCountry(customer?.nationality)
```

**Status check:**
```
(isPEP == true) or (isSanctioned != null)
```

## List Source Configuration

```yaml
list_sources:
  - name: "OFAC SDN"
    type: "sanctions"
    source_url: "${ofac_feed_url}"
    update_frequency: "daily"
    format: "XML"
    enabled: true
```

## Matching Configuration

```yaml
matching:
  algorithm: "jaro_winkler"      # jaro_winkler | levenshtein | exact
  threshold: 85                   # Minimum match score (0-100)
  phonetic_matching: true         # Enable soundex/metaphone
  transliteration: true           # Handle Arabic/Cyrillic names
  name_permutation: true          # Try different name orderings
```

## Rule Management in REIS TFS UI

Transaction rules and search rules are managed via the REIS TFS web interface:
- **Transaction rules**: Side menu > TFS Configuration > List of transaction rules TFS
- **Search rules**: Side menu > TFS Configuration > List of search rules TFS
- **Custom scan variables**: Side menu > TFS Configuration > Custom scan variables

Rules can be associated with **actions** that determine what happens when a rule triggers
(e.g., block transaction, place on hold, generate alert).

## Validation Checklist

1. Rule syntax is valid (test in TFS UI before deploying)
2. All required sanctions lists are configured and enabled
3. Matching threshold balances false positives vs missed matches
4. Real-time vs batch screening scope is correctly defined
5. Alert workflow is linked and functional
6. List update schedule meets regulatory requirements
7. Fuzzy matching handles client's character sets (Latin, Arabic, Cyrillic, etc.)
8. Custom scan variables are properly defined in payload schema
9. Country lists in `.matches()` patterns are up to date
10. Transaction rules and search rules cover both beneficiary and ordering customer
