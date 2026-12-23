#!/usr/bin/env python3
"""
aml-indicators-config-checker — Standalone AML configuration verification script
==================================================================================
Compares Reis platform database configuration against an AML SFD specification
(pre-extracted to JSON by Claude) and generates an Excel report.

Two data-source modes are supported:
  • DB mode   — connect directly to PostgreSQL (default)
  • CSV mode  — use CSV exports of the Reis tables (no DB access required)

──────────────────────────────────────────────────────────────────────────────────
DB mode usage:
    python run_checks.py \\
        --db-url "postgresql://user:pass@host:5432/dbname" \\
        --schema reis_client \\
        --spec-json /tmp/aml_spec.json \\
        --out aml_config_check_report.xlsx \\
        --client-name "BankX"

    Environment variable alternative:
        export REIS_DB_URL="postgresql://user:pass@host:5432/dbname"
        python run_checks.py --spec-json /tmp/aml_spec.json ...

CSV mode usage (only rules.csv is required for C1/C2/C3/C6):
    python run_checks.py \\
        --csv-rules          /exports/rules.csv \\
        --csv-threshold      /exports/threshold_entity.csv \\
        --csv-threshold-val  /exports/threshold_entity_value.csv \\
        --csv-scoring        /exports/scoring_level.csv \\
        --spec-json          /tmp/aml_spec.json \\
        --out                aml_config_check_report.xlsx \\
        --client-name        "BankX"

CSV export SQL (validated against live Reis DB schema — run with psql or pgAdmin):
  Replace {schema} with your actual schema (e.g. public, reis_client, …).
  Note: the column `parsed_rule` (bytea) is intentionally excluded — binary data.

  ── Requis — C1 / C2 / C3 / C6 ──────────────────────────────────────────
  \copy (
      SELECT id, name, code, selection_code,
             validation_start_date, validation_end_date,
             is_enabled, score, type,
             aml_entity_type, window_code, scoring_level_id
      FROM {schema}.rules
      ORDER BY type, name
  ) TO 'rules.csv' CSV HEADER;

  ── Optionnel — C4 : seuils (threshold_entity) ───────────────────────────
  \copy (
      SELECT name,
             int_threshold, long_threshold, decimal_threshold,
             percentage_threshold,
             is_enabled, priority
      FROM {schema}.threshold_entity
      ORDER BY name
  ) TO 'threshold_entity.csv' CSV HEADER;

  ── Optionnel — C4 : valeurs de seuil (threshold_entity_value) ────────────
  \copy (
      SELECT threshold_entity_name, category,
             int_threshold, long_threshold, decimal_threshold,
             percentage_threshold,
             is_enabled, priority
      FROM {schema}.threshold_entity_value
      ORDER BY threshold_entity_name, category
  ) TO 'threshold_entity_value.csv' CSV HEADER;

  ── Optionnel — C5 : niveaux de scoring (scoring_level) ──────────────────
  \copy (
      SELECT id, name,
             min_score, max_score, default_score,
             is_enabled
      FROM {schema}.scoring_level
      ORDER BY name
  ) TO 'scoring_level.csv' CSV HEADER;

──────────────────────────────────────────────────────────────────────────────────
Spec JSON format (produced by Claude during interactive mode):
{
  "client_name": "BankX",
  "sfd_file": "BankX_SFD_AML_v2.xlsx",
  "extraction_date": "2026-04-13",
  "segments": [
    {"code": "SEG01", "name": "Particuliers",
     "validation_start_date": "2024-01-01", "validation_end_date": null,
     "is_enabled": true}
  ],
  "indicators": [
    {"code": "IND01", "name": "Virement > seuil", "type_label": "Indicateur AML",
     "selection_code": "type == 'VIR'", "validation_start_date": "2024-01-01",
     "validation_end_date": null, "is_enabled": true, "score": 10}
  ],
  "thresholds": [
    {"name": "THRESHOLD_VIR", "int_threshold": null, "decimal_threshold": 5000.0,
     "long_threshold": null, "percentage_threshold": null,
     "values": [
       {"category": "PARTICULIER", "int_threshold": null,
        "decimal_threshold": 3000.0, "long_threshold": null,
        "percentage_threshold": null}
     ]}
  ],
  "scoring_levels": [
    {"name": "FAIBLE", "min_score": 0, "max_score": 30, "default_score": 0}
  ],
  "extraction_notes": []
}
"""

import argparse
import csv as csv_mod
import json
import os
import re
import sys
import unicodedata
from datetime import datetime
from pathlib import Path

# ---------------------------------------------------------------------------
# Optional dependency: psycopg2 (only needed in DB mode)
# ---------------------------------------------------------------------------
try:
    import psycopg2
    import psycopg2.extras
    _PSYCOPG2_AVAILABLE = True
except ImportError:
    _PSYCOPG2_AVAILABLE = False

# ---------------------------------------------------------------------------
# Required dependency: openpyxl
# ---------------------------------------------------------------------------
try:
    import openpyxl
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    from openpyxl.utils import get_column_letter
except ImportError:
    sys.exit("❌  openpyxl not installed. Run: pip install openpyxl")


# ---------------------------------------------------------------------------
# SQL queries  (DB mode)
# ---------------------------------------------------------------------------

SQL = {
    "rules_type2": """
        SELECT id, name, code,
               validation_start_date::text, validation_end_date::text,
               is_enabled, type
        FROM {schema}.rules
        WHERE type = 2
        ORDER BY name
    """,
    "rules_type35": """
        SELECT r.id, r.name, r.code, r.selection_code,
               r.validation_start_date::text, r.validation_end_date::text,
               r.is_enabled, r.score, r.type, r.aml_entity_type,
               r.window_code, r.scoring_level_id,
               sl.name AS scoring_level_name
        FROM {schema}.rules r
        LEFT JOIN {schema}.scoring_level sl ON sl.id = r.scoring_level_id
        WHERE r.type IN (3, 5)
        ORDER BY r.type, r.name
    """,
    "rules_type35_raw": """
        SELECT code, name, type, is_enabled
        FROM {schema}.rules
        WHERE type IN (3, 5)
        ORDER BY type, code
    """,
    "threshold_entity": """
        SELECT name, int_threshold, long_threshold, decimal_threshold,
               percentage_threshold, is_enabled, priority
        FROM {schema}.threshold_entity ORDER BY name
    """,
    "threshold_entity_value": """
        SELECT threshold_entity_name, category, int_threshold, long_threshold,
               decimal_threshold, percentage_threshold, is_enabled
        FROM {schema}.threshold_entity_value
        ORDER BY threshold_entity_name, category
    """,
    "scoring_level": """
        SELECT id, name, min_score, max_score, default_score, is_enabled
        FROM {schema}.scoring_level ORDER BY name
    """,
    "rules_scores": """
        SELECT r.code, r.name, r.type, r.score AS rule_score,
               sl.name AS scoring_level_name, sl.min_score, sl.max_score,
               CASE
                   WHEN r.score IS NULL THEN 'KO — score NULL'
                   WHEN sl.id IS NULL THEN 'KO — scoring_level non lié'
                   WHEN r.score < sl.min_score
                       THEN 'KO — score < min (' || sl.min_score::text || ')'
                   WHEN r.score > sl.max_score
                       THEN 'KO — score > max (' || sl.max_score::text || ')'
                   ELSE 'OK'
               END AS plage_statut
        FROM {schema}.rules r
        LEFT JOIN {schema}.scoring_level sl ON sl.id = r.scoring_level_id
        WHERE r.type IN (3, 5)
        ORDER BY r.type, r.name
    """,
    "c6_detail": """
        SELECT DISTINCT
            r.id, r.name, r.code, r.aml_entity_type, r.selection_code, r.is_enabled,
            CASE
                WHEN LOWER(r.code) LIKE '%%aggregate%%' THEN 'direct'
                ELSE 'via assignation: ' || ar.name
            END AS detection_type,
            CASE
                WHEN r.selection_code IS NULL THEN 'KO — selection_code NULL'
                WHEN TRIM(r.selection_code) = '' THEN 'KO — selection_code vide'
                ELSE 'OK'
            END AS selection_code_check
        FROM {schema}.rules r
        LEFT JOIN {schema}.rules ar
            ON ar.type = 5
            AND LOWER(ar.code) LIKE '%%aggregate%%'
            AND LOWER(r.code) LIKE '%%' || LOWER(ar.name) || '%%'
        WHERE r.type = 3
          AND LOWER(r.aml_entity_type) IS DISTINCT FROM 'transaction'
          AND (
              LOWER(r.code) LIKE '%%aggregate%%'
              OR ar.id IS NOT NULL
          )
        ORDER BY detection_type, r.name
    """,
}


CORRECTIVE_ACTIONS = {
    "C1": "Corriger noms/codes/dates/is_enabled des règles de segmentation KO",
    "C2": "Corriger les champs incriminés (score, selection_code, dates, is_enabled) sur les indicateurs/assignations KO",
    "C3": "EXTRA: désactiver les indicateurs non prévus. MISSING: créer les indicateurs manquants.",
    "C4": "Mettre à jour threshold_entity / threshold_entity_value pour les entités KO",
    "C5": "Corriger les scores hors plage et aligner les valeurs sur la SPEC",
    "C6": "Renseigner un selection_code valide sur les indicateurs (type=3) KO identifiés",
}


# ---------------------------------------------------------------------------
# CSV loading helpers
# ---------------------------------------------------------------------------

def _parse_bool(v):
    """Parse boolean-like values from CSV (t/f, true/false, 1/0, oui/non …)."""
    if v is None:
        return None
    s = str(v).strip().lower()
    if s in ("true", "1", "yes", "oui", "t", "on"):
        return True
    if s in ("false", "0", "no", "non", "f", "off", ""):
        return False
    return None


def _parse_num(v):
    """Parse numeric value or None from CSV / DB row."""
    if v is None:
        return None
    s = str(v).strip()
    if s == "":
        return None
    try:
        return float(s.replace(",", "."))
    except ValueError:
        return None


def _detect_delimiter(path):
    """Sniff CSV delimiter (comma vs semicolon vs tab)."""
    with open(path, encoding="utf-8-sig", newline="") as f:
        sample = f.read(4096)
    counts = {",": sample.count(","), ";": sample.count(";"), "\t": sample.count("\t")}
    return max(counts, key=counts.get)


