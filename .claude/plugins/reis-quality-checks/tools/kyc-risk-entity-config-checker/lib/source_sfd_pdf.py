# -*- coding: utf-8 -*-
"""
source_sfd_pdf.py — Extract risk entities / values / levels from SFD PDF
=========================================================================
Uses pdfplumber to pull every table in the PDF, then classifies them with
heuristics based on column-header keywords.

Returns the same structure as source_sfd_xlsx.parse():
  {risk_levels, expected_entities, expected_values, meta}

Limitations:
  - PDF extraction is inherently lossy; misaligned columns may produce empty
    cells. The skill reports per-table detection verdict.
  - If heuristics fail for a given project, supply a JSON override via
    --sfd-pdf-override <path>  (dict with keys matching the return structure).
"""

import json
import re
from pathlib import Path

try:
    import pdfplumber
except ImportError:
    pdfplumber = None


# Heuristic keyword sets (lowercased, accent-insensitive after _clean)
ENTITY_TABLE_HEADERS = {"entite", "entity", "label", "libelle", "apikey", "ponderation",
                        "poids", "weight", "coef"}
VALUE_TABLE_HEADERS  = {"code", "libelle", "label", "name", "risque", "risk", "niveau",
                        "level"}
LEVEL_TABLE_HEADERS  = {"niveau", "level", "valeur", "value", "min", "max", "couleur",
                        "color"}


def _strip_accents(s: str) -> str:
    import unicodedata
    return ''.join(c for c in unicodedata.normalize('NFKD', s)
                   if not unicodedata.combining(c))


def _clean(s) -> str:
    if s is None:
        return ""
    return _strip_accents(str(s)).lower().strip().replace(" ", "").replace("_", "").replace("-", "").replace("é","e").replace("è","e")


def _score_header(header: list, target_keys: set) -> int:
    if not header:
        return 0
    return sum(1 for h in header if _clean(h) in target_keys)


def _first_nonempty_row(rows: list[list]) -> tuple[int, list] | None:
    for i, row in enumerate(rows):
        cleaned = [(c or "").strip() if isinstance(c, str) else "" for c in row]
        if any(cleaned):
            return i, cleaned
    return None


def _table_to_records(rows: list[list]) -> list[dict]:
    """Assume first non-empty row is the header; return list of dicts keyed
    by header (cleaned)."""
    header_info = _first_nonempty_row(rows)
    if not header_info:
        return []
    header_idx, header = header_info
    keys = [_clean(h) for h in header]
    out = []
    for row in rows[header_idx + 1:]:
        if not row or not any((c or "").strip() if isinstance(c, str) else c for c in row):
            continue
        rec = {}
        for i, cell in enumerate(row):
            if i < len(keys) and keys[i]:
                rec[keys[i]] = (cell or "").strip() if isinstance(cell, str) else cell
        if any(rec.values()):
            rec["__header__"] = header
            out.append(rec)
    return out


def _is_entity_table(header: list) -> bool:
    score = _score_header(header, ENTITY_TABLE_HEADERS)
    has_pond = any(_clean(h) in {"ponderation", "poids", "weight", "coef"} for h in header)
    has_name = any(_clean(h) in {"apikey", "entite", "entity", "label", "libelle", "name"}
                   for h in header)
    return has_pond and has_name


def _is_level_table(header: list) -> bool:
    has_level = any(_clean(h) in {"niveau", "level"} for h in header)
    has_value = any(_clean(h) in {"valeur", "value", "min", "max"} for h in header)
    return has_level and has_value and _score_header(header, ENTITY_TABLE_HEADERS) < 2


def _is_value_table(header: list) -> bool:
    keys = [_clean(h) for h in header]
    has_code = "code" in keys
    has_label = any(k in keys for k in ("libelle", "label", "name"))
    has_risk = any(k in keys for k in ("risque", "risk", "niveau"))
    return has_code and has_label and has_risk


def _extract_entities_from_records(records: list[dict]) -> list[dict]:
    out = []
    for r in records:
        header = r.get("__header__", [])
        clean_keys = {_clean(h): h for h in header}
        api_key = ""
        label = ""
        ponderation = None
        for k, v in r.items():
            if k == "__header__":
                continue
            if k == "apikey":
                api_key = str(v).strip()
            elif k in ("entite", "entity"):
                if not api_key:
                    api_key = str(v).strip()
                else:
                    label = str(v).strip()
            elif k in ("libelle", "label", "name"):
                label = str(v).strip()
            elif k in ("ponderation", "poids", "weight", "coef"):
                try:
                    ponderation = float(str(v).replace(",", ".").strip()) if v else None
                except ValueError:
                    ponderation = None
        if api_key:
            out.append({
                "api_key": api_key,
                "label": label,
                "ponderation": ponderation,
                "entity_type": "",
                "obligatoire": None,
                "ref_valeurs": api_key,
            })
    return out


