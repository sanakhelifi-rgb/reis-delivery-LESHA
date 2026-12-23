"""KYC SFD extractor profile.

Reads a client-filled SFD workbook and returns a normalized dict (see
core.extractors package docstring for the shape).

The extractor handles BOTH shapes observed in real client SFDs:

  Shape A — Template-style (Config_Template_KYC_V*.xlsx and SFDs derived
            directly from it):
    Each entity sheet has a column literally named "Entity" with a single
    entity-name value across all rows. Discovery is by Entity column
    (resilient to sheet renames).

  Shape B — Simplified client-style (older / hand-edited SFDs):
    Entity sheets have no "Entity" column; column 1 is a data column (e.g.
    "Code", "Risk Entity"). The entity name is implicit in the sheet
    name's numeric prefix (e.g. "3.2 RiskEntities" → RiskEntity).
    Plus per-risk-factor value sheets named "R<n>-<Label>"
    (e.g. "R1-Country") with columns [Code | Label FR | Label EN |
    Risk level | Custom score | Comment].

LQT_* lookup sheets are always surfaced under `lookups`. The V1.1 template
collapses the legacy per-domain LQT_<Domain> sheets into a single flat
`LQT_Lists` (header: Liste | Code | Libellé); we surface it verbatim and
defer per-domain grouping to the `kyc_referentiels` profile.

Entity-rename note: V1.1 renames the project metadata entity from
`FicheProjet` (V2.2) to `ProjectInfo`. We preserve the emitted top-level
result key `fiche_projet` regardless of the entity-column value, so
downstream tools keep working without rename churn.
"""
from __future__ import annotations

import re
from typing import Any

from ._common import clean, is_separator_row, norm


# Sheet-name prefix → canonical entity name (used for Shape B).
# Keep the mapping permissive: any sheet whose name starts with one of
# these prefixes maps to the named entity, regardless of the suffix
# wording (e.g. "RiskLevels" / "Niveaux de risque" / "Niveaux Risque").
# Aligned with the V1.1 KYC template (Config_Template_KYC_V1_1.xlsx).
SHEET_PREFIX_MAP: dict[str, str] = {
    "1.1":  "ProjectInfo",
    "2.1":  "ConfigurationList",
    "2.2":  "ScreeningList",
    "2.3":  "ScreeningAction",
    "2.4":  "ScreeningField",      # 2.4 ScreeningData → Entity=ScreeningField
    "2.5":  "Queue",
    "2.6":  "QueueRule",
    "2.7":  "Tag",
    "3.1":  "RiskLevel",
    "3.2":  "RiskEntity",
    "3.3":  "BusinessRule",
    "3.4":  "LOV",
    "4.1":  "RelationType",
    "4.2":  "KYCFormField",
    "5.1":  "WFEER",
    "5.2":  "WFEERFormField",
    "5.3":  "MailTemplate",
    "6.1":  "KYCScan",
    "6.2":  "WFScan",
    "6.3":  "WFScanFormField",
    "7.1":  "RecertificationConfig",
    "7.2":  "RecertificationRule",
    "7.3":  "WFRecertification",
    "7.4":  "WFRecertificationFormField",
    "7.5":  "RecertificationTrigger",
    "8.1":  "InitiationConfig",
    "8.2":  "WFInitiation",
    "8.3":  "WFInitiationFormField",
    "9.1":  "Report",
    "9.2":  "ReportField",
    "9.3":  "ReportForm",
    "10.1": "Role",
    "10.2": "SectionAccess",
}

_SHEET_PREFIX_RX = re.compile(r"^(\d+\.\d+)\s+")
_R_SHEET_RX      = re.compile(r"^R(\d+)\s*-\s*(.+)$")


