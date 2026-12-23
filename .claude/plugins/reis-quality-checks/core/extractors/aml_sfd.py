"""AML SFD extractor profile.

Reads a client-supplied AML SFD Config workbook. Sheet identification is by
substring match against normalized sheet names (the same `SHEET_LOOKUP`
strategy used by `tools/aml-spec-checker/runner_hook.py`).

Recognises both legacy V1.0 / V2.x sheet titles (`1.1 FicheProjet`,
`4.1 SeuilsIndicateurs`, `7.1 Roles`, …) and V1.1 titles
(`1.1 ProjectInfo`, `4.1 Thresholds`, `8.1 Roles`, plus new V1.1-only
sheets `5.4 Queues`, `5.5 QueueRules`, `5.6 CaseConfigurations`,
`5.7 CaseTaskAccessModes`, `7.1 Stock`). When a sheet matches a known
entity, its first non-empty row becomes the header and subsequent rows
are projected into dicts keyed by column name. Sheets not matched get
listed under `unknown_sheets`.

`LQT_Lists` (V1.1 consolidated reference table — header
`Liste | Code | Libellé`) is lifted into `result["lookups"]["LQT_Lists"]`
both as a flat row list and grouped by Liste; legacy `LQT_<Domain>` /
`L_<Name>` per-domain lookup sheets are surfaced under their own keys.
"""
from __future__ import annotations

from typing import Any

from ._common import clean, is_separator_row, norm


# Logical entity name → list of normalized substrings (no spaces, dots, accents).
# First match wins.
#
# Naming-stability note: entity names follow the legacy French / V2 convention
# (FicheProjet, Indicateurs, SeuilsIndicateurs, …) so downstream tools that
# read result["entities"][<name>] don't need migration. V1.1 English sheet
# names (ProjectInfo, Indicators, Thresholds, WF_AML_Forms, …) are aliased
# into the same buckets via additional substring patterns.
ENTITY_PROFILE: dict[str, list[str]] = {
    "FicheProjet":         ["11ficheprojet", "11fiche", "ficheprojet",
                            "11projectinfo", "projectinfo"],            # V1.1 alias
    "Segments":            ["21segments", "21 segments", "segments"],
    "SegmentCriteres":     ["22", "segmentcritere", "criteres",
                            "segmentcriteria"],                          # V1.1 alias
    "Indicateurs":         ["31indicateurs", "31 indicateurs", "indicateurs",
                            "31indicators", "indicators"],               # V1.1 alias
    "SeuilsIndicateurs":   ["41seuils", "seuilsindicateurs", "seuils",
                            "41thresholds", "thresholds"],               # V1.1 alias
    "WF_AML":              ["51wf", "51 wf", "wfaml", "wf_aml"],
    "WF_FORMS":            ["52wf", "52 wf", "wfforms", "wf_forms",
                            "52wfamlforms", "wfamlforms"],               # V1.1 alias
    "Mail_Templates":      ["53mail", "53 mail", "mailtemplates",
                            "mail_templates"],
    "Queues":              ["54queues", "queues"],                       # NEW in V1.1
    "QueueRules":          ["55queuerules", "queuerules"],               # NEW in V1.1
    "CaseConfigurations":  ["56caseconfigurations", "caseconfigurations"], # NEW in V1.1
    "CaseTaskAccessModes": ["57casetaskaccessmodes", "casetaskaccessmodes"], # NEW in V1.1
    "Reportings":          ["61report", "reportings"],
    "ReportFields":        ["62report", "reportfields"],
    "Stock":               ["71stock", "stock"],                         # NEW in V1.1
    "Roles":               ["71roles", "71 roles", "81roles", "81 roles",
                            "roles"],                                    # V1.0 + V1.1 alias
    "Sections_Access":     ["72sectionsaccess", "82sectionsaccess",
                            "sectionsaccess", "sections_access"],        # V1.0 + V1.1 alias
}


