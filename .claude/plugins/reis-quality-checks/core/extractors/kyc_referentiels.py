"""KYC Referentiels extractor profile — V1.1.

Parses the client-declared LOV catalogue carried inside a project's KYC SFD
workbook and emits a normalized list of "discovered LOVs". Scope is limited
to the catalogue pair:

  - `3.4 LOVs`   declares each LOV the client adds (one row per LOV;
                 header `Code | Libellé | Type Valeurs | Description`).
  - `LOV_Lists`  carries their values, keyed by `LOV_Code` (header
                 `LOV_Code | Code | Libellé`).

Both sheet names exist in the bare V1.1 template too, but with a schema-
declaration shape (header `Entity | Field | Type | …` and only the 3-4
schema rows). The reader auto-detects which shape is present and skips the
template's schema-only rows.

The emitted `discovered_lovs` dict shape is preserved from the legacy
profile so downstream `tools/kyc-referentiels-lov-checker/` and
`tools/kyc-lov-risk-checker/` keep working without adapter changes. Each
entry carries a `detection` value:

  - LOV_CATALOGUE      — declared in `3.4 LOVs`. Its `rows` come from
                         `LOV_Lists` joined on `LOV_Code = Code`.
  - DECLARED_NO_VALUES — declared in `3.4 LOVs` but no rows in `LOV_Lists`.

Column names are matched fuzzily (`Libellé` ≈ `Libelle` ≈ `Label`, accents/
case ignored) via core.extractors._common.fuzzy_match.

`LQT_Lists` (system lists) and `RSK_Lists` (risk-entity values) are NOT
consumed here. System LOVs are surfaced by the `kyc_sfd` profile under
`lookups.LQT_Lists`; risk-entity values by the same profile under
`risk_entity_values`.
"""
from __future__ import annotations

from typing import Any

from ._common import clean, fuzzy_match, is_separator_row, norm


LOV_CATALOGUE_SHEET_VARIANTS = ["3.4 LOVs", "3.4LOVs", "LOVs"]
LOV_VALUES_SHEET_VARIANTS    = ["LOV_Lists", "LOV Lists", "LOVLists", "lov_lists"]

# `3.4 LOVs` in client-data shape: one row per declared LOV.
LOV_CATALOGUE_COLS = {
    "code":         ["Code", "LOV code", "LOV_Code"],
    "label":        ["Libellé", "Libelle", "Label", "Nom"],
    "type_valeurs": ["Type Valeurs", "Type_Valeurs", "Value Type", "Type"],
    "description":  ["Description", "Desc", "Commentaire", "Comment"],
}

# `LOV_Lists` in client-data shape: one row per value, grouped by `LOV_Code`.
LOV_VALUES_COLS = {
    "lov_code": ["LOV_Code", "LOV code", "LOV_code", "lov_code"],
    "code":     ["Code"],
    "label":    ["Libellé", "Libelle", "Label", "Nom"],
}

# Header columns that mark a sheet as schema-declaration (template) rather
# than data (client SFD). When present, skip the sheet — its rows describe
# the entity's shape, not actual values.
_SCHEMA_HEADER_MARKERS = {"entity", "field"}


