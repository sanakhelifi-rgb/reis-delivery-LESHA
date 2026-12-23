#!/usr/bin/env python3
"""
stock_check.py — REIS reis_db data-quality checker
Usage: python stock_check.py [DATABASE_URL] [OUTPUT_FILE]
Defaults to: postgresql://postgres:postgres@localhost:5432/reis_db
Output: stock_check_results.xlsx
"""

import sys
import os
import psycopg2
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from datetime import datetime

# Force UTF-8 output on Windows
if sys.platform == "win32":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

DATABASE_URL = (
    sys.argv[1] if len(sys.argv) > 1
    else os.environ.get("DATABASE_URL", "postgresql://postgres:postgres@localhost:5432/reis_db")
)

OUTPUT_FILE = (
    sys.argv[2] if len(sys.argv) > 2
    else os.path.join(os.path.dirname(__file__), "..", "stock_check_results_updated.xlsx")
)

# Postgres schema to set as the connection's search_path. Every SQL query in
# this tool uses unqualified table names (`customers`, `eai_outbound_id`, …),
# so the role's `search_path` is what makes them resolve. Default `public`;
# overridden by `--db-schema` on the CLI or by `project.yaml:db:schema` via
# the engine's auto-injection (see core/runner.py).
DB_SCHEMA = (
    sys.argv[3] if len(sys.argv) > 3
    else os.environ.get("DB_SCHEMA", "public")
)

SEP = "=" * 70
PASS = "OK"
FAIL = "FAIL"
NA = "N/A"

# ── Uniqueness criteria applicability ─────────────────────────────────────────
# Some projects legitimately hold non-unique identifiers (e.g. TIN/NID shared
# across family members). Declaring a field non-unique downgrades the matching
# duplicate check (3a/3b/3c) to N/A: the SQL still runs and the duplicate count
# stays visible as information, but the check is excluded from the score.
# Canonical tokens: nid_tin → check 3a, fiscal_no → 3b, trade_no → 3c.
_UNIQUENESS_TOKEN_BY_CHECK = {"3a": "nid_tin", "3b": "fiscal_no", "3c": "trade_no"}
_UNIQUENESS_ALIASES = {
    "nid_tin": "nid_tin", "nid": "nid_tin", "tin": "nid_tin",
    "tin/nid": "nid_tin", "nid/tin": "nid_tin",
    "fiscal_no": "fiscal_no", "trade_no": "trade_no",
}
# Values accepted in expected-values.yaml (stock-check: {3a: N/A}) to declare
# a uniqueness check non-applicable for the project.
_NA_DECLARATIONS = {"N/A", "NA", "NON APPLICABLE", "NOT APPLICABLE"}


def _parse_non_unique(raw) -> set:
    """Parse a comma-separated declaration ('tin/nid, fiscal_no') into
    canonical tokens. Unknown tokens are reported and ignored."""
    tokens = set()
    for part in str(raw or "").replace(";", ",").split(","):
        part = part.strip().lower()
        if not part:
            continue
        canon = _UNIQUENESS_ALIASES.get(part)
        if canon:
            tokens.add(canon)
        else:
            print(f"  ⚠  non-unique-fields: unknown token {part!r} ignored "
                  f"(expected: nid_tin, fiscal_no, trade_no)")
    return tokens


NON_UNIQUE_FIELDS = _parse_non_unique(os.environ.get("STOCK_CHECK_NON_UNIQUE", ""))


def _uniqueness_status(check_id: str, rows) -> tuple:
    """Status + note for a uniqueness check, honouring NON_UNIQUE_FIELDS."""
    if _UNIQUENESS_TOKEN_BY_CHECK.get(check_id) in NON_UNIQUE_FIELDS:
        note = ("Critère d'unicité déclaré non applicable pour ce projet"
                + (f" — {len(rows)} doublon(s) à titre informatif." if rows else "."))
        return NA, note
    return (PASS if not rows else FAIL), None

results = []
queries = []

