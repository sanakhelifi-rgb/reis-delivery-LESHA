#!/usr/bin/env python3
"""
Undo a /config:risk injection — the inverse of
.claude/plugins/reis-config/scripts/inject-risk.py.

WHAT IT IS FOR
  Replaying a config run (a demo, a training session, a botched first attempt).
  `risk_value` has NO unique constraint, so re-running inject-risk.py INSERTS a
  second copy of every graded value rather than matching it. To replay, the risk
  tables must first go back to empty. That is what this does.

WHAT IT DOES NOT DO
  It is a WHOLESALE DELETE of the risk model, not a diff-and-revert. So it is
  only correct when the install held NO risk configuration before the run being
  undone. That is enforced, not assumed: the live row counts must match the CSVs
  exactly, which can only be true if the tables started empty.

  It is therefore NOT a way to retire a factor from a populated install. Retiring
  is disable -> recalculate -> purge -> remove the matrix rows, in that order, and
  deleting a referenced factor instead has blanked ~90 customer cards on this
  delivery. Do not reach for this script for that.

USAGE
  python scripts/run/rollback-risk.py --csv-dir modules/kyc/generated/<CLIENT>/csv --dry-run
  python scripts/run/rollback-risk.py --csv-dir modules/kyc/generated/<CLIENT>/csv

  --csv-dir DIR    the CSVs that were injected; their row counts are the guard
  --expect-db NAME database that must be connected (default: db_demo)
  --dry-run        report what would be deleted, change nothing
  --force          proceed even if the guards disagree. Read the abort message
                   first — it usually means someone else wrote to these tables.

Environment: DATABASE_URL
"""

import argparse
import csv
import os
import sys
from pathlib import Path

try:
    import psycopg2
except ImportError:
    sys.exit("ERROR: psycopg2 not installed. Run: pip install psycopg2-binary")

# Child-to-parent order: audit siblings and dependents before the rows they
# reference, so no FK is violated mid-transaction.
DELETE_ORDER = [
    "risk_value_condition_aud",
    "risk_value_condition",
    "risk_value_calculation_result",
    "risk_value_aud",
    "risk_value",
    "risk_entity_category_aud",
    "risk_entity_category",
    "risk_entity_aud",
    "risk_entity",
    "risk_calculation_result",
    "customer_propagated_risk",
    "risk_override_request_aud",
    "risk_override_request",
    "recertification_frequency_risk_levels_aud",
    "recertification_frequency_risk_levels",
    "risk_level",
]

# CSV -> table it populates. Row counts here are the guard.
GUARDED = {
    "risk_level": "01-risk-levels.csv",
    "risk_entity": "02-risk-entities.csv",
    "risk_value": "03-risk-values.csv",
}

# Sequences reset so a replay produces the same ids as the run being undone.
SEQUENCES = ["risk_level", "risk_entity", "risk_value"]


def csv_rows(path):
    with open(path, encoding="utf-8-sig", newline="") as fh:
        return sum(1 for _ in csv.DictReader(fh))


def main():
    ap = argparse.ArgumentParser(add_help=True)
    ap.add_argument("--csv-dir", required=True,
                    help="directory holding the injected 01/02/03 risk CSVs")
    ap.add_argument("--expect-db", default="db_demo",
                    help="database that must be connected (default: db_demo)")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()

    csv_dir = Path(args.csv_dir)
    expected = {}
    for table, fname in GUARDED.items():
        p = csv_dir / fname
        if not p.exists():
            sys.exit(f"ERROR: {p} not found. --csv-dir must point at the CSVs that "
                     f"were injected, so their row counts can guard the delete.")
        expected[table] = csv_rows(p)

    url = os.environ.get("DATABASE_URL")
    if not url:
        sys.exit("ERROR: DATABASE_URL not set.")

    conn = psycopg2.connect(url, connect_timeout=10)
    conn.autocommit = False
    cur = conn.cursor()

    cur.execute("SELECT current_database()")
    dbname = cur.fetchone()[0]
    print(f"Rollback target: {dbname}   mode: {'DRY RUN' if args.dry_run else 'DELETE'}")
    print(f"Guard CSVs     : {csv_dir}")
    print(f"Expecting      : " + ", ".join(f"{t}={n}" for t, n in expected.items()) + "\n")

    if dbname != args.expect_db and not args.force:
        sys.exit(f"ABORT: connected to '{dbname}', expected '{args.expect_db}'.\n"
                 f"Pass --expect-db {dbname} if that is genuinely the target.")

    counts = {}
    for t in DELETE_ORDER:
        cur.execute(f"SELECT count(*) FROM {t}")
        counts[t] = cur.fetchone()[0]

    live = {t: counts[t] for t in expected}

    # Already rolled back (or never injected). This is a no-op, not a guard
    # failure — reporting it as an abort makes a harmless double-run look broken.
    if not any(counts.values()):
        print("Nothing to delete — the risk tables are already empty.")
        print("Either this rollback has already run, or risk was never injected here.")
        conn.rollback()
        return

    if live != expected and not args.force:
        print("ABORT: live row counts do not match the CSVs.")
        for t, want in expected.items():
            mark = "ok" if live[t] == want else "<-- differs"
            print(f"  {t:<14} live={live[t]:<7} csv={want:<7} {mark}")
        print("\nThis script only handles an install that held NO risk model before the\n"
              "run being undone. A mismatch means either something else wrote to these\n"
              "tables, or the install already had risk configured — in which case a\n"
              "wholesale delete would destroy configuration this run did not create.\n"
              "Investigate before using --force.")
        conn.rollback()
        sys.exit(1)

    to_delete = {t: n for t, n in counts.items() if n}
    if not to_delete:
        print("Nothing to delete — the risk tables are already empty.")
        conn.rollback()
        return

    for t, n in to_delete.items():
        print(f"  {t:<44} {n:>7} rows -> 0")

    if args.dry_run:
        print("\nDRY RUN — nothing deleted.")
        conn.rollback()
        return

    for t in DELETE_ORDER:
        cur.execute(f"DELETE FROM {t}")
    for t in SEQUENCES:
        cur.execute(
            "SELECT setval(pg_get_serial_sequence(%s, 'id'), 1, false) "
            "WHERE pg_get_serial_sequence(%s, 'id') IS NOT NULL", (t, t))

    conn.commit()

    print("\nDeleted. Verifying...")
    ok = True
    for t in GUARDED:
        cur.execute(f"SELECT count(*) FROM {t}")
        got = cur.fetchone()[0]
        if got:
            ok = False
        print(f"  {t:<16} {got:>5}  {'OK' if got == 0 else 'MISMATCH — expected 0'}")
    conn.close()
    print("\nRisk model removed. /config:risk can now be replayed cleanly."
          if ok else "\nWARNING: rows remain. Investigate before replaying.")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
