#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
post-golive-aml — Monitoring Post Go-Live AML
==============================================
Runs 10 SQL checks across 4 criteria against any Reis PostgreSQL database
to verify that the AML module is operating correctly after Go Live.

Checks are aligned with the official Reis monitoring report RP_KYC_8
("Monitoring Post Go Live AML").

Usage — with Go Live date (recommended):
    python run_checks.py \\
        --db-url "postgresql://user:pass@host:5432/dbname" \\
        --start-date 2025-11-15 \\
        --out post_golive_aml_report.xlsx

Usage — with lookback window:
    python run_checks.py \\
        --db-url "postgresql://user:pass@host:5432/dbname" \\
        --lookback-days 90 \\
        --out post_golive_aml_report.xlsx

Environment variable alternative:
    export REIS_DB_URL="postgresql://user:pass@host:5432/dbname"
    python run_checks.py --start-date 2025-11-15 --out report.xlsx
"""

import argparse
import os
import sys
from pathlib import Path
from datetime import datetime, timedelta

# ---------------------------------------------------------------------------
# Dependency check
# ---------------------------------------------------------------------------
try:
    import psycopg2
    import psycopg2.extras
except ImportError:
    sys.exit("psycopg2 not installed. Run: pip install psycopg2-binary")

try:
    import openpyxl
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    from openpyxl.utils import get_column_letter
except ImportError:
    sys.exit("openpyxl not installed. Run: pip install openpyxl")


# ---------------------------------------------------------------------------
# SQL definitions
# ---------------------------------------------------------------------------

SQL_C1 = """
SELECT
    COUNT(DISTINCT id) FILTER (WHERE source = 'contrat')     AS nb_contrats,
    COUNT(DISTINCT id) FILTER (WHERE source = 'transaction') AS nb_transactions,
    COUNT(DISTINCT id) FILTER (WHERE source = 'operation')   AS nb_operations,
    MIN(created_on)    FILTER (WHERE source = 'contrat')     AS oldest_contrat,
    MAX(created_on)    FILTER (WHERE source = 'contrat')     AS newest_contrat,
    MAX(created_on)    FILTER (WHERE source = 'transaction') AS newest_transaction,
    MAX(created_on)    FILTER (WHERE source = 'operation')   AS newest_operation
FROM (
    SELECT id, 'contrat'     AS source, created_on FROM aml_dm_contract   WHERE is_enabled = TRUE AND created_on >= %(window_start)s
    UNION ALL
    SELECT id, 'transaction' AS source, created_on FROM aml_dm_transaction WHERE is_enabled = TRUE AND created_on >= %(window_start)s
    UNION ALL
    SELECT id, 'operation'   AS source, created_on FROM aml_dm_operation   WHERE is_enabled = TRUE AND created_on >= %(window_start)s
) d
"""

SQL_C2A = """
SELECT
    bji.job_name,
    bje.status,
    bje.start_time,
    bje.end_time,
    bse.write_count,
    EXTRACT(EPOCH FROM (bje.end_time - bje.start_time))::integer AS duration_sec,
    COALESCE(alerts.alert_count, 0) AS nb_alertes
FROM batch_job_instance bji
JOIN batch_job_execution bje ON bje.job_instance_id = bji.job_instance_id
JOIN batch_job_execution_params bjep ON bjep.job_execution_id = bje.job_execution_id
JOIN batch_step_execution bse ON bse.job_execution_id = bje.job_execution_id
LEFT JOIN (
    SELECT job_execution_id, COUNT(*) AS alert_count
    FROM aml_transaction_alert
    GROUP BY job_execution_id
) alerts ON alerts.job_execution_id = bje.job_execution_id
WHERE bjep.key_name = 'TenantID' AND bjep.string_val = %(schema)s
  AND bje.start_time >= %(window_start)s
ORDER BY bje.start_time
"""

SQL_C2A_LATEST = """
SELECT
    bji.job_name,
    MAX(bje.start_time) AS derniere_exec,
    SUM(CASE WHEN bje.status = 'COMPLETED' THEN 1 ELSE 0 END) AS completed,
    SUM(CASE WHEN bje.status = 'FAILED'    THEN 1 ELSE 0 END) AS failed,
    COUNT(*) AS total_executions
FROM batch_job_instance bji
JOIN batch_job_execution bje ON bje.job_instance_id = bji.job_instance_id
JOIN batch_job_execution_params bjep ON bjep.job_execution_id = bje.job_execution_id
WHERE bjep.key_name = 'TenantID' AND bjep.string_val = %(schema)s
  AND bje.start_time >= %(window_start)s
GROUP BY bji.job_name
ORDER BY derniere_exec DESC
"""

SQL_C2B = """
SELECT
    r.name AS rule_name,
    COUNT(*) AS nb_executions
FROM executed_rule_info eri
JOIN executed_rule_info_rule erir ON erir.executed_rule_info_id = eri.id
JOIN rules r ON r.id = erir.rule_id
WHERE eri.created_on >= %(window_start)s
GROUP BY r.name
ORDER BY nb_executions DESC
"""

SQL_C3A = """
SELECT COUNT(*) AS nb_alertes
FROM aml_transaction_alert
WHERE is_enabled = TRUE
  AND (is_simulation IS NULL OR is_simulation = FALSE)
  AND created_on >= %(window_start)s