# Mapping of check IDs to checkpoint numbers and criticality values
CHECKPOINT_MAPPING = {
    "1": {"checkpoint": 27, "criticality": 100},
    "2": {"checkpoint": 28, "criticality": 100},
    "3a": {"checkpoint": 29, "criticality": 50},
    "3b": {"checkpoint": 29, "criticality": 50},
    "3c": {"checkpoint": 29, "criticality": 50},
    "4": {"checkpoint": 30, "criticality": 20},
    "4a": {"checkpoint": "31a", "criticality": 50},
    "4b": {"checkpoint": "31a", "criticality": 50},
    "4c": {"checkpoint": "31a", "criticality": 50},
    "4d": {"checkpoint": "31a", "criticality": 50},
    "4e": {"checkpoint": "31a", "criticality": 50},
    "4f": {"checkpoint": "31a", "criticality": 50},
    "4g": {"checkpoint": "31a", "criticality": 50},
    "5": {"checkpoint": "31b", "criticality": 50},
    "6": {"checkpoint": 32, "criticality": 50},
    "7": {"checkpoint": 33, "criticality": 50},
    "104": {"checkpoint": 104, "criticality": 100},
}


def connect():
    """Open a PostgreSQL connection and pin the search_path to DB_SCHEMA.

    All SQL in this tool uses unqualified table names; the role's default
    search_path is the only thing that maps `customers` → `<schema>.customers`.
    We append `, public` so cross-schema fallbacks (e.g. extensions) still
    resolve. Schema name is identifier-quoted to survive special characters,
    and only well-formed identifiers (letters/digits/underscores) are accepted
    to avoid SQL injection via the CLI.
    """
    import re
    conn = psycopg2.connect(DATABASE_URL)
    schema = (DB_SCHEMA or "public").strip()
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", schema):
        # Reject anything that isn't a valid Postgres identifier — refuse to
        # interpolate untrusted input into a SET statement.
        conn.close()
        raise ValueError(
            f"Invalid db_schema {schema!r}: must match [A-Za-z_][A-Za-z0-9_]*."
        )
    with conn.cursor() as cur:
        cur.execute(f'SET search_path TO "{schema}", public')
    return conn