def parse(wb, *, template_wb=None) -> dict:  # noqa: ARG001
    result: dict[str, Any] = {
        "schema_version": 1,
        "profile":        "aml_sfd",
        "fiche_projet":   {},
        "entities":       {},
        "lookups":        {},
        "unknown_sheets": [],
        "warnings":       [],
    }

    consumed_sheets: set[str] = set()

    # Skip meta sheets up front so the entity-first loop doesn't see them.
    for sname in wb.sheetnames:
        if sname.startswith("_"):
            consumed_sheets.add(sname)

    # ── Lookup sheets (V1.1 LQT_Lists + legacy LQT_<Domain> / L_<Name>) ───
    # Pulled out *before* entity-matching so they don't surface as
    # `unknown_sheets`. LQT_Lists is the V1.1 consolidated reference table
    # (header: Liste | Code | Libellé); we also expose synthetic per-Liste
    # keys (LQT_<bucket>) so legacy callers that expected V2.2's individual
    # per-domain sheets keep working.
    for sname in wb.sheetnames:
        if sname in consumed_sheets:
            continue
        if sname == "LQT_Lists":
            grouped = _read_lqt_lists_sheet(wb[sname])
            if grouped is not None:
                result["lookups"]["LQT_Lists"] = {"source_sheet": sname, **grouped}
                for liste, bucket_rows in grouped["by_liste"].items():
                    result["lookups"][f"LQT_{liste}"] = {
                        "source_sheet": sname,
                        "rows":         bucket_rows,
                    }
            consumed_sheets.add(sname)
            continue
        if sname.startswith("LQT_") or sname.startswith("L_"):
            lookup = _read_lookup_sheet(wb[sname])
            if lookup is not None:
                result["lookups"][sname] = {"source_sheet": sname, **lookup}
            consumed_sheets.add(sname)
            continue

    # Entity-first matching: each entity claims the first unused sheet whose
    # normalized title contains any of its substring patterns. Avoids the
    # bug where a generic substring (e.g. "indicateurs") would eat a more
    # specific sheet (e.g. "4.1 SeuilsIndicateurs") on a sheet-first scan.
    sheet_to_entity: dict[str, str] = {}
    for entity, patterns in ENTITY_PROFILE.items():
        for sname in wb.sheetnames:
            if sname in consumed_sheets or sname in sheet_to_entity:
                continue
            title_n = clean(sname)
            if any(clean(p) in title_n for p in patterns):
                sheet_to_entity[sname] = entity
                break

    for sname, matched_entity in sheet_to_entity.items():
        ws = wb[sname]
        rows = [r for r in ws.iter_rows(values_only=True) if any(v is not None for v in r)]
        if len(rows) < 2:
            result["warnings"].append({
                "sheet": sname,
                "kind":  "empty_entity_sheet",
                "entity": matched_entity,
            })
            consumed_sheets.add(sname)
            continue

        hdr = _header_map(rows[0])
        if not hdr:
            result["warnings"].append({
                "sheet": sname,
                "kind":  "no_recognizable_header",
                "entity": matched_entity,
            })
            consumed_sheets.add(sname)
            continue

        columns = [name for name, _ in sorted(hdr.items(), key=lambda kv: kv[1])]
        data_rows = [_project_row(r, hdr) for r in rows[1:] if not is_separator_row(r)]

        # FicheProjet special-case: Field / Valeur pairs (or single horizontal row).
        if matched_entity == "FicheProjet":
            field_idx = hdr.get("Field")
            valeur_idx = hdr.get("Valeur")
            fp: dict[str, Any] = {}
            if field_idx is not None and valeur_idx is not None:
                for r in rows[1:]:
                    if is_separator_row(r):
                        continue
                    if field_idx >= len(r) or r[field_idx] is None:
                        continue
                    key = str(r[field_idx]).strip()
                    val = r[valeur_idx] if valeur_idx < len(r) else None
                    if key:
                        fp[key] = val
            else:
                # Horizontal layout: header row = field names, second row = values.
                if len(rows) >= 2:
                    for col_name, idx in hdr.items():
                        if col_name == "Entity":
                            continue
                        v = rows[1][idx] if idx < len(rows[1]) else None
                        fp[col_name] = v
            result["fiche_projet"] = fp

        # Stock special-case: V1.1 SFDs use a vertical Paramètre|Valeur layout
        # (4 named parameters, one record total). Pivot to a single wide row so
        # runner_hook reads each parameter by name like any other entity. When
        # the sheet doesn't carry both columns (e.g. the bundled template
        # metadata, which has `Paramètre|Type|Required|...` instead), the
        # default row-per-record projection above is kept unchanged.
        if matched_entity == "Stock":
            param_idx = (hdr.get("Paramètre") or hdr.get("Parametre")
                         or hdr.get("Paramètres") or hdr.get("Parameter")
                         or hdr.get("Field"))
            valeur_idx = (hdr.get("Valeur") or hdr.get("Valeurs")
                          or hdr.get("Value"))
            if param_idx is not None and valeur_idx is not None:
                wide: dict[str, Any] = {"Entity": "Stock"}
                for r in rows[1:]:
                    if is_separator_row(r):
                        continue
                    if param_idx >= len(r) or r[param_idx] is None:
                        continue
                    key = str(r[param_idx]).strip()
                    if not key:
                        continue
                    val = r[valeur_idx] if valeur_idx < len(r) else None
                    wide[key] = val
                if len(wide) > 1:  # at least one (param, value) pair pivoted
                    data_rows = [wide]
                    columns = ["Entity"] + [k for k in wide.keys() if k != "Entity"]

        result["entities"][matched_entity] = {
            "source_sheet": sname,
            "columns":      columns,
            "rows":         data_rows,
        }
        consumed_sheets.add(sname)

    # Surface unmatched sheets (excluding the meta ones we already skipped).
    for sname in wb.sheetnames:
        if sname in consumed_sheets:
            continue
        ws = wb[sname]
        rc = sum(1 for r in ws.iter_rows(values_only=True) if any(v is not None for v in r))
        result["unknown_sheets"].append({
            "name":      sname,
            "row_count": max(0, rc - 1),
            "reason":    "not recognized by aml_sfd profile",
        })

    # If a known entity was not found at all, add a warning.
    for entity_name in ENTITY_PROFILE:
        if entity_name not in result["entities"]:
            result["warnings"].append({
                "kind":   "missing_entity",
                "entity": entity_name,
            })

    return result


