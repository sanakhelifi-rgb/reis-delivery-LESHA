#!/usr/bin/env python3
"""
REIS Form Verification Tool
============================
Compares FormIO JSON files against deployed forms in the database.
Reports field-level drift between config files and DB.

Usage:
  python3 scripts/verify-forms.py modules/kyc/config/forms/
  python3 scripts/verify-forms.py modules/kyc/config/forms/<individual onboarding code>.formio.json
  python3 scripts/verify-forms.py --check-db          # List all forms in DB

Environment:
  DATABASE_URL  PostgreSQL connection string
"""

import json
import os
import sys
from pathlib import Path

try:
    import psycopg2
except ImportError:
    print("ERROR: psycopg2 not installed. Run: pip install psycopg2-binary")
    sys.exit(1)

DB_URL = os.environ.get("DATABASE_URL", "postgresql://postgres:postgres@localhost:5432/kyc")


def extract_keys(components):
    """Recursively extract all field keys from FormIO components."""
    keys = []
    for comp in components:
        key = comp.get("key", "")
        comp_type = comp.get("type", "")
        label = comp.get("label", "")
        if key:
            keys.append({"key": key, "type": comp_type, "label": label})
        # Recurse into nested structures
        if "components" in comp:
            keys.extend(extract_keys(comp["components"]))
        if "columns" in comp:
            for col in comp["columns"]:
                if "components" in col:
                    keys.extend(extract_keys(col["components"]))
        if "rows" in comp and isinstance(comp["rows"], list):
            for row in comp["rows"]:
                if isinstance(row, list):
                    for cell in row:
                        if "components" in cell:
                            keys.extend(extract_keys(cell["components"]))
    return keys


def get_db_form(cur, code):
    """Get form from database by code, return parsed JSON and metadata."""
    cur.execute("""
        SELECT id, name, code, status, entity_type, jsonbcontent::text
        FROM forms WHERE code = %s
    """, (code,))
    row = cur.fetchone()
    if not row:
        return None

    form_json = json.loads(row[5]) if row[5] else {}
    return {
        "id": row[0],
        "name": row[1],
        "code": row[2],
        "status": row[3],
        "entity_type": row[4],
        "json": form_json,
        "keys": extract_keys(form_json.get("components", [])),
    }


def list_db_forms(cur):
    """List all forms in the database."""
    cur.execute("""
        SELECT id, name, code, status, entity_type,
               length(content) as content_len
        FROM forms ORDER BY id
    """)
    return cur.fetchall()


def verify_form(filepath, cur):
    """Verify a single FormIO JSON file against the database."""
    filepath = Path(filepath)
    code = filepath.name.replace(".formio.json", "")

    # Read file
    with open(filepath, "r", encoding="utf-8") as f:
        file_json = json.load(f)

    file_keys = extract_keys(file_json.get("components", []))
    file_key_set = {k["key"] for k in file_keys}

    # Check DB
    db_form = get_db_form(cur, code)

    result = {
        "code": code,
        "file": filepath.name,
        "file_keys": file_keys,
        "file_key_count": len(file_keys),
    }

    if not db_form:
        result["db_status"] = "NOT_FOUND"
        result["db_key_count"] = 0
        result["status"] = "NOT_DEPLOYED"
        result["missing_in_db"] = list(file_key_set)
        result["extra_in_db"] = []
        return result

    db_key_set = {k["key"] for k in db_form["keys"]}

    result["db_id"] = db_form["id"]
    result["db_name"] = db_form["name"]
    result["db_status"] = "Approved" if db_form["status"] == 1 else f"status={db_form['status']}"
    result["db_key_count"] = len(db_form["keys"])
    result["db_keys"] = db_form["keys"]
    result["missing_in_db"] = sorted(file_key_set - db_key_set)
    result["extra_in_db"] = sorted(db_key_set - file_key_set)
    result["matching"] = sorted(file_key_set & db_key_set)

    if result["missing_in_db"] or result["extra_in_db"]:
        result["status"] = "DRIFT"
    else:
        result["status"] = "IN_SYNC"

    return result


def print_report(results):
    """Print verification report."""
    print()
    print("=" * 60)
    print("  Form Verification Report")
    print("=" * 60)
    print()

    # Summary table
    print("| Form | File Fields | DB Fields | Status |")
    print("|------|-------------|-----------|--------|")
    for r in results:
        print(f"| {r['code']} | {r['file_key_count']} | {r['db_key_count']} | {r['status']} |")
    print()

    # Details for drifted or undeployed forms
    for r in results:
        if r["status"] == "IN_SYNC":
            continue

        print(f"### {r['code']}: {r['status']}")
        if r["status"] == "NOT_DEPLOYED":
            print(f"  Form exists in file ({r['file_key_count']} fields) but NOT in database.")
            print(f"  → Run: /deploy-config {r['file']}")
        elif r["missing_in_db"]:
            print(f"  Fields in file but NOT in DB: {', '.join(r['missing_in_db'])}")
            print(f"  → File was updated but not redeployed. Run: /deploy-config {r['file']}")
        if r.get("extra_in_db"):
            print(f"  Fields in DB but NOT in file: {', '.join(r['extra_in_db'])}")
            print(f"  → DB was modified outside of config files.")
        print()

    # Summary
    in_sync = sum(1 for r in results if r["status"] == "IN_SYNC")
    drift = sum(1 for r in results if r["status"] == "DRIFT")
    missing = sum(1 for r in results if r["status"] == "NOT_DEPLOYED")
    print(f"Total: {len(results)} forms | {in_sync} in sync | {drift} drifted | {missing} not deployed")
    print("=" * 60)


def main():
    args = sys.argv[1:]

    if not args or "--help" in args:
        print(__doc__)
        return

    conn = psycopg2.connect(DB_URL)
    cur = conn.cursor()

    try:
        if "--check-db" in args:
            forms = list_db_forms(cur)
            print(f"\nForms in database ({len(forms)} total):\n")
            print("| ID | Code | Name | Status |")
            print("|----|------|------|--------|")
            for f in forms:
                status = "Approved" if f[3] == 1 else f"status={f[3]}"
                print(f"| {f[0]} | {f[2]} | {f[1]} | {status} |")
            return

        target = Path(args[0])
        results = []

        if target.is_dir():
            # Verify all forms in directory
            for f in sorted(target.glob("*.formio.json")):
                results.append(verify_form(f, cur))
        elif target.is_file():
            results.append(verify_form(target, cur))
        else:
            # Try as module name
            mod_dir = Path(f"modules/{target}/config/forms")
            if mod_dir.exists():
                for f in sorted(mod_dir.glob("*.formio.json")):
                    results.append(verify_form(f, cur))
            else:
                print(f"ERROR: Not found: {target}")
                sys.exit(1)

        if results:
            print_report(results)
        else:
            print("No .formio.json files found.")

    finally:
        cur.close()
        conn.close()


if __name__ == "__main__":
    main()
