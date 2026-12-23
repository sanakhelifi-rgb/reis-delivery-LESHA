#!/usr/bin/env python3
"""
stock-check-aml — Standalone AML stock verification script
============================================================
Runs all AML stock check criteria against any Reis PostgreSQL database
and generates an Excel report.

Usage:
    python run_checks.py \\
        --db-url "postgresql://user:pass@host:5432/dbname" \\
        --expected-contracts 15000 \\
        --expected-transactions 250000 \\
        --expected-operations 80000 \\
        --mep-date 2025-11-15 \\
        --pth-max-days 365 \\
        --schema public \\
        --out report_stock_check.xlsx

Environment variable alternative (avoids exposing password in shell history):
    export REIS_DB_URL="postgresql://user:pass@host:5432/dbname"
    python run_checks.py --expected-contracts 15000 ...
"""

import argparse
import os
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

# ---------------------------------------------------------------------------
# Dependency check
# ---------------------------------------------------------------------------
try:
    import psycopg2
    import psycopg2.extras
except ImportError:
    sys.exit("❌  psycopg2 not installed. Run: pip install psycopg2-binary")

try:
    import openpyxl
    from openpyxl.styles import (
        Font, PatternFill, Alignment, Border, Side, numbers
    )
    from openpyxl.utils import get_column_letter
except ImportError:
    sys.exit("❌  openpyxl not installed. Run: pip install openpyxl")


# ---------------------------------------------------------------------------
# SQL templates
# ---------------------------------------------------------------------------