def create_excel_output():
    """Generate Excel workbook with Summary, Unified Criteria/Scripts, and Results sheets"""
    wb = Workbook()
    wb.remove(wb.active)  # Remove default sheet
    
    # Define styles
    header_fill = PatternFill(start_color="4472C4", end_color="4472C4", fill_type="solid")
    header_font = Font(bold=True, color="FFFFFF")
    pass_fill = PatternFill(start_color="70AD47", end_color="70AD47", fill_type="solid")
    fail_fill = PatternFill(start_color="FF6B6B", end_color="FF6B6B", fill_type="solid")
    na_fill   = PatternFill(start_color="A6A6A6", end_color="A6A6A6", fill_type="solid")
    pass_font = Font(bold=True, color="FFFFFF")
    fail_font = Font(bold=True, color="FFFFFF")
    na_font   = Font(bold=True, color="FFFFFF")

    def _status_style(status):
        if status == PASS:
            return pass_fill, pass_font
        if status == NA:
            return na_fill, na_font
        return fail_fill, fail_font
    center_align = Alignment(horizontal="center", vertical="center", wrap_text=True)
    left_align = Alignment(horizontal="left", vertical="top", wrap_text=True)
    border = Border(
        left=Side(style="thin"),
        right=Side(style="thin"),
        top=Side(style="thin"),
        bottom=Side(style="thin")
    )
    
    # ── SHEET 1: SUMMARY ────────────────────────────────────────────────────
    ws_summary = wb.create_sheet("Summary")
    ws_summary['A1'] = "REIS Database Stock Check Report"
    ws_summary['A1'].font = Font(size=14, bold=True)
    ws_summary.merge_cells('A1:D1')
    
    ws_summary['A2'] = f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"
    ws_summary['A3'] = (
        f"Database: {DATABASE_URL.split('@')[1] if '@' in DATABASE_URL else DATABASE_URL}"
        f"  |  Schema: {DB_SCHEMA}"
    )
    
    ws_summary['A5'] = "Check ID"
    ws_summary['B5'] = "Title"
    ws_summary['C5'] = "Status"
    ws_summary['D5'] = "Count"
    
    for col in ['A', 'B', 'C', 'D']:
        ws_summary[f'{col}5'].fill = header_fill
        ws_summary[f'{col}5'].font = header_font
        ws_summary[f'{col}5'].alignment = center_align
        ws_summary[f'{col}5'].border = border
    
    row = 6
    for result in results:
        ws_summary[f'A{row}'] = result['id']
        ws_summary[f'B{row}'] = result['title']
        ws_summary[f'C{row}'] = result['status']
        ws_summary[f'D{row}'] = result['count']
        
        # Apply status colors
        status_fill, status_font = _status_style(result['status'])
        ws_summary[f'C{row}'].fill = status_fill
        ws_summary[f'C{row}'].font = status_font
        
        for col in ['A', 'B', 'C', 'D']:
            ws_summary[f'{col}{row}'].border = border
            ws_summary[f'{col}{row}'].alignment = center_align
        
        row += 1
    
    # Adjust column widths
    ws_summary.column_dimensions['A'].width = 12
    ws_summary.column_dimensions['B'].width = 40
    ws_summary.column_dimensions['C'].width = 12
    ws_summary.column_dimensions['D'].width = 10
    
    # ── SHEET 2: CRITERIA & SCRIPTS (UNIFIED) ──────────────────────────────
    ws_unified = wb.create_sheet("Criteria & Scripts")
    ws_unified['A1'] = "STOCK CHECK CRITERIA & SQL SCRIPTS"
    ws_unified['A1'].font = Font(size=14, bold=True)
    ws_unified.merge_cells('A1:H1')
    
    ws_unified['A3'] = "Checkpoint"
    ws_unified['B3'] = "Check ID"
    ws_unified['C3'] = "Criticality"
    ws_unified['D3'] = "Description"
    ws_unified['E3'] = "SQL Query"
    ws_unified['F3'] = "Status"
    ws_unified['G3'] = "Count"
    ws_unified['H3'] = "Comments"
    
    for col in ['A', 'B', 'C', 'D', 'E', 'F', 'G', 'H']:
        ws_unified[f'{col}3'].fill = header_fill
        ws_unified[f'{col}3'].font = header_font
        ws_unified[f'{col}3'].alignment = center_align
        ws_unified[f'{col}3'].border = border
    
    # Create a mapping of check_id to query
    query_map = {q['id']: q['query'] for q in queries}
    
    row = 4
    for result in results:
        # Handle risk entity checks (5-*) mapping to 31b
        if result['id'].startswith('5-'):
            checkpoint_info = {"checkpoint": "31b", "criticality": 50}
        else:
            checkpoint_info = CHECKPOINT_MAPPING.get(result['id'], {})
        
        checkpoint = checkpoint_info.get("checkpoint", "N/A")
        criticality = checkpoint_info.get("criticality", "N/A")
        
        ws_unified[f'A{row}'] = checkpoint
        ws_unified[f'B{row}'] = result['id']
        ws_unified[f'C{row}'] = criticality
        ws_unified[f'D{row}'] = result['note'] or result['title']
        ws_unified[f'E{row}'] = query_map.get(result['id'], "N/A")
        ws_unified[f'F{row}'] = result['status']
        ws_unified[f'G{row}'] = result['count']
        
        # Generate comment based on status and count
        if result['status'] == PASS:
            comment = "✓ All validations passed"
        elif result['status'] == NA:
            comment = "○ Critère non applicable (déclaré par le projet)"
            if result['count']:
                comment += f" — {result['count']} doublon(s) à titre informatif"
        else:
            comment = f"⚠ {result['count']} issue(s) detected"
        ws_unified[f'H{row}'] = comment

        # Apply status colors to Status column
        status_fill, status_font = _status_style(result['status'])
        ws_unified[f'F{row}'].fill = status_fill
        ws_unified[f'F{row}'].font = status_font
        
        for col in ['A', 'B', 'C', 'D', 'E', 'F', 'G', 'H']:
            ws_unified[f'{col}{row}'].border = border
            ws_unified[f'{col}{row}'].alignment = left_align
        
        # Set row height for visibility
        ws_unified.row_dimensions[row].height = max(30, len(query_map.get(result['id'], "").split('\n')) * 3)
        row += 1
    
    ws_unified.column_dimensions['A'].width = 12
    ws_unified.column_dimensions['B'].width = 10
    ws_unified.column_dimensions['C'].width = 12
    ws_unified.column_dimensions['D'].width = 35
    ws_unified.column_dimensions['E'].width = 50
    ws_unified.column_dimensions['F'].width = 10
    ws_unified.column_dimensions['G'].width = 8
    ws_unified.column_dimensions['H'].width = 25
    
    # ── SHEET 3: RESULTS ────────────────────────────────────────────────────
    ws_results = wb.create_sheet("Results")
    ws_results['A1'] = "DETAILED RESULTS"
    ws_results['A1'].font = Font(size=14, bold=True)
    ws_results.merge_cells('A1:B1')
    
    row = 3
    for result in results:
        if result['count'] > 0:  # Only show results with data
            ws_results[f'A{row}'] = f"[{result['id']}] {result['title']}"
            ws_results[f'A{row}'].font = Font(bold=True, size=11)
            ws_results.merge_cells(f'A{row}:E{row}')
            row += 1
            
            # Show up to 100 rows per check
            for data_row in result['rows'][:100]:
                for col_idx, cell_val in enumerate(data_row):
                    col_letter = chr(65 + col_idx)  # A, B, C...
                    ws_results[f'{col_letter}{row}'] = str(cell_val) if cell_val is not None else "NULL"
                    ws_results[f'{col_letter}{row}'].border = border
                    ws_results[f'{col_letter}{row}'].alignment = left_align
                row += 1
            
            if result['count'] > 100:
                ws_results[f'A{row}'] = f"... and {result['count'] - 100} more rows"
                ws_results[f'A{row}'].font = Font(italic=True)
                row += 1
            
            row += 1  # Blank row between checks
    
    ws_results.column_dimensions['A'].width = 20
    
    # Save workbook
    wb.save(OUTPUT_FILE)
    print(f"\n✅ Excel report generated: {OUTPUT_FILE}")


