#!/usr/bin/env python3
"""
REIS Config Loader
==================
NOT FOR CONFIGURATION ANY MORE. Each config part has its own injector in
.claude/plugins/reis-config/scripts/inject-<part>.py, which dry-runs with a
field-level diff and resolves every reference before writing. Use those.

THIS FILE IS STILL LIVE for one thing: scripts/internal/seed-data/load-seed.py imports it
to load seed CSVs, and scripts/run/init-project.sh calls that during project setup.
That is generic CSV->table loading, not REIS configuration, which is why it
survives. Do not extend it, and do not use it to inject config.

Generic configuration injection engine for the REIS platform.
Reads CSV/TSV data files and injects them into the PostgreSQL database.

This is the project-repo replacement for the MCP inject_config tool.
Advantages over MCP inject_config:
  - Handles LOV junction tables (lov_tags + lov_in_tag)
  - Correct column names verified against live DB
  - Existence checks before insert (idempotent)
  - Ships with the template, maintained per project
  - No MCP connection required

Usage:
  # Inject a specific config file
  python3 scripts/internal/config-loader.py risk-levels data/tier1/risk-levels.csv
  python3 scripts/internal/config-loader.py lov data/tier1/lov.csv
  python3 scripts/internal/config-loader.py customers data/tier2/test-customers.csv

  # Inject from a directory (all CSVs)
  python3 scripts/internal/config-loader.py risk-values data/tier1/risk-values.csv --dry-run

  # List supported config types
  python3 scripts/internal/config-loader.py --list-types

Environment:
  DATABASE_URL  PostgreSQL connection string
                Default: postgresql://postgres:postgres@localhost:5432/kyc
"""

import csv
import json
import os
import sys
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional

try:
    import psycopg2
except ImportError:
    print("ERROR: psycopg2 not installed. Run: pip install psycopg2-binary")
    sys.exit(1)

DB_URL = os.environ.get("DATABASE_URL", "postgresql://postgres:postgres@localhost:5432/kyc")


# ============================================================
# Core utilities
# ============================================================