def parse(wb, *, template_wb=None) -> dict:  # noqa: ARG001 — template_wb unused
    """Parse an SFD workbook's `3.4 LOVs` + `LOV_Lists` into discovered_lovs[]."""
    result: dict[str, Any] = {
        "schema_version":  2,
        "profile":         "kyc_referentiels",
        "fiche_projet":    {},
        "entities":        {},
        "lookups":         {},
        "discovered_lovs": [],
        "unknown_sheets":  [],
        "warnings":        [],
    }

    cat_ws = _find_sheet(wb, LOV_CATALOGUE_SHEET_VARIANTS)
    val_ws = _find_sheet(wb, LOV_VALUES_SHEET_VARIANTS)

    consumed: set[str] = set()

    # ── 3.4 LOVs + LOV_Lists (client-declared catalogue) ─────────────────────
    # Both sheets exist in the bare template too, but with a schema-declaration
    # header (Entity | Field | Type | ...). Only client SFDs populate them with
    # actual data — we detect that by checking whether the header is the data
    # shape we expect.
    cat_data_rows: list[tuple[int, dict[str, Any]]] = []
    if cat_ws is not None and _is_data_shape(cat_ws):
        consumed.add(cat_ws.title)
        rows, _ = _read_table(cat_ws, LOV_CATALOGUE_COLS)
        for i, r in enumerate(rows, start=2):
            if norm(r.get("code")):
                cat_data_rows.append((i, r))
    elif cat_ws is not None:
        consumed.add(cat_ws.title)   # template's schema-only shape — silently skip
    else:
        result["warnings"].append({
            "kind":  "missing_sheet",
            "sheet": "3.4 LOVs",
            "note":  "Catalogue sheet '3.4 LOVs' not found — no LOVs can be discovered.",
        })

    val_groups: dict[str, list[tuple[int, dict[str, Any]]]] = {}
    if val_ws is not None and _is_data_shape(val_ws):
        consumed.add(val_ws.title)
        rows, _ = _read_table(val_ws, LOV_VALUES_COLS)
        for i, r in enumerate(rows, start=2):
            lov_code = norm(r.get("lov_code"))
            if not lov_code:
                continue
            val_groups.setdefault(_norm_key(lov_code), []).append((i, r))
    elif val_ws is not None:
        consumed.add(val_ws.title)
    else:
        result["warnings"].append({
            "kind":  "missing_sheet",
            "sheet": "LOV_Lists",
            "note":  "Values sheet 'LOV_Lists' not found — every declared LOV "
                     "will be reported as DECLARED_NO_VALUES.",
        })

    declared_codes_seen: set[str] = set()
    for cat_idx, cat_row in cat_data_rows:
        lov_code = norm(cat_row.get("code"))
        label    = norm(cat_row.get("label"))
        applied  = norm(cat_row.get("description"))
        key = _norm_key(lov_code)
        declared_codes_seen.add(key)

        entries = val_groups.get(key, [])
        rows_out, anomalies = _build_rows_out(entries, lov_code)
        detection = "LOV_CATALOGUE" if rows_out else "DECLARED_NO_VALUES"
        if not rows_out:
            anomalies.append(
                f"LOV '{lov_code}' declared in '3.4 LOVs' but no rows in 'LOV_Lists'"
            )
        result["discovered_lovs"].append({
            "sheet_name":          val_ws.title if val_ws is not None else (cat_ws.title if cat_ws else ""),
            "declared_name":       lov_code,
            "label_fr":            label,
            "applied_to":          applied,
            "detection":           detection,
            "resolution_strategy": "CATALOGUE_DIRECT",
            "resolution_score":    1.0 if rows_out else 0.0,
            "rows":                rows_out,
            "anomalies":           anomalies,
        })

    # Orphan LOV_Lists rows whose LOV_Code isn't declared in 3.4 LOVs
    for key, entries in val_groups.items():
        if key in declared_codes_seen:
            continue
        result["warnings"].append({
            "kind":  "orphan_lov_values",
            "code":  norm(entries[0][1].get("lov_code")),
            "count": len(entries),
            "note":  f"LOV_Lists has {len(entries)} row(s) with LOV_Code "
                     f"{norm(entries[0][1].get('lov_code'))!r} but it isn't "
                     f"declared in '3.4 LOVs'.",
        })

    # ── Surface non-LOV sheets that look LOV-related but weren't consumed ────
    for sn in wb.sheetnames:
        if sn in consumed:
            continue
        cn = clean(sn)
        if "lov" in cn:
            ws = wb[sn]
            rc = sum(1 for r in ws.iter_rows(values_only=True)
                     if any(v is not None for v in r))
            result["unknown_sheets"].append({
                "name":      sn,
                "row_count": max(0, rc - 1),
                "reason":    "name contains 'lov' but not recognized as "
                             "3.4 LOVs / LOV_Lists",
            })

    return result


