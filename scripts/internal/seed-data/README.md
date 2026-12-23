# REIS Seed Data

Baseline configuration and test data for fresh REIS deployments. Data is stored in CSV/TSV files, loaded by a Python script.

## Quick Start

```bash
# Install dependency
pip install psycopg2-binary

# Load everything (config + test data)
./scripts/internal/seed-data/load-seed.sh

# Load only platform configuration (no test data)
./scripts/internal/seed-data/load-seed.sh --config-only

# Preview without executing
./scripts/internal/seed-data/load-seed.sh --dry-run
```

## Architecture

```
scripts/internal/seed-data/
├── data/                          # Data files (edit these)
│   ├── tier1/                     # Reference configuration
│   │   ├── org-structure.csv
│   │   ├── risk-levels.csv
│   │   ├── risk-entities.csv
│   │   ├── risk-values.csv
│   │   ├── lov.csv
│   │   ├── high-risk-countries.csv
│   │   ├── criticality-levels.csv
│   │   ├── recertification.csv
│   │   ├── reports.csv
│   │   └── roles.csv
│   └── tier2/                     # Test data
│       ├── test-users.csv
│       ├── test-customers.csv
│       ├── test-contracts.csv
│       ├── aml-rules.tsv          # TSV (SpEL expressions contain commas)
│       ├── thresholds.csv
│       ├── transactions.csv
│       └── sanctions.csv
│
├── load-seed.py                   # Python loader (reads CSVs, injects to DB)
├── load-seed.sh                   # Shell wrapper
├── reset-seed.sh                  # Reset and reload
└── README.md
```

**Key principle:** Data lives in CSV files. The loader script reads them. To update seed data, edit the CSV — never the loader script.

## What's Included

### Tier 1: Reference Configuration

Platform baseline that every REIS deployment needs. Teams customize per client after loading.

| File | Content | Rows |
|------|---------|------|
| `org-structure.csv` | 1 org unit + 1 agency (HQ) | 2 |
| `risk-levels.csv` | Low / Medium / High | 3 |
| `risk-entities.csv` | 7 KYC risk entity types | 7 |
| `risk-values.csv` | Country, profession, sector, product, channel scores | ~85 |
| `lov.csv` | Countries, titles, professions, legal forms, products, currencies | ~80 |
| `high-risk-countries.csv` | FATF grey/black list | 12 |
| `criticality-levels.csv` | 5-level alert severity | 5 |
| `recertification.csv` | Schedules per risk level | 3 |
| `reports.csv` | Standard report definitions | 5 |
| `roles.csv` | Delivery roles | 6 |

### Tier 2: Test Data

Synthetic data for smoke tests, integration testing, and demos. Never for production.

| File | Content | Rows |
|------|---------|------|
| `test-users.csv` | SA, FC, IE, PM test accounts | 4 |
| `test-customers.csv` | 15 individuals + 5 corporates | 20 |
| `test-contracts.csv` | Accounts per customer | 15 |
| `aml-rules.tsv` | 5 AML + 2 business + 3 segmentation rules | 10 |
| `thresholds.csv` | Detection thresholds per segment | 13 |
| `transactions.csv` | Scenario-triggering transactions | 22 |
| `sanctions.csv` | Synthetic sanctions/PEP entries | 10 |

## Customization

To add or modify seed data, edit the CSV files directly. Examples:

**Add a country to LOV:**
```csv
# Append to data/tier1/lov.csv
pays,Mauritanie,MR
```

**Add a risk value:**
```csv
# Append to data/tier1/risk-values.csv
citizenship,CountryRiskValue,Mauritania,MR,35.0
```

**Add an AML scenario:**
```tsv
# Append to data/tier2/aml-rules.tsv (tab-separated)
New Scenario	Description	3	TRANSACTION	60.0	aggregate(query('transaction')...
```

Then re-run `./scripts/internal/seed-data/load-seed.sh` — existing data is preserved (ON CONFLICT DO NOTHING).

## Transaction Patterns

Tier 2 transactions are designed to trigger specific scenarios:

| Pattern | Scenario | Customers |
|---------|----------|-----------|
| Large cash deposit (>500K) | SCN-001 | Omar Diallo, Ali Hassan, Moussa Konaté |
| Structuring (4x deposits ~140K in 7 days) | SCN-002 | Omar Diallo |
| Rapid fund movement (credit then debit) | SCN-003 | Ali Hassan |
| International transfer to high-risk country | SCN-004 | Nikolai Petrov, Yusuf Osman |

## Environment

```bash
export DATABASE_URL="postgresql://postgres:postgres@localhost:5432/kyc"
```

## File Formats

- **CSV** — Standard comma-separated, UTF-8, with header row
- **TSV** — Tab-separated for files containing SpEL expressions (which use commas)
- Empty fields are treated as NULL
- Boolean fields: `true` / `false`