def header(n, title):
    print()
    print(SEP)
    print(f"CHECK {n} — {title}")
    print(SEP)


def record(check_id, title, status, rows=None, note=None, query=None):
    results.append({"id": check_id, "title": title, "status": status,
                    "count": len(rows) if rows else 0, "note": note, "rows": rows or []})
    if query:
        queries.append({"id": check_id, "title": title, "query": query})
    tag = "✅" if status == PASS else ("○" if status == NA else "❌")
    if status == PASS:
        print(f"  {tag} {PASS}")
    elif status == NA:
        print(f"  {tag} {NA} — critère non applicable")
    else:
        print(f"  {tag} {FAIL} — {len(rows)} row(s)")
    if note:
        print(f"  ℹ  {note}")
    if rows:
        for r in rows:
            print("    " + "  |  ".join(str(x) if x is not None else "NULL" for x in r))


def run_all():
    conn = connect()
    cur = conn.cursor()
    print(f"\nConnected to: {DATABASE_URL}")
    print("Running stock checks…\n")

    # ── CHECK 1 ─────────────────────────────────────────────────────────────
    header(1, "Customers (type 0,1) missing from eai_outbound_id")
    query1 = """
        SELECT c.id, c.customer_type, c.entity_type, c.first_name, c.last_name, c.business_name
        FROM customers c
        LEFT JOIN eai_outbound_id e ON c.id = e.customer_id
        WHERE e.customer_id IS NULL
          AND c.customer_type IN (0, 1)
        ORDER BY c.id
    """
    cur.execute(query1)
    rows = cur.fetchall()
    print("  Cols: id | customer_type | entity_type | first_name | last_name | business_name")
    record("1", "Customers missing from eai_outbound_id",
           PASS if not rows else FAIL, rows,
           "Every customer (type 0/1) must have an eai_outbound_id entry.", query1)

    # ── CHECK 2 ─────────────────────────────────────────────────────────────
    header(2, "Uniqueness of (sys_id_, system_) in eai_outbound_id")
    query2 = """
        SELECT sys_id_, system_, COUNT(*) AS cnt
        FROM eai_outbound_id
        GROUP BY sys_id_, system_
        HAVING COUNT(*) > 1
        ORDER BY cnt DESC
    """
    cur.execute(query2)
    rows = cur.fetchall()
    print("  Cols: sys_id_ | system_ | count")
    record("2", "Duplicate (sys_id_, system_) in eai_outbound_id",
           PASS if not rows else FAIL, rows, query=query2)

    # ── CHECK 3a ─────────────────────────────────────────────────────────────
    header("3a", "Duplicate (nid, tin) for PP customers (type 0,1)")
    query3a = """
        SELECT nid, tin, COUNT(*) AS occurrence
        FROM customers
        WHERE customer_type IN (0, 1)
          AND entity_type = 'PP'
          AND nid IS NOT NULL AND nid <> ''
        GROUP BY nid, tin
        HAVING COUNT(*) > 1
        ORDER BY occurrence DESC
    """
    cur.execute(query3a)
    rows = cur.fetchall()
    print("  Cols: nid | tin | occurrence")
    status3a, note3a = _uniqueness_status("3a", rows)
    record("3a", "Duplicate (nid, tin) — PP", status3a, rows, note3a, query=query3a)

    # ── CHECK 3b ─────────────────────────────────────────────────────────────
    header("3b", "Duplicate fiscal_no for PM customers (type 0,1)")
    query3b = """
        SELECT fiscal_no, COUNT(*) AS occurrence
        FROM customers
        WHERE customer_type IN (0, 1)
          AND entity_type = 'PM'
          AND fiscal_no IS NOT NULL AND trim(fiscal_no) <> ''
        GROUP BY fiscal_no
        HAVING COUNT(*) > 1
        ORDER BY occurrence DESC
    """
    cur.execute(query3b)
    rows = cur.fetchall()
    print("  Cols: fiscal_no | occurrence")
    status3b, note3b = _uniqueness_status("3b", rows)
    record("3b", "Duplicate fiscal_no — PM", status3b, rows, note3b, query=query3b)

    # ── CHECK 3c ─────────────────────────────────────────────────────────────
    header("3c", "Duplicate trade_no for PM customers (type 0,1)")
    query3c = """
        SELECT trade_no, COUNT(*) AS occurrence
        FROM customers
        WHERE customer_type IN (0, 1)
          AND entity_type = 'PM'
          AND trade_no IS NOT NULL AND trim(trade_no) <> ''
        GROUP BY trade_no
        HAVING COUNT(*) > 1
        ORDER BY occurrence DESC
    """
    cur.execute(query3c)
    rows = cur.fetchall()
    print("  Cols: trade_no | occurrence")
    status3c, note3c = _uniqueness_status("3c", rows)
    record("3c", "Duplicate trade_no — PM", status3c, rows, note3c, query=query3c)

    # ── CHECK 4 ─────────────────────────────────────────────────────────────
    header(4, "Customers with missing entity_type")
    query4 = """
        SELECT id, customer_type, first_name, last_name, business_name
        FROM customers
        WHERE entity_type IS NULL OR trim(entity_type) = ''
        ORDER BY id
    """
    cur.execute(query4)
    rows = cur.fetchall()
    print("  Cols: id | customer_type | first_name | last_name | business_name")
    record("4", "Missing entity_type", PASS if not rows else FAIL, rows, query=query4)

    # ── CHECK 4a–4g: mandatory screening fields ──────────────────────────────
    screening_checks = [
        ("4a", "PP — first_name",   "first_name",    "PP", False),
        ("4b", "PP — last_name",    "last_name",     "PP", False),
        ("4c", "PP — birth_date",   "birth_date",    "PP", True),
        ("4d", "PP — citizenship",  "citizenship",   "PP", False),
        ("4e", "PP — nationality",  "nationality",   "PP", False),
        ("4f", "PM — nationality",  "nationality",   "PM", False),
        ("4g", "PM — business_name","business_name", "PM", False),
    ]
    for check_id, title, col, etype, is_date in screening_checks:
        header(check_id, f"Mandatory field missing: {col} ({etype})")
        if is_date:
            condition = f'("{col}" IS NULL OR trim(CAST("{col}" AS TEXT)) = \'\')'
        else:
            condition = f'("{col}" IS NULL OR trim("{col}") = \'\')'
        query_text = f"""
            SELECT id, entity_type, first_name, last_name, business_name
            FROM customers
            WHERE {condition} AND entity_type = %s
            ORDER BY id
        """
        cur.execute(query_text, (etype,))
        rows = cur.fetchall()
        print("  Cols: id | entity_type | first_name | last_name | business_name")
        record(check_id, f"Missing {col} — {etype}", PASS if not rows else FAIL, rows, query=query_text)

    # ── CHECK 5: invalid risk entity values ──────────────────────────────────
    cur.execute("SELECT id, name FROM risk_entity ORDER BY id")
    entities = cur.fetchall()

    for entity_id, entity_name in entities:
        check_id = f"5-{entity_name}"
        header(check_id, f"Invalid risk entity values: '{entity_name}' in form_instance")

        # Single-value (string)
        query_single = """
            SELECT fi.id, fi.customer_id, fi.form_data ->> %s AS val
            FROM form_instance fi
            WHERE jsonb_typeof(fi.form_data -> %s) = 'string'
              AND COALESCE(NULLIF(fi.form_data ->> %s, ''), '') <> ''
              AND fi.form_data ->> %s NOT IN (
                  SELECT value FROM risk_value WHERE risk_entity_id = %s
              )
            ORDER BY fi.id
        """
        cur.execute(query_single, (entity_name, entity_name, entity_name, entity_name, entity_id))
        single = cur.fetchall()

        # Array (multi-select)
        query_multi = """
            SELECT fi.id, fi.customer_id, p.item
            FROM form_instance fi
            CROSS JOIN LATERAL jsonb_array_elements_text(fi.form_data -> %s) AS p(item)
            WHERE jsonb_typeof(fi.form_data -> %s) = 'array'
              AND p.item NOT IN (
                  SELECT value FROM risk_value WHERE risk_entity_id = %s
              )
            ORDER BY fi.id
        """
        cur.execute(query_multi, (entity_name, entity_name, entity_id))
        multi = cur.fetchall()

        rows = single + multi
        print("  Cols: form_instance_id | customer_id | invalid_value")
        combined_query = f"-- Single-value query:\n{query_single}\n-- Multi-select query:\n{query_multi}"
        record(check_id, f"Invalid values for '{entity_name}'",
               PASS if not rows else FAIL, rows, query=combined_query)

    # ── CHECK 6: KYC form instances ──────────────────────────────────────────
    header(6, "Customers with status_client set but no KYC form_instance")
    query6 = """
        SELECT c.id, c.customer_type, c.entity_type, c.status_client,
               c.first_name, c.last_name, c.business_name
        FROM customers c
        LEFT JOIN form_instance fi ON c.id = fi.customer_id
        WHERE fi.customer_id IS NULL
          AND c.status_client IS NOT NULL
        ORDER BY c.id
    """
    cur.execute(query6)
    rows = cur.fetchall()
    print("  Cols: id | customer_type | entity_type | status_client | first_name | last_name | business_name")
    record("6", "Customers missing KYC form_instance", PASS if not rows else FAIL, rows, query=query6)

    # ── CHECK 7: risk calculation results ─────────────────────────────────────
    header(7, "Customers (type=0, status_client set) missing risk_calculation_result")
    query7 = """
        SELECT c.id, c.customer_type, c.entity_type, c.status_client,
               c.first_name, c.last_name, c.business_name
        FROM customers c
        LEFT JOIN risk_calculation_result rcr ON c.id = rcr.customer_id
        WHERE rcr.customer_id IS NULL
          AND c.status_client IS NOT NULL
          AND c.customer_type = 0
        ORDER BY c.id
    """
    cur.execute(query7)
    rows = cur.fetchall()
    print("  Cols: id | customer_type | entity_type | status_client | first_name | last_name | business_name")
    record("7", "Customers missing risk calculation (type=0)",
           PASS if not rows else FAIL, rows, query=query7)

    # ── CHECK 104: Stock clients not filtered ────────────────────────────────
    header("104", "Stock clients not filtered against watchlists")
    query104 = """
        SELECT customer_type, COUNT(*) AS total, MAX(created_on) AS last_c_on,
               STRING_AGG(c.id::VARCHAR, ',' ORDER BY id DESC) AS customer_ids
        FROM customers c
        WHERE last_batch_date IS NULL AND is_enabled
        GROUP BY customer_type
    """
    cur.execute(query104)
    rows = cur.fetchall()
    print("  Cols: customer_type | total | last_c_on | customer_ids")
    record("104", "Stock clients not filtered against watchlists",
           PASS if not rows else FAIL, rows, query=query104)

    conn.close()

    # ── GENERATE EXCEL OUTPUT ────────────────────────────────────────────────
    create_excel_output()

    # ── SUMMARY ──────────────────────────────────────────────────────────────
    print()
    print(SEP)
    print("SUMMARY")
    print(SEP)
    passed = [r for r in results if r["status"] == PASS]
    failed = [r for r in results if r["status"] == FAIL]
    not_applicable = [r for r in results if r["status"] == NA]
    print(f"  Total checks : {len(results)}")
    print(f"  Passed       : {len(passed)}")
    print(f"  Failed       : {len(failed)}")
    if not_applicable:
        print(f"  N/A          : {len(not_applicable)} (critères déclarés non applicables)")
    if failed:
        print()
        print("  Issues requiring attention:")
        for r in failed:
            print(f"    ❌ [{r['id']}] {r['title']} — {r['count']} row(s)")
    else:
        print()
        print("  ✅ All checks passed.")
    print()