def _load_csv(path):
    """
    Load a CSV file into a list of dicts.
    Keys are normalised to lowercase with spaces stripped.
    Handles UTF-8 BOM, comma/semicolon/tab delimiters.
    Returns [] if path is None or file not found.
    """
    if not path:
        return []
    if not os.path.isfile(path):
        print(f"  ⚠️  CSV introuvable : {path}")
        return []

    delim = _detect_delimiter(path)
    rows = []
    with open(path, encoding="utf-8-sig", newline="") as f:
        reader = csv_mod.DictReader(f, delimiter=delim)
        for row in reader:
            rows.append({
                k.strip().lower(): (v.strip() if isinstance(v, str) else v)
                for k, v in row.items()
            })
    return rows


# ---------------------------------------------------------------------------
# Data loading — DB mode
# ---------------------------------------------------------------------------

def _run_sql(cursor, sql, schema):
    cursor.execute(sql.replace("{schema}", schema))
    return [dict(r) for r in cursor.fetchall()]


def fetch_raw_data_from_db(conn, schema):
    """Run all SQL queries and return a unified raw_data dict."""
    with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        return {
            "rules_type2":           _run_sql(cur, SQL["rules_type2"],          schema),
            "rules_type35":          _run_sql(cur, SQL["rules_type35"],          schema),
            "rules_type35_raw":      _run_sql(cur, SQL["rules_type35_raw"],      schema),
            "threshold_entity":      _run_sql(cur, SQL["threshold_entity"],      schema),
            "threshold_entity_value":_run_sql(cur, SQL["threshold_entity_value"],schema),
            "scoring_level":         _run_sql(cur, SQL["scoring_level"],         schema),
            "rules_scores":          _run_sql(cur, SQL["rules_scores"],          schema),
            "c6_detail":             _run_sql(cur, SQL["c6_detail"],             schema),
            "source": "db",
        }


# ---------------------------------------------------------------------------
# Data loading — CSV mode
# ---------------------------------------------------------------------------

def _c6_from_rules_csv(all_rules):
    """
    Replicate the C6 SQL JOIN logic in Python.
    Input: list of normalised rule dicts (all types).
    Returns: list of c6 detail dicts (same shape as DB query result).
    """
    agg_assignations = [
        r for r in all_rules
        if str(r.get("type", "")).strip() == "5"
        and "aggregate" in str(r.get("code", "") or "").lower()
    ]

    seen_ids = set()
    c6_rows = []
    for r in all_rules:
        if str(r.get("type", "")).strip() != "3":
            continue
        if str(r.get("aml_entity_type", "") or "").lower() == "transaction":
            continue

        code_lower = str(r.get("code", "") or "").lower()
        is_direct = "aggregate" in code_lower

        matched_ar = None
        for ar in agg_assignations:
            ar_name = str(ar.get("name", "") or "").lower()
            if ar_name and ar_name in code_lower:
                matched_ar = ar
                break

        if not is_direct and matched_ar is None:
            continue

        rid = r.get("id")
        if rid in seen_ids:
            continue
        seen_ids.add(rid)

        sel = r.get("selection_code")
        if not sel or sel == "":
            sc_check = "KO — selection_code NULL" if sel is None else "KO — selection_code vide"
        else:
            sc_check = "OK"

        c6_rows.append({
            "id":                   r.get("id"),
            "name":                 r.get("name"),
            "code":                 r.get("code"),
            "aml_entity_type":      r.get("aml_entity_type"),
            "selection_code":       sel,
            "is_enabled":           r.get("is_enabled"),
            "detection_type":       "direct" if is_direct
                                    else f"via assignation: {matched_ar.get('name', '')}",
            "selection_code_check": sc_check,
        })

    return sorted(c6_rows, key=lambda x: (x["detection_type"], str(x.get("name", ""))))


def _rules_scores_from_csv(all_rules, scoring_level_rows):
    """
    Replicate C5_rules SQL (rules LEFT JOIN scoring_level) in Python.
    Returns list of dicts matching the DB query shape.
    """
    sl_by_id   = {str(r.get("id", "")).strip(): r for r in scoring_level_rows}
    sl_by_name = {str(r.get("name", "")).strip(): r for r in scoring_level_rows}

    result = []
    for r in all_rules:
        t = str(r.get("type", "")).strip()
        if t not in ("3", "5"):
            continue

        sl_id   = str(r.get("scoring_level_id", "") or "").strip()
        sl_name = str(r.get("scoring_level_name", "") or "").strip()
        sl = sl_by_id.get(sl_id) or sl_by_name.get(sl_name)

        score = _parse_num(r.get("score") or r.get("rule_score"))
        if score is None:
            plage_statut = "KO — score NULL"
        elif sl is None:
            plage_statut = "KO — scoring_level non lié"
        else:
            min_s = _parse_num(sl.get("min_score"))
            max_s = _parse_num(sl.get("max_score"))
            if min_s is not None and score < min_s:
                plage_statut = f"KO — score < min ({min_s})"
            elif max_s is not None and score > max_s:
                plage_statut = f"KO — score > max ({max_s})"
            else:
                plage_statut = "OK"

        result.append({
            "code":               r.get("code"),
            "name":               r.get("name"),
            "type":               int(t) if t.isdigit() else t,
            "rule_score":         score,
            "scoring_level_name": sl.get("name") if sl else None,
            "min_score":          _parse_num(sl.get("min_score")) if sl else None,
            "max_score":          _parse_num(sl.get("max_score")) if sl else None,
            "plage_statut":       plage_statut,
        })
    return result


def _enrich_rules_type35(rules_type35_raw, scoring_level_rows):
    """Add scoring_level_name to raw type-3/5 rules (CSV mode equivalent of the JOIN)."""
    sl_by_id   = {str(r.get("id", "")).strip(): r for r in scoring_level_rows}
    enriched = []
    for r in rules_type35_raw:
        sl_id = str(r.get("scoring_level_id", "") or "").strip()
        sl = sl_by_id.get(sl_id)
        row = dict(r)
        row["scoring_level_name"] = sl.get("name") if sl else None
        # Normalise date fields
        for df in ("validation_start_date", "validation_end_date"):
            v = row.get(df)
            row[df] = str(v)[:10] if v else None
        enriched.append(row)
    return enriched


def fetch_raw_data_from_csv(args):
    """Load all table data from CSV files and return a unified raw_data dict."""
    all_rules = _load_csv(args.csv_rules)
    scoring   = _load_csv(args.csv_scoring)

    # Normalise boolean / numeric fields in rules
    for r in all_rules:
        r["is_enabled"]       = _parse_bool(r.get("is_enabled"))
        r["score"]            = _parse_num(r.get("score"))
        r["type"]             = str(r.get("type", "")).strip()

    # Normalise scoring_level numeric fields
    for s in scoring:
        s["min_score"]     = _parse_num(s.get("min_score"))
        s["max_score"]     = _parse_num(s.get("max_score"))
        s["default_score"] = _parse_num(s.get("default_score"))
        s["is_enabled"]    = _parse_bool(s.get("is_enabled"))

    rules_type2      = [r for r in all_rules if r.get("type") == "2"]
    rules_type35_raw = [r for r in all_rules if r.get("type") in ("3", "5")]
    rules_type35     = _enrich_rules_type35(rules_type35_raw, scoring)

    te_rows  = _load_csv(args.csv_threshold)
    tev_rows = _load_csv(args.csv_threshold_val)
    for r in te_rows:
        for f in ("int_threshold", "long_threshold", "decimal_threshold", "percentage_threshold"):
            r[f] = _parse_num(r.get(f))
        r["is_enabled"] = _parse_bool(r.get("is_enabled"))
    for r in tev_rows:
        for f in ("int_threshold", "long_threshold", "decimal_threshold", "percentage_threshold"):
            r[f] = _parse_num(r.get(f))
        r["is_enabled"] = _parse_bool(r.get("is_enabled"))
        # priority is NOT NULL in Reis DB — normalise to int if present in CSV
        prio = r.get("priority")
        r["priority"] = int(prio) if prio is not None and str(prio).strip().lstrip("-").isdigit() else None

    return {
        "rules_type2":            rules_type2,
        "rules_type35":           rules_type35,
        "rules_type35_raw":       [{"code": r.get("code"), "name": r.get("name"),
                                    "type": r.get("type"), "is_enabled": r.get("is_enabled")}
                                   for r in rules_type35_raw],
        "threshold_entity":       te_rows,
        "threshold_entity_value": tev_rows,
        "scoring_level":          scoring,
        "rules_scores":           _rules_scores_from_csv(all_rules, scoring),
        "c6_detail":              _c6_from_rules_csv(all_rules),
        "source": "csv",
    }


# ---------------------------------------------------------------------------
# Excel style constants
# ---------------------------------------------------------------------------

HDR_FILL  = "1F3864"
WHITE     = "FFFFFF"
OK_FILL   = "C6EFCE"
OK_TEXT   = "006100"
KO_FILL   = "FFC7CE"
KO_TEXT   = "9C0006"
SKIP_FILL = "EDEDED"
SKIP_TEXT = "666666"
GREY_FILL = "D6DCE4"

_thin   = Side(style="thin")
_border = Border(left=_thin, right=_thin, top=_thin, bottom=_thin)


def _hdr(ws, row, values, fill_hex=HDR_FILL, font_color=WHITE):
    fill = PatternFill("solid", fgColor=fill_hex)
    font = Font(bold=True, color=font_color, name="Arial", size=10)
    for col, val in enumerate(values, 1):
        c = ws.cell(row=row, column=col, value=val)
        c.fill = fill
        c.font = font
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        c.border = _border


def _cell(ws, row, col, value, fill_hex=None, font_bold=False, font_color="000000"):
    c = ws.cell(row=row, column=col, value=value)
    if fill_hex:
        c.fill = PatternFill("solid", fgColor=fill_hex)
    c.font = Font(bold=font_bold, color=font_color, name="Arial", size=10)
    c.alignment = Alignment(vertical="center", wrap_text=True)
    c.border = _border
    return c


def _col_width(ws, widths):
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = w


def _status_colors(statut):
    if not statut or statut.startswith("—") or statut.startswith("SKIP"):
        return SKIP_FILL, SKIP_TEXT
    if statut.startswith("OK"):
        return OK_FILL, OK_TEXT
    return KO_FILL, KO_TEXT


# ---------------------------------------------------------------------------
# Comparison helpers
# ---------------------------------------------------------------------------

def _normalize_name(s):
    if not s:
        return ""
    s = str(s).strip().lower()
    s = unicodedata.normalize("NFD", s)
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    return " ".join(s.split())


def _extract_rule_code(row):
    """Return the best-effort short identifier for a Reis `rules` row.

    In the Reis schema, `rules.code` holds the DSL expression body
    (e.g. `customer.entityType == 'PP' and ...`) and is NOT a usable
    identifier. The short identifier lives in `rules.name`, which
    typically follows one of two conventions:
      • `"<CODE> - <libellé>"`  (indicators, e.g. "Esp1 - Cumul mensuel …")
      • `"<CODE>"`              (segmentation, e.g. "PP_S")
    """
    name = str(row.get("name", "") or "").strip()
    if not name:
        return ""
    if " - " in name:
        return name.split(" - ", 1)[0].strip()
    return name


