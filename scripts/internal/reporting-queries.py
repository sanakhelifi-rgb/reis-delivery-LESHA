#!/usr/bin/env python3
"""
REIS Reporting Queries — Run standard reporting queries against the database.

Usage:
  python3 scripts/internal/reporting-queries.py                  # Interactive menu
  python3 scripts/internal/reporting-queries.py --all             # Run all queries
  python3 scripts/internal/reporting-queries.py --query 1 3 5     # Run specific queries

Reads DATABASE_URL from .claude/settings.local.json or environment variable.
"""

import json
import os
import sys
import argparse

try:
    import psycopg2
    from psycopg2.extras import RealDictCursor
except ImportError:
    print("ERROR: psycopg2 not installed. Run: pip install psycopg2-binary")
    sys.exit(1)

# ── Query catalogue ──────────────────────────────────────────────────────

QUERIES = [
    {
        "id": 1,
        "name": "Alertes par indicateur",
        "description": "Nombre d'alertes par indicateur / Alert count per indicator",
        "sql": """
            SELECT r.name AS indicateur, count(*) AS value
            FROM aml_transaction_alert ata
            LEFT JOIN rules r ON r.id = ata.rule_id
            GROUP BY r.name
            ORDER BY value DESC
        """,
    },
    {
        "id": 2,
        "name": "Alertes par indicateur et statut",
        "description": "Nombre et pourcentage d'alertes par indicateur et par statut",
        "sql": """
            SELECT r.name AS indicateur,
                   CASE
                       WHEN ata.alert_status = 1 THEN 'NONE'
                       WHEN ata.alert_status = 2 THEN 'CONFIRMED'
                       WHEN ata.alert_status = 3 THEN 'IGNORED'
                       WHEN ata.alert_status = 4 THEN 'ONGOING'
                       ELSE NULL
                   END AS status,
                   count(*) AS value
            FROM aml_transaction_alert ata
            LEFT JOIN rules r ON r.id = ata.rule_id
            GROUP BY ata.alert_status, r.name
            ORDER BY value DESC
        """,
    },
    {
        "id": 3,
        "name": "Alertes par indicateur et segment AML",
        "description": "Nombre d'alertes par indicateur et par segment AML",
        "sql": """
            SELECT r.name AS indicateur, cc."name" AS segment, count(*) AS value
            FROM aml_transaction_alert ata
            LEFT JOIN customers_in_categories cic ON cic.customer_id = ata.customer_id
            LEFT JOIN customers_categories cc ON cc.id = cic.customer_id
            LEFT JOIN rules r ON r.id = ata.rule_id
            GROUP BY cc."name", r.name
            ORDER BY value DESC
        """,
    },
    {
        "id": 4,
        "name": "Alertes par indicateur et type d'entite",
        "description": "Nombre d'alertes par indicateur et par entity_type (PP/PM)",
        "sql": """
            SELECT r."name" AS indicateur, c.entity_type, count(*) AS value
            FROM aml_transaction_alert ata
            LEFT JOIN customers c ON c.id = ata.customer_id
            LEFT JOIN rules r ON r.id = ata.rule_id
            GROUP BY c.entity_type, r.name
            ORDER BY value DESC
        """,
    },
    {
        "id": 5,
        "name": "Delai moyen/min/max workflows AML",
        "description": "Delais moyen, min et max de traitement des workflows AML",
        "sql": """
            SELECT
                CONCAT(
                    EXTRACT(HOUR FROM (avg(end_time_ - start_time_)))::TEXT, 'h ',
                    EXTRACT(MINUTE FROM (avg(end_time_ - start_time_)))::TEXT, 'min'
                ) AS avg_time,
                CONCAT(
                    EXTRACT(HOUR FROM (min(end_time_ - start_time_)))::TEXT, 'h ',
                    EXTRACT(MINUTE FROM (min(end_time_ - start_time_)))::TEXT, 'min'
                ) AS min_time,
                CONCAT(
                    EXTRACT(HOUR FROM (max(end_time_ - start_time_)))::TEXT, 'h ',
                    EXTRACT(MINUTE FROM (max(end_time_ - start_time_)))::TEXT, 'min'
                ) AS max_time
            FROM act_hi_procinst ahp
            WHERE tenant_id_ = 'aml' AND end_time_ IS NOT NULL
        """,
    },
    {
        "id": 6,
        "name": "Top 2 indicateurs par agence",
        "description": "Les 2 indicateurs les plus recurrents par agence",
        "sql": """
            WITH ranked_results AS (
                SELECT
                    r."name" AS rule_name,
                    adb."name" AS agency_name,
                    COUNT(*) AS alert_count,
                    ROW_NUMBER() OVER (PARTITION BY adb."name" ORDER BY COUNT(*) DESC) AS row_num
                FROM aml_transaction_alert ata
                LEFT JOIN aml_dm_transaction adt ON adt.transaction_id = ata.transaction_id
                LEFT JOIN rules r ON r.id = ata.rule_id
                LEFT JOIN aml_dm_branch adb ON adb.id = adt.branch_id
                GROUP BY r."name", adb."name"
            )
            SELECT rule_name, agency_name, alert_count
            FROM ranked_results
            WHERE row_num <= 2
            ORDER BY agency_name, alert_count DESC
        """,
    },
]

