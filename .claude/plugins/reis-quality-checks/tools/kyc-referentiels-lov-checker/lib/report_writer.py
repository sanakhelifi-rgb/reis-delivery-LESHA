# -*- coding: utf-8 -*-
"""
report_writer.py — Excel output for kyc-referentiels-lov-checker.

Produces a workbook with 7 sheets:
  Synthèse, Discovery, Cartographie, CQ-1 Complétude, CQ-2 Libellés,
  CQ-3 Intégrité, CQ-4 Activation, Anomalies techniques.
"""

from __future__ import annotations

from datetime import datetime

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter


# ── Styling ───────────────────────────────────────────────────────────────────

_HEADER_FILL = PatternFill("solid", fgColor="1F4E78")
_HEADER_FONT = Font(bold=True, color="FFFFFF", size=11)
_TITLE_FONT = Font(bold=True, size=14, color="1F4E78")
_THIN_SIDE = Side(style="thin", color="AAAAAA")
_BORDER = Border(left=_THIN_SIDE, right=_THIN_SIDE,
                 top=_THIN_SIDE, bottom=_THIN_SIDE)

_SEV_FILL = {
    "Bloquant": PatternFill("solid", fgColor="E06666"),
    "Majeur":   PatternFill("solid", fgColor="F6B26B"),
    "Mineur":   PatternFill("solid", fgColor="FFD966"),
    "Info":     PatternFill("solid", fgColor="D9E1F2"),
    "Conforme": PatternFill("solid", fgColor="B6D7A8"),
}

_STATUS_FILL = {
    "OK":              PatternFill("solid", fgColor="B6D7A8"),
    "MANQUANT_DB":     PatternFill("solid", fgColor="E06666"),
    "STRAY_DB":        PatternFill("solid", fgColor="FFD966"),
    "CODE_DIVERGENT":  PatternFill("solid", fgColor="F6B26B"),
    "LABEL_DIVERGENT": PatternFill("solid", fgColor="F6B26B"),
    "INACTIVE":        PatternFill("solid", fgColor="FFD966"),
    "NOT_CHECKED":     PatternFill("solid", fgColor="D9D9D9"),
}


def _write_header(ws, headers: list[str], row: int = 1):
    for col, h in enumerate(headers, start=1):
        c = ws.cell(row=row, column=col, value=h)
        c.fill = _HEADER_FILL
        c.font = _HEADER_FONT
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        c.border = _BORDER
    ws.freeze_panes = ws.cell(row=row + 1, column=1).coordinate
    ws.auto_filter.ref = f"A{row}:{get_column_letter(len(headers))}{row}"


def _autosize(ws, min_w: int = 10, max_w: int = 60):
    for col in ws.columns:
        letter = get_column_letter(col[0].column)
        length = max((len(str(c.value)) if c.value is not None else 0) for c in col)
        ws.column_dimensions[letter].width = max(min_w, min(max_w, length + 2))


# ── Sheet builders ────────────────────────────────────────────────────────────