QUERIES = {
    "C1": {
        "label": "Nombre de contrats importés",
        "table": "aml_dm_contract",
        "bloq_since": "01/10/2025",
        "sql": """
            SELECT
                COUNT(*) AS nb_importes,
                %(expected)s AS nb_attendus,
                COUNT(*) - %(expected)s AS ecart,
                CASE
                    WHEN COUNT(*) = %(expected)s THEN 'OK'
                    ELSE 'KO — écart de ' || (COUNT(*) - %(expected)s)::text || ' contrat(s)'
                END AS statut
            FROM {schema}.aml_dm_contract
        """,
        "params": lambda a: {"expected": a.expected_contracts},
        "skip_if": lambda a: False,
    },
    "C2": {
        "label": "Nombre de transactions importées",
        "table": "aml_dm_transaction",
        "bloq_since": "01/10/2025",
        "sql": """
            SELECT
                COUNT(*) AS nb_importes,
                %(expected)s AS nb_attendus,
                COUNT(*) - %(expected)s AS ecart,
                CASE
                    WHEN COUNT(*) = %(expected)s THEN 'OK'
                    ELSE 'KO — écart de ' || (COUNT(*) - %(expected)s)::text || ' transaction(s)'
                END AS statut
            FROM {schema}.aml_dm_transaction
        """,
        "params": lambda a: {"expected": a.expected_transactions},
        "skip_if": lambda a: False,
    },
    "C2b": {
        "label": "Nombre d'opérations importées",
        "table": "aml_dm_operation",
        "bloq_since": "01/10/2025",
        "sql": """
            SELECT
                COUNT(*) AS nb_importes,
                %(expected)s AS nb_attendus,
                COUNT(*) - %(expected)s AS ecart,
                CASE
                    WHEN COUNT(*) = %(expected)s THEN 'OK'
                    ELSE 'KO — écart de ' || (COUNT(*) - %(expected)s)::text || ' opération(s)'
                END AS statut
            FROM {schema}.aml_dm_operation
        """,
        "params": lambda a: {"expected": a.expected_operations},
        "skip_if": lambda a: a.expected_operations is None,
    },
    "C3": {
        "label": "Couverture PTH — transactions",
        "table": "aml_dm_transaction",
        "bloq_since": "19/10/2025",
        "sql": """
            SELECT
                MIN(operation_date)::date AS date_min,
                MAX(operation_date)::date AS date_max,
                %(mep_date)s::date AS date_mep,
                (%(mep_date)s::date - %(pth_days)s * INTERVAL '1 day')::date AS date_debut_requise,
                CASE
                    WHEN MIN(operation_date) IS NULL
                        THEN 'KO — aucune transaction importée'
                    WHEN MIN(operation_date)::date
                           <= (%(mep_date)s::date - %(pth_days)s * INTERVAL '1 day')::date
                        THEN 'OK'
                    ELSE 'KO — stock trop court de '
                         || (MIN(operation_date)::date
                             - (%(mep_date)s::date - %(pth_days)s * INTERVAL '1 day')::date)::text
                         || ' jour(s)'
                END AS statut,
                MIN(operation_date)::date
                    - (%(mep_date)s::date - %(pth_days)s * INTERVAL '1 day')::date AS ecart_jours
            FROM {schema}.aml_dm_transaction
        """,
        "params": lambda a: {"mep_date": a.mep_date, "pth_days": a.pth_max_days},
        "skip_if": lambda a: False,
    },
    "C3b": {
        "label": "Couverture PTH — opérations",
        "table": "aml_dm_operation",
        "bloq_since": "19/10/2025",
        "sql": """
            SELECT
                MIN(operation_date)::date AS date_min,
                MAX(operation_date)::date AS date_max,
                %(mep_date)s::date AS date_mep,
                (%(mep_date)s::date - %(pth_days)s * INTERVAL '1 day')::date AS date_debut_requise,
                CASE
                    WHEN MIN(operation_date) IS NULL
                        THEN 'KO — aucune opération importée'
                    WHEN MIN(operation_date)::date
                           <= (%(mep_date)s::date - %(pth_days)s * INTERVAL '1 day')::date
                        THEN 'OK'
                    ELSE 'KO — stock trop court de '
                         || (MIN(operation_date)::date
                             - (%(mep_date)s::date - %(pth_days)s * INTERVAL '1 day')::date)::text
                         || ' jour(s)'
                END AS statut,
                MIN(operation_date)::date
                    - (%(mep_date)s::date - %(pth_days)s * INTERVAL '1 day')::date AS ecart_jours
            FROM {schema}.aml_dm_operation
        """,
        "params": lambda a: {"mep_date": a.mep_date, "pth_days": a.pth_max_days},
        "skip_if": lambda a: a.expected_operations is None,
    },
    "C4a": {
        "label": "MONITORED=TRUE — contrats",
        "table": "aml_dm_contract",
        "bloq_since": "19/10/2025",
        "sql": """
            SELECT
                COUNT(*) AS total,
                COUNT(*) FILTER (WHERE monitored = TRUE) AS nb_true,
                COUNT(*) FILTER (WHERE monitored IS DISTINCT FROM TRUE) AS nb_non_true,
                CASE
                    WHEN COUNT(*) FILTER (WHERE monitored IS DISTINCT FROM TRUE) = 0 THEN 'OK'
                    ELSE 'KO — ' || COUNT(*) FILTER (WHERE monitored IS DISTINCT FROM TRUE)::text
                         || ' contrat(s) avec monitored != TRUE (dont NULL)'
                END AS statut
            FROM {schema}.aml_dm_contract
        """,
        "params": lambda a: {},
        "skip_if": lambda a: False,
    },
    "C4b": {
        "label": "MONITORED=TRUE — transactions",
        "table": "aml_dm_transaction",
        "bloq_since": "19/10/2025",
        "sql": """
            SELECT
                COUNT(*) AS total,
                COUNT(*) FILTER (WHERE monitored = TRUE) AS nb_true,
                COUNT(*) FILTER (WHERE monitored != TRUE) AS nb_false,
                CASE
                    WHEN COUNT(*) FILTER (WHERE monitored != TRUE) = 0 THEN 'OK'
                    ELSE 'KO — ' || COUNT(*) FILTER (WHERE monitored != TRUE)::text
                         || ' transaction(s) avec monitored = FALSE'
                END AS statut
            FROM {schema}.aml_dm_transaction
        """,
        "params": lambda a: {},
        "skip_if": lambda a: False,
    },
    "C4c": {
        "label": "MONITORED=TRUE — opérations",
        "table": "aml_dm_operation",
        "bloq_since": "19/10/2025",
        "sql": """
            SELECT
                COUNT(*) AS total,
                COUNT(*) FILTER (WHERE monitored = TRUE) AS nb_true,
                COUNT(*) FILTER (WHERE monitored != TRUE) AS nb_false,
                CASE
                    WHEN COUNT(*) FILTER (WHERE monitored != TRUE) = 0 THEN 'OK'
                    ELSE 'KO — ' || COUNT(*) FILTER (WHERE monitored != TRUE)::text
                         || ' opération(s) avec monitored = FALSE'
                END AS statut
            FROM {schema}.aml_dm_operation
        """,
        "params": lambda a: {},
        "skip_if": lambda a: a.expected_operations is None,
    },
    "C5": {
        "label": "Balayage AML + alertes clôturées",
        "table": "aml_transaction_alert",
        "bloq_since": "19/10/2025",
        "sql": """
            SELECT
                COUNT(*) AS total_alertes,
                COUNT(*) FILTER (WHERE alert_status = 4) AS nb_cloturees,
                COUNT(*) FILTER (WHERE alert_status != 4) AS nb_non_cloturees,
                CASE
                    WHEN COUNT(*) = 0
                        THEN 'KO — aucune alerte (balayage non exécuté ?)'
                    WHEN COUNT(*) FILTER (WHERE alert_status != 4) > 0
                        THEN 'KO — ' || COUNT(*) FILTER (WHERE alert_status != 4)::text
                             || ' alerte(s) non clôturée(s)'
                    ELSE 'OK'
                END AS statut
            FROM {schema}.aml_transaction_alert
            WHERE (is_simulation IS NULL OR is_simulation = FALSE)
        """,
        "params": lambda a: {},
        "skip_if": lambda a: False,
    },
}