def _extract_levels_from_records(records: list[dict]) -> list[dict]:
    out = []
    for r in records:
        code = r.get("niveau") or r.get("level") or r.get("code") or ""
        label = r.get("libelle") or r.get("label") or ""
        val = r.get("valeur") or r.get("value")
        mn = r.get("valeurmin") or r.get("min")
        mx = r.get("valeurmax") or r.get("max")
        def num(x):
            if x in (None, ""):
                return None
            try:
                f = float(str(x).replace(",", ".").strip())
                return int(f) if f.is_integer() else f
            except ValueError:
                return None
        code = str(code).strip()
        if code and code.lower() not in ("code", "niveau"):
            out.append({
                "code": code,
                "label": str(label).strip(),
                "value": num(val),
                "min":   num(mn),
                "max":   num(mx),
            })
    return out


def _extract_values_from_records(records: list[dict]) -> list[dict]:
    out = []
    for r in records:
        code = r.get("code") or ""
        label = r.get("libelle") or r.get("label") or r.get("name") or ""
        risque = r.get("risque") or r.get("risk") or r.get("niveau") or ""
        code = str(code).strip()
        if code and code.lower() != "code":
            out.append({
                "code": code,
                "label": str(label).strip(),
                "risque_code": str(risque).strip(),
            })
    return out


def _heading_for_values_table(page_text: str, table_bbox: tuple | None) -> str:
    """Find the preceding heading that probably names the entity (e.g. 'Liste des
    pays', 'Professions', 'Secteur d'activité', …). Crude: return the last
    non-empty paragraph before the table."""
    if not page_text:
        return ""
    # Take the last bullet/line before the table
    lines = [ln.strip() for ln in page_text.splitlines() if ln.strip()]
    if not lines:
        return ""
    return lines[-1][:120]


def parse(sfd_pdf: str, override_json: str | None = None) -> dict:
    pdf_path = Path(sfd_pdf)
    result = {
        "risk_levels": [],
        "expected_entities": [],
        "expected_values": {},
        "meta": {
            "sfd_file": str(pdf_path),
            "source": "pdf",
            "tables_found": 0,
            "warnings": [],
        },
    }

    if override_json and Path(override_json).exists():
        override = json.loads(Path(override_json).read_text(encoding="utf-8"))
        result.update({k: override[k] for k in ("risk_levels", "expected_entities",
                                                "expected_values") if k in override})
        result["meta"]["source"] = "pdf+override"
        return result

    if pdfplumber is None:
        result["meta"]["warnings"].append("pdfplumber not installed; pip install pdfplumber")
        return result

    all_tables = []  # list of (page_num, heading, header, records)
    with pdfplumber.open(pdf_path) as pdf:
        for pnum, page in enumerate(pdf.pages, start=1):
            tables = page.extract_tables() or []
            page_text = page.extract_text() or ""
            for tbl in tables:
                rows = [[(c or "").strip() if isinstance(c, str) else c for c in row]
                        for row in tbl if row]
                records = _table_to_records(rows)
                if not records:
                    continue
                header = records[0]["__header__"] if records else []
                all_tables.append((pnum, page_text, header, records, rows))

    result["meta"]["tables_found"] = len(all_tables)

    # Classify
    entities_records = []
    levels_records = []
    value_tables = []  # list of (heading, records)

    for pnum, page_text, header, records, rows in all_tables:
        if _is_level_table(header) and not levels_records:
            levels_records = records
        elif _is_entity_table(header):
            entities_records.extend(records)
        elif _is_value_table(header):
            heading = _heading_for_values_table(page_text, None)
            value_tables.append((heading, records))

    result["risk_levels"]       = _extract_levels_from_records(levels_records)
    result["expected_entities"] = _extract_entities_from_records(entities_records)

    # Map value tables to entity API keys via heading-matching
    entity_keys = [e["api_key"] for e in result["expected_entities"]]
    values_by_key = {}
    for heading, records in value_tables:
        matched_key = None
        heading_clean = _clean(heading)
        # Try match by substring
        for ek in entity_keys:
            if _clean(ek) and _clean(ek) in heading_clean:
                matched_key = ek
                break
        # Heuristic heading keywords
        if not matched_key:
            if "pays" in heading_clean or "country" in heading_clean:
                for ek in entity_keys:
                    if _clean(ek) in ("nationality", "citizenship"):
                        if ek not in values_by_key:
                            matched_key = ek
                            break
            elif "profession" in heading_clean:
                for ek in entity_keys:
                    if _clean(ek) == "profession":
                        matched_key = ek
                        break
            elif "activit" in heading_clean or "secteur" in heading_clean:
                for ek in entity_keys:
                    if _clean(ek) == "activity":
                        matched_key = ek
                        break
            elif "canal" in heading_clean or "distribution" in heading_clean:
                for ek in entity_keys:
                    if _clean(ek) == "canal":
                        matched_key = ek
                        break
            elif "residence" in heading_clean or "resid" in heading_clean:
                for ek in entity_keys:
                    if "residence" in _clean(ek):
                        matched_key = ek
                        break

        vals = _extract_values_from_records(records)
        if matched_key:
            values_by_key.setdefault(matched_key, []).extend(vals)
        else:
            key = f"__unmatched__{len(values_by_key)}"
            values_by_key[key] = vals
            result["meta"]["warnings"].append(
                f"Unmatched value table (heading='{heading[:60]}', {len(vals)} rows). "
                "Use --sfd-pdf-override to provide explicit mapping."
            )

    # For entities that do appear but have no matched values, inherit nationality tables
    for ek in entity_keys:
        values_by_key.setdefault(ek, [])

    result["expected_values"] = values_by_key
    return result