def main():
    try:
        run_all()
    except psycopg2.OperationalError as e:
        print(f"\n❌ Could not connect to database: {e}", file=sys.stderr)
        sys.exit(1)
    except Exception as e:
        print(f"\n❌ Unexpected error: {e}", file=sys.stderr)
        sys.exit(1)


# ══════════════════════════════════════════════════════════════════════════════
# qcheck dispatch — `run(ctx)`
# ══════════════════════════════════════════════════════════════════════════════

# CHECKPOINT_MAPPING.criticality scores → canonical severity labels.
# Mapping aligned with checks.yaml (set by the Quality Director):
#   100 → Bloquant   (checks 1, 2, 104)
#    50 → Majeur     (checks 3a/b/c, 4a–4g, 5, 6, 7)
#    20 → Mineur     (check 4)
_SCORE_TO_SEVERITY = {100: "Bloquant", 50: "Majeur", 20: "Mineur"}


def _severity_for(check_id: str) -> str:
    """Look up the QD-defined severity for a runner-side check id.

    Handles dynamic sub-check ids like '5-nationality' by falling back to
    the prefix before the first dash ('5'). Defaults to 'Bloquant' if even
    the prefix isn't in CHECKPOINT_MAPPING.
    """
    info = CHECKPOINT_MAPPING.get(check_id)
    if info is None and "-" in check_id:
        info = CHECKPOINT_MAPPING.get(check_id.split("-", 1)[0])
    info = info or {}
    score = info.get("criticality", 100)
    return _SCORE_TO_SEVERITY.get(score, "Bloquant")