CORRECTIVE_ACTIONS = {
    "C1":  "Fournir la liste des contrats manquants + preuve de partage client",
    "C2":  "Fournir la liste des transactions manquantes + preuve de partage client",
    "C2b": "Fournir la liste des opérations manquantes + preuve de partage client",
    "C3":  "Importer les transactions couvrant la période requise (mep_date − pth_max_days)",
    "C3b": "Importer les opérations couvrant la période requise (mep_date − pth_max_days)",
    "C4a": "Mettre à jour monitored=TRUE sur tous les contrats",
    "C4b": "Mettre à jour monitored=TRUE sur toutes les transactions",
    "C4c": "Mettre à jour monitored=TRUE sur toutes les opérations",
    "C5":  "Exécuter le job de balayage AML puis forcer clôture sur toutes les alertes",
}


# ---------------------------------------------------------------------------
# Excel helpers
# ---------------------------------------------------------------------------

DARK_BLUE  = "2F5496"
WHITE      = "FFFFFF"
OK_FILL    = "C6EFCE"
OK_TEXT    = "006100"
KO_FILL    = "FFC7CE"
KO_TEXT    = "9C0006"
SKIP_FILL  = "EDEDED"
SKIP_TEXT  = "666666"
HDR_FILL   = "1F3864"
GREY_FILL  = "D6DCE4"

thin = Side(style="thin")
border_all = Border(left=thin, right=thin, top=thin, bottom=thin)


def _hdr(ws, row, values, fill_hex=HDR_FILL, font_color=WHITE):
    fill = PatternFill("solid", fgColor=fill_hex)
    font = Font(bold=True, color=font_color, name="Arial", size=10)
    for col, val in enumerate(values, 1):
        c = ws.cell(row=row, column=col, value=val)
        c.fill = fill
        c.font = font
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        c.border = border_all


def _cell(ws, row, col, value, fill_hex=None, font_bold=False, font_color="000000"):
    c = ws.cell(row=row, column=col, value=value)
    if fill_hex:
        c.fill = PatternFill("solid", fgColor=fill_hex)
    c.font = Font(bold=font_bold, color=font_color, name="Arial", size=10)
    c.alignment = Alignment(vertical="center", wrap_text=True)
    c.border = border_all
    return c


def _col_width(ws, widths):
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = w


# ---------------------------------------------------------------------------
# Report generation
# ---------------------------------------------------------------------------