def _match_by_code_or_name(spec_item, db_rows, key_field="code"):
    spec_code = str(spec_item.get("code", "") or "").strip()
    spec_name = str(spec_item.get("name", "") or "").strip()

    # 1. spec.code vs db.<key_field>  (rarely useful on Reis — db.code holds DSL text)
    if spec_code:
        for row in db_rows:
            if str(row.get(key_field, "") or "").strip() == spec_code:
                return row

    # 2. spec.code vs db.name  (Reis convention: identifier lives in rules.name)
    if spec_code:
        for row in db_rows:
            if str(row.get("name", "") or "").strip() == spec_code:
                return row

    # 3. spec.code vs db.name prefix  ("<CODE> - <libellé>" convention, case-insensitive)
    if spec_code:
        code_cf = spec_code.casefold()
        for row in db_rows:
            if _extract_rule_code(row).casefold() == code_cf:
                return row

    # 4. spec.name vs db.name  (exact)
    if spec_name:
        for row in db_rows:
            if str(row.get("name", "") or "").strip() == spec_name:
                return row

    # 5. spec.name vs db.name  (normalised — accent/case-insensitive)
    if spec_name:
        norm_spec = _normalize_name(spec_name)
        for row in db_rows:
            if _normalize_name(str(row.get("name", "") or "")) == norm_spec:
                return row
    return None


def _compare_dates(spec_val, db_val):
    s = (str(spec_val).strip()[:10] if spec_val else None)
    d = (str(db_val).strip()[:10]   if db_val  else None)
    if s and d:
        return (s == d), ("" if s == d else f"Spec={s} DB={d}")
    if not s and not d:
        return True, ""
    if s and not d:
        return False, f"Spec={s} DB=NULL"
    return True, ""   # spec has no date → OK


def _compare_numeric(spec_val, db_val, tolerance=0.001):
    if spec_val is None and db_val is None:
        return True, ""
    if spec_val is None:
        return True, ""    # spec not constrained
    if db_val is None:
        return False, f"Spec={spec_val} DB=NULL"
    try:
        sv, dv = float(spec_val), float(db_val)
        ok = abs(sv - dv) <= tolerance
        return ok, ("" if ok else f"Spec={sv} DB={dv}")
    except (TypeError, ValueError):
        ok = str(spec_val) == str(db_val)
        return ok, ("" if ok else f"Spec={spec_val} DB={db_val}")


# ---------------------------------------------------------------------------
# Per-criterion comparison logic  (unchanged — work on list-of-dicts)
# ---------------------------------------------------------------------------

def compare_c1(spec_segments, db_rows):
    results = []
    spec_codes = {str(s.get("code", "") or "").strip() for s in spec_segments}

    for seg in spec_segments:
        db = _match_by_code_or_name(seg, db_rows)
        if db is None:
            results.append({
                "code_spec": seg.get("code"), "code_db": None,
                "name_spec": seg.get("name"), "name_db": None,
                "start_spec": seg.get("validation_start_date"), "start_db": None,
                "end_spec":   seg.get("validation_end_date"),   "end_db":   None,
                "enabled_spec": seg.get("is_enabled"),          "enabled_db": None,
                "statut": "KO — MISSING (absent de la DB)",
            })
            continue

        issues = []
        ok_s, d_s = _compare_dates(seg.get("validation_start_date"), db.get("validation_start_date"))
        if not ok_s: issues.append(f"date_début: {d_s}")
        ok_e, d_e = _compare_dates(seg.get("validation_end_date"), db.get("validation_end_date"))
        if not ok_e: issues.append(f"date_fin: {d_e}")
        spec_en = bool(seg.get("is_enabled", True))
        db_en   = bool(db.get("is_enabled") or False)
        if spec_en != db_en:
            issues.append(f"is_enabled: Spec={spec_en} DB={db_en}")

        results.append({
            "code_spec": seg.get("code"), "code_db": db.get("code"),
            "name_spec": seg.get("name"), "name_db": db.get("name"),
            "start_spec": seg.get("validation_start_date"),
            "start_db":   db.get("validation_start_date"),
            "end_spec":   seg.get("validation_end_date"),
            "end_db":     db.get("validation_end_date"),
            "enabled_spec": seg.get("is_enabled"), "enabled_db": db.get("is_enabled"),
            "statut": "OK" if not issues else "KO — " + "; ".join(issues),
        })

    for db_row in db_rows:
        # Compare against the short identifier extracted from db.name, NOT db.code
        # (db.code carries the DSL body, not a usable identifier).
        if _extract_rule_code(db_row) not in spec_codes:
            results.append({
                "code_spec": None, "code_db": db_row.get("code"),
                "name_spec": None, "name_db": db_row.get("name"),
                "start_spec": None, "start_db": db_row.get("validation_start_date"),
                "end_spec":   None, "end_db":   db_row.get("validation_end_date"),
                "enabled_spec": None, "enabled_db": db_row.get("is_enabled"),
                "statut": "KO — EXTRA (non prévu dans SPEC)",
            })
    return results


def compare_c2(spec_indicators, db_rows):
    results = []
    for ind in spec_indicators:
        db = _match_by_code_or_name(ind, db_rows)
        if db is None:
            results.append({
                "code": ind.get("code"), "name_spec": ind.get("name"), "name_db": None,
                "type_label": ind.get("type_label", ""), "db_type": None,
                "sel_spec": ind.get("selection_code"), "sel_db": None,
                "score_spec": ind.get("score"), "score_db": None,
                "start_spec": ind.get("validation_start_date"), "start_db": None,
                "end_spec":   ind.get("validation_end_date"),   "end_db":   None,
                "enabled_spec": ind.get("is_enabled"), "enabled_db": None,
                "statut": "KO — MISSING (absent de la DB)",
            })
            continue

        issues = []
        ok_s, d_s = _compare_dates(ind.get("validation_start_date"), db.get("validation_start_date"))
        if not ok_s: issues.append(f"date_début: {d_s}")
        ok_e, d_e = _compare_dates(ind.get("validation_end_date"), db.get("validation_end_date"))
        if not ok_e: issues.append(f"date_fin: {d_e}")
        spec_en = bool(ind.get("is_enabled", True))
        db_en   = bool(db.get("is_enabled") or False)
        if spec_en != db_en:
            issues.append(f"is_enabled: Spec={spec_en} DB={db_en}")
        if ind.get("score") is not None:
            ok_sc, d_sc = _compare_numeric(ind.get("score"),
                                           db.get("score") or db.get("rule_score"), tolerance=0)
            if not ok_sc: issues.append(f"score: {d_sc}")
        if ind.get("selection_code"):
            db_sel = str(db.get("selection_code") or "").strip()
            if not db_sel:
                issues.append("selection_code: vide/NULL en DB")

        db_type_val = db.get("type")
        db_type_label = (
            "Indicateur AML" if str(db_type_val) == "3"
            else "Règle d'assignation" if str(db_type_val) == "5"
            else str(db_type_val)
        )
        results.append({
            "code": ind.get("code"),
            "name_spec": ind.get("name"), "name_db": db.get("name"),
            "type_label": ind.get("type_label", ""), "db_type": db_type_label,
            "sel_spec": ind.get("selection_code"), "sel_db": db.get("selection_code"),
            "score_spec": ind.get("score"),
            "score_db":   db.get("score") or db.get("rule_score"),
            "start_spec": ind.get("validation_start_date"),
            "start_db":   db.get("validation_start_date"),
            "end_spec":   ind.get("validation_end_date"),
            "end_db":     db.get("validation_end_date"),
            "enabled_spec": ind.get("is_enabled"), "enabled_db": db.get("is_enabled"),
            "statut": "OK" if not issues else "KO — " + "; ".join(issues),
        })
    return results


def compare_c3(spec_indicators, db_rows):
    # Match on the short identifier extracted from db.name, NOT on db.code
    # (Reis's rules.code holds the DSL body, not a usable identifier).
    spec_codes = {str(i.get("code", "") or "").strip() for i in spec_indicators}
    db_codes   = {_extract_rule_code(r) for r in db_rows}
    extra   = [r for r in db_rows
               if _extract_rule_code(r) not in spec_codes]
    missing = [i for i in spec_indicators
               if str(i.get("code", "") or "").strip() not in db_codes]
    return extra, missing


def compare_c4(spec_thresholds, db_headers, db_values):
    results = []
    db_header_map = {str(r["name"]).strip(): r for r in db_headers}
    db_value_map  = {
        (str(r["threshold_entity_name"]).strip(), str(r.get("category","") or "").strip()): r
        for r in db_values
    }

    for spec_te in spec_thresholds:
        te_name = str(spec_te.get("name", "") or "").strip()
        db_te   = db_header_map.get(te_name)
        for field in ("int_threshold", "decimal_threshold", "long_threshold", "percentage_threshold"):
            tol = 0.001 if "decimal" in field or "percentage" in field else 0
            sv  = spec_te.get(field)
            dv  = db_te.get(field) if db_te else None
            ok, detail = _compare_numeric(sv, dv, tolerance=tol)
            results.append({
                "entity":   te_name, "category": "(header)", "champ": field,
                "val_spec": sv,      "val_db":   dv,
                "statut":   "OK" if ok else f"KO — {detail}",
            })
        for spec_val_row in spec_te.get("values", []):
            cat        = str(spec_val_row.get("category", "") or "").strip()
            db_val_row = db_value_map.get((te_name, cat))
            for field in ("int_threshold", "decimal_threshold", "long_threshold", "percentage_threshold"):
                tol = 0.001 if "decimal" in field or "percentage" in field else 0
                sv  = spec_val_row.get(field)
                dv  = db_val_row.get(field) if db_val_row else None
                ok, detail = _compare_numeric(sv, dv, tolerance=tol)
                results.append({
                    "entity": te_name, "category": cat, "champ": field,
                    "val_spec": sv, "val_db": dv,
                    "statut": "OK" if ok else f"KO — {detail}",
                })
    return results


