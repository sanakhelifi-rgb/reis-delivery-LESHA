# -*- coding: utf-8 -*-
"""
report_writer.py — Write the Excel conformity report
=======================================================
Produces an xlsx with these sheets:
  1. Synthèse                — global verdict + per-entity summary
  2. CQ-2 Poids nul          — enabled risk_entity with coef=0/NULL
  3. Entités                 — C1/C2/C3 findings
  4. Valeurs - <API Key>     — one sheet per entity with C5/C6/C7 detail
  5. Anomalies techniques    — C9 (typos, encoding)
"""

from datetime import datetime
from pathlib import Path
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter


_THIN = Side(style="thin", color="BFBFBF")
_BORDER = Border(left=_THIN, right=_THIN, top=_THIN, bottom=_THIN)

_FILL = {
    "title":       PatternFill("solid", fgColor="1F4E78"),
    "section":     PatternFill("solid", fgColor="D9E1F2"),
    "header":      PatternFill("solid", fgColor="2F5597"),
    "ok":          PatternFill("solid", fgColor="C6EFCE"),
    "minor":       PatternFill("solid", fgColor="FFEB9C"),
    "major":       PatternFill("solid", fgColor="FFC7CE"),
    "blocker":     PatternFill("solid", fgColor="E06666"),
    "na":          PatternFill("solid", fgColor="EDEDED"),
}
_FONT = {
    "title":      Font(name="Calibri", bold=True, size=14, color="FFFFFF"),
    "section":    Font(name="Calibri", bold=True, size=11, color="1F4E78"),
    "header":     Font(name="Calibri", bold=True, size=10, color="FFFFFF"),
    "data":       Font(name="Calibri", size=10),
    "bold":       Font(name="Calibri", bold=True, size=10),
}


def _style_header_row(ws, row_idx: int, ncols: int):
    for c in range(1, ncols + 1):
        cell = ws.cell(row=row_idx, column=c)
        cell.fill = _FILL["header"]
        cell.font = _FONT["header"]
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = _BORDER


def _style_data_cell(cell, fill_key: str | None = None):
    cell.font = _FONT["data"]
    cell.alignment = Alignment(vertical="center", wrap_text=True)
    cell.border = _BORDER
    if fill_key:
        cell.fill = _FILL[fill_key]


def _autosize(ws, max_width=60):
    widths: dict[str, int] = {}
    for row in ws.iter_rows():
        for cell in row:
            letter = getattr(cell, "column_letter", None)
            if not letter or cell.value is None:
                continue
            l = max(len(str(line)) for line in str(cell.value).split("\n"))
            if l > widths.get(letter, 0):
                widths[letter] = l
    for letter, length in widths.items():
        ws.column_dimensions[letter].width = min(max(12, length + 2), max_width)


def _verdict_fill(status: str) -> str:
    s = (status or "").lower()
    if "conforme" in s and "non" not in s:
        return "ok"
    # Value-level categorical labels (Option 3 — C5c CODE DIVERGENT = Bloquant)
    if "niveau ko" in s or "code divergent" in s:
        return "blocker"
    if "manquant en db" in s:
        return "major"
    if "en db hors sfd" in s:
        return "minor"
    if "desactivee en db" in s.replace("é", "e"):
        return "minor"
    if "libell" in s and "ecart" in s.replace("é", "e"):
        return "minor"
    # Generic verdict keywords
    if "bloqu" in s:
        return "blocker"
    if "majeur" in s or "maj" in s:
        return "major"
    if "mineur" in s or "min" in s:
        return "minor"
    if "non évalu" in s or "non evalu" in s or "n/a" in s:
        return "na"
    return "na"


# ── Main ───────────────────────────────────────────────────────────────────────
def write_report(output_path: str, results: dict):
    """
    `results` structure:
      {
        "project_name": str,
        "sources": {"db": str, "sfd": str, "annex": str|None},
        "entity_rows": [ {api_key, label_sfd, label_db, coef_sfd, coef_db,
                          n_vals_sfd, n_vals_db, status, comments}, ...],
        "cq2_rows":   [ {id, name, label, coef, is_enabled}, ... ],
        "entity_findings":  [ {code, level, entity, message}, ... ],
        "values_detail":    { api_key: [ {code, label_sfd, label_db,
                                          niveau_sfd, niveau_db, conformite, note}, ...] },
        "tech_anomalies":   [ {category, count, description, recommendation}, ... ],
        "verdict": str,
        "counters": {"B": int, "M": int, "m": int, "OK": int, "NA": int},
      }
    """
    wb = Workbook()
    _write_synthesis(wb, results)
    _write_cq2(wb, results)
    _write_entities(wb, results)
    _write_values(wb, results)
    _write_tech(wb, results)

    # Remove default sheet if still empty
    if "Sheet" in wb.sheetnames:
        del wb["Sheet"]

    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    wb.save(output_path)