def build_report(results, args, out_path):
    wb = openpyxl.Workbook()

    # ── Sheet 1: Summary ────────────────────────────────────────────────────
    ws = wb.active
    ws.title = "Résumé"
    ws.row_dimensions[1].height = 30

    _hdr(ws, 1, [
        "Critère", "Description", "Table", "Valeur DB", "Attendu/Règle",
        "Statut", "Écart / Détail", "Bloquant depuis", "Action corrective"
    ])

    ok_count = 0
    ko_count = 0
    skip_count = 0

    for r_idx, (crit_id, res) in enumerate(results.items(), 2):
        ws.row_dimensions[r_idx].height = 22

        if res["skipped"]:
            fill  = SKIP_FILL
            ftxt  = SKIP_TEXT
            skip_count += 1
        elif res["statut"].startswith("OK"):
            fill  = OK_FILL
            ftxt  = OK_TEXT
            ok_count += 1
        else:
            fill  = KO_FILL
            ftxt  = KO_TEXT
            ko_count += 1

        qdef = QUERIES[crit_id]

        _cell(ws, r_idx, 1, crit_id,             fill, font_bold=True, font_color=ftxt)
        _cell(ws, r_idx, 2, qdef["label"],        fill, font_color=ftxt)
        _cell(ws, r_idx, 3, qdef["table"],        fill, font_color=ftxt)
        _cell(ws, r_idx, 4, res.get("valeur_db"), fill, font_color=ftxt)
        _cell(ws, r_idx, 5, res.get("attendu"),   fill, font_color=ftxt)
        _cell(ws, r_idx, 6, res["statut"],        fill, font_bold=True, font_color=ftxt)
        _cell(ws, r_idx, 7, res.get("detail"),    fill, font_color=ftxt)
        _cell(ws, r_idx, 8, qdef["bloq_since"],   fill, font_color=ftxt)
        action = CORRECTIVE_ACTIONS.get(crit_id, "") if not res["statut"].startswith("OK") else ""
        _cell(ws, r_idx, 9, action,               fill, font_color=ftxt)

    _col_width(ws, [10, 32, 24, 14, 26, 38, 38, 16, 55])
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:I{1 + len(results)}"

    # ── Global header block (rows below table) ───────────────────────────────
    gap = len(results) + 3
    total = ok_count + ko_count
    ws.cell(row=gap,     column=1, value="RÉSULTAT GLOBAL").font = Font(bold=True, size=12)
    ws.cell(row=gap + 1, column=1, value=f"✅  OK   : {ok_count} / {total}")
    ws.cell(row=gap + 2, column=1, value=f"❌  KO   : {ko_count} / {total}")
    ws.cell(row=gap + 3, column=1, value=f"—   Ignorés : {skip_count}")
    ws.cell(row=gap + 5, column=1, value=f"Date exécution : {datetime.now().strftime('%Y-%m-%d %H:%M')}")
    ws.cell(row=gap + 6, column=1, value=f"Date MEP       : {args.mep_date}")
    ws.cell(row=gap + 7, column=1, value=f"PTH max (jours): {args.pth_max_days}")
    ws.cell(row=gap + 8, column=1, value=f"Schema DB      : {args.schema}")

    # ── Sheet 2: Détail PTH ──────────────────────────────────────────────────
    ws2 = wb.create_sheet("Détail PTH")
    _hdr(ws2, 1, [
        "Critère", "Table", "Date min DB", "Date max DB",
        "Date MEP", "Date début requise", "Statut", "Écart (jours)"
    ])
    pth_checks = ["C3", "C3b"]
    for r_idx, crit_id in enumerate(pth_checks, 2):
        res = results[crit_id]
        if res["skipped"]:
            continue
        fill = OK_FILL if res["statut"].startswith("OK") else KO_FILL
        ftxt = OK_TEXT if res["statut"].startswith("OK") else KO_TEXT
        _cell(ws2, r_idx, 1, crit_id,                     fill, font_bold=True, font_color=ftxt)
        _cell(ws2, r_idx, 2, QUERIES[crit_id]["table"],    fill, font_color=ftxt)
        _cell(ws2, r_idx, 3, str(res.get("date_min", "")), fill, font_color=ftxt)
        _cell(ws2, r_idx, 4, str(res.get("date_max", "")), fill, font_color=ftxt)
        _cell(ws2, r_idx, 5, str(args.mep_date),           fill, font_color=ftxt)
        _cell(ws2, r_idx, 6, str(res.get("date_debut_requise", "")), fill, font_color=ftxt)
        _cell(ws2, r_idx, 7, res["statut"],                fill, font_bold=True, font_color=ftxt)
        _cell(ws2, r_idx, 8, res.get("ecart_jours"),       fill, font_color=ftxt)
    _col_width(ws2, [10, 22, 16, 16, 14, 20, 44, 14])
    ws2.freeze_panes = "A2"

    # ── Sheet 3: Détail MONITORED ────────────────────────────────────────────
    ws3 = wb.create_sheet("Détail MONITORED")
    _hdr(ws3, 1, [
        "Critère", "Table", "Total enregistrements",
        "monitored=TRUE", "monitored≠TRUE", "Statut"
    ])
    mon_checks = ["C4a", "C4b", "C4c"]
    for r_idx, crit_id in enumerate(mon_checks, 2):
        res = results[crit_id]
        if res["skipped"]:
            continue
        fill = OK_FILL if res["statut"].startswith("OK") else KO_FILL
        ftxt = OK_TEXT if res["statut"].startswith("OK") else KO_TEXT
        _cell(ws3, r_idx, 1, crit_id,                   fill, font_bold=True, font_color=ftxt)
        _cell(ws3, r_idx, 2, QUERIES[crit_id]["table"],  fill, font_color=ftxt)
        _cell(ws3, r_idx, 3, res.get("total"),           fill, font_color=ftxt)
        _cell(ws3, r_idx, 4, res.get("nb_true"),         fill, font_color=ftxt)
        _cell(ws3, r_idx, 5, res.get("nb_non_true"),     fill, font_color=ftxt)
        _cell(ws3, r_idx, 6, res["statut"],              fill, font_bold=True, font_color=ftxt)
    _col_width(ws3, [10, 22, 22, 18, 18, 44])
    ws3.freeze_panes = "A2"

    wb.save(out_path)
    return ok_count, ko_count, skip_count