def parse(wb, *, template_wb=None) -> dict:
    """Extract structured KYC SFD data from `wb` (an openpyxl Workbook)."""
    result: dict[str, Any] = {
        "schema_version":      1,
        "profile":             "kyc_sfd",
        "fiche_projet":        {},
        "entities":            {},
        "lookups":             {},
        "risk_entity_values":  {},   # populated from R<n>-<label> sheets (Shape B)
        "unknown_sheets":      [],
        "warnings":            [],
    }

    consumed_sheets: set[str] = set()

    for sname in wb.sheetnames:
        ws = wb[sname]

        # ── LQT_Lists (V1.1 consolidated reference table) ─────────────────
        # Header: Liste | Code | Libellé — group rows by Liste so downstream
        # tools (kyc-sfd-xlsx-checker C9) can still address per-domain lookups
        # via synthetic LQT_<Liste> keys.
        if sname == "LQT_Lists":
            grouped = _read_lqt_lists_sheet(ws)
            if grouped is not None:
                result["lookups"]["LQT_Lists"] = {"source_sheet": sname, **grouped}
                # Also expose synthetic per-Liste keys for legacy callers that
                # expected V2.2's individual LQT_<Domain> sheets.
                for liste, rows in grouped["by_liste"].items():
                    synthetic_key = f"LQT_{liste}"
                    result["lookups"][synthetic_key] = {
                        "source_sheet": sname,
                        "rows":         rows,
                        "synthetic":    True,
                    }
            # Mark the sheet consumed even when the bare template's schema-only
            # shape returns None — we recognised it by name, no need to flag it
            # as "unknown".
            consumed_sheets.add(sname)
            continue

        # ── LOV_Lists (V1.1 consolidated LOV reference table) ─────────────
        # Header: LOV_Code | Code | Libellé — same shape as LQT_Lists but
        # grouped by LOV_Code. Surfaced under lookups so downstream LOV
        # checks can address per-list values via synthetic LOV_<Code> keys.
        if sname == "LOV_Lists":
            grouped = _read_lqt_lists_sheet(ws, group_col_names=("lovcode", "lov", "liste", "list"))
            if grouped is not None:
                result["lookups"]["LOV_Lists"] = {"source_sheet": sname, **grouped}
                for liste, rows in grouped["by_liste"].items():
                    result["lookups"][f"LOV_{liste}"] = {
                        "source_sheet": sname,
                        "rows":         rows,
                        "synthetic":    True,
                    }
            consumed_sheets.add(sname)
            continue

        # ── RSK_Lists (V1.1 consolidated risk-entity values) ──────────────
        # Header in client SFDs: RSK_Code | Code | Libellé | Risque — one row
        # per (risk_entity_label, value) pair. Group rows by RSK_Code so the
        # output mirrors the V2.2 R<n>-<Label> sheet contract that downstream
        # tools (kyc-risk-entity-config-checker C5/C6/C7,
        # kyc-lov-risk-checker B1/D1) already consume from
        # `risk_entity_values`. In the bare V1.1 template the same sheet
        # carries only 4 schema-declaration rows (header: Entity | Field | …);
        # `_read_rsk_lists_sheet` detects that shape and skips silently.
        if sname == "RSK_Lists":
            grouped = _read_rsk_lists_sheet(ws)
            if grouped is not None:
                for rsk_code, info in grouped.items():
                    # Keep V2.2 R-sheet column names so the adapter in
                    # kyc-risk-entity-config-checker (which reads "Risk level"
                    # / "Niveau de risque" / "Risque") finds the data without
                    # any tool-side changes.
                    result["risk_entity_values"][rsk_code] = {
                        "source_sheet": sname,
                        "columns":      info["columns"],
                        "rows":         info["rows"],
                    }
            # Mark consumed even when schema-only template shape returns None.
            consumed_sheets.add(sname)
            continue

        # ── Legacy LQT_<Domain> / L_<Name> lookup sheets ──────────────────
        # Retained for back-compat with hand-edited SFDs that may still ship
        # per-domain LQT sheets. Bare V1.1 templates only contain LQT_Lists.
        if sname.startswith("LQT_") or sname.startswith("L_"):
            lookup = _read_lookup_sheet(ws)
            if lookup is not None:
                result["lookups"][sname] = {"source_sheet": sname, **lookup}
                consumed_sheets.add(sname)
            continue

        # ── meta / instruction sheets — skip silently ─────────────────────
        if sname.startswith("_"):
            consumed_sheets.add(sname)
            continue

        rows = [r for r in ws.iter_rows(values_only=True) if any(v is not None for v in r)]
        if len(rows) < 2:
            continue

        # ── R<n>-<Label> risk-entity-value sheets (Shape B) ───────────────
        m = _R_SHEET_RX.match(sname.strip())
        if m:
            label = m.group(2).strip()
            hdr = _header_map(rows[0])
            data_rows = [_project_row(r, hdr) for r in rows[1:] if not is_separator_row(r)]
            columns = [name for name, _ in sorted(hdr.items(), key=lambda kv: kv[1])]
            result["risk_entity_values"][label] = {
                "source_sheet": sname,
                "columns":      columns,
                "rows":         data_rows,
            }
            consumed_sheets.add(sname)
            continue

        hdr = _header_map(rows[0])

        # ── Shape A: Entity column discovery (template SFDs) ──────────────
        if "Entity" in hdr:
            _consume_entity_column_sheet(sname, rows, hdr, result)
            consumed_sheets.add(sname)
            continue

        # ── Shape B: sheet-prefix discovery (client SFDs) ─────────────────
        prefix = _prefix_of(sname)
        if prefix and prefix in SHEET_PREFIX_MAP:
            entity_name = SHEET_PREFIX_MAP[prefix]
            _consume_prefix_mapped_sheet(sname, rows, hdr, entity_name, result)
            consumed_sheets.add(sname)
            continue

        # ── Unknown ───────────────────────────────────────────────────────
        result["unknown_sheets"].append({
            "name":      sname,
            "row_count": len(rows) - 1,
            "reason":    "no Entity column and sheet-name prefix not in SHEET_PREFIX_MAP",
        })

    # Anything not consumed and not flagged is genuinely orphan.
    for sname in wb.sheetnames:
        if sname not in consumed_sheets and not any(
            u["name"] == sname for u in result["unknown_sheets"]
        ):
            ws = wb[sname]
            rc = sum(1 for r in ws.iter_rows(values_only=True) if any(v is not None for v in r))
            result["unknown_sheets"].append({
                "name":      sname,
                "row_count": max(0, rc - 1),
                "reason":    "not recognized by kyc_sfd profile",
            })

    return result