"""

SQL_C3B = """
SELECT
    CASE alert_status
        WHEN 1 THEN 'Non traitée'
        WHEN 2 THEN 'Confirmée'
        WHEN 3 THEN 'Ignorée'
        WHEN 4 THEN 'En cours'
        ELSE 'Inconnu (' || alert_status::text || ')'
    END AS statut,
    alert_status,
    COUNT(*) AS nombre_alertes
FROM aml_transaction_alert
WHERE is_enabled = TRUE
  AND created_on >= %(window_start)s
  AND alert_status IN (1, 2, 3, 4)
GROUP BY alert_status
ORDER BY alert_status
"""

SQL_C3C = """
SELECT COUNT(DISTINCT customer_id) AS nb_clients_suspects
FROM aml_transaction_alert
WHERE is_enabled = TRUE
  AND (is_simulation IS NULL OR is_simulation = FALSE)
  AND created_on >= %(window_start)s
"""

SQL_C4A = """
SELECT
    COUNT(*) FILTER (WHERE start_time_ >= %(window_start)s) AS declenches,
    COUNT(*) FILTER (WHERE end_time_   >= %(window_start)s) AS termines,
    COUNT(*) AS total_historique,
    MAX(start_time_) AS dernier_declenchement
FROM act_hi_procinst
WHERE tenant_id_ = 'aml'
"""

SQL_C4B = """
SELECT
    SUM(CASE WHEN start_time_ >= %(window_start)s THEN 1 ELSE 0 END) AS tasks_declenchees,
    SUM(CASE WHEN end_time_   >= %(window_start)s
             AND end_time_ IS NOT NULL THEN 1 ELSE 0 END) AS tasks_terminees,
    COUNT(*) AS total_historique
FROM act_hi_actinst
WHERE act_type_ = 'userTask' AND tenant_id_ = 'aml'
"""

SQL_C4C = """
SELECT
    act_name_,
    COUNT(*)                                           AS nb_total,
    COUNT(*) FILTER (WHERE end_time_ IS NOT NULL)     AS terminees,
    COUNT(*) FILTER (WHERE end_time_ IS NULL)          AS en_attente,
    COUNT(*) FILTER (WHERE delete_reason_ IS NOT NULL) AS en_erreur
FROM act_hi_actinst
WHERE act_type_ = 'mailTask'
  AND tenant_id_ = 'aml'
  AND start_time_ >= %(window_start)s
GROUP BY act_name_
ORDER BY en_attente DESC
"""

SQL_C4D = """
SELECT
    SPLIT_PART(proc_def_id_, ':', 1) AS workflow,
    type_,
    handler_type_,
    LEFT(exception_msg_, 300) AS message_erreur,
    COUNT(*) AS nb