def _shorten(s, n=180):
    if s is None:
        return ""
    s = str(s)
    return s if len(s) <= n else s[: n - 1] + "…"


def _error_verdict(tool_id: str, check_id: str, message: str, ecart=None) -> dict:
    row = {
        "id":          check_id,
        "status":      "ERROR",
        "expected":    "stock-check runs end-to-end",
        "actual":      message,
        "criticality": "Bloquant",
    }
    if ecart:
        row["ecart"] = ecart
    return {"tool": tool_id, "phase": "PREGL", "checks": [row]}


def _results_to_canonical_verdict(tool_id: str, results_list: list) -> dict:
    """Map record() dicts → canonical {tool, phase, checks: [...]} shape.

    Result-dict shape (from `record()`): {id, title, status, count, note, rows}.
    """
    _SEV_ORDER     = {"Conforme": 0, "Mineur": 1, "Majeur": 2, "Bloquant": 3}
    _SEV_BY_ORDER  = {v: k for k, v in _SEV_ORDER.items()}

    checks_out = []
    worst = 0
    for r in results_list:
        cid    = r["id"]
        title  = r.get("title", "")
        count  = r.get("count", 0)
        note   = r.get("note") or ""
        passed = r["status"] == PASS
        if passed:
            qstatus     = "OK"
            criticality = "Conforme"
            actual      = title or "OK"
        elif r["status"] == NA:
            # Uniqueness criterion declared non-applicable for the project —
            # excluded from the score (result_store counts NA separately).
            qstatus     = "NA"
            criticality = "N/A"
            actual      = f"{title} — non applicable" + (f" · {note}" if note else "")
        else:
            qstatus     = "KO"
            criticality = _severity_for(cid)
            actual      = f"{title} — {count} row(s)" + (f" · {note}" if note else "")
            worst       = max(worst, _SEV_ORDER[criticality])
        checks_out.append({
            "id":          cid,
            "status":      qstatus,
            "expected":    f"check {cid} (expected: 0 anomalies)",
            "actual":      _shorten(actual),
            "criticality": criticality,
        })

    verdict = _SEV_BY_ORDER[worst]
    checks_out.append({
        "id":          "VERDICT",
        "status":      "OK" if verdict == "Conforme" else "KO",
        "expected":    "Conforme",
        "actual":      verdict,
        "criticality": verdict if verdict != "Conforme" else "Conforme",
    })
    return {
        "tool":  tool_id,
        "phase": "PREGL",
        "checks": checks_out,
        "meta": {
            "verdict":     verdict,
            "check_count": len(results_list),
        },
    }