# ── Database connection ──────────────────────────────────────────────────

def get_database_url():
    """Read DATABASE_URL from environment or settings.local.json."""
    url = os.environ.get("DATABASE_URL")
    if url:
        return url

    settings_path = os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        ".claude", "settings.local.json"
    )
    if os.path.exists(settings_path):
        with open(settings_path) as f:
            settings = json.load(f)
        url = settings.get("env", {}).get("DATABASE_URL")
        if url:
            return url

    print("ERROR: DATABASE_URL not found.")
    print("Set it in .claude/settings.local.json or as an environment variable.")
    sys.exit(1)


def run_query(conn, query):
    """Execute a query and return rows + column names."""
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute(query["sql"])
        rows = cur.fetchall()
        columns = [desc[0] for desc in cur.description] if cur.description else []
    return columns, rows


def print_table(columns, rows):
    """Print results as a formatted table."""
    if not rows:
        print("  (no results)")
        return

    # Calculate column widths
    widths = {col: len(col) for col in columns}
    for row in rows:
        for col in columns:
            val = str(row.get(col, ""))
            widths[col] = max(widths[col], len(val))

    # Header
    header = " | ".join(col.ljust(widths[col]) for col in columns)
    separator = "-+-".join("-" * widths[col] for col in columns)
    print(f"  {header}")
    print(f"  {separator}")

    # Rows
    for row in rows:
        line = " | ".join(str(row.get(col, "")).ljust(widths[col]) for col in columns)
        print(f"  {line}")

    print(f"\n  ({len(rows)} rows)")


# ── Main ─────────────────────────────────────────────────────────────────

def show_menu():
    """Display interactive menu."""
    print("\n╔══════════════════════════════════════════════╗")
    print("║       REIS Reporting Queries                 ║")
    print("╚══════════════════════════════════════════════╝\n")
    for q in QUERIES:
        print(f"  [{q['id']}] {q['name']}")
        print(f"      {q['description']}")
    print(f"\n  [a] Run all queries")
    print(f"  [q] Quit\n")


def main():
    parser = argparse.ArgumentParser(description="REIS Reporting Queries")
    parser.add_argument("--all", action="store_true", help="Run all queries")
    parser.add_argument("--query", nargs="+", type=int, help="Run specific query IDs")
    args = parser.parse_args()

    db_url = get_database_url()
    conn = psycopg2.connect(db_url)
    conn.set_session(readonly=True)

    try:
        if args.all:
            selected = QUERIES
        elif args.query:
            selected = [q for q in QUERIES if q["id"] in args.query]
            if not selected:
                print(f"ERROR: No matching queries for IDs: {args.query}")
                sys.exit(1)
        else:
            # Interactive mode
            show_menu()
            choice = input("Select query (number, 'a' for all, 'q' to quit): ").strip()
            if choice.lower() == "q":
                return
            elif choice.lower() == "a":
                selected = QUERIES
            else:
                try:
                    ids = [int(x.strip()) for x in choice.replace(",", " ").split()]
                    selected = [q for q in QUERIES if q["id"] in ids]
                except ValueError:
                    print("Invalid selection.")
                    return

        for q in selected:
            print(f"\n{'='*60}")
            print(f"  [{q['id']}] {q['name']}")
            print(f"  {q['description']}")
            print(f"{'='*60}\n")
            try:
                columns, rows = run_query(conn, q)
                print_table(columns, rows)
            except Exception as e:
                print(f"  ERROR: {e}")

    finally:
        conn.close()


if __name__ == "__main__":
    main()