# ── per-shape consumers ────────────────────────────────────────────────────

def _consume_entity_column_sheet(sname, rows, hdr, result):
    """Shape A: sheet has an Entity column with a single value across data rows."""
    e_col = hdr["Entity"]
    entity_names = {
        str(r[e_col]).strip()
        for r in rows[1:]
        if e_col < len(r) and r[e_col] is not None and str(r[e_col]).strip()
    }
    if len(entity_names) != 1:
        result["unknown_sheets"].append({
            "name":      sname,
            "row_count": len(rows) - 1,
            "reason":    f"Entity column has {len(entity_names)} distinct values (expected 1)",
        })
        return

    entity_name = entity_names.pop()
    data_rows_raw = [r for r in rows[1:] if not is_separator_row(r)]
    columns = [name for name, _ in sorted(hdr.items(), key=lambda kv: kv[1])]
    data_rows = [_project_row(r, hdr) for r in data_rows_raw]

    if entity_name in ("ProjectInfo", "FicheProjet"):
        _capture_fiche_projet_keyvalue(data_rows_raw, hdr, result)

    if entity_name in result["entities"]:
        prev = result["entities"][entity_name]["source_sheet"]
        result["warnings"].append({
            "kind":           "entity_collision",
            "entity":         entity_name,
            "previous_sheet": prev,
            "current_sheet":  sname,
            "resolution":     "last-write-wins",
        })
    result["entities"][entity_name] = {
        "source_sheet": sname,
        "columns":      columns,
        "rows":         data_rows,
    }


