# -*- coding: utf-8 -*-
"""
discover.py — Phase 1 : discover LOV sheets from the project referentiels file.

Pipeline:
  1. Open `*_Referentiels_KYC_V*.xlsx`.
  2. Locate SOMMAIRE (alias-tolerant).
  3. Filter rows where Type column == "List Of Values" (variants tolerated).
  4. For each declared LOV, resolve the real sheet via fuzzy.resolve_sheet().
  5. Parse Code/Libellé columns from the resolved sheet.
  6. Fallback: if SOMMAIRE missing/ambiguous, scan every data sheet and keep
     those with a strict Code+Libellé header (no Risque column).

Output: list[DiscoveredLOV].
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

import openpyxl

from fuzzy import (
    build_sheet_aliases,
    find_sommaire_sheet,
    norm_code,
    resolve_sheet,
    tokens_fr,
)


# ── Data model ────────────────────────────────────────────────────────────────

@dataclass
class LovRow:
    code: str
    label: str
    row_index: int  # 1-based for audit trail


@dataclass
class DiscoveredLOV:
    sheet_name: str                 # actual sheet title in the workbook
    declared_name: str              # name as written in SOMMAIRE / LOV_Catalogue
    detection: str                  # "SOMMAIRE" | "HEADER_FALLBACK" | "LOV_CATALOGUE"
    resolution_strategy: str        # from fuzzy.resolve_sheet or "CATALOGUE_DIRECT"
    resolution_score: float
    rows: list[LovRow] = field(default_factory=list)
    anomalies: list[str] = field(default_factory=list)


# ── Adapter: build DiscoveredLOV list from the kyc_referentiels extractor ─────

def discover_from_extracted(extracted: dict) -> list[DiscoveredLOV]:
    """Convert the kyc_referentiels profile output → list[DiscoveredLOV].

    Used by `runner_hook.py:run(ctx)` when `ctx.args['referentiels_data']` is
    populated by `core.runner._apply_extractors`.
    """
    out: list[DiscoveredLOV] = []
    for d in (extracted or {}).get("discovered_lovs") or []:
        rows = [
            LovRow(
                code=str(r.get("code", "")).strip(),
                label=str(r.get("label", "") or "").strip(),
                row_index=int(r.get("row_index") or 0),
            )
            for r in (d.get("rows") or [])
        ]
        out.append(DiscoveredLOV(
            sheet_name=str(d.get("sheet_name") or ""),
            declared_name=str(d.get("declared_name") or ""),
            detection=str(d.get("detection") or "LOV_CATALOGUE"),
            resolution_strategy=str(d.get("resolution_strategy") or "CATALOGUE_DIRECT"),
            resolution_score=float(d.get("resolution_score") or 0.0),
            rows=rows,
            anomalies=list(d.get("anomalies") or []),
        ))
    return out


# ── Type column detection ─────────────────────────────────────────────────────

_LOV_TYPE_TOKENS = {
    frozenset({"list", "of", "values"}),
    frozenset({"liste", "de", "valeurs"}),
    frozenset({"lov"}),
    frozenset({"list", "values"}),
    frozenset({"liste", "valeurs"}),
}

_RISK_ENTITY_MARKERS = {"risk", "risque", "entity", "entite", "entitity"}


def _is_lov_type(val) -> bool:
    if not isinstance(val, str):
        return False
    toks = tokens_fr(val)
    if not toks:
        return False
    if toks & _RISK_ENTITY_MARKERS:
        return False
    for pattern in _LOV_TYPE_TOKENS:
        if pattern.issubset(toks):
            return True
    return False


# ── Header parsing (Code / Libellé / Risque) ──────────────────────────────────

_CODE_HEADERS = {"code", "codes", "identifiant", "id", "key"}
_LABEL_HEADERS = {"libelle", "libelles", "label", "libellé", "libellés", "name", "nom",
                  "intitule", "intitulé", "description"}
_RISK_HEADERS = {"risque", "risk", "niveau de risque", "niveau risque", "risk level"}


def _find_header_row(ws, max_scan: int = 15):
    """Return (row_idx, code_col, label_col, risk_col) or None."""
    for i, row in enumerate(ws.iter_rows(values_only=True, max_row=max_scan), start=1):
        code_col = label_col = risk_col = None
        for j, cell in enumerate(row):
            if not isinstance(cell, str):
                continue
            norm = norm_code(cell)
            if norm in _CODE_HEADERS and code_col is None:
                code_col = j
            elif norm in _LABEL_HEADERS and label_col is None:
                label_col = j
            elif norm in _RISK_HEADERS and risk_col is None:
                risk_col = j
        if code_col is not None and label_col is not None:
            return i, code_col, label_col, risk_col
    return None


def _read_lov_rows(ws, header_row: int, code_col: int, label_col: int) -> list[LovRow]:
    out: list[LovRow] = []
    for idx, row in enumerate(ws.iter_rows(values_only=True), start=1):
        if idx <= header_row:
            continue
        if code_col >= len(row) and label_col >= len(row):
            continue
        raw_code = row[code_col] if code_col < len(row) else None
        raw_label = row[label_col] if label_col < len(row) else None
        # Drop fully-empty rows
        if (raw_code is None or str(raw_code).strip() == "") and \
           (raw_label is None or str(raw_label).strip() == ""):
            continue
        code = "" if raw_code is None else str(raw_code).strip()
        label = "" if raw_label is None else str(raw_label).strip()
        # Normalize numeric codes stored as floats (e.g. 10.0 → "10")
        try:
            f = float(code)
            if f.is_integer():
                code = str(int(f))
        except (TypeError, ValueError):
            pass
        # Skip placeholder rows (ellipsis/empty labels)
        if code == "" and label == "":
            continue
        if code.strip() in {"...", "…", "-"} and label.strip() in {"...", "…", "-", ""}:
            continue
        out.append(LovRow(code=code, label=label, row_index=idx))
    return out


# ── Main entry point ──────────────────────────────────────────────────────────

def discover_lovs(xlsx_path: str) -> list[DiscoveredLOV]:
    wb = openpyxl.load_workbook(xlsx_path, data_only=True)
    sheet_map = {s.title.strip(): s for s in wb.worksheets}
    aliases = build_sheet_aliases(wb)

    discovered: list[DiscoveredLOV] = []
    seen_sheets: set[str] = set()

    # ── Phase 1a : parse SOMMAIRE rows with Type = List Of Values ────────────
    toc = find_sommaire_sheet(wb)
    toc_entries: list[tuple[str, int]] = []  # (declared_name, sommaire_row_idx)
    if toc is not None:
        toc_rows = list(toc.iter_rows(values_only=True))
        label_col = type_col = None
        # Detect column indices from the first header-looking row
        for row in toc_rows[:15]:
            for j, cell in enumerate(row):
                if not isinstance(cell, str):
                    continue
                ct = norm_code(cell)
                if ct == "type" or ct.startswith("type "):
                    type_col = j
                elif ct in ("libelle", "label", "nom", "feuille", "sheet",
                            "fiches kyc", "referentiels"):
                    if label_col is None:
                        label_col = j
            if type_col is not None:
                break
        # If type_col is found but no label_col, pick the first string-heavy
        # column to its left.
        if type_col is not None and label_col is None:
            for j in range(type_col):
                if any(isinstance(r[j], str) and len(r[j].strip()) > 2
                       for r in toc_rows if j < len(r)):
                    label_col = j
                    break

        if type_col is not None and label_col is not None:
            for idx, row in enumerate(toc_rows, start=1):
                if type_col >= len(row) or label_col >= len(row):
                    continue
                if _is_lov_type(row[type_col]):
                    lbl = row[label_col]
                    if isinstance(lbl, str) and lbl.strip():
                        toc_entries.append((lbl.strip(), idx))

    # ── Phase 1b : resolve each SOMMAIRE-declared LOV to a sheet ─────────────
    for declared, idx in toc_entries:
        sheet_name, strategy, score = resolve_sheet(declared, sheet_map, aliases)
        if sheet_name is None:
            discovered.append(DiscoveredLOV(
                sheet_name="",
                declared_name=declared,
                detection="SOMMAIRE",
                resolution_strategy=strategy,
                resolution_score=score,
                anomalies=[f"Feuille LOV déclarée au SOMMAIRE (ligne {idx}) "
                           f"mais introuvable dans le workbook"],
            ))
            continue
        ws = sheet_map[sheet_name]
        header = _find_header_row(ws)
        if not header:
            discovered.append(DiscoveredLOV(
                sheet_name=sheet_name,
                declared_name=declared,
                detection="SOMMAIRE",
                resolution_strategy=strategy,
                resolution_score=score,
                anomalies=[f"En-tête Code/Libellé introuvable dans la feuille "
                           f"'{sheet_name}'"],
            ))
            seen_sheets.add(sheet_name)
            continue
        header_row, code_col, label_col, risk_col = header
        rows = _read_lov_rows(ws, header_row, code_col, label_col)
        anoms = []
        if risk_col is not None:
            anoms.append(f"Colonne 'Risque' détectée dans la feuille '{sheet_name}' — "
                         f"probablement une Risk Entity mal classée en SOMMAIRE")
        discovered.append(DiscoveredLOV(
            sheet_name=sheet_name,
            declared_name=declared,
            detection="SOMMAIRE",
            resolution_strategy=strategy,
            resolution_score=score,
            rows=rows,
            anomalies=anoms,
        ))
        seen_sheets.add(sheet_name)

    # ── Phase 1c : fallback — scan sheets not covered by SOMMAIRE ───────────
    for name, ws in sheet_map.items():
        if name in seen_sheets:
            continue
        # Skip SOMMAIRE, Formulaires, Niveaux de risque by name heuristic
        low = name.lower()
        if any(k in low for k in ("sommaire", "formulaire", "niveau de risque",
                                  "niveaux de risque", "fiche")):
            continue
        header = _find_header_row(ws)
        if not header:
            continue
        header_row, code_col, label_col, risk_col = header
        if risk_col is not None:
            # Has a Risque column → Risk Entity, skip (covered by another plugin)
            continue
        rows = _read_lov_rows(ws, header_row, code_col, label_col)
        if not rows:
            continue
        discovered.append(DiscoveredLOV(
            sheet_name=name,
            declared_name=name,
            detection="HEADER_FALLBACK",
            resolution_strategy="SHEET_HEADER",
            resolution_score=1.0,
            rows=rows,
        ))
        seen_sheets.add(name)

    return discovered


# ── CLI smoke-test ────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import sys
    if len(sys.argv) < 2:
        print("Usage: python discover.py <referentiels.xlsx>")
        sys.exit(2)
    for lov in discover_lovs(sys.argv[1]):
        print(f"[{lov.detection:16s}] {lov.sheet_name or '(unresolved)':35s} "
              f"decl='{lov.declared_name}' "
              f"strategy={lov.resolution_strategy} score={lov.resolution_score} "
              f"rows={len(lov.rows)} anoms={len(lov.anomalies)}")
        for a in lov.anomalies:
            print(f"    ⚠ {a}")