def compare_c5_levels(spec_levels, db_levels):
    results = []
    db_map = {str(r["name"]).strip(): r for r in db_levels}
    for sl in spec_levels:
        sl_name = str(sl.get("name", "") or "").strip()
        db = db_map.get(sl_name)
        if db is None:
            results.append({
                "name": sl_name,
                "min_spec": sl.get("min_score"), "min_db": None,
                "max_spec": sl.get("max_score"), "max_db": None,
                "default_spec": sl.get("default_score"), "default_db": None,
                "statut": "KO — MISSING",
            })
            continue
        issues = []
        for sk, dk in [("min_score","min_score"),("max_score","max_score"),
                       ("default_score","default_score")]:
            ok, detail = _compare_numeric(sl.get(sk), db.get(dk), tolerance=0)
            if not ok: issues.append(f"{sk}: {detail}")
        results.append({
            "name": sl_name,
            "min_spec": sl.get("min_score"), "min_db": db.get("min_score"),
            "max_spec": sl.get("max_score"), "max_db": db.get("max_score"),
            "default_spec": sl.get("default_score"), "default_db": db.get("default_score"),
            "statut": "OK" if not issues else "KO — " + "; ".join(issues),
        })
    return results


# ---------------------------------------------------------------------------
# Unified execute_checks  (works on pre-loaded raw_data — DB or CSV)
# ---------------------------------------------------------------------------

def execute_checks(raw_data, spec, args):
    results = {}
    source  = raw_data.get("source", "db")

    spec_segments   = spec.get("segments",      [])
    spec_indicators = spec.get("indicators",     [])
    spec_thresholds = spec.get("thresholds",     [])
    spec_levels     = spec.get("scoring_levels", [])

    # ── C1 ───────────────────────────────────────────────────────────────────
    if spec_segments:
        c1_detail = compare_c1(spec_segments, raw_data["rules_type2"])
        nb_ko = sum(1 for r in c1_detail if not r["statut"].startswith("OK"))
        results["C1_detail"] = c1_detail
        results["C1"] = {
            "statut": "OK" if nb_ko == 0 else f"KO — {nb_ko} ligne(s) KO",
            "detail": f"{nb_ko} KO / {len(c1_detail)} segments analysés",
        }
        print(f"  [C1]  {'✅' if nb_ko==0 else '❌'}  {results['C1']['statut']}")
    else:
        results["C1"] = {"statut": "SKIP — segments absents du SFD", "detail": ""}
        results["C1_detail"] = []
        print("  [C1]  —  ignoré (spec absente)")

    # ── C2 ───────────────────────────────────────────────────────────────────
    if spec_indicators:
        c2_detail = compare_c2(spec_indicators, raw_data["rules_type35"])
        nb_ko = sum(1 for r in c2_detail if not r["statut"].startswith("OK"))
        results["C2_detail"] = c2_detail
        results["C2"] = {
            "statut": "OK" if nb_ko == 0 else f"KO — {nb_ko} indicateur(s)/assignation(s) KO",
            "detail": f"{nb_ko} KO / {len(c2_detail)} règles analysées",
        }
        print(f"  [C2]  {'✅' if nb_ko==0 else '❌'}  {results['C2']['statut']}")
    else:
        results["C2"] = {"statut": "SKIP — indicateurs absents du SFD", "detail": ""}
        results["C2_detail"] = []
        print("  [C2]  —  ignoré (spec absente)")

    # ── C3 ───────────────────────────────────────────────────────────────────
    if spec_indicators:
        extra, missing = compare_c3(spec_indicators, raw_data["rules_type35_raw"])
        nb_issues = len(extra) + len(missing)
        results["C3_extra"]   = extra
        results["C3_missing"] = missing
        results["C3"] = {
            "statut": "OK" if nb_issues == 0 else f"KO — {len(extra)} EXTRA, {len(missing)} MISSING",
            "detail": f"{len(extra)} extra / {len(missing)} manquants",
        }
        print(f"  [C3]  {'✅' if nb_issues==0 else '❌'}  {results['C3']['statut']}")
    else:
        results["C3"] = {"statut": "SKIP — indicateurs absents du SFD", "detail": ""}
        results["C3_extra"]   = []
        results["C3_missing"] = []
        print("  [C3]  —  ignoré (spec absente)")

    # ── C4 ───────────────────────────────────────────────────────────────────
    if spec_thresholds:
        if raw_data["threshold_entity"]:
            c4_detail = compare_c4(spec_thresholds,
                                   raw_data["threshold_entity"],
                                   raw_data["threshold_entity_value"])
            nb_ko = sum(1 for r in c4_detail if not r["statut"].startswith("OK"))
            results["C4_detail"] = c4_detail
            results["C4"] = {
                "statut": "OK" if nb_ko == 0 else f"KO — {nb_ko} champ(s) KO",
                "detail": f"{nb_ko} KO / {len(c4_detail)} champs analysés",
            }
            print(f"  [C4]  {'✅' if nb_ko==0 else '❌'}  {results['C4']['statut']}")
        else:
            skp_msg = ("SKIP — threshold CSV non fourni" if source == "csv"
                       else "SKIP — table threshold_entity vide")
            results["C4"] = {"statut": skp_msg, "detail": ""}
            results["C4_detail"] = []
            print(f"  [C4]  —  {skp_msg}")
    else:
        results["C4"] = {"statut": "SKIP — seuils absents du SFD", "detail": ""}
        results["C4_detail"] = []
        print("  [C4]  —  ignoré (spec absente)")

    # ── C5 ───────────────────────────────────────────────────────────────────
    c5_levels = compare_c5_levels(spec_levels, raw_data["scoring_level"]) if spec_levels else []

    spec_score_map = {
        str(i.get("code", "") or "").strip(): i.get("score")
        for i in spec_indicators
    }
    c5_rules_detail = []
    for row in raw_data["rules_scores"]:
        code       = str(row.get("code", "") or "").strip()
        score_spec = spec_score_map.get(code)
        statut     = row.get("plage_statut", "OK")
        if score_spec is not None:
            ok_sc, d_sc = _compare_numeric(score_spec,
                                           row.get("rule_score") or row.get("score"),
                                           tolerance=0)
            if not ok_sc:
                statut = f"KO — score: {d_sc}"
            elif not (row.get("plage_statut", "OK") or "OK").startswith("OK"):
                statut = row["plage_statut"]
        row["score_spec"] = score_spec
        row["statut"]     = statut
        c5_rules_detail.append(row)

    nb_ko_levels = sum(1 for r in c5_levels      if not r["statut"].startswith("OK"))
    nb_ko_rules  = sum(1 for r in c5_rules_detail if not str(r.get("statut","OK")).startswith("OK"))
    nb_ko_total  = nb_ko_levels + nb_ko_rules

    results["C5_levels"]       = c5_levels
    results["C5_rules_detail"] = c5_rules_detail
    results["C5"] = {
        "statut": "OK" if nb_ko_total == 0
                  else f"KO — {nb_ko_levels} niveau(x) + {nb_ko_rules} règle(s) KO",
        "detail": f"{nb_ko_levels} niveaux KO / {nb_ko_rules} règles KO",
    }
    print(f"  [C5]  {'✅' if nb_ko_total==0 else '❌'}  {results['C5']['statut']}")

    # ── C6 ───────────────────────────────────────────────────────────────────
    db_c6  = raw_data["c6_detail"]
    nb_ko  = sum(1 for r in db_c6 if not str(r.get("selection_code_check","OK")).startswith("OK"))
    results["C6_detail"] = db_c6
    results["C6"] = {
        "statut": "OK" if nb_ko == 0 else f"KO — {nb_ko} indicateur(s) sans selection_code",
        "detail": f"{nb_ko} KO / {len(db_c6)} indicateurs à agrégation",
    }
    print(f"  [C6]  {'✅' if nb_ko==0 else '❌'}  {results['C6']['statut']}")

    return results


# ---------------------------------------------------------------------------
# Report generation  (unchanged)
# ---------------------------------------------------------------------------