def _consume_prefix_mapped_sheet(sname, rows, hdr, entity_name, result):
    """Shape B: entity name resolved from sheet-name prefix; no Entity column.

    For ProjectInfo in Shape B the layout is still Field/Valeur columns
    (just without an Entity column). For every other entity, all columns
    are data columns.
    """
    data_rows_raw = [r for r in rows[1:] if not is_separator_row(r)]
    columns = [name for name, _ in sorted(hdr.items(), key=lambda kv: kv[1])]
    data_rows = [_project_row(r, hdr) for r in data_rows_raw]

    if entity_name in ("ProjectInfo", "FicheProjet"):
        _capture_fiche_projet_keyvalue(data_rows_raw, hdr, result)

    if entity_name in result["entities"]:
        prev = result["entities"][entity_name]["source_sheet"]
        result["warnings"].append({
            "kind":           "entity_collision",
            "entity":         entity_name,
            "previous_sheet": prev,
            "current_sheet":  sname,
            "resolution":     "last-write-wins",
        })
    result["entities"][entity_name] = {
        "source_sheet": sname,
        "columns":      columns,
        "rows":         data_rows,
    }


def _capture_fiche_projet_keyvalue(data_rows_raw, hdr, result):
    """Populate result['fiche_projet'] from a Field/Valeur sheet.

    Triggered by the ProjectInfo entity (V1.1) or its legacy FicheProjet
    alias (V2.2 SFDs). The emitted result-key is kept as `fiche_projet`
    regardless of the V1.1 rename, so downstream tools that read
    `result["fiche_projet"]` continue to work without churn.
    """
    field_idx = hdr.get("Field")
    valeur_idx = hdr.get("Valeur")
    if field_idx is None or valeur_idx is None:
        return
    fp: dict[str, Any] = {}
    for r in data_rows_raw:
        if field_idx < len(r) and r[field_idx] is not None:
            key = str(r[field_idx]).strip()
            val = r[valeur_idx] if valeur_idx < len(r) else None
            if key:
                fp[key] = val
    if fp:
        result["fiche_projet"] = fp


def _prefix_of(sheet_name: str) -> str | None:
    """Return the leading X.Y prefix from a sheet name, e.g. '3.2 Entités Risque' → '3.2'.
    Returns None if no prefix is present."""
    m = _SHEET_PREFIX_RX.match(sheet_name)
    return m.group(1) if m else None


# ── helpers ────────────────────────────────────────────────────────────────

def _header_map(header_row: tuple) -> dict[str, int]:
    """Build a {column_name: column_index} dict from the first row."""
    out: dict[str, int] = {}
    for i, v in enumerate(header_row):
        if v is None:
            continue
        key = str(v).strip()
        if key and key not in out:  # first occurrence wins on duplicate headers
            out[key] = i
    return out


def _project_row(row: tuple, header: dict[str, int]) -> dict[str, Any]:
    """Project a tuple row into a dict keyed by column name."""
    out: dict[str, Any] = {}
    for col_name, idx in header.items():
        out[col_name] = row[idx] if idx < len(row) else None
    return out


def _read_lqt_lists_sheet(
    ws, group_col_names: tuple[str, ...] = ("liste", "list")
) -> dict[str, Any] | None:
    """Parse a V1.1 consolidated reference table (`LQT_Lists` / `LOV_Lists`).

    Header: <group> | Code | Libellé, where <group> matches one of
    `group_col_names` (normalized). Returns
        {"by_liste": {<group>: [{code, label}, ...]}, "rows": [...]}
    `rows` is the flat list (preserved for callers that want the raw view);
    `by_liste` is the grouped view (preferred for per-domain LOV lookups).
    None if the sheet is empty / missing the group or Code column.
    """
    rows = [r for r in ws.iter_rows(values_only=True) if any(v is not None for v in r)]
    if len(rows) < 2:
        return None
    hdr = _header_map(rows[0])
    liste_col = None
    code_col = None
    label_col = None
    for name, idx in hdr.items():
        n = clean(name)
        if n in group_col_names and liste_col is None:
            liste_col = idx
        elif n == "code" and code_col is None:
            code_col = idx
        elif n in ("label", "libelle", "libellé", "nom") and label_col is None:
            label_col = idx
    if liste_col is None or code_col is None:
        return None
    flat: list[dict[str, Any]] = []
    grouped: dict[str, list[dict[str, Any]]] = {}
    for r in rows[1:]:
        if liste_col >= len(r) or code_col >= len(r):
            continue
        liste = norm(r[liste_col])
        code = norm(r[code_col])
        if not liste or not code:
            continue
        label = norm(r[label_col]) if label_col is not None and label_col < len(r) else ""
        entry = {"code": code, "label": label}
        flat.append({"liste": liste, **entry})
        grouped.setdefault(liste, []).append(entry)
    return {"rows": flat, "by_liste": grouped}