# ── Sheet 1 : Synthèse ─────────────────────────────────────────────────────────
def _write_synthesis(wb: Workbook, results: dict):
    ws = wb.active
    ws.title = "1. Synthèse"
    ws.sheet_view.showGridLines = False

    # Title
    ws.merge_cells("A1:H1")
    ws["A1"] = f"REVUE DE CONFORMITÉ — ENTITÉS DE RISQUE — {results.get('project_name', '')}"
    ws["A1"].font = _FONT["title"]
    ws["A1"].fill = _FILL["title"]
    ws["A1"].alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[1].height = 26

    # Sources
    src = results.get("sources", {})
    ws.merge_cells("A2:H2")
    ws["A2"] = (f"Sources — DB: {src.get('db', '?')} | SFD: {src.get('sfd', '?')}"
                f" | Annex: {src.get('annex') or 'N/A'} | Date: {datetime.now():%Y-%m-%d %H:%M}")
    ws["A2"].font = _FONT["data"]

    # Verdict
    verdict = results.get("verdict", "Inconnu")
    ws.merge_cells("A4:H4")
    ws["A4"] = f"VERDICT GLOBAL : {verdict}"
    ws["A4"].font = Font(name="Calibri", bold=True, size=12)
    ws["A4"].fill = _FILL[_verdict_fill(verdict)]
    ws["A4"].alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[4].height = 22

    counters = results.get("counters", {})
    ws["A5"] = (f"Compteurs — Bloquants: {counters.get('B', 0)}  |  "
                f"Majeurs: {counters.get('M', 0)}  |  "
                f"Mineurs: {counters.get('m', 0)}  |  "
                f"Conformes: {counters.get('OK', 0)}  |  "
                f"Non évalué: {counters.get('NA', 0)}")
    ws.merge_cells("A5:H5")
    ws["A5"].font = _FONT["bold"]

    # Per-entity summary table
    headers = ["API Key", "Label SFD", "Label DB", "Coef SFD", "Coef DB",
               "Nb valeurs SFD", "Nb valeurs DB", "Statut"]
    start_row = 7
    for i, h in enumerate(headers, start=1):
        ws.cell(row=start_row, column=i, value=h)
    _style_header_row(ws, start_row, len(headers))

    for idx, row in enumerate(results.get("entity_rows", []), start=start_row + 1):
        values = [
            row.get("api_key"),
            row.get("label_sfd"),
            row.get("label_db"),
            row.get("coef_sfd"),
            row.get("coef_db"),
            row.get("n_vals_sfd"),
            row.get("n_vals_db"),
            row.get("status"),
        ]
        fill = _verdict_fill(row.get("status", ""))
        for i, v in enumerate(values, start=1):
            c = ws.cell(row=idx, column=i, value=v)
            _style_data_cell(c, fill if i == len(values) else None)

    _autosize(ws)


# ── Sheet 2 : CQ-2 Poids nul ───────────────────────────────────────────────────
def _write_cq2(wb: Workbook, results: dict):
    ws = wb.create_sheet("2. CQ-2 Poids nul")
    ws.sheet_view.showGridLines = False

    ws.merge_cells("A1:E1")
    ws["A1"] = "CQ-2 — ENTITÉS DE RISQUE ACTIVES AVEC PONDÉRATION NULLE"
    ws["A1"].font = _FONT["title"]
    ws["A1"].fill = _FILL["title"]
    ws["A1"].alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[1].height = 24

    ws["A3"] = ("Une entité de risque activée avec un coefficient nul (0 ou NULL) "
                "est incluse dans le calcul du risque sans aucune contribution : "
                "cela traduit une anomalie de configuration.")
    ws["A3"].font = _FONT["data"]
    ws.merge_cells("A3:E3")

    headers = ["ID", "API Key (name)", "Label", "Coef", "is_enabled"]
    for i, h in enumerate(headers, start=1):
        ws.cell(row=5, column=i, value=h)
    _style_header_row(ws, 5, len(headers))

    rows = results.get("cq2_rows", [])
    if not rows:
        ws.merge_cells("A6:E6")
        ws["A6"] = "✓ CONFORME — Aucune entité active avec coef=0 ou NULL."
        ws["A6"].font = _FONT["bold"]
        ws["A6"].fill = _FILL["ok"]
        ws["A6"].alignment = Alignment(horizontal="center", vertical="center")
    else:
        for idx, r in enumerate(rows, start=6):
            values = [r.get("id"), r.get("name"), r.get("label"),
                      r.get("coef"), r.get("is_enabled")]
            for i, v in enumerate(values, start=1):
                _style_data_cell(ws.cell(row=idx, column=i, value=v), "blocker")
    _autosize(ws)