# ── helpers ────────────────────────────────────────────────────────────────

def _match_entity(sheet_name: str) -> str | None:
    """Return the logical entity name for a worksheet, or None."""
    title_n = clean(sheet_name)
    for entity, patterns in ENTITY_PROFILE.items():
        for p in patterns:
            if clean(p) in title_n:
                return entity
    return None


def _header_map(header_row: tuple) -> dict[str, int]:
    out: dict[str, int] = {}
    for i, v in enumerate(header_row):
        if v is None:
            continue
        key = str(v).strip()
        if key and key not in out:
            out[key] = i
    return out


def _project_row(row: tuple, header: dict[str, int]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for col_name, idx in header.items():
        out[col_name] = row[idx] if idx < len(row) else None
    return out


def _read_lqt_lists_sheet(ws) -> dict[str, Any] | None:
    """Parse the V1.1 `LQT_Lists` consolidated reference table.

    Header: Liste | Code | Libellé. Returns
        {"rows":     [{liste, code, label}, ...],
         "by_liste": {<liste>: [{code, label}, ...]}}
    or None when the sheet is empty / missing required columns.
    """
    rows = [r for r in ws.iter_rows(values_only=True) if any(v is not None for v in r)]
    if len(rows) < 2:
        return None
    hdr = _header_map(rows[0])
    liste_col = code_col = label_col = None
    for name, idx in hdr.items():
        n = clean(name)
        if n in ("liste", "list") and liste_col is None:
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
        # Skip visual section dividers (framed liste field, no code).
        if liste.startswith("──") or liste.startswith("--"):
            continue
        label = norm(r[label_col]) if label_col is not None and label_col < len(r) else ""
        flat.append({"liste": liste, "code": code, "label": label})
        grouped.setdefault(liste, []).append({"code": code, "label": label})
    return {"rows": flat, "by_liste": grouped}


def _read_lookup_sheet(ws) -> dict[str, Any] | None:
    """Parse a legacy single-domain lookup sheet (LQT_<Domain> / L_<Name>).

    Header: Code | Libellé (in some order). Returns {"rows": [{code, label}, ...]}
    or None when no Code column can be located.
    """
    rows = [r for r in ws.iter_rows(values_only=True) if any(v is not None for v in r)]
    if len(rows) < 2:
        return None
    hdr = _header_map(rows[0])
    code_col = label_col = None
    for name, idx in hdr.items():
        n = clean(name)
        if n == "code" and code_col is None:
            code_col = idx
        elif n in ("label", "libelle", "libellé", "nom") and label_col is None:
            label_col = idx
    if code_col is None:
        return None
    out_rows: list[dict[str, Any]] = []
    for r in rows[1:]:
        if code_col >= len(r) or r[code_col] is None:
            continue
        code = norm(r[code_col])
        if not code:
            continue
        label = norm(r[label_col]) if label_col is not None and label_col < len(r) else ""
        out_rows.append({"code": code, "label": label})
    return {"rows": out_rows}
