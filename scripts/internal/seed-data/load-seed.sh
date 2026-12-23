#!/bin/bash
# ============================================================
# REIS Seed Data Loader (shell wrapper)
# ============================================================
# Delegates to load-seed.py which reads CSV data files.
#
# Usage:
#   ./scripts/internal/seed-data/load-seed.sh              # Load tier1 + tier2
#   ./scripts/internal/seed-data/load-seed.sh --config-only # Load tier1 only
#   ./scripts/internal/seed-data/load-seed.sh --test-only   # Load tier2 only
#   ./scripts/internal/seed-data/load-seed.sh --dry-run     # Show SQL without executing
# ============================================================

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
python3 "$SCRIPT_DIR/load-seed.py" "$@"
