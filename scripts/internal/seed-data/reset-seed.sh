#!/bin/bash
# ============================================================
# REIS Seed Data Reset
# ============================================================
# Clears seed data tables and reloads from CSV files.
# WARNING: This deletes data from the affected tables.
#
# Usage:
#   ./scripts/internal/seed-data/reset-seed.sh
# ============================================================

set -e

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
DB_URL="${DATABASE_URL:-postgresql://postgres:postgres@localhost:5432/kyc}"

echo "=============================================="
echo "  REIS Seed Data Reset"
echo "=============================================="
echo "  Database: $DB_URL"
echo ""
echo "  WARNING: This will delete seed test data."
read -p "  Continue? (y/n): " CONFIRM

if [[ ! "$CONFIRM" =~ ^[Yy] ]]; then
  echo "  Aborted."
  exit 0
fi

echo ""
echo "Clearing seed test data (tier2)..."

psql "$DB_URL" -q <<'SQL'
-- Tier 2: test data (clear in FK dependency order)
DELETE FROM aml_dm_transaction WHERE transaction_id LIKE 'TXN-%';
DELETE FROM aml_dm_contract WHERE num_contract LIKE 'CTR-%';
DELETE FROM customers WHERE eai_id LIKE 'TEST-%';
DELETE FROM threshold_entity_value WHERE threshold_entity_name IN ('seg_1','seg_4','seg_5');
DELETE FROM threshold_entity WHERE name IN ('seg_1','seg_4','seg_5');
DELETE FROM rules WHERE name IN (
  'Large Cash Deposit','Structured Cash Deposits','Rapid Fund Movement',
  'International Transfer High Risk','Amount Exceeds Profile',
  'PEP Customer Rule','High Risk Workflow',
  'Retail Individual','Corporate Customer','High Risk Segment'
);
DELETE FROM users WHERE matriculate IN ('SA-001','FC-001','IE-001','PM-001');
-- Sanctions: delete names first (FK), then persons
DELETE FROM name WHERE person_id IN (
  SELECT reis_id FROM person WHERE sanction_list_type IS NOT NULL
  AND created_on > NOW() - INTERVAL '7 days'
);
DELETE FROM person WHERE sanction_list_type IS NOT NULL
  AND created_on > NOW() - INTERVAL '7 days';
SQL

echo "  Tier 2 cleared."
echo ""

echo "Reloading seed data..."
python3 "$SCRIPT_DIR/load-seed.py"