FROM act_ru_deadletter_job
WHERE tenant_id_ = 'aml'
GROUP BY workflow, type_, handler_type_, message_erreur
ORDER BY nb DESC
"""


# ---------------------------------------------------------------------------
# Excel style constants
# ---------------------------------------------------------------------------

HDR_FILL  = "1F3864"
WHITE     = "FFFFFF"
PASS_FILL = "C6EFCE";  PASS_TEXT = "006100"
FAIL_FILL = "FFC7CE";  FAIL_TEXT = "9C0006"
WARN_FILL = "FFEB9C";  WARN_TEXT = "9C6500"
INFO_FILL = "DAEEF3";  INFO_TEXT = "204D6F"
SKIP_FILL = "EDEDED";  SKIP_TEXT = "666666"

_thin   = Side(style="thin")
_border = Border(left=_thin, right=_thin, top=_thin, bottom=_thin)


def _hdr(ws, row, values, fill_hex=HDR_FILL):
    fill = PatternFill("solid", fgColor=fill_hex)
    font = Font(bold=True, color=WHITE, name="Arial", size=10)
    for col, val in enumerate(values, 1):
        c = ws.cell(row=row, column=col, value=val)
        c.fill = fill
        c.font = font
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        c.border = _border


def _cell(ws, row, col, value, fill_hex=None, bold=False, color="000000"):
    c = ws.cell(row=row, column=col, value=value)
    if fill_hex:
        c.fill = PatternFill("solid", fgColor=fill_hex)
    c.font = Font(bold=bold, color=color, name="Arial", size=10)
    c.alignment = Alignment(vertical="center", wrap_text=True)
    c.border = _border
    return c


def _col_width(ws, widths):
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = w


def _status_colors(statut: str):
    s = statut.upper()
    if s.startswith("PASS"):   return PASS_FILL, PASS_TEXT
    if s.startswith("FAIL"):   return FAIL_FILL, FAIL_TEXT
    if s.startswith("WARN"):   return WARN_FILL, WARN_TEXT
    if s.startswith("INFO"):   return INFO_FILL, INFO_TEXT
    return SKIP_FILL, SKIP_TEXT


# ---------------------------------------------------------------------------
# Check logic helpers
# ---------------------------------------------------------------------------

def _fmt_dt(v):
    """Format datetime or None to string."""
    if v is None:
        return "—"
    if hasattr(v, "strftime"):
        return v.strftime("%Y-%m-%d %H:%M")
    return str(v)


def eval_c1(row):
    nb_c = row["nb_contrats"]   or 0
    nb_t = row["nb_transactions"] or 0
    nb_o = row["nb_operations"]  or 0
    if nb_c == 0 or nb_t == 0:
        return "FAIL", f"nb_contrats={nb_c}, nb_transactions={nb_t}"
    if nb_o == 0:
        return "WARN", f"nb_contrats={nb_c}, nb_transactions={nb_t}, nb_operations=0 (table peut être vide sur ce déploiement)"
    return "PASS", f"nb_contrats={nb_c}, nb_transactions={nb_t}, nb_operations={nb_o}"


def eval_c2a(latest_rows):
    if not latest_rows:
        return "WARN", "Aucun job exécuté dans la fenêtre d'analyse"
    failed = [r for r in latest_rows if r["failed"] > 0]
    if failed:
        names = ", ".join(r["job_name"] for r in failed)
        return "FAIL", f"Job(s) en échec : {names}"
    return "PASS", f"{len(latest_rows)} job(s) détecté(s), tous COMPLETED"


def eval_c2b(rows):
    if not rows:
        return "WARN", "Aucune règle exécutée dans la fenêtre d'analyse"
    total = sum(r["nb_executions"] for r in rows)
    return "INFO", f"{len(rows)} règle(s), {total} exécution(s) au total"


def eval_c3a(nb_alertes, c2a_statut):
    if nb_alertes == 0:
        if c2a_statut == "FAIL":
            return "INFO", "0 alerte — cascade probable de l'échec batch (C2-A FAIL)"
        if c2a_statut == "WARN":
            return "INFO", "0 alerte — aucun job exécuté dans la fenêtre (voir C2-A)"
        return "INFO", "0 alerte — normal si aucune activité suspecte dans la période"
    return "INFO", f"{nb_alertes} alerte(s) générée(s)"


def eval_c3b(rows):
    if not rows:
        return "INFO", "Aucune alerte dans la période"
    non_traitees = sum(r["nombre_alertes"] for r in rows if r["alert_status"] == 1)
    if non_traitees > 0:
        return "WARN", f"{non_traitees} alerte(s) non traitée(s) (statut=1)"
    return "PASS", "Toutes les alertes ont un statut de traitement"


def eval_c3c(nb_clients):
    return "INFO", f"{nb_clients} client(s) suspect(s) identifié(s)"


def eval_c4a(row):
    dec = row["declenches"] or 0
    ter = row["termines"]   or 0
    if dec == 0 and ter == 0:
        return "WARN", "Aucun workflow AML déclenché dans la fenêtre d'analyse"
    taux = round(ter / dec * 100) if dec > 0 else 0
    return "INFO", f"{dec} déclenché(s), {ter} terminé(s) ({taux}% completion)"


def eval_c4b(row):
    dec = row["tasks_declenchees"] or 0
    ter = row["tasks_terminees"]   or 0
    return "INFO", f"{dec} tâche(s) utilisateur déclenchée(s), {ter} terminée(s)"


def eval_c4c(rows):
    if not rows:
        return "PASS", "Aucune tâche mailTask AML dans la fenêtre (PASS — aucune bloquée)"
    en_attente = sum(r["en_attente"] for r in rows)
    en_erreur  = sum(r["en_erreur"]  for r in rows)
    if en_attente > 0:
        return "FAIL", f"{en_attente} tâche(s) mailTask bloquée(s) (en_attente > 0)"
    if en_erreur > 0:
        return "WARN", f"{en_erreur} tâche(s) mailTask en erreur (workflow peut avoir continué)"
    return "PASS", f"Toutes les tâches mailTask terminées ({len(rows)} type(s))"


def eval_c4d(rows):
    if not rows:
        return "PASS", "0 job deadletter AML"
    total = sum(r["nb"] for r in rows)
    patterns = len(rows)
    return "FAIL", f"{total} job(s) deadletter AML — {patterns} pattern(s) d'erreur"


# ---------------------------------------------------------------------------
# Corrective actions
# ---------------------------------------------------------------------------

ACTIONS = {
    "C1":   "Vérifier le connecteur d'alimentation AML (pipeline contrats/transactions/opérations)",
    "C2-A": "Investiguer les jobs batch en échec dans Spring Batch Admin — relancer manuellement si nécessaire",
    "C2-B": "Vérifier la configuration du moteur de règles AML — aucune règle exécutée dans la période",
    "C3-A": "Cf. C2-A — si les jobs ont tournés et 0 alerte, vérifier la configuration des règles et seuils",
    "C3-B": "Affecter les alertes non traitées aux agents de conformité",
    "C3-C": "(Information) — Aucune action requise automatiquement",
    "C4-A": "Vérifier que les workflows AML sont déployés (Flowable Admin) et que les triggers sont actifs",
    "C4-B": "(Information) — Aucune action requise automatiquement",
    "C4-C": "Débloquer les tâches mailTask : vérifier la configuration SMTP dans Flowable",
    "C4-D": "Traiter les jobs deadletter dans Flowable Admin — chaque pattern = type de processus bloqué",
}


# ---------------------------------------------------------------------------
# Database execution
# ---------------------------------------------------------------------------

def _fetchall(cur, sql, params):
    cur.execute(sql, params)
    return [dict(r) for r in cur.fetchall()]


def _fetchone(cur, sql, params):
    cur.execute(sql, params)
    row = cur.fetchone()
    return dict(row) if row else {}


def run_all_checks(conn, window_start, schema):
    p = {"window_start": window_start, "schema": schema}
    results = {}

    with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:

        # C1 — Data feed
        try:
            row = _fetchone(cur, SQL_C1, p)
            statut, detail = eval_c1(row)
            results["C1"] = {"statut": statut, "detail": detail, "raw": row}
            _print_check("C1", statut, detail)
        except Exception as e:
            results["C1"] = {"statut": "FAIL", "detail": f"ERREUR — {e}", "raw": {}}
            _print_check("C1", "FAIL", str(e))

        # C2-A — Batch jobs
        try:
            detail_rows = _fetchall(cur, SQL_C2A, p)
            latest_rows = _fetchall(cur, SQL_C2A_LATEST, p)
            statut, detail = eval_c2a(latest_rows)
            results["C2-A"] = {"statut": statut, "detail": detail, "raw": detail_rows, "summary": latest_rows}
            _print_check("C2-A", statut, detail)
        except Exception as e:
            results["C2-A"] = {"statut": "FAIL", "detail": f"ERREUR — {e}", "raw": [], "summary": []}
            _print_check("C2-A", "FAIL", str(e))

        # C2-B — Rules engine
        try:
            rows = _fetchall(cur, SQL_C2B, p)
            statut, detail = eval_c2b(rows)
            results["C2-B"] = {"statut": statut, "detail": detail, "raw": rows}
            _print_check("C2-B", statut, detail)
        except Exception as e:
            results["C2-B"] = {"statut": "FAIL", "detail": f"ERREUR — {e}", "raw": []}
            _print_check("C2-B", "FAIL", str(e))

        # C3-A — Alert count
        try:
            row = _fetchone(cur, SQL_C3A, p)
            nb = row.get("nb_alertes", 0) or 0
            c2a_statut = results.get("C2-A", {}).get("statut", "")
            statut, detail = eval_c3a(nb, c2a_statut)
            results["C3-A"] = {"statut": statut, "detail": detail, "nb_alertes": nb}
            _print_check("C3-A", statut, detail)
        except Exception as e:
            results["C3-A"] = {"statut": "FAIL", "detail": f"ERREUR — {e}", "nb_alertes": 0}
            _print_check("C3-A", "FAIL", str(e))

        # C3-B — Alert status breakdown
        try:
            rows = _fetchall(cur, SQL_C3B, p)
            statut, detail = eval_c3b(rows)
            results["C3-B"] = {"statut": statut, "detail": detail, "raw": rows}
            _print_check("C3-B", statut, detail)
        except Exception as e:
            results["C3-B"] = {"statut": "FAIL", "detail": f"ERREUR — {e}", "raw": []}
            _print_check("C3-B", "FAIL", str(e))

        # C3-C — Suspect clients
        try:
            row = _fetchone(cur, SQL_C3C, p)
            nb = row.get("nb_clients_suspects", 0) or 0
            statut, detail = eval_c3c(nb)
            results["C3-C"] = {"statut": statut, "detail": detail, "nb_clients_suspects": nb}
            _print_check("C3-C", statut, detail)
        except Exception as e:
            results["C3-C"] = {"statut": "FAIL", "detail": f"ERREUR — {e}", "nb_clients_suspects": 0}
            _print_check("C3-C", "FAIL", str(e))

        # C4-A — Workflow activity
        try:
            row = _fetchone(cur, SQL_C4A, p)
            statut, detail = eval_c4a(row)
            results["C4-A"] = {"statut": statut, "detail": detail, "raw": row}
            _print_check("C4-A", statut, detail)
        except Exception as e:
            results["C4-A"] = {"statut": "FAIL", "detail": f"ERREUR — {e}", "raw": {}}
            _print_check("C4-A", "FAIL", str(e))

        # C4-B — User tasks
        try:
            row = _fetchone(cur, SQL_C4B, p)
            statut, detail = eval_c4b(row)
            results["C4-B"] = {"statut": statut, "detail": detail, "raw": row}
            _print_check("C4-B", statut, detail)
        except Exception as e:
            results["C4-B"] = {"statut": "FAIL", "detail": f"ERREUR — {e}", "raw": {}}
            _print_check("C4-B", "FAIL", str(e))

        # C4-C — Mail tasks
        try:
            rows = _fetchall(cur, SQL_C4C, p)
            statut, detail = eval_c4c(rows)
            results["C4-C"] = {"statut": statut, "detail": detail, "raw": rows}
            _print_check("C4-C", statut, detail)
        except Exception as e:
            results["C4-C"] = {"statut": "FAIL", "detail": f"ERREUR — {e}", "raw": []}
            _print_check("C4-C", "FAIL", str(e))

        # C4-D — Deadletter jobs
        try:
            rows = _fetchall(cur, SQL_C4D, p)
            statut, detail = eval_c4d(rows)
            results["C4-D"] = {"statut": statut, "detail": detail, "raw": rows}
            _print_check("C4-D", statut, detail)
        except Exception as e:
            results["C4-D"] = {"statut": "FAIL", "detail": f"ERREUR — {e}", "raw": []}
            _print_check("C4-D", "FAIL", str(e))

    return results


def _print_check(cid, statut, detail):
    icons = {"PASS": "✅", "WARN": "⚠️", "FAIL": "❌", "INFO": "ℹ️"}
    icon = icons.get(statut[:4].upper(), "—")
    print(f"  [{cid:<5}] {icon}  {statut:<5}  {detail}")


# ---------------------------------------------------------------------------
# Excel report
# ---------------------------------------------------------------------------

CHECK_META = {
    "C1":   ("Données AML injectées dans la période",              "aml_dm_contract / transaction / operation"),
    "C2-A": ("Jobs batch AML exécutés dans la fenêtre",           "batch_job_execution"),
    "C2-B": ("Règles AML déclenchées (moteur de règles)",         "executed_rule_info"),
    "C3-A": ("Nombre total d'alertes AML créées",                 "aml_transaction_alert"),
    "C3-B": ("Répartition des alertes par statut",                "aml_transaction_alert"),
    "C3-C": ("Clients suspects identifiés",                       "aml_transaction_alert"),
    "C4-A": ("Workflows AML déclenchés et terminés",              "act_hi_procinst"),
    "C4-B": ("Tâches utilisateur AML (userTask)",                 "act_hi_actinst"),
    "C4-C": ("Tâches email AML (mailTask) — bloquées / en erreur","act_hi_actinst"),
    "C4-D": ("Jobs deadletter AML",                               "act_ru_deadletter_job"),
}


def build_report(results, window_start, schema, out_path):
    wb = openpyxl.Workbook()

    # ── Sheet 1: Résumé ──────────────────────────────────────────────────────
    ws = wb.active
    ws.title = "Résumé"
    ws.row_dimensions[1].height = 30

    _hdr(ws, 1, ["Critère", "Description", "Table(s)", "Statut", "Valeur observée", "Action corrective"])

    pass_c = warn_c = fail_c = info_c = 0
    for r_idx, (cid, res) in enumerate(results.items(), 2):
        ws.row_dimensions[r_idx].height = 22
        statut = res.get("statut", "—")
        detail = res.get("detail", "—")
        fill, txt = _status_colors(statut)
        label, tables = CHECK_META.get(cid, (cid, "—"))
        action = ACTIONS.get(cid, "") if not statut.startswith(("PASS", "INFO")) else ""

        _cell(ws, r_idx, 1, cid,    fill, bold=True, color=txt)
        _cell(ws, r_idx, 2, label,  fill, color=txt)
        _cell(ws, r_idx, 3, tables, fill, color=txt)
        _cell(ws, r_idx, 4, statut, fill, bold=True, color=txt)
        _cell(ws, r_idx, 5, detail, fill, color=txt)
        _cell(ws, r_idx, 6, action, fill, color=txt)

        s = statut.upper()
        if s.startswith("PASS"):  pass_c += 1
        elif s.startswith("WARN"): warn_c += 1
        elif s.startswith("FAIL"): fail_c += 1
        else:                      info_c += 1

    _col_width(ws, [9, 44, 32, 7, 58, 58])
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:F{1 + len(results)}"

    gap = len(results) + 3
    ws.cell(row=gap,   column=1, value="RÉSULTAT GLOBAL").font = Font(bold=True, size=12)
    ws.cell(row=gap+1, column=1, value=f"PASS  : {pass_c}")
    ws.cell(row=gap+2, column=1, value=f"WARN  : {warn_c}")
    ws.cell(row=gap+3, column=1, value=f"FAIL  : {fail_c}")
    ws.cell(row=gap+4, column=1, value=f"INFO  : {info_c}")
    ws.cell(row=gap+6, column=1, value=f"Date exécution  : {datetime.now().strftime('%Y-%m-%d %H:%M')}")
    ws.cell(row=gap+7, column=1, value=f"Fenêtre début   : {window_start.strftime('%Y-%m-%d')}")
    ws.cell(row=gap+8, column=1, value=f"Schéma (TenantID): {schema}")

    # ── Sheet 2: Balayages ───────────────────────────────────────────────────
    ws2 = wb.create_sheet("Balayages")
    ws2.cell(row=1, column=1, value="C2-A — Jobs batch AML exécutés dans la fenêtre").font = Font(bold=True, size=11)
    ws2.merge_cells("A1:G1")
    _hdr(ws2, 2, ["Job Name", "Statut", "Début", "Fin", "Enreg. traités", "Durée (sec)", "Alertes générées"])
    for r_idx, row in enumerate(results.get("C2-A", {}).get("raw", []), 3):
        fill, txt = (FAIL_FILL, FAIL_TEXT) if row.get("status") == "FAILED" else (None, "000000")
        _cell(ws2, r_idx, 1, row.get("job_name"),    fill, color=txt)
        _cell(ws2, r_idx, 2, row.get("status"),      fill, bold=True, color=txt)
        _cell(ws2, r_idx, 3, _fmt_dt(row.get("start_time")), fill, color=txt)
        _cell(ws2, r_idx, 4, _fmt_dt(row.get("end_time")),   fill, color=txt)
        _cell(ws2, r_idx, 5, row.get("write_count"), fill, color=txt)
        _cell(ws2, r_idx, 6, row.get("duration_sec"),fill, color=txt)
        _cell(ws2, r_idx, 7, row.get("nb_alertes"),  fill, color=txt)

    next_row = max(4, len(results.get("C2-A", {}).get("raw", [])) + 4)
    ws2.cell(row=next_row, column=1, value="C2-B — Règles AML déclenchées").font = Font(bold=True, size=11)
    ws2.merge_cells(f"A{next_row}:B{next_row}")
    _hdr(ws2, next_row + 1, ["Règle", "Nb exécutions"])
    for r_idx, row in enumerate(results.get("C2-B", {}).get("raw", []), next_row + 2):
        _cell(ws2, r_idx, 1, row.get("rule_name"))
        _cell(ws2, r_idx, 2, row.get("nb_executions"))

    _col_width(ws2, [32, 12, 18, 18, 16, 14, 18])
    ws2.freeze_panes = "A3"

    # ── Sheet 3: Alertes ─────────────────────────────────────────────────────
    ws3 = wb.create_sheet("Alertes")
    ws3.cell(row=1, column=1, value="C3-A — Alertes AML dans la fenêtre").font = Font(bold=True, size=11)
    nb_alertes = results.get("C3-A", {}).get("nb_alertes", 0)
    ws3.cell(row=2, column=1, value=f"Total alertes : {nb_alertes}")
    ws3.cell(row=3, column=1, value=f"Clients suspects : {results.get('C3-C', {}).get('nb_clients_suspects', 0)}")

    ws3.cell(row=5, column=1, value="C3-B — Répartition par statut").font = Font(bold=True, size=11)
    _hdr(ws3, 6, ["Statut", "Nombre d'alertes"])
    for r_idx, row in enumerate(results.get("C3-B", {}).get("raw", []), 7):
        fill, txt = (WARN_FILL, WARN_TEXT) if row.get("alert_status") == 1 else (None, "000000")
        _cell(ws3, r_idx, 1, row.get("statut"),          fill, color=txt)
        _cell(ws3, r_idx, 2, row.get("nombre_alertes"),  fill, bold=True, color=txt)

    _col_width(ws3, [24, 20])

    # ── Sheet 4: Workflows ───────────────────────────────────────────────────
    ws4 = wb.create_sheet("Workflows")

    # C4-A summary
    ws4.cell(row=1, column=1, value="C4-A — Activité workflows AML").font = Font(bold=True, size=11)
    c4a = results.get("C4-A", {}).get("raw", {})
    ws4.cell(row=2, column=1, value=f"Déclenchés dans la fenêtre : {c4a.get('declenches', 0)}")
    ws4.cell(row=3, column=1, value=f"Terminés dans la fenêtre   : {c4a.get('termines', 0)}")
    ws4.cell(row=4, column=1, value=f"Total historique (all time): {c4a.get('total_historique', 0)}")
    ws4.cell(row=5, column=1, value=f"Dernier déclenchement      : {_fmt_dt(c4a.get('dernier_declenchement'))}")

    # C4-B summary
    ws4.cell(row=7, column=1, value="C4-B — Tâches utilisateur AML (userTask)").font = Font(bold=True, size=11)
    c4b = results.get("C4-B", {}).get("raw", {})
    ws4.cell(row=8, column=1, value=f"Déclenchées dans la fenêtre: {c4b.get('tasks_declenchees', 0)}")
    ws4.cell(row=9, column=1, value=f"Terminées dans la fenêtre  : {c4b.get('tasks_terminees', 0)}")
    ws4.cell(row=10, column=1, value=f"Total historique           : {c4b.get('total_historique', 0)}")

    # C4-C mail tasks
    ws4.cell(row=12, column=1, value="C4-C — Tâches email AML (mailTask)").font = Font(bold=True, size=11)
    c4c_rows = results.get("C4-C", {}).get("raw", [])
    if c4c_rows:
        _hdr(ws4, 13, ["Tâche", "Total", "Terminées", "En attente", "En erreur"])
        for r_idx, row in enumerate(c4c_rows, 14):
            en_att = row.get("en_attente", 0) or 0
            en_err = row.get("en_erreur", 0)  or 0
            fill = FAIL_FILL if en_att > 0 else (WARN_FILL if en_err > 0 else None)
            txt  = FAIL_TEXT if en_att > 0 else (WARN_TEXT if en_err > 0 else "000000")
            _cell(ws4, r_idx, 1, row.get("act_name_"),  fill, color=txt)
            _cell(ws4, r_idx, 2, row.get("nb_total"),   fill, color=txt)
            _cell(ws4, r_idx, 3, row.get("terminees"),  fill, color=txt)
            _cell(ws4, r_idx, 4, en_att, fill, bold=True, color=txt)
            _cell(ws4, r_idx, 5, en_err, fill, color=txt)
        next_row4 = 14 + len(c4c_rows) + 2
    else:
        ws4.cell(row=13, column=1, value="Aucune tâche mailTask AML dans la fenêtre d'analyse — PASS")
        next_row4 = 16

    # C4-D deadletters
    ws4.cell(row=next_row4, column=1, value="C4-D — Jobs deadletter AML").font = Font(bold=True, size=11)
    c4d_rows = results.get("C4-D", {}).get("raw", [])
    if c4d_rows:
        _hdr(ws4, next_row4 + 1, ["Workflow", "Type", "Handler", "Message erreur", "Nb"])
        for r_idx, row in enumerate(c4d_rows, next_row4 + 2):
            _cell(ws4, r_idx, 1, row.get("workflow"),       FAIL_FILL, bold=True, color=FAIL_TEXT)
            _cell(ws4, r_idx, 2, row.get("type_"),          FAIL_FILL, color=FAIL_TEXT)
            _cell(ws4, r_idx, 3, row.get("handler_type_"),  FAIL_FILL, color=FAIL_TEXT)
            _cell(ws4, r_idx, 4, row.get("message_erreur"), FAIL_FILL, color=FAIL_TEXT)
            _cell(ws4, r_idx, 5, row.get("nb"),             FAIL_FILL, bold=True, color=FAIL_TEXT)
    else:
        ws4.cell(row=next_row4 + 1, column=1, value="0 job deadletter AML — PASS")

    _col_width(ws4, [42, 12, 22, 60, 8])

    wb.save(out_path)
    return pass_c, warn_c, fail_c, info_c


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def parse_args():
    p = argparse.ArgumentParser(
        description="AML Post Go-Live Checks — Reis Platform monitoring",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    p.add_argument("--db-url",
                   default=os.environ.get("REIS_DB_URL"),
                   help="PostgreSQL URL. Alternatively set REIS_DB_URL env var.")
    p.add_argument("--schema",
                   default="public",
                   help="TenantID value in batch_job_execution_params (Reis schema)")
    p.add_argument("--start-date",
                   default=None,
                   help="Start of monitoring window as YYYY-MM-DD (e.g. Go Live date). "
                        "Takes precedence over --lookback-days.")
    p.add_argument("--lookback-days",
                   type=int, default=1,
                   help="Monitoring window in days back from now. Ignored if --start-date is set.")
    p.add_argument("--out",
                   default=None,
                   help="Output Excel file path (default: post_golive_aml_<date>.xlsx)")
    return p.parse_args()


def main():
    args = parse_args()

    if not args.db_url:
        sys.exit("No database URL provided. Use --db-url or set REIS_DB_URL.")

    # Resolve time window
    if args.start_date:
        try:
            window_start = datetime.strptime(args.start_date, "%Y-%m-%d")
        except ValueError:
            sys.exit(f"Invalid --start-date '{args.start_date}'. Expected YYYY-MM-DD.")
        window_label = f"depuis {args.start_date} (date Go Live)"
    else:
        window_start = datetime.now() - timedelta(days=args.lookback_days)
        window_label = f"{args.lookback_days} jour(s) en arrière (depuis {window_start.strftime('%Y-%m-%d')})"

    # Default output filename
    out_path = args.out or f"post_golive_aml_{datetime.now().strftime('%Y%m%d_%H%M')}.xlsx"

    print()
    print("━" * 54)
    print("  MONITORING POST GO-LIVE AML — Reis Platform")
    print("━" * 54)
    print(f"  Schéma (TenantID) : {args.schema}")
    print(f"  Fenêtre           : {window_label}")
    print(f"  Sortie            : {out_path}")
    print("━" * 54)
    print()

    print("Connexion à la base de données...")
    try:
        conn = psycopg2.connect(args.db_url)
        conn.set_session(readonly=True, autocommit=True)
        print("  ✅  Connexion établie\n")
    except Exception as e:
        sys.exit(f"Connexion échouée : {e}")

    print("Exécution des vérifications...\n")
    results = run_all_checks(conn, window_start, args.schema)
    conn.close()

    print("\nGénération du rapport Excel...")
    pass_c, warn_c, fail_c, info_c = build_report(results, window_start, args.schema, out_path)
    print(f"  ✅  Rapport sauvegardé : {out_path}\n")

    print("━" * 54)
    print(f"  PASS : {pass_c}  |  WARN : {warn_c}  |  FAIL : {fail_c}  |  INFO : {info_c}")
    print("━" * 54)
    print()

    return 0 if fail_c == 0 else 1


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
    """Build the argparse Namespace expected by run_all_checks / build_report.

    Auto-fills `db_url` from `ctx.db` (project.yaml + .env) when not passed
    on the CLI, matching the convenience pattern used by the other migrated
    AML tools.
    """
    import argparse
    a = ctx.args or {}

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
    _default = Path(out_dir) / f"qcheck-report-post-golive-aml-{stamp}.xlsx"
    # `--out`/`--output` may be a full file path OR just a destination folder.
    out = _resolve_output_path(a.get("out") or a.get("output"), _default)

    return argparse.Namespace(
        db_url        = db_url,
        schema        = a.get("db_schema") or a.get("schema") or "public",
        start_date    = a.get("start_date"),
        lookback_days = int(a.get("lookback_days") or 1),
        out           = out,
    )


def _results_to_canonical_verdict(results: dict, tool_id: str) -> dict:
    """Map run_all_checks() output → {tool, phase, checks: [...]}.

    Translates the tool's domain status vocabulary (PASS / WARN / FAIL /
    INFO) into the canonical OK / KO / NA shape:
      PASS → OK
      WARN → KO (criticality Mineur)
      FAIL → KO (criticality Majeur)
      INFO → NA (informational only)
    """
    crit_order = ["C1", "C2-A", "C2-B", "C3-A", "C3-B", "C3-C",
                  "C4-A", "C4-B", "C4-C", "C4-D"]
    severity_for_warn = {"C1": "Majeur"}  # most checks fail-blocking; default Mineur for WARN

    checks: list[dict] = []
    for cid in crit_order:
        entry = results.get(cid) or {}
        statut = str(entry.get("statut") or "—").strip().upper()
        detail = entry.get("detail") or ""
        if statut.startswith("PASS") or statut.startswith("OK"):
            status, crit = "OK", "OK"
        elif statut.startswith("FAIL") or statut.startswith("KO") or statut.startswith("ERR"):
            status, crit = "KO", "Majeur"
        elif statut.startswith("WARN"):
            status, crit = "KO", severity_for_warn.get(cid, "Mineur")
        elif statut.startswith("INFO"):
            status, crit = "NA", "OK"
        else:
            status, crit = "NA", "OK"
        checks.append({
            "id":          cid,
            "status":      status,
            "expected":    "PASS",
            "actual":      statut,
            "ecart":       detail or None,
            "criticality": crit,
        })

    ko = sum(1 for c in checks if c["status"] == "KO")
    err = sum(1 for c in checks if c["status"] == "ERROR")
    checks.append({
        "id":          "VERDICT",
        "status":      "OK" if (ko + err) == 0 else "KO",
        "expected":    "0 KO + 0 ERROR",
        "actual":      f"{ko} KO, {err} ERROR",
        "criticality": "Majeur" if (ko + err) else "OK",
    })
    return {"tool": tool_id, "phase": "POST", "checks": checks}


def run(ctx):
    """qcheck dispatch — rich verdict.

    Connects to the Reis DB, executes the 10 monitoring SQL checks aligned
    with RP_KYC_8 within the configured window (`--start-date` preferred,
    falls back to `--lookback-days`), and emits one canonical check entry
    per criterion.
    """
    import traceback
    tool_id = "post-golive-aml"
    args_ns = _build_args_namespace(ctx, tool_id)

    if not args_ns.db_url:
        return {"tool": tool_id, "phase": "POST", "checks": [{
            "id": "INPUT", "status": "ERROR",
            "expected": "DB connection (project.yaml:db with DATABASE_PASSWORD)",
            "actual": "no db_url available", "criticality": "Bloquant",
        }]}

    # Resolve monitoring window
    if args_ns.start_date:
        try:
            window_start = datetime.strptime(args_ns.start_date, "%Y-%m-%d")
        except (TypeError, ValueError):
            return {"tool": tool_id, "phase": "POST", "checks": [{
                "id": "INPUT", "status": "ERROR",
                "expected": "start-date YYYY-MM-DD",
                "actual": str(args_ns.start_date),
                "criticality": "Bloquant",
            }]}
    else:
        window_start = datetime.now() - timedelta(days=args_ns.lookback_days)

    try:
        conn = psycopg2.connect(args_ns.db_url)
        conn.set_session(readonly=True, autocommit=True)
    except Exception as e:
        return {"tool": tool_id, "phase": "POST", "checks": [{
            "id": "DB_CONNECT", "status": "ERROR",
            "expected": "DB reachable",
            "actual": f"{type(e).__name__}: {e}",
            "criticality": "Bloquant",
        }]}
    try:
        try:
            results = run_all_checks(conn, window_start, args_ns.schema)
        except Exception as e:
            return {"tool": tool_id, "phase": "POST", "checks": [{
                "id": "EVALUATE", "status": "ERROR",
                "expected": "run_all_checks completes",
                "actual": f"{type(e).__name__}: {e}",
                "ecart": traceback.format_exc(),
                "criticality": "Bloquant",
            }]}
    finally:
        try:
            conn.close()
        except Exception:
            pass

    # Optional Excel report — best effort
    try:
        build_report(results, window_start, args_ns.schema, args_ns.out)
    except Exception:
        pass

    return _results_to_canonical_verdict(results, tool_id)


if __name__ == "__main__":
    sys.exit(main())