def _resolve_output_path(raw, default_path) -> str:
    """Resolve a user-supplied ``--output`` into a concrete file path.

    Accepts a full file path OR a directory — users often pass just the
    destination folder:
      • empty / None                          → ``default_path`` (auto location)
      • an existing dir, a trailing ``/``/``\\``,
        or a value with no file extension      → ``<folder>/<default basename>``
      • a full file path                       → used verbatim
    The parent directory is always created.
    """
    from pathlib import Path
    default_path = Path(default_path)
    if not raw:
        target = default_path
    else:
        p = Path(str(raw)).expanduser()
        raw_str = str(raw)
        if p.is_dir() or raw_str.endswith(("/", "\\")) or p.suffix == "":
            target = p / default_path.name
        else:
            target = p
    target.parent.mkdir(parents=True, exist_ok=True)
    return str(target)


def run(ctx):
    """qcheck dispatch entry.

    Reads `db_url` and `output` from ctx.args; auto-derives `db_url` from
    `ctx.db` when not supplied (recipe step 5). Resets the module-level
    `results`/`queries` lists, overrides `DATABASE_URL`/`OUTPUT_FILE`, then
    calls the existing `run_all()` + `create_excel_output()` byte-identically.
    Maps the per-check results to canonical verdict shape.

    No check logic changes — only plumbing.
    """
    import traceback
    from pathlib import Path
    from datetime import datetime
    global DATABASE_URL, OUTPUT_FILE, DB_SCHEMA, NON_UNIQUE_FIELDS, results, queries

    tool_id = "stock-check"
    a = ctx.args

    # ── Resolve uniqueness applicability (task R15) ──────────────────────────
    # Sources merged (any of them can declare a field non-unique):
    #   1. CLI flag        --non-unique-fields "tin/nid, fiscal_no"
    #   2. expected-values.yaml   stock-check: {3a: N/A}
    #   3. env             STOCK_CHECK_NON_UNIQUE (standalone parity)
    non_unique = _parse_non_unique(os.environ.get("STOCK_CHECK_NON_UNIQUE", ""))
    non_unique |= _parse_non_unique(a.get("non_unique_fields")
                                    or a.get("non-unique-fields"))
    for cid, token in _UNIQUENESS_TOKEN_BY_CHECK.items():
        declared = str(ctx.expected_for(tool_id, cid, "") or "").strip().upper()
        if declared in _NA_DECLARATIONS:
            non_unique.add(token)
    NON_UNIQUE_FIELDS = non_unique

    # ── Resolve db_url ────────────────────────────────────────────────────────
    db_url = a.get("db_url") or a.get("db-url")
    if not db_url and getattr(ctx, "db", None) is not None:
        try:
            db_url = ctx.db.url()
        except Exception:
            db_url = None
    if not db_url:
        db_url = os.environ.get(
            "DATABASE_URL",
            "postgresql://postgres:postgres@localhost:5432/reis_db",
        )

    # ── Resolve db_schema ────────────────────────────────────────────────────
    # CLI flag wins; then ctx.db.schema (from project.yaml:db:schema, surfaced
    # by core/runner.py's auto-injection); then DB_SCHEMA env / module default.
    db_schema = a.get("db_schema") or a.get("schema")
    if not db_schema and getattr(ctx, "db", None) is not None:
        db_schema = getattr(ctx.db, "schema", None)
    db_schema = db_schema or "public"

    # ── Resolve output ────────────────────────────────────────────────────────
    try:
        out_dir = ctx.outputs_dir_for(tool_id)
        stamp   = datetime.now().strftime("%Y-%m-%d_%Hh%Mm%S")
        _default = str(out_dir / f"qcheck-report-{tool_id}-{stamp}.xlsx")
    except Exception:
        _default = os.path.join(os.path.dirname(__file__),
                                "..", "stock_check_results_updated.xlsx")
    # `--output` may be a full file path OR just a destination folder.
    output = _resolve_output_path(a.get("output"), _default)

    # ── Override globals + reset accumulators ────────────────────────────────
    DATABASE_URL = db_url
    OUTPUT_FILE  = output
    DB_SCHEMA    = db_schema
    results.clear()
    queries.clear()

    # ── Run the checks ────────────────────────────────────────────────────────
    try:
        run_all()
    except psycopg2.OperationalError as e:
        return _error_verdict(tool_id, "DB_CONNECT",
                              f"DB connection failed: {e}")
    except psycopg2.errors.InvalidSchemaName as e:
        return _error_verdict(tool_id, "DB_SCHEMA",
                              f"Schema {db_schema!r} not found in DB: {e}")
    except ValueError as e:
        return _error_verdict(tool_id, "DB_SCHEMA",
                              f"Invalid --db-schema: {e}")
    except Exception as e:
        return _error_verdict(tool_id, "EXCEPTION",
                              f"{type(e).__name__}: {e}",
                              ecart=traceback.format_exc())

    # ── Write Excel report (best-effort) ─────────────────────────────────────
    try:
        create_excel_output()
    except Exception:
        pass  # report write is informational; verdict is the canonical output

    return _results_to_canonical_verdict(tool_id, results)


if __name__ == "__main__":
    main()
