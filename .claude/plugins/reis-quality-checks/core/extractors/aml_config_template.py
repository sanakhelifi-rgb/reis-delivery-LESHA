"""AML Config Template extractor profile.

Reads a Config_Template_AML_V1.1.xlsx (the schema definition itself, not a
client-filled SFD) and returns a normalized dict capturing every entity
sheet's field declarations plus the `LQT_Lists` reference data.

Mirrors the `kyc_config_template` profile structurally — both V1.1
templates share the same 10-column metadata layout
(Entity, Field, Type, Min_value, Max_value, Format, Separator, Required,
Reference, Description) plus an `LQT_Lists` consolidated reference sheet.

Two AML-specific quirks the parser handles:
  • The `7.1 Stock` sheet uses `Paramètre` instead of `Field` as the
    field-name column. Each parsed Stock row is normalised so it also
    exposes a `Field` key (= the Paramètre value), keeping the downstream
    schema builder generic.
  • Reference cells use both the simple `LIST: <sheet>` form AND a
    bracket-filter form `LIST: LQT_Lists[Liste=<name>]` that picks a
    specific list out of the consolidated LQT_Lists sheet. The bracket
    form is preserved verbatim — the schema builder decodes it.
"""
from __future__ import annotations

from typing import Any

from ._common import clean, is_separator_row, norm


META_SHEET_NAMES = ("_Config", "_Instructions", "_Changelog")


def parse(wb, *, template_wb=None) -> dict:  # noqa: ARG001 — template_wb unused for this profile
    """Extract the schema declarations from a Config_Template_AML workbook."""
    result: dict[str, Any] = {
        "schema_version": 1,
        "profile":        "aml_config_template",
        "fiche_projet":   {},
        "entities":       {},
        "lookups":        {},
        "unknown_sheets": [],
        "warnings":       [],
        "template_meta":  {},
    }

    consumed: set[str] = set()

    # ── _Config ───────────────────────────────────────────────────────────
    if "_Config" in wb.sheetnames:
        ws = wb["_Config"]
        cfg: dict[str, Any] = {}
        for r in ws.iter_rows(values_only=True):
            if r and r[0] and len(r) >= 2 and r[1] is not None:
                cfg[str(r[0]).strip()] = r[1]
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

        if sname == "LQT_Lists":
            lk = _read_lqt_lists_sheet(ws)
            if lk is not None:
                result["lookups"]["LQT_Lists"] = {"source_sheet": sname, **lk}
            consumed.add(sname)
            continue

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
        # Some sheets carry trailing informational notes (e.g. "ℹ V1.1 :
        # cette feuille était…") that land in the Entity column. Filter them
        # out so the "exactly 1 distinct entity per sheet" invariant holds.
        # Heuristic: an entity name is short (< 40 chars), without a colon,
        # and doesn't start with an info emoji or list marker.
        def _looks_like_entity_name(v) -> bool:
            if v is None:
                return False
            s = str(v).strip()
            if not s or len(s) >= 40 or ":" in s:
                return False
            if s.startswith(("ℹ", "⚠", "·", "—", "–", "→")):
                return False
            return True

        entity_rows = [r for r in rows[1:]
                       if e_col < len(r) and _looks_like_entity_name(r[e_col])]
        names = {str(r[e_col]).strip() for r in entity_rows}
        if len(names) != 1:
            result["unknown_sheets"].append({
                "name":      sname,
                "row_count": len(rows) - 1,
                "reason":    f"Entity column has {len(names)} distinct values (expected 1)",
            })
            continue

        entity_name = names.pop()
        # Project only the rows that passed the entity-name guard above,
        # so trailing informational notes don't pollute the field list.
        data_rows = [_project_row(r, hdr) for r in entity_rows
                     if not is_separator_row(r)]

        # Normalise the `Paramètre` column to `Field` so downstream consumers
        # don't need to special-case the `7.1 Stock` sheet (which uses the
        # FR "Paramètre" header instead of the English "Field" used by every
        # other entity sheet in V1.1).
        if "Paramètre" in hdr and "Field" not in hdr:
            for row in data_rows:
                if "Paramètre" in row and row["Paramètre"] is not None:
                    row.setdefault("Field", row["Paramètre"])

        columns = [name for name, _ in sorted(hdr.items(), key=lambda kv: kv[1])]

        # ProjectInfo (the V1.1 ProjectInfo entity is the equivalent of the
        # legacy V1.0 FicheProjet). Surface its field declarations under
        # `fiche_projet` for convenience so downstream tools have the same
        # entry point as the KYC pipeline.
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
            "reason":    "not recognized by aml_config_template profile",
        })

    return result


# ── helpers ────────────────────────────────────────────────────────────────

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
        {"rows": [{liste, code, label}, ...],
         "by_liste": {<liste>: [{code, label}, ...]}}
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
        # Skip the `── DocumentType ──` group-divider rows that LQT_Lists uses
        # as visual section markers (no Code value, framed liste field).
        if liste.startswith("──") or liste.startswith("--"):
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