def build_report(results, spec, args, out_path):
    wb        = openpyxl.Workbook()
    now_str   = datetime.now().strftime("%Y-%m-%d %H:%M")
    client    = args.client_name or spec.get("client_name", "—")
    sfd_file  = spec.get("sfd_file", "—")
    data_src  = getattr(args, "csv_rules", None) and "CSV" or "PostgreSQL DB"

    CRIT_META = {
        "C1": ("Règles de segmentation",           "rules (type=2)"),
        "C2": ("Indicateurs AML et assignations",  "rules (type=3, 5)"),
        "C3": ("Exclusivité des indicateurs",      "rules (type=3, 5)"),
        "C4": ("Seuils configurés",                "threshold_entity, threshold_entity_value"),
        "C5": ("Scores et niveaux de scoring",     "scoring_level, rules (type=3, 5)"),
        "C6": ("Règles de sélection — agrégation", "rules (type=3)"),
    }

    # ── Sheet 1: Résumé ──────────────────────────────────────────────────────
    ws = wb.active
    ws.title = "Résumé"
    ws.row_dimensions[1].height = 30
    _hdr(ws, 1, ["Critère", "Description", "Tables", "Statut",
                 "Nb KO / Détail", "Action corrective"])

    ok_count = ko_count = skip_count = 0
    for r_idx, crit_id in enumerate(["C1","C2","C3","C4","C5","C6"], 2):
        ws.row_dimensions[r_idx].height = 22
        res    = results.get(crit_id, {"statut": "SKIP — non exécuté", "detail": ""})
        statut = res.get("statut", "—")
        fill, ftxt = _status_colors(statut)
        if   statut.startswith("OK"):   ok_count   += 1
        elif statut.startswith("SKIP") or statut.startswith("—"): skip_count += 1
        else: ko_count += 1

        label, tables = CRIT_META[crit_id]
        action = CORRECTIVE_ACTIONS.get(crit_id, "") if not statut.startswith("OK") else ""
        _cell(ws, r_idx, 1, crit_id, fill, font_bold=True, font_color=ftxt)
        _cell(ws, r_idx, 2, label,   fill, font_color=ftxt)
        _cell(ws, r_idx, 3, tables,  fill, font_color=ftxt)
        _cell(ws, r_idx, 4, statut,  fill, font_bold=True, font_color=ftxt)
        _cell(ws, r_idx, 5, res.get("detail", ""), fill, font_color=ftxt)
        _cell(ws, r_idx, 6, action,  fill, font_color=ftxt)

    _col_width(ws, [10, 34, 38, 30, 40, 65])
    ws.freeze_panes = "A2"

    gap = 10
    ws.cell(row=gap,     column=1, value="RÉSULTAT GLOBAL").font = Font(bold=True, size=12)
    ws.cell(row=gap + 1, column=1, value=f"✅  OK    : {ok_count} / 6")
    ws.cell(row=gap + 2, column=1, value=f"❌  KO    : {ko_count} / 6")
    ws.cell(row=gap + 3, column=1, value=f"—   Ignorés : {skip_count} / 6")
    ws.cell(row=gap + 5, column=1, value=f"Date exécution : {now_str}")
    ws.cell(row=gap + 6, column=1, value=f"Client         : {client}")
    ws.cell(row=gap + 7, column=1, value=f"SFD            : {sfd_file}")
    ws.cell(row=gap + 8, column=1, value=f"Source données : {data_src}")
    # Show the Postgres schema actually queried so reviewers can audit it
    # against the project.yaml setting. Only meaningful in DB mode.
    if data_src == "PostgreSQL DB":
        ws.cell(row=gap + 9, column=1,
                value=f"Schéma DB      : {getattr(args, 'schema', None) or 'public'}")

    # ── Sheet 2: C1 ─────────────────────────────────────────────────────────
    ws2 = wb.create_sheet("C1 Segmentation")
    _hdr(ws2, 1, ["Code Spec","Code DB","Nom Spec","Nom DB",
                  "Date début Spec","Date début DB","Date fin Spec","Date fin DB",
                  "Enabled Spec","Enabled DB","Statut"])
    for r_idx, row in enumerate(results.get("C1_detail", []), 2):
        fill, ftxt = _status_colors(row["statut"])
        vals = [row["code_spec"], row["code_db"], row["name_spec"], row["name_db"],
                row["start_spec"], str(row["start_db"] or "") if row["start_db"] else None,
                row["end_spec"],   str(row["end_db"]   or "") if row["end_db"]   else None,
                str(row["enabled_spec"]) if row["enabled_spec"] is not None else None,
                str(row["enabled_db"])   if row["enabled_db"]   is not None else None,
                row["statut"]]
        for col, v in enumerate(vals, 1):
            _cell(ws2, r_idx, col, v, fill, font_bold=(col == 11), font_color=ftxt)
    _col_width(ws2, [14,14,28,28,16,16,16,16,12,12,44])
    ws2.freeze_panes = "A2"

    # ── Sheet 3: C2 ─────────────────────────────────────────────────────────
    ws3 = wb.create_sheet("C2 Indicateurs")
    _hdr(ws3, 1, ["Code","Nom Spec","Nom DB","Type Spec","Type DB",
                  "Sel. Code Spec","Sel. Code DB",
                  "Score Spec","Score DB",
                  "Date début Spec","Date début DB","Date fin Spec","Date fin DB",
                  "Enabled Spec","Enabled DB","Statut"])
    for r_idx, row in enumerate(results.get("C2_detail", []), 2):
        fill, ftxt = _status_colors(row["statut"])
        vals = [row["code"], row["name_spec"], row["name_db"],
                row["type_label"], row["db_type"],
                row["sel_spec"], row["sel_db"],
                row["score_spec"], row["score_db"],
                row["start_spec"],
                str(row["start_db"] or "") if row["start_db"] else None,
                row["end_spec"],
                str(row["end_db"] or "") if row["end_db"] else None,
                str(row["enabled_spec"]) if row["enabled_spec"] is not None else None,
                str(row["enabled_db"])   if row["enabled_db"]   is not None else None,
                row["statut"]]
        for col, v in enumerate(vals, 1):
            _cell(ws3, r_idx, col, v, fill, font_bold=(col == 16), font_color=ftxt)
    _col_width(ws3, [14,28,28,20,20,30,30,10,10,16,16,16,16,12,12,44])
    ws3.freeze_panes = "A2"

    # ── Sheet 4: C3 ─────────────────────────────────────────────────────────
    ws4 = wb.create_sheet("C3 Exclusivité")
    extra   = results.get("C3_extra",   [])
    missing = results.get("C3_missing", [])
    ws4.cell(row=1, column=1,
             value="EXTRA — En DB, non prévu dans SPEC").font = Font(bold=True, size=11)
    _hdr(ws4, 2, ["Code","Nom","Type","is_enabled"], fill_hex=KO_FILL, font_color=KO_TEXT)
    for r_idx, row in enumerate(extra, 3):
        type_lbl = "Indicateur AML" if str(row.get("type","")) == "3" else "Règle d'assignation"
        _cell(ws4, r_idx, 1, row.get("code"),      KO_FILL, font_color=KO_TEXT)
        _cell(ws4, r_idx, 2, row.get("name"),      KO_FILL, font_color=KO_TEXT)
        _cell(ws4, r_idx, 3, type_lbl,             KO_FILL, font_color=KO_TEXT)
        _cell(ws4, r_idx, 4, str(row.get("is_enabled")), KO_FILL, font_color=KO_TEXT)
    sep = max(len(extra) + 5, 5)
    ws4.cell(row=sep, column=1,
             value="MISSING — Dans SPEC, absent de la DB").font = Font(bold=True, size=11)
    _hdr(ws4, sep + 1, ["Code","Nom","Type Spec"], fill_hex=KO_FILL, font_color=KO_TEXT)
    for r_idx, row in enumerate(missing, sep + 2):
        _cell(ws4, r_idx, 1, row.get("code"),           KO_FILL, font_color=KO_TEXT)
        _cell(ws4, r_idx, 2, row.get("name"),           KO_FILL, font_color=KO_TEXT)
        _cell(ws4, r_idx, 3, row.get("type_label",""),  KO_FILL, font_color=KO_TEXT)
    if not extra and not missing:
        ws4.cell(row=3, column=1,
                 value="✅  Aucun écart — tous les indicateurs DB correspondent à la SPEC")
    _col_width(ws4, [20,40,24,12])

    # ── Sheet 5: C4 ─────────────────────────────────────────────────────────
    ws5 = wb.create_sheet("C4 Seuils")
    _hdr(ws5, 1, ["Entité (threshold)","Catégorie","Champ",
                  "Valeur Spec","Valeur DB","Statut"])
    for r_idx, row in enumerate(results.get("C4_detail", []), 2):
        fill, ftxt = _status_colors(row["statut"])
        _cell(ws5, r_idx, 1, row["entity"],   fill, font_color=ftxt)
        _cell(ws5, r_idx, 2, row["category"], fill, font_color=ftxt)
        _cell(ws5, r_idx, 3, row["champ"],    fill, font_color=ftxt)
        _cell(ws5, r_idx, 4, row["val_spec"], fill, font_color=ftxt)
        _cell(ws5, r_idx, 5, row["val_db"],   fill, font_color=ftxt)
        _cell(ws5, r_idx, 6, row["statut"],   fill, font_bold=True, font_color=ftxt)
    _col_width(ws5, [32,20,28,16,16,44])
    ws5.freeze_panes = "A2"

    # ── Sheet 6: C5 ─────────────────────────────────────────────────────────
    ws6 = wb.create_sheet("C5 Scores")
    ws6.cell(row=1, column=1, value="Scoring Levels").font = Font(bold=True, size=11)
    _hdr(ws6, 2, ["Nom","Min Spec","Min DB","Max Spec","Max DB",
                  "Default Spec","Default DB","Statut"])
    for r_idx, row in enumerate(results.get("C5_levels", []), 3):
        fill, ftxt = _status_colors(row["statut"])
        vals = [row["name"], row["min_spec"], row["min_db"],
                row["max_spec"], row["max_db"],
                row["default_spec"], row["default_db"], row["statut"]]
        for col, v in enumerate(vals, 1):
            _cell(ws6, r_idx, col, v, fill, font_bold=(col == 8), font_color=ftxt)
    sep6 = max(len(results.get("C5_levels", [])) + 5, 6)
    ws6.cell(row=sep6, column=1,
             value="Scores des règles (type=3/5)").font = Font(bold=True, size=11)
    _hdr(ws6, sep6 + 1, ["Code","Nom","Type","Score Spec","Score DB",
                          "Scoring Level","Min","Max","Plage OK?","Statut"])
    for r_idx, row in enumerate(results.get("C5_rules_detail", []), sep6 + 2):
        fill, ftxt = _status_colors(str(row.get("statut","OK")))
        type_lbl = "Indicateur AML" if str(row.get("type","")) == "3" else "Règle d'assignation"
        vals = [row.get("code"), row.get("name"), type_lbl,
                row.get("score_spec"), row.get("rule_score") or row.get("score"),
                row.get("scoring_level_name"), row.get("min_score"), row.get("max_score"),
                row.get("plage_statut"), row.get("statut","OK")]
        for col, v in enumerate(vals, 1):
            _cell(ws6, r_idx, col, v, fill, font_bold=(col == 10), font_color=ftxt)
    _col_width(ws6, [16,32,20,12,12,22,8,8,32,44])
    ws6.freeze_panes = "A2"

    # ── Sheet 7: C6 ─────────────────────────────────────────────────────────
    ws7 = wb.create_sheet("C6 Agrégation")
    _hdr(ws7, 1, ["ID","Nom","aml_entity_type","Detection type",
                  "Selection Code","is_enabled","Statut"])
    for r_idx, row in enumerate(results.get("C6_detail", []), 2):
        statut = row.get("selection_code_check", "—")
        fill, ftxt = _status_colors(statut)
        _cell(ws7, r_idx, 1, row.get("id"),              fill, font_color=ftxt)
        _cell(ws7, r_idx, 2, row.get("name"),            fill, font_color=ftxt)
        _cell(ws7, r_idx, 3, row.get("aml_entity_type"), fill, font_color=ftxt)
        _cell(ws7, r_idx, 4, row.get("detection_type"),  fill, font_color=ftxt)
        _cell(ws7, r_idx, 5, row.get("selection_code"),  fill, font_color=ftxt)
        _cell(ws7, r_idx, 6, str(row.get("is_enabled")), fill, font_color=ftxt)
        _cell(ws7, r_idx, 7, statut, fill, font_bold=True, font_color=ftxt)
    if not results.get("C6_detail"):
        ws7.cell(row=2, column=1,
                 value="✅  Aucun indicateur à agrégation détecté (ou tous avec aml_entity_type=transaction)")
    _col_width(ws7, [8,32,18,36,40,12,36])
    ws7.freeze_panes = "A2"

    wb.save(out_path)
    return ok_count, ko_count, skip_count


# ---------------------------------------------------------------------------
# SFD Excel auto-extraction
# ---------------------------------------------------------------------------

def _norm_col(s):
    """Normalise a column header: remove accents, lowercase, replace non-alnum with '_'."""
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "_", s.lower()).strip("_")


def _find_col(headers, candidates):
    """
    Find the best matching header for a list of candidate names.
    First tries exact normalised match, then substring match.
    Returns the original header string or None.
    """
    norm_map = {_norm_col(h): h for h in headers if h}
    for c in candidates:
        nc = _norm_col(c)
        if nc in norm_map:
            return norm_map[nc]
    # Substring fallback
    for c in candidates:
        nc = _norm_col(c)
        for nh, h in norm_map.items():
            if nc and (nc in nh or nh in nc):
                return h
    return None