def _build_synthese(wb, project_name, global_verdict, lov_results, counts,
                     db_source: str | None = None):
    ws = wb.create_sheet("Synthèse", 0)
    ws["A1"] = f"Rapport de conformité LOV — {project_name}"
    ws["A1"].font = _TITLE_FONT
    ws["A2"] = f"Généré le {datetime.now().strftime('%Y-%m-%d %H:%M')}"
    # Source DB / schéma (visible audit trail of what was actually queried).
    # Omitted when the caller didn't pass one (e.g. CSV-only run).
    if db_source:
        ws["A3"] = f"Source : {db_source}"
    ws["A4"] = f"Verdict global : {global_verdict}"
    ws["A4"].fill = _SEV_FILL.get(global_verdict, _SEV_FILL["Conforme"])
    ws["A4"].font = Font(bold=True, size=12)

    # Compteurs criticité
    ws["A5"] = "Compteurs par criticité"
    ws["A5"].font = Font(bold=True, size=12)
    ws["A6"] = "Bloquant"
    ws["B6"] = counts.get("Bloquant", 0)
    ws["A7"] = "Majeur"
    ws["B7"] = counts.get("Majeur", 0)
    ws["A8"] = "Mineur"
    ws["B8"] = counts.get("Mineur", 0)
    ws["A9"] = "Info"
    ws["B9"] = counts.get("Info", 0)
    for r in range(6, 10):
        ws[f"A{r}"].fill = _SEV_FILL[ws[f"A{r}"].value]
        ws[f"A{r}"].font = Font(bold=True)

    # Résumé par LOV
    start = 12
    ws.cell(row=start - 1, column=1, value="Synthèse par LOV").font = Font(bold=True, size=12)
    headers = ["LOV (feuille)", "Source Reis", "Verdict",
               "# Référentiel", "# DB", "# DB actifs",
               "# Bloquants", "# Majeurs", "# Mineurs", "# Info",
               "Raison 'Non évalué'"]
    _write_header(ws, headers, row=start)
    for i, r in enumerate(lov_results, start=start + 1):
        sev_counts = {"Bloquant": 0, "Majeur": 0, "Mineur": 0, "Info": 0}
        for f in r.findings:
            sev_counts[f.severity] = sev_counts.get(f.severity, 0) + 1
        verdict = r.verdict if not r.not_checked_reason else "Non évalué"
        row = [
            r.lov_sheet, r.source_label or "—", verdict,
            r.ref_count, r.db_count, r.db_enabled_count,
            sev_counts["Bloquant"], sev_counts["Majeur"],
            sev_counts["Mineur"], sev_counts["Info"],
            r.not_checked_reason,
        ]
        for col, val in enumerate(row, start=1):
            c = ws.cell(row=i, column=col, value=val)
            c.border = _BORDER
            if col == 3:
                c.fill = _SEV_FILL.get(verdict, _SEV_FILL["Info"])
                c.font = Font(bold=True)
    _autosize(ws)


def _build_discovery(wb, discovered):
    ws = wb.create_sheet("Discovery")
    ws["A1"] = "LOV découvertes dans le référentiel"
    ws["A1"].font = _TITLE_FONT
    _write_header(ws, ["Feuille", "Nom déclaré (SOMMAIRE)", "Mode de détection",
                       "Stratégie", "Score", "# lignes", "Anomalies"], row=3)
    for i, d in enumerate(discovered, start=4):
        ws.cell(row=i, column=1, value=d.sheet_name).border = _BORDER
        ws.cell(row=i, column=2, value=d.declared_name).border = _BORDER
        ws.cell(row=i, column=3, value=d.detection).border = _BORDER
        ws.cell(row=i, column=4, value=d.resolution_strategy).border = _BORDER
        ws.cell(row=i, column=5, value=d.resolution_score).border = _BORDER
        ws.cell(row=i, column=6, value=len(d.rows)).border = _BORDER
        ws.cell(row=i, column=7, value=" | ".join(d.anomalies)).border = _BORDER
    _autosize(ws)


def _build_cartographie(wb, resolutions):
    ws = wb.create_sheet("Cartographie")
    ws["A1"] = "Résolution source Reis par LOV"
    ws["A1"].font = _TITLE_FONT
    _write_header(ws, ["Feuille", "Stratégie", "Confiance",
                       "Source (kind)", "Tag / Table",
                       "Colonne code", "Colonne libellé",
                       "Candidats (R5)", "Note"], row=3)
    for i, r in enumerate(resolutions, start=4):
        src = r.source
        ws.cell(row=i, column=1, value=r.sheet_name).border = _BORDER
        ws.cell(row=i, column=2, value=r.strategy).border = _BORDER
        ws.cell(row=i, column=3, value=r.confidence).border = _BORDER
        ws.cell(row=i, column=4, value=src.kind if src else "").border = _BORDER
        ws.cell(row=i, column=5,
                value=(src.tag if src and src.kind == "lov_tag"
                       else src.table if src else "")).border = _BORDER
        ws.cell(row=i, column=6, value=src.code_col if src else "").border = _BORDER
        ws.cell(row=i, column=7, value=src.label_col if src else "").border = _BORDER
        ws.cell(row=i, column=8, value=", ".join(r.candidates)).border = _BORDER
        ws.cell(row=i, column=9, value=r.note).border = _BORDER
    _autosize(ws)