def _read_rsk_lists_sheet(ws) -> dict[str, dict[str, Any]] | None:
    """Parse the V1.1 `RSK_Lists` consolidated risk-entity values table.

    Client-data shape — header: RSK_Code | Code | Libellé | Risque
        One row per (risk_entity_code, value) pair. Group rows by RSK_Code so
        downstream tools (kyc-risk-entity-config-checker C5/C6/C7,
        kyc-lov-risk-checker B1/D1) find their per-entity data under
        `risk_entity_values[<RSK_Code>] = {columns, rows}`.

    Template-schema shape — header: Entity | Field | Type | ...
        Only 3-4 rows describing the RSK_List entity's column shape. The
        function detects that shape and returns `None`, leaving
        `risk_entity_values` empty for the bare template.

    Output: `{<rsk_code>: {"columns": [...], "rows": [{...}, ...]}}` or None.
    The per-row dicts preserve column names verbatim ("Code", "Libellé",
    "Risque") so the existing adapter that probes
    `r.get("Risk level") or r.get("Niveau de risque") or r.get("Risque")`
    finds the risk-level value without modification.
    """
    rows = [r for r in ws.iter_rows(values_only=True) if any(v is not None for v in r)]
    if len(rows) < 2:
        return None
    hdr = _header_map(rows[0])
    # Template-schema detection: header contains both "Entity" and "Field".
    norm_keys = {clean(k) for k in hdr.keys()}
    if {"entity", "field"} <= norm_keys:
        return None

    rsk_col = code_col = label_col = risk_col = None
    for name, idx in hdr.items():
        n = clean(name)
        if n in ("rskcode", "rsk", "riskentitycode") and rsk_col is None:
            rsk_col = idx
        elif n == "code" and code_col is None:
            code_col = idx
        elif n in ("label", "libelle", "libellé", "nom") and label_col is None:
            label_col = idx
        elif n in ("risque", "risklevel", "niveauderisque", "risk") and risk_col is None:
            risk_col = idx
    if rsk_col is None or code_col is None:
        return None

    # Column names exposed in the output dict mirror what the V2.2 R-sheets
    # produced, so the kyc-risk-entity-config-checker adapter finds them.
    columns = ["Code", "Label FR", "Risk level"]
    grouped: dict[str, dict[str, Any]] = {}
    for r in rows[1:]:
        if rsk_col >= len(r) or code_col >= len(r):
            continue
        rsk = norm(r[rsk_col])
        code = norm(r[code_col])
        if not rsk or not code:
            continue
        label = norm(r[label_col]) if label_col is not None and label_col < len(r) else ""
        risk  = norm(r[risk_col])  if risk_col  is not None and risk_col  < len(r) else ""
        entry = {"Code": code, "Label FR": label, "Risk level": risk}
        grouped.setdefault(rsk, {"columns": columns, "rows": []})["rows"].append(entry)
    return grouped or None


def _read_lookup_sheet(ws) -> dict[str, Any] | None:
    """Parse an LQT_* / L_* lookup sheet (columns: Code, Label or Libellé).

    Returns {"rows": [{code, label}, ...]} or None if the sheet is empty /
    has no recognizable header.
    """
    rows = [r for r in ws.iter_rows(values_only=True) if any(v is not None for v in r)]
    if len(rows) < 2:
        return None
    hdr = _header_map(rows[0])
    # Find code column (case-insensitive Code)
    code_col = None
    label_col = None
    for name, idx in hdr.items():
        n = clean(name)
        if n == "code" and code_col is None:
            code_col = idx
        if n in ("label", "libelle", "libellé") and label_col is None:
            label_col = idx
    if code_col is None:
        return None
    out_rows = []
    for r in rows[1:]:
        if code_col >= len(r) or r[code_col] is None:
            continue
        code = norm(r[code_col])
        if not code:
            continue
        label = norm(r[label_col]) if label_col is not None and label_col < len(r) else ""
        out_rows.append({"code": code, "label": label})
    return {"rows": out_rows}