# ── Helpers ───────────────────────────────────────────────────────────────────

def _norm_key(s: str) -> str:
    """Normalised comparison key (accent + case insensitive)."""
    return clean(s)


def _is_data_shape(ws) -> bool:
    """Tell apart a client-SFD data sheet from the template's schema-declaration
    shape for `3.4 LOVs` and `LOV_Lists`.

    Template header: `Entity | Field | Type | Format | …` — rows describe the
    entity's columns. We skip those (handled by the kyc_sfd Shape A path).

    Client-data header: `Code | Libellé | …` (3.4 LOVs) or `LOV_Code | Code |
    Libellé` (LOV_Lists) — rows are the actual catalogue / values. We consume
    those here.

    Heuristic: if the header row contains both "entity" and "field" (case-
    insensitive, accent-folded), it's the schema shape — skip.
    """
    try:
        first = next(ws.iter_rows(values_only=True, max_row=1))
    except StopIteration:
        return False
    header_norm = {clean(c) for c in first if c is not None}
    return not (_SCHEMA_HEADER_MARKERS <= header_norm)


def _build_rows_out(
    entries: list[tuple[int, dict[str, Any]]],
    declared_name: str,
) -> tuple[list[dict[str, Any]], list[str]]:
    """Materialise the `rows` list + duplicate anomalies for one LOV.

    Legacy V2.2 row shape preserved (`label_en`, `parent`, `is_enabled` set to
    None because V1.1's `LOV_Lists` doesn't carry those columns).
    """
    rows_out: list[dict[str, Any]] = []
    anomalies: list[str] = []
    seen: dict[str, int] = {}
    for row_idx, r in entries:
        value_code = norm(r.get("code"))
        label      = norm(r.get("label"))
        if not value_code:
            anomalies.append(f"row {row_idx}: empty Code (dropped)")
            continue
        seen[value_code] = seen.get(value_code, 0) + 1
        rows_out.append({
            "code":       value_code,
            "label":      label,
            "row_index":  row_idx,
            "label_en":   None,
            "parent":     None,
            "is_enabled": None,
        })
    for code, n in seen.items():
        if n > 1:
            anomalies.append(f"Value code '{code}' duplicated {n} times in '{declared_name}'")
    return rows_out, anomalies


def _find_sheet(wb, variants: list[str]):
    """Find a worksheet whose title fuzzy-matches any variant. None if absent."""
    titles = list(wb.sheetnames)
    for v in variants:
        idx = fuzzy_match(v, titles)
        if idx is not None:
            return wb[titles[idx]]
    return None


def _read_table(ws, col_spec: dict[str, list[str]]
                ) -> tuple[list[dict[str, Any]], dict[str, int | None]]:
    """Read a sheet's data rows, projecting each row to {key: value} per col_spec.

    Returns (rows, col_index_map). Blank and separator rows are skipped.
    """
    rows = [r for r in ws.iter_rows(values_only=True)
            if any(v is not None for v in r)]
    if not rows:
        return [], {k: None for k in col_spec}

    header = [norm(c) for c in rows[0]]
    col_idx: dict[str, int | None] = {}
    for key, variants in col_spec.items():
        idx = None
        for v in variants:
            idx = fuzzy_match(v, header)
            if idx is not None:
                break
        col_idx[key] = idx

    data: list[dict[str, Any]] = []
    for raw in rows[1:]:
        if is_separator_row(raw):
            continue
        proj: dict[str, Any] = {}
        for key, idx in col_idx.items():
            if idx is None or idx >= len(raw):
                proj[key] = None
            else:
                proj[key] = raw[idx]
        data.append(proj)
    return data, col_idx