# ── Sheet 3 : Entités (C1/C2/C3) ───────────────────────────────────────────────
def _write_entities(wb: Workbook, results: dict):
    ws = wb.create_sheet("3. Entités")
    ws.sheet_view.showGridLines = False

    ws.merge_cells("A1:D1")
    ws["A1"] = "C1 / C2 / C3 — CONFORMITÉ LISTE, PONDÉRATIONS, LABELS"
    ws["A1"].font = _FONT["title"]
    ws["A1"].fill = _FILL["title"]
    ws["A1"].alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[1].height = 24

    headers = ["Code", "Niveau", "Entité concernée", "Constat"]
    for i, h in enumerate(headers, start=1):
        ws.cell(row=3, column=i, value=h)
    _style_header_row(ws, 3, len(headers))

    findings = results.get("entity_findings", [])
    if not findings:
        ws.merge_cells("A4:D4")
        ws["A4"] = "✓ CONFORME — Aucune anomalie sur C1/C2/C3."
        ws["A4"].font = _FONT["bold"]
        ws["A4"].fill = _FILL["ok"]
        ws["A4"].alignment = Alignment(horizontal="center", vertical="center")
    else:
        for idx, f in enumerate(findings, start=4):
            fill = {"Bloquant": "blocker", "Majeur": "major",
                    "Mineur": "minor"}.get(f.get("level", ""), "na")
            values = [f.get("code"), f.get("level"), f.get("entity"), f.get("message")]
            for i, v in enumerate(values, start=1):
                _style_data_cell(ws.cell(row=idx, column=i, value=v), fill if i == 2 else None)
    _autosize(ws, max_width=80)


# ── Sheet 4 : Valeurs — per entity ─────────────────────────────────────────────
def _write_values(wb: Workbook, results: dict):
    values_detail = results.get("values_detail", {})
    if not values_detail:
        return
    for api_key, rows in values_detail.items():
        if not api_key:
            continue
        sheet_name = f"4. Valeurs - {api_key}"[:31]  # Excel 31-char limit
        # Handle collisions
        base = sheet_name
        i = 2
        while sheet_name in wb.sheetnames:
            sheet_name = f"{base[:28]}({i})"
            i += 1
        ws = wb.create_sheet(sheet_name)
        ws.sheet_view.showGridLines = False

        ws.merge_cells("A1:G1")
        ws["A1"] = f"VALEURS — {api_key}"
        ws["A1"].font = _FONT["title"]
        ws["A1"].fill = _FILL["title"]
        ws["A1"].alignment = Alignment(horizontal="center", vertical="center")
        ws.row_dimensions[1].height = 22

        headers = ["Code", "Libellé SFD", "Libellé DB",
                   "Niveau SFD", "Niveau DB", "Conformité", "Note"]
        for i, h in enumerate(headers, start=1):
            ws.cell(row=3, column=i, value=h)
        _style_header_row(ws, 3, len(headers))

        if not rows:
            ws.merge_cells("A4:G4")
            ws["A4"] = "Aucune valeur à comparer (vérifier disponibilité annex / PDF)."
            ws["A4"].fill = _FILL["na"]
            ws["A4"].alignment = Alignment(horizontal="center", vertical="center")
        else:
            for idx, r in enumerate(rows, start=4):
                fill = _verdict_fill(r.get("conformite", ""))
                values = [r.get("code"), r.get("label_sfd"), r.get("label_db"),
                          r.get("niveau_sfd"), r.get("niveau_db"),
                          r.get("conformite"), r.get("note")]
                for i, v in enumerate(values, start=1):
                    _style_data_cell(ws.cell(row=idx, column=i, value=v),
                                     fill if i == 6 else None)
        _autosize(ws, max_width=60)


# ── Sheet 5 : Anomalies techniques ─────────────────────────────────────────────
def _write_tech(wb: Workbook, results: dict):
    ws = wb.create_sheet("5. Anomalies techniques")
    ws.sheet_view.showGridLines = False

    ws.merge_cells("A1:D1")
    ws["A1"] = "ANOMALIES TECHNIQUES / QUALITÉ"
    ws["A1"].font = _FONT["title"]
    ws["A1"].fill = _FILL["title"]
    ws["A1"].alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[1].height = 24

    headers = ["Catégorie", "Occurrences", "Description", "Recommandation"]
    for i, h in enumerate(headers, start=1):
        ws.cell(row=3, column=i, value=h)
    _style_header_row(ws, 3, len(headers))

    anomalies = results.get("tech_anomalies", [])
    if not anomalies:
        ws.merge_cells("A4:D4")
        ws["A4"] = "✓ Aucune anomalie technique détectée."
        ws["A4"].font = _FONT["bold"]
        ws["A4"].fill = _FILL["ok"]
        ws["A4"].alignment = Alignment(horizontal="center", vertical="center")
    else:
        for idx, a in enumerate(anomalies, start=4):
            values = [a.get("category"), a.get("count"),
                      a.get("description"), a.get("recommendation")]
            for i, v in enumerate(values, start=1):
                _style_data_cell(ws.cell(row=idx, column=i, value=v), "minor")
    _autosize(ws, max_width=90)