def read_csv(filepath):
    """Read a CSV file and return list of dicts."""
    with open(filepath, "r", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def read_tsv(filepath):
    """Read a TSV file and return list of dicts."""
    with open(filepath, "r", encoding="utf-8") as f:
        return list(csv.DictReader(f, delimiter="\t"))


def read_data(filepath):
    """Read CSV or TSV based on extension."""
    filepath = Path(filepath)
    if filepath.suffix == ".tsv":
        return read_tsv(filepath)
    return read_csv(filepath)


def exists(cur, table, condition, params):
    """Check if a row exists in a table."""
    cur.execute(f"SELECT 1 FROM {table} WHERE {condition} LIMIT 1", params)
    return cur.fetchone() is not None


# ============================================================
# Config type handlers
# Each handler: (cur, rows, dry_run) -> (inserted, skipped)
# ============================================================

def inject_org_structure(cur, rows, dry_run=False):
    """Inject organizational units and agencies."""
    inserted = 0
    for row in rows:
        if row["type"] == "org_unit":
            if not dry_run and exists(cur, "organizational_unit", "code = %s", (row["code"],)):
                continue
            if not dry_run:
                cur.execute("""
                    INSERT INTO organizational_unit (code, name, location, created_on, is_enabled)
                    VALUES (%s, %s, %s, NOW(), true)
                """, (row["code"], row["name"], row["location"]))
            inserted += 1
        elif row["type"] == "agency":
            if not dry_run and exists(cur, "agency", "code = %s", (row["code"],)):
                continue
            if not dry_run:
                cur.execute("""
                    INSERT INTO agency (code, name, location, distribution_channel, created_on, is_enabled, organizational_unit_id)
                    VALUES (%s, %s, %s, %s, NOW(), true,
                            (SELECT id FROM organizational_unit LIMIT 1))
                """, (row["code"], row["name"], row["location"], row["distribution_channel"]))
            inserted += 1
    return inserted, len(rows) - inserted


def inject_risk_levels(cur, rows, dry_run=False, reset=False):
    """Inject risk levels.

    Default: upsert by name (UPDATE ranges/value/color for an existing name,
    INSERT if new) — so re-applying the SFD overwrites drift when names match.

    reset=True: if the table already holds exactly the same NUMBER of levels as
    the CSV, overwrite them in id order from the CSV. This repairs levels that
    were renamed/edited in the UI (names no longer match) WITHOUT changing ids,
    so existing risk_value FK links stay valid and simply resolve to the
    restored level. Falls back to upsert-by-name if the counts differ."""
    def _vals(row):
        return (row["name"], row["label"], int(row["risk_level_start"]),
                int(row["risk_level_end"]), int(row["risk_level_value"]), row["color"])

    if dry_run:
        return len(rows), 0

    if reset:
        cur.execute("SELECT id FROM risk_level ORDER BY id")
        ids = [r[0] for r in cur.fetchall()]
        if len(ids) == len(rows):
            for ex_id, row in zip(ids, rows):
                v = _vals(row)
                cur.execute("""
                    UPDATE risk_level SET name=%s, label=%s, risk_level_start=%s,
                        risk_level_end=%s, risk_level_value=%s, color=%s, is_enabled=true
                    WHERE id=%s
                """, v + (ex_id,))
            return len(rows), 0
        # counts differ -> fall through to upsert-by-name

    inserted = 0
    updated = 0
    for row in rows:
        cur.execute("SELECT id FROM risk_level WHERE name = %s", (row["name"],))
        if cur.fetchone():
            cur.execute("""
                UPDATE risk_level SET label=%s, risk_level_start=%s, risk_level_end=%s,
                    risk_level_value=%s, color=%s, is_enabled=true WHERE name=%s
            """, (row["label"], int(row["risk_level_start"]), int(row["risk_level_end"]),
                  int(row["risk_level_value"]), row["color"], row["name"]))
            updated += 1
        else:
            cur.execute("""
                INSERT INTO risk_level (name, label, risk_level_start, risk_level_end, risk_level_value, color, created_on, is_enabled)
                VALUES (%s, %s, %s, %s, %s, %s, NOW(), true)
            """, _vals(row))
            inserted += 1
    return inserted + updated, 0


def inject_risk_entities(cur, rows, dry_run=False):
    """Inject risk entity types.

    Upserts by name and ALWAYS sets `format` (the entity discriminator the Reis
    UI requires) — defaults to 'enumerated' for level-based entities. Existing
    rows are UPDATED (so a missing/blank format is backfilled)."""
    inserted = 0
    updated = 0
    for row in rows:
        fmt = (row.get("format") or "").strip() or "enumerated"
        if dry_run:
            inserted += 1
            continue
        # Match by name; else by label (allows renaming name in place, e.g.
        # display "Country" -> api-key "country", keeping the id and its FK links).
        cur.execute("SELECT id FROM risk_entity WHERE name = %s", (row["name"],))
        found = cur.fetchone()
        if not found:
            cur.execute("SELECT id FROM risk_entity WHERE label = %s AND name <> %s",
                        (row["label"], row["name"]))
            found = cur.fetchone()
        if found:
            cur.execute("""
                UPDATE risk_entity SET name = %s, label = %s, coef = %s, format = %s, is_enabled = true
                WHERE id = %s
            """, (row["name"], row["label"], float(row["coef"]), fmt, found[0]))
            updated += 1
        else:
            cur.execute("""
                INSERT INTO risk_entity (name, label, coef, format, is_enabled)
                VALUES (%s, %s, %s, %s, true)
            """, (row["name"], row["label"], float(row["coef"]), fmt))
            inserted += 1
    return inserted + updated, 0


def inject_risk_values(cur, rows, dry_run=False):
    """Inject risk values per entity.

    Uses REIS admin UI's native "level-mode" pattern so values render correctly
    in the Entites de risque screen (Niveau du risque column).

    UI-compatible attributes applied per row:
      - risk_entity_type = row['risk_entity_type'] if provided, else 'enumerated'
        (REIS stores a Hibernate discriminator here; admin UI creates values
         with 'enumerated' - NOT class names like 'CountryRiskValue').
      - has_risk_score = false (level-mode; UI shows the Niveau du risque column
        instead of a numeric score).
      - risk_score = 0.0 (ignored in level-mode; the row's risk_level drives
        risk calculation).
      - risk_name / risk_formula = '' (empty string, not NULL - matches what
        the admin UI writes when creating a value).
      - risk_level_id resolved via FK subquery on the row's risk_level
        (RF / RM / RE); if missing, derived from risk_score using the
        risk_level.risk_level_start/end ranges.
    """
    inserted = 0
    for row in rows:
        entity_type = row.get("risk_entity_type") or "enumerated"
        risk_level = row.get("risk_level")
        if not dry_run:
            if risk_level:
                # Explicit level from CSV
                cur.execute("""
                    INSERT INTO risk_value (
                        name, value, risk_score, risk_entity_type,
                        is_enabled, has_risk_score,
                        risk_entity_id, risk_level_id,
                        risk_name, risk_formula
                    )
                    VALUES (%s, %s, 0.0, %s, true, false,
                            (SELECT id FROM risk_entity WHERE name = %s),
                            (SELECT id FROM risk_level WHERE name = %s),
                            '', '')
                    ON CONFLICT DO NOTHING
                """, (row["name"], row["value"], entity_type,
                      row["entity"], risk_level))
            else:
                # Fallback: derive level from score via risk_level ranges
                score = float(row.get("risk_score") or 0)
                cur.execute("""
                    INSERT INTO risk_value (
                        name, value, risk_score, risk_entity_type,
                        is_enabled, has_risk_score,
                        risk_entity_id, risk_level_id,
                        risk_name, risk_formula
                    )
                    VALUES (%s, %s, 0.0, %s, true, false,
                            (SELECT id FROM risk_entity WHERE name = %s),
                            (SELECT id FROM risk_level
                             WHERE %s BETWEEN risk_level_start AND risk_level_end
                             LIMIT 1),
                            '', '')
                    ON CONFLICT DO NOTHING
                """, (row["name"], row["value"], entity_type,
                      row["entity"], score))
            inserted += cur.rowcount
        else:
            inserted += 1
    return inserted, len(rows) - inserted


def inject_lov(cur, rows, dry_run=False):
    """Inject LOV items with full tag support (lov + lov_tags + lov_in_tag)."""
    if dry_run:
        tags = set(row["tag"] for row in rows)
        return len(rows), 0

    tags = set(row["tag"] for row in rows)

    # Create tags first
    for tag in sorted(tags):
        cur.execute("""
            INSERT INTO lov_tags (name, created_on, is_enabled)
            VALUES (%s, NOW(), true)
            ON CONFLICT DO NOTHING
        """, (tag,))

    # Insert LOV items and link to tags
    inserted = 0
    for row in rows:
        if exists(cur, "lov", "name = %s AND value = %s", (row["name"], row["value"])):
            continue
        cur.execute("""
            INSERT INTO lov (name, value, created_on, is_enabled)
            VALUES (%s, %s, NOW(), true)
            RETURNING id
        """, (row["name"], row["value"]))
        result = cur.fetchone()
        if result:
            cur.execute("""
                INSERT INTO lov_in_tag (lov_id, tags_id)
                VALUES (%s, (SELECT id FROM lov_tags WHERE name = %s))
                ON CONFLICT DO NOTHING
            """, (result[0], row["tag"]))
            inserted += 1
    return inserted, len(rows) - inserted


def inject_high_risk_countries(cur, rows, dry_run=False):
    """Inject high-risk countries."""
    inserted = 0
    for row in rows:
        if not dry_run:
            cur.execute("""
                INSERT INTO high_risk_countries (country_name, list_name, begin_date, created_on, is_enabled)
                VALUES (%s, %s, NOW(), NOW(), true)
                ON CONFLICT DO NOTHING
            """, (row["country_name"], int(row["list_name"])))
            inserted += cur.rowcount
        else:
            inserted += 1
    return inserted, len(rows) - inserted


def inject_criticality_levels(cur, rows, dry_run=False):
    """Inject criticality levels."""
    inserted = 0
    for row in rows:
        if not dry_run:
            cur.execute("""
                INSERT INTO criticality_levels (name, threshold_min, threshold_max, color, created_on, is_enabled)
                VALUES (%s, %s, %s, %s, NOW(), true)
                ON CONFLICT DO NOTHING
            """, (row["name"], int(row["threshold_min"]), int(row["threshold_max"]), row["color"]))
            inserted += cur.rowcount
        else:
            inserted += 1
    return inserted, len(rows) - inserted


def inject_recertification(cur, rows, dry_run=False):
    """Inject recertification frequencies."""
    inserted = 0
    for row in rows:
        if not dry_run and exists(cur, "recertification_frequency", "name = %s", (row["name"],)):
            continue
        if not dry_run:
            cur.execute("""
                INSERT INTO recertification_frequency (
                    name, description,
                    first_recertification, first_recertification_unit,
                    periodic_recertification, periodic_recertification_unit,
                    reconciliation_time, reconciliation_time_unit,
                    created_on, is_enabled)
                VALUES (%s, %s, %s, 3, %s, 3, %s, 3, NOW(), true)
            """, (row["name"], row["description"],
                  int(row["first_recertification"]),
                  int(row["periodic_recertification"]),
                  int(row["reconciliation_time"])))
        inserted += 1
    return inserted, len(rows) - inserted


def inject_reports(cur, rows, dry_run=False):
    """Inject report definitions."""
    inserted = 0
    for row in rows:
        if not dry_run:
            cur.execute("""
                INSERT INTO report (name, type, created_on, is_enabled)
                VALUES (%s, %s, NOW(), true)
                ON CONFLICT DO NOTHING
            """, (row["name"], row["type"]))
            inserted += cur.rowcount
        else:
            inserted += 1
    return inserted, len(rows) - inserted


def inject_roles(cur, rows, dry_run=False):
    """Inject role definitions."""
    inserted = 0
    for row in rows:
        if not dry_run:
            cur.execute("""
                INSERT INTO roles (name, type, application_type, data_admin, technical, priorite, created_on, is_enabled)
                VALUES (%s, %s, %s, %s, %s, %s, NOW(), true)
                ON CONFLICT DO NOTHING
            """, (row["name"], row["type"], row["application_type"],
                  row["data_admin"] == "true", row["technical"] == "true",
                  int(row["priorite"])))
            inserted += cur.rowcount
        else:
            inserted += 1
    return inserted, len(rows) - inserted


def inject_workflow_config(cur, rows, dry_run=False):
    """Inject workflow configurations."""
    inserted = 0
    for row in rows:
        if not dry_run and exists(cur, "workflow_config", "workflow_key = %s", (row["workflow_key"],)):
            continue
        if not dry_run:
            cur.execute("""
                INSERT INTO workflow_config (workflow_key, workflow_name, wf_type, tenant, default_config, created_on, is_enabled)
                VALUES (%s, %s, %s, %s, true, NOW(), true)
            """, (row["workflow_key"], row["workflow_name"],
                  int(row["wf_type"]), row["tenant"]))
        inserted += 1
    return inserted, len(rows) - inserted


def inject_customers(cur, rows, dry_run=False):
    """Inject customer records."""
    inserted = 0
    for row in rows:
        if not dry_run and exists(cur, "customers", "eai_id = %s", (row["eai_id"],)):
            continue
        ctype = int(row["customer_type"])
        if not dry_run:
            cur.execute("""
                INSERT INTO customers (
                    eai_id, customer_type, first_name, last_name, business_name, whole_name,
                    nationality, citizenship, birth_date, profession, activity, gender,
                    risk_value, is_pep, is_sanctioned, entity_type,
                    customer_status, created_on, is_enabled, monitored)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                        %s, %s, false, %s, 1, NOW(), true, true)
            """, (
                row["eai_id"], ctype,
                row["first_name"] or None, row["last_name"] or None,
                row["business_name"] or None,
                f"{row['first_name']} {row['last_name']}".strip() if ctype == 0 else row["business_name"],
                row["nationality"], row["citizenship"],
                row["birth_date"] or None, row["profession"] or None,
                row["activity"] or None, row["gender"] or None,
                int(row["risk_value"]), row["is_pep"] == "true",
                row["entity_type"],
            ))
        inserted += 1
    return inserted, len(rows) - inserted


def inject_contracts(cur, rows, dry_run=False):
    """Inject contract records."""
    inserted = 0
    for row in rows:
        if not dry_run and exists(cur, "aml_dm_contract", "num_contract = %s", (row["num_contract"],)):
            continue
        if not dry_run:
            cur.execute("""
                INSERT INTO aml_dm_contract (
                    num_contract, customer_id, product_type, currency,
                    contract_balance, account_status, opened_date,
                    created_on, is_enabled, monitored, suspect)
                VALUES (%s, %s, %s, %s, %s, %s, %s::timestamp, NOW(), true, true, false)
            """, (row["num_contract"], row["customer_eai_id"], row["product_type"],
                  row["currency"], float(row["contract_balance"]),
                  row["account_status"], row["opened_date"]))
        inserted += 1
    return inserted, len(rows) - inserted


def inject_rules(cur, rows, dry_run=False):
    """Inject AML/business/segmentation rules from TSV."""
    inserted = 0
    for row in rows:
        if not dry_run and exists(cur, "rules", "name = %s", (row["name"],)):
            continue
        rtype = int(row["type"])
        score = float(row["score"]) if row["score"] else 0.0
        if not dry_run:
            cur.execute("""
                INSERT INTO rules (
                    name, description, code, type, aml_entity_type,
                    is_expression_language, is_enabled, score, rule_priority,
                    created_by, created_on)
                VALUES (%s, %s, %s, %s, %s, true, true, %s, 1, 1, NOW())
            """, (row["name"], row["description"], row["code"],
                  rtype, row["aml_entity_type"] or None, score))
        inserted += 1
    return inserted, len(rows) - inserted


def inject_thresholds(cur, rows, dry_run=False):
    """Inject threshold entities and values."""
    entities = set(row["threshold_entity_name"] for row in rows)
    for i, name in enumerate(sorted(entities), 1):
        if not dry_run:
            cur.execute("""
                INSERT INTO threshold_entity (name, priority, is_enabled, created_on)
                VALUES (%s, %s, true, NOW())
                ON CONFLICT DO NOTHING
            """, (name, i))

    inserted = 0
    for row in rows:
        long_val = int(row["long_threshold"]) if row["long_threshold"] else None
        dec_val = float(row["decimal_threshold"]) if row["decimal_threshold"] else None
        if not dry_run:
            cur.execute("""
                INSERT INTO threshold_entity_value (
                    category, threshold_entity_name, priority,
                    long_threshold, decimal_threshold,
                    created_on, is_enabled)
                VALUES (%s, %s, %s, %s, %s, NOW(), true)
                ON CONFLICT DO NOTHING
            """, (row["category"], row["threshold_entity_name"],
                  int(row["priority"]), long_val, dec_val))
            inserted += cur.rowcount
        else:
            inserted += 1
    return inserted, len(rows) - inserted


def inject_transactions(cur, rows, dry_run=False):
    """Inject transaction records with relative dates."""
    now = datetime.now()
    inserted = 0
    for row in rows:
        if not dry_run and exists(cur, "aml_dm_transaction", "transaction_id = %s", (row["transaction_id"],)):
            continue
        op_date = now - timedelta(days=int(row["days_ago"]))
        counterparty = row["counterparty_country"] or None
        if not dry_run:
            cur.execute("""
                INSERT INTO aml_dm_transaction (
                    transaction_id, customer_id, contract_id,
                    amount_national_currency, amount_original_currency, currency,
                    is_cash, operation_date, operation_nature,
                    transaction_type, product_type, counterparty_country,
                    created_on, is_enabled, monitored)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, NOW(), true, true)
            """, (row["transaction_id"], row["customer_eai_id"], row["contract_id"],
                  float(row["amount"]), float(row["amount"]), row["currency"],
                  row["is_cash"] == "true", op_date, row["operation_nature"],
                  row["transaction_type"], row["product_type"], counterparty))
        inserted += 1
    return inserted, len(rows) - inserted


def inject_sanctions(cur, rows, dry_run=False):
    """Inject sanctions/PEP list entries (person + name tables)."""
    inserted = 0
    for row in rows:
        if not dry_run:
            if exists(cur, "name", "whole_name = %s", (row["whole_name"],)):
                continue
            cur.execute("""
                INSERT INTO person (person_type, sanction_list_type, created_on, is_enabled)
                VALUES (%s, %s, NOW(), true)
                RETURNING reis_id
            """, (row["person_type"], row["sanction_list_type"]))
            pid = cur.fetchone()[0]
            cur.execute("""
                INSERT INTO name (whole_name, first_name, last_name, name_type, person_id, created_on, is_enabled)
                VALUES (%s, %s, %s, 'PRIMARY', %s, NOW(), true)
            """, (row["whole_name"], row["first_name"], row["last_name"], pid))
        inserted += 1
    return inserted, len(rows) - inserted


def inject_users(cur, rows, dry_run=False):
    """Inject user accounts."""
    pwd_hash = "$2a$10$N9qo8uLOickgx2ZMRZoMye/eDXkB5OLhwiPzTNhUa83Ic28Z/jOyS"
    inserted = 0
    for row in rows:
        if not dry_run and exists(cur, "users", "matriculate = %s", (row["matriculate"],)):
            continue
        if not dry_run:
            cur.execute("""
                INSERT INTO users (first_name, last_name, email, matriculate, password_hash,
                                   local, temporary_password, created_on, is_enabled,
                                   agency_id)
                VALUES (%s, %s, %s, %s, %s, true, true, NOW(), true,
                        (SELECT id FROM agency LIMIT 1))
            """, (row["first_name"], row["last_name"], row["email"],
                  row["matriculate"], pwd_hash))
        inserted += 1
    return inserted, len(rows) - inserted


# ============================================================
# Config artifact handlers (FormIO, BPMN — from module config/)
# ============================================================

def inject_formio(cur, filepath, dry_run=False):
    """
    Inject a FormIO JSON form directly from a .formio.json file.
    Not CSV-based — reads the JSON file and injects into forms table.

    The form code is derived from the filename:
      individual-onboarding.formio.json → individual-onboarding

    Returns: (inserted, skipped)
    """
    filepath = Path(filepath)
    code = filepath.name.replace(".formio.json", "")
    name = code.replace("-", " ").title()

    with open(filepath, "r", encoding="utf-8") as f:
        content = f.read()

    # Parse to validate and get as jsonb
    try:
        form_json = json.loads(content)
    except json.JSONDecodeError as e:
        raise ValueError(f"Invalid JSON in {filepath}: {e}")

    if dry_run:
        print(f"  Would inject form: {name} (code={code}, {len(content)} bytes)")
        return 1, 0

    # Check if form exists by code
    if exists(cur, "forms", "code = %s", (code,)):
        # Update existing form
        cur.execute("""
            UPDATE forms SET content = %s, jsonbcontent = %s::jsonb, name = %s
            WHERE code = %s
        """, (content, content, name, code))
        return 0, 1  # 0 inserted, 1 updated (reported as skipped)

    # Determine entity_type from filename convention
    entity_type = 1 if "corporate" in code or "company" in code or "_pm" in code else 0

    cur.execute("""
        INSERT INTO forms (name, code, content, jsonbcontent, entity_type, type, status, created_on, is_enabled)
        VALUES (%s, %s, %s, %s::jsonb, %s, 0, 1, NOW(), true)
    """, (name, code, content, content, entity_type))
    return 1, 0


def inject_formio_file(cur, rows_unused, dry_run=False, filepath=None):
    """Wrapper for CONFIG_TYPES registry — delegates to inject_formio."""
    if filepath:
        return inject_formio(cur, filepath, dry_run)
    return 0, 0


def deploy_formio(filepath, db_url=None, dry_run=False):
    """
    Deploy a FormIO JSON form to the database.
    Public API for direct file injection (not CSV-based).

    Args:
        filepath: Path to .formio.json file
        db_url: PostgreSQL connection string
        dry_run: Validate without inserting

    Returns:
        dict with success, inserted/updated, form details
    """
    filepath = Path(filepath)
    if not filepath.exists():
        return {"success": False, "error": f"File not found: {filepath}"}
    if not filepath.name.endswith(".formio.json"):
        return {"success": False, "error": f"Expected .formio.json file, got: {filepath.name}"}

    url = db_url or DB_URL
    conn = psycopg2.connect(url)
    conn.autocommit = False
    cur = conn.cursor()

    try:
        inserted, updated = inject_formio(cur, filepath, dry_run)
        if not dry_run:
            conn.commit()
        else:
            conn.rollback()

        code = filepath.name.replace(".formio.json", "")
        return {
            "success": True,
            "action": "inserted" if inserted else "updated",
            "form_code": code,
            "form_name": code.replace("-", " ").title(),
            "file": filepath.name,
        }
    except Exception as e:
        conn.rollback()
        return {"success": False, "error": str(e)}
    finally:
        cur.close()
        conn.close()


def deploy_config_directory(config_dir, db_url=None, dry_run=False):
    """
    Deploy all config artifacts from a module's config/ directory.

    Scans for:
      - config/forms/*.formio.json → forms table
      - config/rules/*.rule.dsl → rules table (future)
      - config/scenarios/*.scenario.dsl → rules table (future)

    Returns:
        list of result dicts
    """
    config_dir = Path(config_dir)
    results = []

    # Deploy FormIO forms
    forms_dir = config_dir / "forms"
    if forms_dir.exists():
        for f in sorted(forms_dir.glob("*.formio.json")):
            result = deploy_formio(f, db_url, dry_run)
            results.append(result)
            status = result.get("action", "error") if result["success"] else f"ERROR: {result.get('error')}"
            print(f"  {f.name}: {status}")

    # Future: deploy DSL rules, BPMN workflows, JRXML reports, etc.
    # rules_dir = config_dir / "rules"
    # scenarios_dir = config_dir / "scenarios"
    # workflows_dir = config_dir / "workflows"

    return results


# ============================================================
# Registry of supported config types
# ============================================================

CONFIG_TYPES = {
    "org-structure":      {"handler": inject_org_structure,      "format": "csv", "description": "Organizational units and agencies"},
    "risk-levels":        {"handler": inject_risk_levels,        "format": "csv", "description": "Risk level definitions (Low/Medium/High)"},
    "risk-entities":      {"handler": inject_risk_entities,      "format": "csv", "description": "Risk entity types with weights"},
    "risk-values":        {"handler": inject_risk_values,        "format": "csv", "description": "Risk values per entity (country, profession, etc.)"},
    "lov":                {"handler": inject_lov,                "format": "csv", "description": "Lists of Values with tag support"},
    "high-risk-countries":{"handler": inject_high_risk_countries,"format": "csv", "description": "FATF high-risk country list"},
    "criticality-levels": {"handler": inject_criticality_levels, "format": "csv", "description": "Alert severity levels"},
    "recertification":    {"handler": inject_recertification,    "format": "csv", "description": "Recertification frequency schedules"},
    "reports":            {"handler": inject_reports,            "format": "csv", "description": "Report definitions"},
    "roles":              {"handler": inject_roles,              "format": "csv", "description": "User role definitions"},
    "workflow-config":    {"handler": inject_workflow_config,    "format": "csv", "description": "Workflow configurations"},
    "customers":          {"handler": inject_customers,          "format": "csv", "description": "Customer records"},
    "contracts":          {"handler": inject_contracts,          "format": "csv", "description": "Contract/account records"},
    "rules":              {"handler": inject_rules,              "format": "tsv", "description": "AML/business/segmentation rules (SpEL DSL)"},
    "thresholds":         {"handler": inject_thresholds,         "format": "csv", "description": "Detection thresholds per segment"},
    "transactions":       {"handler": inject_transactions,       "format": "csv", "description": "Transaction records (relative dates)"},
    "sanctions":          {"handler": inject_sanctions,          "format": "csv", "description": "Sanctions/PEP list entries"},
    "users":              {"handler": inject_users,              "format": "csv", "description": "User accounts"},
    "formio":             {"handler": inject_formio_file,        "format": "json","description": "FormIO form (*.formio.json file)"},
}


# ============================================================
# Public API — used by load-seed.py and future /inject-config
# ============================================================

def inject_config(config_type, filepath, db_url=None, dry_run=False, reset=False):
    """
    Inject a single config file into the database.

    Args:
        config_type: One of CONFIG_TYPES keys
        filepath: Path to CSV/TSV data file
        db_url: PostgreSQL connection string (default: DATABASE_URL env)
        dry_run: If True, validate without inserting

    Returns:
        dict with 'inserted', 'skipped', 'total', 'success'
    """
    if config_type not in CONFIG_TYPES:
        return {"success": False, "error": f"Unknown config type: {config_type}. Use --list-types to see available types."}

    ct = CONFIG_TYPES[config_type]
    filepath = Path(filepath)

    if not filepath.exists():
        return {"success": False, "error": f"File not found: {filepath}"}

    is_json = ct["format"] == "json"
    if is_json:
        rows = []  # JSON handlers (e.g. FormIO) read the file by path, not parsed rows
    else:
        rows = read_tsv(filepath) if ct["format"] == "tsv" else read_csv(filepath)
        if not rows:
            return {"success": True, "inserted": 0, "skipped": 0, "total": 0}

    url = db_url or DB_URL

    try:
        conn = psycopg2.connect(url, connect_timeout=10)
    except psycopg2.OperationalError as e:
        err_msg = str(e).strip()
        if "could not connect" in err_msg or "Connection refused" in err_msg:
            return {"success": False, "error": f"Cannot connect to database. Check that PostgreSQL is running and DATABASE_URL is correct.\n  DATABASE_URL={url}\n  Detail: {err_msg}"}
        elif "authentication failed" in err_msg or "password" in err_msg:
            return {"success": False, "error": f"Database authentication failed. Check username/password in DATABASE_URL.\n  Detail: {err_msg}"}
        elif "does not exist" in err_msg:
            return {"success": False, "error": f"Database does not exist. Check the database name in DATABASE_URL.\n  DATABASE_URL={url}\n  Detail: {err_msg}"}
        else:
            return {"success": False, "error": f"Database connection error: {err_msg}"}

    conn.autocommit = False
    cur = conn.cursor()

    try:
        if is_json:
            inserted, skipped = ct["handler"](cur, rows, dry_run, filepath=filepath)
        elif config_type == "risk-levels":
            inserted, skipped = ct["handler"](cur, rows, dry_run, reset)
        else:
            inserted, skipped = ct["handler"](cur, rows, dry_run)
        if not dry_run:
            conn.commit()
        else:
            conn.rollback()
        return {"success": True, "inserted": inserted, "skipped": skipped, "total": len(rows)}
    except KeyError as e:
        conn.rollback()
        return {"success": False, "error": f"Missing column in CSV: {e}. Check that your CSV headers match the expected format. Use --list-types to see requirements."}
    except psycopg2.errors.UndefinedColumn as e:
        conn.rollback()
        col_info = str(e).strip().split('\n')[0]
        return {"success": False, "error": f"Database schema mismatch: {col_info}\n  The database table may have a different schema than expected. Check column names with: \\d <table_name>"}
    except psycopg2.errors.UndefinedTable as e:
        conn.rollback()
        tbl_info = str(e).strip().split('\n')[0]
        return {"success": False, "error": f"Database table not found: {tbl_info}\n  Ensure the REIS schema is initialized. Check DATABASE_URL points to the correct database."}
    except Exception as e:
        conn.rollback()
        return {"success": False, "error": f"{type(e).__name__}: {e}"}
    finally:
        cur.close()
        conn.close()


def inject_directory(directory, db_url=None, dry_run=False):
    """
    Inject all config files from a directory.
    Files must be named as: {config-type}.csv or {config-type}.tsv

    Returns:
        list of result dicts
    """
    directory = Path(directory)
    results = []

    for filepath in sorted(directory.glob("*.csv")) + sorted(directory.glob("*.tsv")):
        # Derive config type from filename (strip numeric prefix and extension)
        name = filepath.stem
        # Handle numbered files like "01-org-structure"
        if name[0].isdigit() and "-" in name:
            name = name.split("-", 1)[1]

        # Try to find matching config type
        config_type = None
        for ct_name in CONFIG_TYPES:
            if ct_name == name or name.startswith(ct_name) or name.endswith(ct_name):
                config_type = ct_name
                break

        # Also try with filename as-is (e.g., "test-customers" → "customers")
        if not config_type:
            for ct_name in CONFIG_TYPES:
                if ct_name in name:
                    config_type = ct_name
                    break

        if config_type:
            result = inject_config(config_type, filepath, db_url, dry_run)
            result["file"] = filepath.name
            result["config_type"] = config_type
            results.append(result)
            status = f"{result.get('inserted', 0)} inserted" if result["success"] else f"ERROR: {result.get('error', '')}"
            print(f"  {filepath.name}: {status}")
        else:
            print(f"  {filepath.name}: SKIPPED (unknown config type)")

    return results


# ============================================================
# CLI
# ============================================================

def main():
    args = sys.argv[1:]

    if not args or "--help" in args or "-h" in args:
        print(__doc__)
        return

    if "--list-types" in args:
        print("Supported config types:")
        print()
        for name, ct in CONFIG_TYPES.items():
            fmt = ct["format"].upper()
            print(f"  {name:<22} [{fmt}]  {ct['description']}")
        return

    dry_run = "--dry-run" in args
    reset = "--reset" in args
    args = [a for a in args if a not in ("--dry-run", "--reset")]

    if len(args) < 2:
        print("Usage: config-loader.py <config-type> <file.csv> [--dry-run]")
        print("       config-loader.py --list-types")
        sys.exit(1)

    config_type = args[0]
    filepath = args[1]

    print(f"Injecting {config_type} from {filepath}...")
    if dry_run:
        print("  Mode: DRY RUN")

    result = inject_config(config_type, filepath, dry_run=dry_run, reset=reset)

    if result["success"]:
        print(f"  Result: {result['inserted']} inserted, {result['skipped']} skipped (total: {result['total']})")
    else:
        print(f"  ERROR: {result['error']}")
        sys.exit(1)


if __name__ == "__main__":
    main()
