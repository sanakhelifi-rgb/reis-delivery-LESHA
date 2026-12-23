#!/usr/bin/env python3
"""
REIS Seed Data Loader
=====================
Thin wrapper around config-loader.py that loads seed data CSVs.

Usage:
  python3 scripts/internal/seed-data/load-seed.py                    # Load tier1 + tier2
  python3 scripts/internal/seed-data/load-seed.py --config-only      # Load tier1 only
  python3 scripts/internal/seed-data/load-seed.py --test-only        # Load tier2 only
  python3 scripts/internal/seed-data/load-seed.py --dry-run          # Show without executing
"""

import sys
from pathlib import Path

# Add scripts/ to path so we can import config-loader
sys.path.insert(0, str(Path(__file__).parent.parent))
from importlib import import_module
loader = import_module("config-loader")

SEED_DIR = Path(__file__).parent / "data"

TIER1_FILES = [
    ("org-structure",      "tier1/org-structure.csv"),
    ("risk-levels",        "tier1/risk-levels.csv"),
    ("risk-entities",      "tier1/risk-entities.csv"),
    ("risk-values",        "tier1/risk-values.csv"),
    ("lov",                "tier1/lov.csv"),
    ("high-risk-countries","tier1/high-risk-countries.csv"),
    ("criticality-levels", "tier1/criticality-levels.csv"),
    ("recertification",    "tier1/recertification.csv"),
    ("reports",            "tier1/reports.csv"),
    ("roles",              "tier1/roles.csv"),
    ("workflow-config",    "tier1/workflow-config.csv"),
]

TIER2_FILES = [
    ("users",              "tier2/test-users.csv"),
    ("customers",          "tier2/test-customers.csv"),
    ("contracts",          "tier2/test-contracts.csv"),
    ("rules",              "tier2/aml-rules.tsv"),
    ("thresholds",         "tier2/thresholds.csv"),
    ("transactions",       "tier2/transactions.csv"),
    ("sanctions",          "tier2/sanctions.csv"),
]


def load_tier(tier_name, file_list, dry_run=False):
    """Load a tier of seed data files."""
    print(f"Loading {tier_name}...")
    for config_type, rel_path in file_list:
        filepath = SEED_DIR / rel_path
        result = loader.inject_config(config_type, filepath, dry_run=dry_run)
        if result["success"]:
            print(f"  {rel_path}: {result['inserted']} inserted, {result['skipped']} skipped")
        else:
            print(f"  {rel_path}: ERROR - {result.get('error', 'unknown')}")
    print()


def main():
    args = sys.argv[1:]
    dry_run = "--dry-run" in args
    config_only = "--config-only" in args
    test_only = "--test-only" in args

    print("=" * 50)
    print("  REIS Seed Data Loader")
    print("=" * 50)
    print(f"  Database: {loader.DB_URL}")
    if dry_run:
        print("  Mode: DRY RUN (no changes)")
    print()

    if not test_only:
        load_tier("Tier 1: Reference Configuration", TIER1_FILES, dry_run)

    if not config_only:
        load_tier("Tier 2: Test Data", TIER2_FILES, dry_run)

    print("=" * 50)
    if dry_run:
        print("  Dry run complete (no changes made)")
    else:
        print("  Seed data loaded successfully")
    print("=" * 50)


if __name__ == "__main__":
    main()