# ---------------------------------------------------------------------------
# Query execution
# ---------------------------------------------------------------------------

def run_query(cursor, sql_template, schema, params):
    sql = sql_template.replace("{schema}", schema)
    cursor.execute(sql, params)
    row = cursor.fetchone()
    return dict(row) if row else {}


def execute_checks(conn, args):
    results = {}
    schema = args.schema

    with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        for crit_id, qdef in QUERIES.items():
            skip = qdef["skip_if"](args)
            if skip:
                results[crit_id] = {"skipped": True, "statut": "—  ignoré (paramètre absent)"}
                print(f"  [{crit_id}]  ↷  ignoré")
                continue

            try:
                params = qdef["params"](args)
                row = run_query(cur, qdef["sql"], schema, params)
                statut = row.get("statut", "ERREUR — résultat vide")

                res = {"skipped": False, "statut": statut, "raw": row}

                # Enrich per check type
                if crit_id in ("C1", "C2", "C2b"):
                    res["valeur_db"] = row.get("nb_importes")
                    res["attendu"]   = row.get("nb_attendus")
                    res["detail"]    = f"écart = {row.get('ecart', '?')}"
                elif crit_id in ("C3", "C3b"):
                    res["date_min"]            = row.get("date_min")
                    res["date_max"]            = row.get("date_max")
                    res["date_debut_requise"]  = row.get("date_debut_requise")
                    res["ecart_jours"]         = row.get("ecart_jours")
                    res["valeur_db"]           = str(row.get("date_min", ""))
                    res["attendu"]             = str(row.get("date_debut_requise", ""))
                    res["detail"]              = f"écart = {row.get('ecart_jours', '?')} jour(s)"
                elif crit_id in ("C4a", "C4b", "C4c"):
                    res["total"]       = row.get("total")
                    res["nb_true"]     = row.get("nb_true")
                    res["nb_non_true"] = row.get("nb_non_true") or row.get("nb_false")
                    res["valeur_db"]   = res["nb_non_true"]
                    res["attendu"]     = 0
                    res["detail"]      = f"{res['nb_non_true']} enreg. avec monitored ≠ TRUE"
                elif crit_id == "C5":
                    res["valeur_db"] = row.get("nb_non_cloturees")
                    res["attendu"]   = 0
                    res["detail"]    = (
                        f"total={row.get('total_alertes')}  "
                        f"clôturées={row.get('nb_cloturees')}  "
                        f"ouvertes={row.get('nb_non_cloturees')}"
                    )

                icon = "✅" if statut.startswith("OK") else "❌"
                print(f"  [{crit_id}]  {icon}  {statut}")
                results[crit_id] = res

            except Exception as e:
                results[crit_id] = {
                    "skipped": False,
                    "statut": f"ERREUR — {e}",
                    "valeur_db": None, "attendu": None, "detail": str(e),
                }
                print(f"  [{crit_id}]  ⚠️  ERREUR: {e}")

    return results


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def parse_args():
    p = argparse.ArgumentParser(
        description="AML Stock Check — Reis platform pre-MEP verification",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    p.add_argument("--db-url",
                   default=os.environ.get("REIS_DB_URL"),
                   help="PostgreSQL connection URL. Alternatively set REIS_DB_URL env var.")
    p.add_argument("--schema",
                   default="public",
                   help="Target database schema")
    p.add_argument("--expected-contracts",
                   type=int, required=True,
                   help="Expected number of contracts (from client stock file)")
    p.add_argument("--expected-transactions",
                   type=int, required=True,
                   help="Expected number of transactions (from client stock file)")
    p.add_argument("--expected-operations",
                   type=int, default=None,
                   help="Expected number of operations (from client stock file). "
                        "Omit to skip C2b/C3b/C4c checks.")
    p.add_argument("--mep-date",
                   required=True,
                   help="Go-live date in YYYY-MM-DD format")
    p.add_argument("--pth-max-days",
                   type=int, required=True,
                   help="Maximum historical depth required (days)")
    p.add_argument("--out",
                   default="stock_check_aml_report.xlsx",
                   help="Output Excel file path")
    return p.parse_args()


def main():
    args = parse_args()

    if not args.db_url:
        sys.exit("❌  No database URL provided. Use --db-url or set REIS_DB_URL.")

    # Validate mep-date
    try:
        datetime.strptime(args.mep_date, "%Y-%m-%d")
    except ValueError:
        sys.exit(f"❌  Invalid mep-date '{args.mep_date}'. Expected YYYY-MM-DD.")

    print("\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
    print("  STOCK CHECK AML — Reis Platform")
    print("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
    print(f"  Schema          : {args.schema}")
    print(f"  Contrats attendus   : {args.expected_contracts:,}")
    print(f"  Transactions att.   : {args.expected_transactions:,}")
    print(f"  Opérations att.     : {args.expected_operations or '—  (ignoré)'}")
    print(f"  Date MEP            : {args.mep_date}")
    print(f"  PTH max (jours)     : {args.pth_max_days}")
    print("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n")

    print("Connexion à la base de données...")
    try:
        conn = psycopg2.connect(args.db_url)
        conn.set_session(readonly=True, autocommit=True)
        print("  ✅  Connexion établie\n")
    except Exception as e:
        sys.exit(f"❌  Connexion échouée : {e}")

    print("Exécution des vérifications...\n")
    results = execute_checks(conn, args)
    conn.close()

    print("\nGénération du rapport Excel...")
    ok, ko, skipped = build_report(results, args, args.out)
    print(f"  ✅  Rapport sauvegardé : {args.out}\n")

    total = ok + ko
    print("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
    print(f"  Résultat global : {ok}/{total} OK  |  {ko}/{total} KO  |  {skipped} ignoré(s)")
    print("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n")

    return 0 if ko == 0 else 1


# ── qcheck dispatch (rich run(ctx) — emits per-check verdicts) ─────────────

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
    """Build the argparse Namespace expected by execute_checks/build_report.

    Maps manifest input names (kebab-case → snake_case via ctx.args) onto the
    attribute names this tool's legacy code uses. Also auto-fills `db_url`
    from `ctx.db` when the user hasn't supplied one.
    """
    import argparse
    a = ctx.args or {}

    # DB URL — prefer explicit --db-url, else derive from project.yaml + .env
    db_url = a.get("db_url")
    if not db_url and getattr(ctx, "db", None) is not None:
        try:
            db_url = ctx.db.url()
        except Exception:
            db_url = None

    if hasattr(ctx, "outputs_dir_for"):
        out_dir = ctx.outputs_dir_for(tool_id)
    else:
        out_dir = Path("outputs") / tool_id
    stamp = datetime.now().strftime("%Y-%m-%d_%Hh%Mm%S")
    _default = Path(out_dir) / f"qcheck-report-{tool_id}-{stamp}.xlsx"
    # `--out`/`--output` may be a full file path OR just a destination folder.
    out = _resolve_output_path(a.get("out") or a.get("output"), _default)

    return argparse.Namespace(
        db_url                = db_url,
        schema                = a.get("db_schema") or a.get("schema") or "public",
        # Manifest uses '-count' suffix on these; legacy code reads the
        # short form — bridge both naming styles.
        expected_contracts    = a.get("expected_contract_count")   or a.get("expected_contracts"),
        expected_transactions = a.get("expected_tx_count")          or a.get("expected_transactions"),
        expected_operations   = a.get("expected_operation_count")   or a.get("expected_operations"),
        mep_date              = a.get("mep_date"),
        pth_max_days          = a.get("pth_max_days"),
        out                   = out,
    )


def _results_to_canonical_verdict(results: dict, tool_id: str) -> dict:
    """Map execute_checks() results dict → {tool, phase, checks: [...]}."""
    # All five blocker criteria per checks.yaml — every check is Bloquant
    # in this tool (pre-MEP gate).
    crit_order = ["C1", "C2", "C2b", "C3", "C3b", "C4a", "C4b", "C4c", "C5"]
    checks: list[dict] = []
    for cid in crit_order:
        entry = results.get(cid) or {}
        statut = str(entry.get("statut") or "—").strip()
        detail = entry.get("detail")
        if entry.get("skipped"):
            status = "NA"
        elif statut.startswith("OK"):
            status = "OK"
        elif statut.startswith("ERREUR"):
            status = "ERROR"
        else:
            status = "KO"
        checks.append({
            "id":          cid,
            "status":      status,
            "expected":    "OK",
            "actual":      statut,
            "ecart":       detail or None,
            "criticality": "Bloquant",
        })

    ko = sum(1 for c in checks if c["status"] == "KO")
    err = sum(1 for c in checks if c["status"] == "ERROR")
    checks.append({
        "id":          "VERDICT",
        "status":      "OK" if (ko + err) == 0 else "KO",
        "expected":    "0 KO + 0 ERROR",
        "actual":      f"{ko} KO, {err} ERROR",
        "criticality": "Bloquant" if (ko + err) else "OK",
    })
    return {"tool": tool_id, "phase": "PREGL", "checks": checks}


def run(ctx):
    """qcheck dispatch — rich verdict.

    Connects to the Reis DB (URL from --db-url or auto-derived from
    `ctx.db`), runs the 8 SQL checks (C1, C2, C2b, C3, C3b, C4a, C4b, C4c,
    C5), and emits one canonical check entry per criterion.
    """
    import traceback
    tool_id = "stock-check-aml"
    args_ns = _build_args_namespace(ctx, tool_id)

    # ── Pre-flight validation ────────────────────────────────────────
    if not args_ns.db_url:
        return {"tool": tool_id, "phase": "PREGL", "checks": [{
            "id": "INPUT", "status": "ERROR",
            "expected": "DB connection (project.yaml:db with DATABASE_PASSWORD)",
            "actual": "no db_url available", "criticality": "Bloquant",
        }]}
    if not args_ns.mep_date:
        return {"tool": tool_id, "phase": "PREGL", "checks": [{
            "id": "INPUT", "status": "ERROR",
            "expected": "--mep-date YYYY-MM-DD",
            "actual": "missing", "criticality": "Bloquant",
        }]}
    try:
        datetime.strptime(args_ns.mep_date, "%Y-%m-%d")
    except (TypeError, ValueError):
        return {"tool": tool_id, "phase": "PREGL", "checks": [{
            "id": "INPUT", "status": "ERROR",
            "expected": "mep-date in YYYY-MM-DD format",
            "actual": str(args_ns.mep_date), "criticality": "Bloquant",
        }]}

    # ── Connect + run ────────────────────────────────────────────────
    try:
        conn = psycopg2.connect(args_ns.db_url)
        conn.set_session(readonly=True, autocommit=True)
    except Exception as e:
        return {"tool": tool_id, "phase": "PREGL", "checks": [{
            "id": "DB_CONNECT", "status": "ERROR",
            "expected": "DB reachable",
            "actual": f"{type(e).__name__}: {e}",
            "criticality": "Bloquant",
        }]}
    try:
        try:
            results = execute_checks(conn, args_ns)
        except Exception as e:
            return {"tool": tool_id, "phase": "PREGL", "checks": [{
                "id": "EVALUATE", "status": "ERROR",
                "expected": "execute_checks completes",
                "actual": f"{type(e).__name__}: {e}",
                "ecart": traceback.format_exc(),
                "criticality": "Bloquant",
            }]}
    finally:
        try:
            conn.close()
        except Exception:
            pass

    # Optional Excel report — best effort, don't abort on failure.
    try:
        build_report(results, args_ns, args_ns.out)
    except Exception:
        pass

    return _results_to_canonical_verdict(results, tool_id)


if __name__ == "__main__":
    sys.exit(main())
