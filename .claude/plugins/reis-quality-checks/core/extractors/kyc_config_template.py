"""KYC Config Template extractor profile.

Reads a Config_Template_KYC_V*.xlsx (the schema definition itself, not a
client-filled SFD) and returns a normalized dict capturing every entity
sheet's field declarations plus the LQT_* lookup tables.

Structurally identical to kyc_sfd: schema sheets all have an `Entity` column
and Field-row layout. The difference is semantic — here, the `Valeur` column
is empty (it's a template; clients fill it). The `Required` / `Reference` /
`Type` / `Description` columns carry the contract.

Used for:
  - tools that validate an SFD against the template (cross-reference required
    fields, allowed reference codes, etc.)
  - diffing template versions to see what changed between V2.1 and V2.2.
"""
from __future__ import annotations

from typing import Any

from ._common import clean, is_separator_row, norm


# Sheets to capture verbatim as `meta` rather than as entities.
META_SHEET_NAMES = ("_Config", "_Instructions", "_Changelog")


def parse(wb, *, template_wb=None) -> dict:  # noqa: ARG001 — template_wb unused for this profile
    """Extract the schema declarations from a Config_Template_KYC workbook."""
    result: dict[str, Any] = {
        "schema_version": 1,
        "profile":        "kyc_config_template",
        "fiche_projet":   {},        # template's FicheProjet schema, not a Valeur dict
        "entities":       {},
        "lookups":        {},
        "unknown_sheets": [],
        "warnings":       [],
        "template_meta":  {},        # _Config rows, _Changelog rows
    }

    consumed: set[str] = set()

    # ── _Config ───────────────────────────────────────────────────────────
    if "_Config" in wb.sheetnames:
        ws = wb["_Config"]
        cfg: dict[str, Any] = {}
        for r in ws.iter_rows(values_only=True):
            if r and r[0] and len(r) >= 2 and r[1] is not None:
                cfg[str(r[0]).strip()] = r[1]
        # Drop the header row (Setting / Value / Description)
        cfg.pop("Setting", None)
        result["template_meta"]["config"] = cfg
        consumed.add("_Config")

    # ── _Instructions ─────────────────────────────────────────────────────
    if "_Instructions" in wb.sheetnames:
        ws = wb["_Instructions"]
        lines = []
        for r in ws.iter_rows(values_only=True):
            v = r[0] if r else None
            if v is not None and str(v).strip():
                lines.append(str(v))
        if lines:
            result["template_meta"]["instructions"] = "\n".join(lines)
        consumed.add("_Instructions")

    # ── _Changelog ────────────────────────────────────────────────────────
    if "_Changelog" in wb.sheetnames:
        ws = wb["_Changelog"]
        rows = [r for r in ws.iter_rows(values_only=True) if any(v is not None for v in r)]
        if len(rows) >= 2:
            header = _header_map(rows[1] if str(rows[0][0]).startswith("CHANGELOG") else rows[0])
            data_start = 2 if str(rows[0][0]).startswith("CHANGELOG") else 1
            cl_rows = [_project_row(r, header) for r in rows[data_start:] if not is_separator_row(r)]
            result["template_meta"]["changelog"] = cl_rows
        consumed.add("_Changelog")

    # ── entity / lookup sheets ────────────────────────────────────────────
    for sname in wb.sheetnames:
        if sname in consumed:
            continue
        ws = wb[sname]

        # V1.1 consolidates per-domain LQT sheets into a single flat LQT_Lists
        # table (Liste/Code/Libellé). Defer per-domain grouping to the
        # `kyc_referentiels` profile — here we just stash the raw rows.
        if sname == "LQT_Lists":
            lk = _read_lqt_lists_sheet(ws)
            if lk is not None:
                result["lookups"]["LQT_Lists"] = {"source_sheet": sname, **lk}
            consumed.add(sname)
            continue

        # Legacy per-domain LQT_<Domain> / L_<Name> sheets (V2.2 layout) —
        # retained for back-compat with hand-edited workbooks.
        if sname.startswith("LQT_") or sname.startswith("L_"):
            lk = _read_lookup_sheet(ws)
            if lk is not None:
                result["lookups"][sname] = {"source_sheet": sname, **lk}
            consumed.add(sname)
            continue

        if sname.startswith("_"):
            consumed.add(sname)
            continue

        rows = [r for r in ws.iter_rows(values_only=True) if any(v is not None for v in r)]
        if len(rows) < 2:
            continue

        hdr = _header_map(rows[0])
        if "Entity" not in hdr:
            result["unknown_sheets"].append({
                "name":      sname,
                "row_count": len(rows) - 1,
                "reason":    "no Entity column",
            })
            continue

        e_col = hdr["Entity"]
        names = {
            str(r[e_col]).strip()
            for r in rows[1:]
            if e_col < len(r) and r[e_col] is not None and str(r[e_col]).strip()
        }
        if len(names) != 1:
            result["unknown_sheets"].append({
                "name":      sname,
                "row_count": len(rows) - 1,
                "reason":    f"Entity column has {len(names)} distinct values (expected 1)",
            })
            continue

        entity_name = names.pop()
        data_rows = [_project_row(r, hdr) for r in rows[1:] if not is_separator_row(r)]
        columns = [name for name, _ in sorted(hdr.items(), key=lambda kv: kv[1])]

        # ProjectInfo (V1.1) / FicheProjet (V2.2 alias) in the template is a
        # Field-list (no Valeur values filled). Surface its declarations under
        # `fiche_projet` for convenience — the result key is preserved across
        # the V1.1 entity rename so downstream tools don't need to migrate.
        if entity_name in ("ProjectInfo", "FicheProjet"):
            field_idx = hdr.get("Field")
            req_idx = hdr.get("Required")
            type_idx = hdr.get("Type")
            ref_idx = hdr.get("Reference")
            fp: dict[str, dict[str, Any]] = {}
            for r in rows[1:]:
                if is_separator_row(r):
                    continue
                if field_idx is None or field_idx >= len(r) or r[field_idx] is None:
                    continue
                key = str(r[field_idx]).strip()
                if not key:
                    continue
                fp[key] = {
                    "type":      r[type_idx] if type_idx is not None and type_idx < len(r) else None,
                    "required":  r[req_idx]  if req_idx  is not None and req_idx  < len(r) else None,
                    "reference": r[ref_idx]  if ref_idx  is not None and ref_idx  < len(r) else None,
                }
            result["fiche_projet"] = fp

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
        consumed.add(sname)

    # Anything left unconsumed gets flagged.
    for sname in wb.sheetnames:
        if sname in consumed:
            continue
        if any(u["name"] == sname for u in result["unknown_sheets"]):
            continue
        ws = wb[sname]
        rc = sum(1 for r in ws.iter_rows(values_only=True) if any(v is not None for v in r))
        result["unknown_sheets"].append({
            "name":      sname,
            "row_count": max(0, rc - 1),
            "reason":    "not recognized by kyc_config_template profile",
        })

    return result


# ── helpers (mirror kyc_sfd) ───────────────────────────────────────────────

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
        {"rows": [{liste, code, label}, ...], "by_liste": {<liste>: [{code, label}, ...]}}
    or None if the sheet has no recognisable header.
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
        label = norm(r[label_col]) if label_col is not None and label_col < len(r) else ""
        flat.append({"liste": liste, "code": code, "label": label})
        grouped.setdefault(liste, []).append({"code": code, "label": label})
    return {"rows": flat, "by_liste": grouped}


def _read_lookup_sheet(ws) -> dict[str, Any] | None:
    rows = [r for r in ws.iter_rows(values_only=True) if any(v is not None for v in r)]
    if len(rows) < 2:
        return None
    hdr = _header_map(rows[0])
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