def _parse_date_sfd(v):
    """Parse a date value from an SFD cell (datetime, date, string in various formats)."""
    if v is None:
        return None
    if hasattr(v, "strftime"):                         # datetime / date object from openpyxl
        return v.strftime("%Y-%m-%d")
    s = str(v).strip()
    if not s or s in ("-", "—", "N/A", "n/a"):
        return None
    for fmt in ("%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y", "%d.%m.%Y", "%Y/%m/%d"):
        try:
            return datetime.strptime(s, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return None


def _parse_bool_sfd(v):
    """Parse boolean from SFD cell (Oui/Non/O/N/X/✓/1/0/True/False)."""
    if v is None:
        return None
    s = str(v).strip().lower()
    if s in ("oui", "o", "yes", "y", "x", "✓", "1", "true", "vrai", "actif"):
        return True
    if s in ("non", "n", "no", "0", "false", "faux", "inactif", ""):
        return False
    return None


def _sheet_kw_score(name, keywords):
    """Score a sheet name by how many keywords appear in its normalised form."""
    n = _norm_col(name)
    return sum(1 for k in keywords if _norm_col(k) in n)


def _ws_to_rows(ws):
    """Convert a worksheet to a list of lists of cell values (read-only-safe)."""
    return [[cell.value for cell in row] for row in ws.iter_rows()]


def _extract_segments_from_ws(ws, notes):
    """Extract segmentation rules (type=2) from a worksheet."""
    rows = _ws_to_rows(ws)
    if not rows:
        return []
    # Find first non-empty row to use as header
    hdr_idx = next((i for i, r in enumerate(rows) if any(c for c in r)), 0)
    headers = [str(v or "") for v in rows[hdr_idx]]
    code_c    = _find_col(headers, ["code", "code_regle", "identifiant", "reference"])
    name_c    = _find_col(headers, ["nom", "libelle", "name", "designation", "intitule"])
    start_c   = _find_col(headers, ["date_debut", "debut", "start", "validation_start", "date_start"])
    end_c     = _find_col(headers, ["date_fin", "fin", "end", "validation_end", "date_end"])
    enabled_c = _find_col(headers, ["actif", "enabled", "is_enabled", "statut", "active"])

    if not code_c and not name_c:
        notes.append(f"  ⚠️  Segmentation : colonnes code/nom introuvables dans '{ws.title}'")
        return []

    result = []
    for row in rows[hdr_idx + 1:]:
        d = dict(zip(headers, [v for v in row]))
        code = str(d.get(code_c) or "").strip()
        name = str(d.get(name_c) or "").strip()
        if not code and not name:
            continue
        result.append({
            "code":                  code,
            "name":                  name,
            "validation_start_date": _parse_date_sfd(d.get(start_c)),
            "validation_end_date":   _parse_date_sfd(d.get(end_c)),
            "is_enabled":            _parse_bool_sfd(d.get(enabled_c)) if enabled_c else True,
        })
    return result


def _extract_indicators_from_ws(ws, notes):
    """Extract AML indicator/assignation rules (type=3/5) from a worksheet."""
    rows = _ws_to_rows(ws)
    if not rows:
        return []
    hdr_idx = next((i for i, r in enumerate(rows) if any(c for c in r)), 0)
    headers = [str(v or "") for v in rows[hdr_idx]]

    code_c    = _find_col(headers, ["code", "code_indicateur", "code_regle", "identifiant"])
    name_c    = _find_col(headers, ["nom", "libelle", "name", "designation", "intitule"])
    type_c    = _find_col(headers, ["type", "type_regle", "categorie"])
    score_c   = _find_col(headers, ["score", "note", "valeur_score", "valeur"])
    sel_c     = _find_col(headers, ["selection_code", "code_selection", "selection", "filtre"])
    start_c   = _find_col(headers, ["date_debut", "debut", "start", "validation_start"])
    end_c     = _find_col(headers, ["date_fin", "fin", "end", "validation_end"])
    enabled_c = _find_col(headers, ["actif", "enabled", "is_enabled", "statut", "active"])

    if not code_c and not name_c:
        notes.append(f"  ⚠️  Indicateurs : colonnes code/nom introuvables dans '{ws.title}'")
        return []

    result = []
    for row in rows[hdr_idx + 1:]:
        d = dict(zip(headers, [v for v in row]))
        code = str(d.get(code_c) or "").strip()
        name = str(d.get(name_c) or "").strip()
        if not code and not name:
            continue
        # Determine type label from type column, default to "Indicateur AML"
        type_raw = str(d.get(type_c) or "").strip().lower() if type_c else ""
        if any(k in type_raw for k in ["assign", "5", "aggreg"]):
            type_label = "Assignation"
        else:
            type_label = "Indicateur AML"
        result.append({
            "code":                  code,
            "name":                  name,
            "type_label":            type_label,
            "selection_code":        str(d.get(sel_c) or "").strip() if sel_c else None,
            "score":                 _parse_num(d.get(score_c)) if score_c else None,
            "validation_start_date": _parse_date_sfd(d.get(start_c)),
            "validation_end_date":   _parse_date_sfd(d.get(end_c)),
            "is_enabled":            _parse_bool_sfd(d.get(enabled_c)) if enabled_c else True,
        })
    return result


def _extract_thresholds_from_ws(ws, notes):
    """Extract threshold_entity entries from a worksheet."""
    rows = _ws_to_rows(ws)
    if not rows:
        return []
    hdr_idx = next((i for i, r in enumerate(rows) if any(c for c in r)), 0)
    headers = [str(v or "") for v in rows[hdr_idx]]

    name_c    = _find_col(headers, ["nom", "seuil", "name", "libelle", "entite", "parametre"])
    int_c     = _find_col(headers, ["int_threshold", "seuil_entier", "entier", "integer", "int"])
    long_c    = _find_col(headers, ["long_threshold", "seuil_long", "long"])
    dec_c     = _find_col(headers, ["decimal_threshold", "seuil_decimal", "decimal", "montant", "valeur"])
    pct_c     = _find_col(headers, ["percentage_threshold", "taux", "pourcentage", "percent", "pct"])
    enabled_c = _find_col(headers, ["actif", "enabled", "is_enabled", "statut", "active"])

    if not name_c:
        notes.append(f"  ⚠️  Seuils : colonne nom introuvable dans '{ws.title}'")
        return []

    result = []
    for row in rows[hdr_idx + 1:]:
        d = dict(zip(headers, [v for v in row]))
        name = str(d.get(name_c) or "").strip()
        if not name:
            continue
        result.append({
            "name":                 name,
            "int_threshold":        _parse_num(d.get(int_c))  if int_c  else None,
            "long_threshold":       _parse_num(d.get(long_c)) if long_c else None,
            "decimal_threshold":    _parse_num(d.get(dec_c))  if dec_c  else None,
            "percentage_threshold": _parse_num(d.get(pct_c))  if pct_c  else None,
            "is_enabled":           _parse_bool_sfd(d.get(enabled_c)) if enabled_c else True,
            "values": [],  # threshold_entity_value — not extracted (requires hierarchical format)
        })
    return result


def _extract_scoring_from_ws(ws, notes):
    """Extract scoring_level entries from a worksheet."""
    rows = _ws_to_rows(ws)
    if not rows:
        return []
    hdr_idx = next((i for i, r in enumerate(rows) if any(c for c in r)), 0)
    headers = [str(v or "") for v in rows[hdr_idx]]

    name_c    = _find_col(headers, ["nom", "niveau", "level", "name", "libelle", "risque"])
    min_c     = _find_col(headers, ["score_min", "min_score", "min", "minimum", "borne_inf"])
    max_c     = _find_col(headers, ["score_max", "max_score", "max", "maximum", "borne_sup"])
    def_c     = _find_col(headers, ["score_defaut", "defaut", "default_score", "default", "par_defaut"])

    if not name_c:
        notes.append(f"  ⚠️  Scoring : colonne nom/niveau introuvable dans '{ws.title}'")
        return []

    result = []
    for row in rows[hdr_idx + 1:]:
        d = dict(zip(headers, [v for v in row]))
        name = str(d.get(name_c) or "").strip()
        if not name:
            continue
        result.append({
            "name":          name,
            "min_score":     _parse_num(d.get(min_c)) if min_c else None,
            "max_score":     _parse_num(d.get(max_c)) if max_c else None,
            "default_score": _parse_num(d.get(def_c)) if def_c else None,
        })
    return result


def extract_spec_from_sfd_xlsx(path, client_name=None):
    """
    Best-effort automatic extraction of AML spec from an Excel SFD file.
    Uses heuristic sheet-name and column-name matching.
    Returns a spec dict compatible with the --spec-json JSON format.
    Prints what was found and warns about ambiguities.
    """
    print(f"\n  📄  Extraction SFD Excel : {os.path.basename(path)}")
    wb   = openpyxl.load_workbook(path, read_only=True, data_only=True)
    names = wb.sheetnames
    notes = []

    def _best_sheet(keywords, min_score=1):
        scored = [(s, _sheet_kw_score(s, keywords)) for s in names]
        best = max(scored, key=lambda x: x[1])
        return best[0] if best[1] >= min_score else None

    # ── Sheet detection ────────────────────────────────────────────────────────
    seg_name = _best_sheet(["segment", "segmentation", "perimetre", "perimeter"])
    ind_name = _best_sheet(["indicateur", "indicator", "regle", "aml", "rule"])
    thr_name = _best_sheet(["seuil", "threshold", "limite", "montant", "parametre"])
    scr_name = _best_sheet(["scoring", "score", "niveau", "risque", "level"])

    # Avoid using the same sheet for two sections (pick second best in that case)
    used = set()
    def _pick(candidate):
        if candidate and candidate not in used:
            used.add(candidate)
            return candidate
        return None

    seg_sheet = _pick(seg_name)
    ind_sheet = _pick(ind_name)
    thr_sheet = _pick(thr_name)
    scr_sheet = _pick(scr_name)

    print(f"  Feuilles détectées :")
    print(f"    Segmentation  → '{seg_sheet or '—'}'")
    print(f"    Indicateurs   → '{ind_sheet or '—'}'")
    print(f"    Seuils        → '{thr_sheet or '—'}'")
    print(f"    Scoring       → '{scr_sheet or '—'}'")

    # ── Extractions ───────────────────────────────────────────────────────────
    segments      = _extract_segments_from_ws(wb[seg_sheet], notes) if seg_sheet else []
    indicators    = _extract_indicators_from_ws(wb[ind_sheet], notes) if ind_sheet else []
    thresholds    = _extract_thresholds_from_ws(wb[thr_sheet], notes) if thr_sheet else []
    scoring_levels = _extract_scoring_from_ws(wb[scr_sheet], notes) if scr_sheet else []

    wb.close()

    print(f"  Résultat extraction :")
    print(f"    Segments       : {len(segments)}")
    print(f"    Indicateurs    : {len(indicators)}")
    print(f"    Seuils         : {len(thresholds)}")
    print(f"    Scoring levels : {len(scoring_levels)}")
    for n in notes:
        print(n)

    return {
        "client_name":      client_name or "—",
        "sfd_file":         os.path.basename(path),
        "extraction_date":  datetime.now().strftime("%Y-%m-%d"),
        "extraction_source": "auto",
        "segments":         segments,
        "indicators":       indicators,
        "thresholds":       thresholds,
        "scoring_levels":   scoring_levels,
        "extraction_notes": notes,
    }


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def parse_args():
    p = argparse.ArgumentParser(
        description="AML Indicators Config Checker — Reis platform configuration verification",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )

    # ── Data source: DB mode ─────────────────────────────────────────────────
    db_grp = p.add_argument_group("DB mode (PostgreSQL direct connection)")
    db_grp.add_argument("--db-url",
                        default=os.environ.get("REIS_DB_URL"),
                        help="PostgreSQL URL. Alternatively set REIS_DB_URL env var.")
    db_grp.add_argument("--schema", default="public",
                        help="Target database schema")

    # ── Data source: CSV mode ────────────────────────────────────────────────
    csv_grp = p.add_argument_group(
        "CSV mode (table exports — no DB access required)",
        description="Provide at minimum --csv-rules. Other CSVs unlock C4/C5."
    )
    csv_grp.add_argument("--csv-rules",
                         metavar="PATH",
                         help="CSV export of the `rules` table (required for CSV mode). "
                              "Covers C1 / C2 / C3 / C6.")
    csv_grp.add_argument("--csv-threshold",
                         metavar="PATH",
                         help="CSV export of `threshold_entity`  (optional — enables C4).")
    csv_grp.add_argument("--csv-threshold-val",
                         metavar="PATH",
                         help="CSV export of `threshold_entity_value` (optional — enables C4).")
    csv_grp.add_argument("--csv-scoring",
                         metavar="PATH",
                         help="CSV export of `scoring_level`  (optional — enables C5 ranges).")

    # ── Spec & output ────────────────────────────────────────────────────────
    p.add_argument("--spec-json", metavar="PATH", default=None,
                   help="Pre-extracted spec JSON (produced by Claude). "
                        "If omitted, only C6 (DB-integrity) is run.")
    p.add_argument("--sfd-path", metavar="PATH", default=None,
                   help="SFD document path (.pdf or .xlsx) — used as label when "
                        "--spec-json is absent (dashboard mode).")
    p.add_argument("--out",
                   default=f"aml_config_check_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx",
                   help="Output Excel file path")
    p.add_argument("--client-name", default=None,
                   help="Client name for report header")
    return p.parse_args()


def main():
    args = parse_args()

    # ── Determine mode ────────────────────────────────────────────────────────
    csv_mode = bool(args.csv_rules)
    db_mode  = bool(args.db_url)

    if not csv_mode and not db_mode:
        sys.exit(
            "❌  No data source provided.\n"
            "    DB mode  : use --db-url (or set REIS_DB_URL)\n"
            "    CSV mode : use --csv-rules <path/to/rules.csv>"
        )
    if csv_mode and db_mode:
        print("  ⚠️  Both --csv-rules and --db-url provided — CSV mode takes priority.")
        db_mode = False

    if db_mode and not _PSYCOPG2_AVAILABLE:
        sys.exit("❌  psycopg2 not installed. Run: pip install psycopg2-binary")

    print("\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
    print("  AML INDICATORS CONFIG CHECKER — Reis Platform")
    print("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
    print(f"  Mode           : {'CSV' if csv_mode else 'PostgreSQL DB'}")

    # ── Load spec ─────────────────────────────────────────────────────────────
    if args.spec_json:
        # Pre-extracted JSON provided explicitly
        try:
            with open(args.spec_json, encoding="utf-8") as f:
                spec = json.load(f)
            print(f"  Spec JSON      : {args.spec_json}")
        except (OSError, json.JSONDecodeError) as e:
            sys.exit(f"❌  Cannot read spec JSON: {e}")

    elif args.sfd_path and args.sfd_path.lower().endswith(".xlsx"):
        # SFD is an Excel file — attempt automatic extraction
        sfd_path = args.sfd_path
        if not os.path.isfile(sfd_path):
            sys.exit(f"❌  SFD file not found: {sfd_path}")
        spec = extract_spec_from_sfd_xlsx(sfd_path, client_name=args.client_name)
        if args.client_name:
            spec["client_name"] = args.client_name

    elif args.sfd_path and args.sfd_path.lower().endswith(".pdf"):
        # PDF SFD — cannot auto-extract without Claude; run C6-only
        print(f"  ⚠️  SFD PDF détecté : extraction automatique non supportée sans Claude.")
        print(f"      Exécution en mode intégrité DB uniquement (C6).")
        print(f"      → Pour C1–C5 : utilisez le skill interactif pour générer un spec-json,")
        print(f"        puis fournissez --spec-json <chemin>.")
        spec = {
            "client_name":     args.client_name or "—",
            "sfd_file":        os.path.basename(args.sfd_path),
            "extraction_date": datetime.now().strftime("%Y-%m-%d"),
            "segments": [], "indicators": [], "thresholds": [], "scoring_levels": [],
            "extraction_notes": [
                "SFD PDF : extraction automatique non supportée — C6 uniquement.",
                "Fournir --spec-json pour activer C1–C5.",
            ],
        }

    else:
        # No spec at all — C6 integrity-only mode
        sfd_label = args.sfd_path or "—  (non fourni)"
        spec = {
            "client_name":     args.client_name or "—",
            "sfd_file":        sfd_label,
            "extraction_date": datetime.now().strftime("%Y-%m-%d"),
            "segments": [], "indicators": [], "thresholds": [], "scoring_levels": [],
            "extraction_notes": [
                "Aucun SFD ni spec-json fourni — seul C6 (intégrité selection_code) est exécuté.",
                "Fournir --sfd-path <fichier.xlsx> ou --spec-json <spec.json> pour C1–C5.",
            ],
        }
        print("  ⚠️  Aucun SFD/spec-json — mode intégrité DB uniquement (C6)")

    client = args.client_name or spec.get("client_name", "—")
    print(f"  Client         : {client}")
    print(f"  SFD            : {spec.get('sfd_file','—')}")
    if csv_mode:
        print(f"  rules.csv      : {args.csv_rules}")
        print(f"  threshold.csv  : {args.csv_threshold   or '— (C4 ignoré)'}")
        print(f"  threshold_val  : {args.csv_threshold_val or '— (C4 ignoré)'}")
        print(f"  scoring.csv    : {args.csv_scoring      or '— (C5 ranges ignorés)'}")
    else:
        schema = args.schema
        print(f"  Schema DB      : {schema}")
    print(f"  Segments       : {len(spec.get('segments',[]))}")
    print(f"  Indicateurs    : {len(spec.get('indicators',[]))}")
    print(f"  Seuils         : {len(spec.get('thresholds',[]))}")
    print(f"  Scoring levels : {len(spec.get('scoring_levels',[]))}")
    print("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n")

    # ── Load raw data ─────────────────────────────────────────────────────────
    if csv_mode:
        print("Chargement des fichiers CSV...")
        raw_data = fetch_raw_data_from_csv(args)
        print(f"  ✅  rules chargées  : {len(raw_data['rules_type2'])} type=2 / "
              f"{len(raw_data['rules_type35'])} type=3/5\n")
    else:
        print("Connexion à la base de données...")
        try:
            conn = psycopg2.connect(args.db_url)
            conn.set_session(readonly=True, autocommit=True)
            print("  ✅  Connexion établie\n")
        except Exception as e:
            sys.exit(f"❌  Connexion échouée : {e}")
        raw_data = fetch_raw_data_from_db(conn, args.schema)
        conn.close()

    # ── Run comparisons ───────────────────────────────────────────────────────
    print("Exécution des vérifications...\n")
    results = execute_checks(raw_data, spec, args)

    # ── Generate report ───────────────────────────────────────────────────────
    print("\nGénération du rapport Excel...")
    ok, ko, skipped = build_report(results, spec, args, args.out)
    print(f"  ✅  Rapport sauvegardé : {args.out}\n")

    print("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
    print(f"  Résultat global : {ok}/6 OK  |  {ko}/6 KO  |  {skipped} ignoré(s)")
    print("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n")

    return 0 if ko == 0 else 1


# ── qcheck dispatch entry (step 2 — delegates to standalone main) ──────────
# ── qcheck dispatch (Phase C — extractor-driven, no JSON intermediate) ────

def _spec_from_extracted(sfd_data: dict, sfd_filename: str, client_name: str | None = None) -> dict:
    """Build the in-memory spec dict directly from the qcheck extractor YAML.

    Replaces the JSON intermediate: instead of reading a pre-extracted JSON
    file, we take the parsed YAML dict (aml_sfd profile output) and project
    it into the shape the existing compare_c1…compare_c5 functions expect:

        {client_name, sfd_file, extraction_date, extraction_source,
         segments[], indicators[], thresholds[], scoring_levels[],
         extraction_notes[]}

    `scoring_levels` stays [] (the AML SFD doesn't carry that section —
    it's a DB-side construct populated from `scoring_level` table; C5 will
    fall back to integrity-only checks).
    """
    entities = sfd_data.get("entities") or {}
    fp       = sfd_data.get("fiche_projet") or {}
    notes: list[str] = ["Spec construite depuis l'extracteur aml_sfd (sans JSON intermédiaire)."]

    def _row(d, *keys, default=None):
        for k in keys:
            if k in d and d[k] not in (None, ""):
                return d[k]
        return default

    # ── segments ──────────────────────────────────────────────────────
    seg_rows = ((entities.get("Segments") or {}).get("rows") or [])
    segments = []
    for r in seg_rows:
        code = str(_row(r, "Code", "code") or "").strip()
        name = str(_row(r, "Libellé", "Libelle", "name") or "").strip()
        if not (code or name):
            continue
        segments.append({
            "code":                  code,
            "name":                  name,
            "validation_start_date": None,
            "validation_end_date":   None,
            "is_enabled":            True,
        })

    # ── indicators ────────────────────────────────────────────────────
    ind_rows = ((entities.get("Indicateurs") or {}).get("rows") or [])
    indicators = []
    for r in ind_rows:
        code = str(_row(r, "Code", "code") or "").strip()
        name = str(_row(r, "Libellé", "Libelle", "name") or "").strip()
        if not (code or name):
            continue
        type_raw = str(_row(r, "Type Indicateur", "type") or "").strip().lower()
        type_label = "Assignation" if "assign" in type_raw or "aggreg" in type_raw else "Indicateur AML"
        score_raw = _row(r, "Score", "score")
        try:
            score = float(score_raw) if score_raw not in (None, "") else None
        except (TypeError, ValueError):
            score = None
        indicators.append({
            "code":                  code,
            "name":                  name,
            "type_label":            type_label,
            "selection_code":        str(_row(r, "selection_code", "Code Sélection", default="") or "").strip() or None,
            "score":                 score,
            "validation_start_date": None,
            "validation_end_date":   None,
            "is_enabled":            True,
        })

    # ── thresholds (pivot SeuilsIndicateurs rows by Code Seuil → typed values) ─
    seuils_rows = ((entities.get("SeuilsIndicateurs") or {}).get("rows") or [])
    by_name: dict[str, dict] = {}
    for r in seuils_rows:
        nm = str(_row(r, "Code Seuil", "Nom", "name") or "").strip()
        if not nm:
            continue
        tk = str(_row(r, "Type", "type") or "").strip().upper()
        val_raw = _row(r, "Seuil", "Valeur", "value")
        try:
            val = float(val_raw) if val_raw not in (None, "") else None
        except (TypeError, ValueError):
            val = None
        slot = by_name.setdefault(nm, {
            "name":                 nm,
            "int_threshold":        None,
            "long_threshold":       None,
            "decimal_threshold":    None,
            "percentage_threshold": None,
            "is_enabled":           True,
            "values":               [],
        })
        if tk == "ENTIER":      slot["int_threshold"]        = val
        elif tk == "LONG":      slot["long_threshold"]       = val
        elif tk == "DECIMAL":   slot["decimal_threshold"]    = val
        elif tk == "POURCENTAGE": slot["percentage_threshold"] = val
        # Capture per-segment threshold values for downstream C4 detail (best effort).
        seg = str(_row(r, "Code Segment", default="") or "").strip()
        if seg and val is not None:
            slot["values"].append({"segment_code": seg, "value": val})
    thresholds = list(by_name.values())

    if not thresholds:
        notes.append("Aucun seuil trouvé dans SeuilsIndicateurs — C4 sera ignoré.")
    if not segments:
        notes.append("Aucun segment trouvé — C1 sera ignoré.")
    if not indicators:
        notes.append("Aucun indicateur trouvé — C2/C3 seront ignorés.")

    return {
        "client_name":       client_name or fp.get("Client") or "—",
        "sfd_file":          sfd_filename,
        "extraction_date":   datetime.now().strftime("%Y-%m-%d"),
        "extraction_source": "yaml-extractor",
        "segments":          segments,
        "indicators":        indicators,
        "thresholds":        thresholds,
        "scoring_levels":    [],   # not present in the AML SFD; C5 falls back to integrity-only
        "extraction_notes":  notes,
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


def _build_args_namespace(ctx, tool_id: str):
    """Build the argparse Namespace expected by execute_checks / build_report,
    from ctx.args + ctx.db. Mirrors the fields parse_args() would produce."""
    import argparse
    a = ctx.args or {}

    # Determine output path
    outputs_dir = (ctx.outputs_dir_for(tool_id)
                   if hasattr(ctx, "outputs_dir_for")
                   else Path.cwd() / "outputs")
    stamp = datetime.now().strftime("%Y-%m-%d_%Hh%Mm%S")
    _default = Path(outputs_dir) / f"qcheck-report-aml-indicators-config-checker-{stamp}.xlsx"
    # `--out`/`--output` may be a full file path OR just a destination folder.
    out = _resolve_output_path(a.get("out") or a.get("output"), _default)

    # DB URL — prefer ctx.db when --db-mode db and no explicit --db-url passed.
    db_url = a.get("db_url")
    if (a.get("db_mode") or "db") == "db" and not db_url and getattr(ctx, "db", None) is not None:
        try:
            db_url = ctx.db.url()
        except Exception:
            db_url = None

    return argparse.Namespace(
        db_url            = db_url,
        schema            = a.get("db_schema") or a.get("schema") or "public",
        csv_rules         = a.get("csv_rules"),
        csv_threshold     = a.get("csv_threshold"),
        csv_threshold_val = a.get("csv_threshold_val"),
        csv_scoring       = a.get("csv_scoring"),
        spec_json         = a.get("spec_json"),
        sfd_path          = a.get("sfd"),
        out               = out,
        client_name       = a.get("client_name"),
    )


def _results_to_canonical_verdict(results: dict, tool_id: str) -> dict:
    """Map execute_checks output → {tool, phase, checks: [...]}."""
    checks: list[dict] = []
    # 6 named checks: C1, C2, C3, C4, C5, C6
    severity = {
        "C1": "Bloquant", "C2": "Bloquant", "C3": "Bloquant",
        "C4": "Majeur",   "C5": "Majeur",   "C6": "Majeur",
    }
    for cid in ("C1", "C2", "C3", "C4", "C5", "C6"):
        entry = results.get(cid) or {}
        statut = str(entry.get("statut") or "SKIP").strip()
        detail = str(entry.get("detail") or "").strip()
        if statut.startswith("OK"):
            status = "OK"
        elif statut.startswith("SKIP"):
            status = "NA"
        else:
            status = "KO"
        checks.append({
            "id":          cid,
            "status":      status,
            "expected":    "OK",
            "actual":      statut,
            "ecart":       detail or None,
            "criticality": severity.get(cid, "Majeur"),
        })

    # Global verdict
    ko_count = sum(1 for c in checks if c["status"] == "KO")
    checks.append({
        "id":          "VERDICT",
        "status":      "OK" if ko_count == 0 else "KO",
        "expected":    "0 KO",
        "actual":      f"{ko_count} KO" if ko_count else "0 KO",
        "criticality": "Bloquant" if ko_count else "OK",
    })
    return {"tool": tool_id, "phase": "BUILD", "checks": checks}


def run(ctx):
    """qcheck dispatch — extractor-driven (Phase C).

    Spec-loading priority:
      1. ctx.args["sfd_data"]  — preferred. The aml_sfd extractor parsed the
         xlsx; we build the spec dict directly from it via
         _spec_from_extracted. No JSON intermediate, no second xlsx read.
      2. ctx.args["spec_json"] — legacy fallback (pre-built JSON).
      3. Nothing — C6-only integrity mode (matches main()).
    """
    import traceback
    tool_id = "aml-indicators-config-checker"
    a = ctx.args or {}

    args_ns = _build_args_namespace(ctx, tool_id)

    # ── Build spec ───────────────────────────────────────────────────
    sfd_data = a.get("sfd_data")
    if isinstance(sfd_data, dict) and sfd_data.get("entities"):
        sfd_filename = os.path.basename(args_ns.sfd_path or "—")
        spec = _spec_from_extracted(sfd_data, sfd_filename, client_name=args_ns.client_name)
    elif args_ns.spec_json:
        try:
            with open(args_ns.spec_json, encoding="utf-8") as f:
                spec = json.load(f)
        except (OSError, json.JSONDecodeError) as e:
            return {
                "tool": tool_id, "phase": "BUILD",
                "checks": [{
                    "id": "SPEC_LOAD", "status": "ERROR",
                    "expected": "spec readable",
                    "actual": f"{type(e).__name__}: {e}",
                    "criticality": "Bloquant",
                }],
            }
    else:
        spec = {
            "client_name": args_ns.client_name or "—",
            "sfd_file":    args_ns.sfd_path or "—",
            "segments": [], "indicators": [], "thresholds": [], "scoring_levels": [],
            "extraction_notes": [
                "Aucun --sfd ni --spec-json fourni — seul C6 (intégrité DB) sera exécuté.",
            ],
        }

    # ── Determine data-source mode ───────────────────────────────────
    csv_mode = bool(args_ns.csv_rules)
    db_mode  = bool(args_ns.db_url)
    if not csv_mode and not db_mode:
        return {
            "tool": tool_id, "phase": "BUILD",
            "checks": [{
                "id": "INPUT", "status": "ERROR",
                "expected": "--db-mode db (with ctx.db configured) or --db-mode csv (with --csv-rules)",
                "actual": "no data source",
                "criticality": "Bloquant",
            }],
        }

    # ── Load raw_data ────────────────────────────────────────────────
    try:
        if csv_mode:
            raw_data = fetch_raw_data_from_csv(args_ns)
        else:
            if not _PSYCOPG2_AVAILABLE:
                return {
                    "tool": tool_id, "phase": "BUILD",
                    "checks": [{"id": "DEP", "status": "ERROR",
                                "expected": "psycopg2 installed",
                                "actual": "psycopg2 missing — pip install psycopg2-binary",
                                "criticality": "Bloquant"}],
                }
            conn = psycopg2.connect(args_ns.db_url)
            conn.set_session(readonly=True, autocommit=True)
            try:
                raw_data = fetch_raw_data_from_db(conn, args_ns.schema)
            finally:
                conn.close()
    except SystemExit as e:
        return {
            "tool": tool_id, "phase": "BUILD",
            "checks": [{"id": "DATA_LOAD", "status": "ERROR",
                        "expected": "raw data loaded",
                        "actual": str(e), "criticality": "Bloquant"}],
        }
    except Exception as e:
        return {
            "tool": tool_id, "phase": "BUILD",
            "checks": [{"id": "DATA_LOAD", "status": "ERROR",
                        "expected": "raw data loaded",
                        "actual": f"{type(e).__name__}: {e}",
                        "ecart": traceback.format_exc(),
                        "criticality": "Bloquant"}],
        }

    # ── Run comparisons ──────────────────────────────────────────────
    try:
        results = execute_checks(raw_data, spec, args_ns)
    except Exception as e:
        return {
            "tool": tool_id, "phase": "BUILD",
            "checks": [{"id": "EVALUATE", "status": "ERROR",
                        "expected": "execute_checks completes",
                        "actual": f"{type(e).__name__}: {e}",
                        "ecart": traceback.format_exc(),
                        "criticality": "Bloquant"}],
        }

    # ── Excel report (optional / best-effort) ────────────────────────
    try:
        build_report(results, spec, args_ns, args_ns.out)
    except Exception:
        pass  # don't abort — JSON verdict still meaningful

    return _results_to_canonical_verdict(results, tool_id)


if __name__ == "__main__":
    sys.exit(main())