def _build_completeness(wb, lov_results):
    ws = wb.create_sheet("CQ-1 Complétude")
    _write_header(ws, ["LOV", "Statut", "Match par",
                       "Code réf", "Libellé réf",
                       "Code DB", "Libellé DB"], row=1)
    i = 2
    for r in lov_results:
        for row in r.completeness:
            c1 = ws.cell(row=i, column=1, value=row.lov_sheet); c1.border = _BORDER
            c2 = ws.cell(row=i, column=2, value=row.status); c2.border = _BORDER
            if row.status in _STATUS_FILL:
                c2.fill = _STATUS_FILL[row.status]
            ws.cell(row=i, column=3, value=row.match_by).border = _BORDER
            ws.cell(row=i, column=4, value=row.code_ref).border = _BORDER
            ws.cell(row=i, column=5, value=row.label_ref).border = _BORDER
            ws.cell(row=i, column=6, value=row.code_db).border = _BORDER
            ws.cell(row=i, column=7, value=row.label_db).border = _BORDER
            i += 1
    _autosize(ws)


def _build_findings(wb, sheet_name, lov_results, criteria: tuple[str, ...]):
    ws = wb.create_sheet(sheet_name)
    _write_header(ws, ["LOV", "Critère", "Sévérité", "Code",
                       "Libellé réf", "Libellé DB", "Message"], row=1)
    i = 2
    for r in lov_results:
        for f in r.findings:
            if not f.criterion.startswith(criteria):
                continue
            ws.cell(row=i, column=1, value=f.lov_sheet).border = _BORDER
            ws.cell(row=i, column=2, value=f.criterion).border = _BORDER
            sev = ws.cell(row=i, column=3, value=f.severity)
            sev.border = _BORDER
            sev.fill = _SEV_FILL.get(f.severity, _SEV_FILL["Info"])
            ws.cell(row=i, column=4, value=f.code).border = _BORDER
            ws.cell(row=i, column=5, value=f.label_ref).border = _BORDER
            ws.cell(row=i, column=6, value=f.label_db).border = _BORDER
            ws.cell(row=i, column=7, value=f.message).border = _BORDER
            i += 1
    _autosize(ws)


def _build_anomalies(wb, discovered, resolutions, lov_results):
    ws = wb.create_sheet("Anomalies techniques")
    _write_header(ws, ["Type", "LOV", "Détail"], row=1)
    i = 2

    def add(kind, name, detail):
        nonlocal i
        ws.cell(row=i, column=1, value=kind).border = _BORDER
        ws.cell(row=i, column=2, value=name).border = _BORDER
        ws.cell(row=i, column=3, value=detail).border = _BORDER
        i += 1

    for d in discovered:
        for a in d.anomalies:
            add("Discovery", d.sheet_name or d.declared_name, a)
    for r in resolutions:
        if r.strategy == "R5_NONE":
            add("Resolution", r.sheet_name,
                f"Source Reis introuvable. Candidats : {', '.join(r.candidates)}")
    for r in lov_results:
        if r.not_checked_reason:
            add("Checks", r.lov_sheet, r.not_checked_reason)
    _autosize(ws)


# ── Main entry point ──────────────────────────────────────────────────────────

def write_report(path: str, project_name: str,
                 discovered, resolutions, lov_results,
                 db_source: str | None = None):
    # Global verdict = worst criticality across all findings
    sev_counts = {"Bloquant": 0, "Majeur": 0, "Mineur": 0, "Info": 0}
    for r in lov_results:
        for f in r.findings:
            sev_counts[f.severity] = sev_counts.get(f.severity, 0) + 1
    if sev_counts["Bloquant"]:
        verdict = "Bloquant"
    elif sev_counts["Majeur"]:
        verdict = "Majeur"
    elif sev_counts["Mineur"]:
        verdict = "Mineur"
    else:
        verdict = "Conforme"

    wb = Workbook()
    # Remove the default sheet created by openpyxl
    wb.remove(wb.active)

    _build_synthese(wb, project_name, verdict, lov_results, sev_counts, db_source)
    _build_discovery(wb, discovered)
    _build_cartographie(wb, resolutions)
    _build_completeness(wb, lov_results)
    _build_findings(wb, "CQ-2 Libellés",   lov_results, ("C2",))
    _build_findings(wb, "CQ-3 Intégrité",  lov_results, ("C3",))
    _build_findings(wb, "CQ-4 Activation", lov_results, ("C4",))
    _build_anomalies(wb, discovered, resolutions, lov_results)

    wb.save(path)
    return verdict, sev_counts
