"""template_schema.py — derive validation rules from the Config_Template_KYC.

Replaces the hardcoded `EXPECTED_COLUMNS`, `REQUIRED`, `TYPES`, `FORMATS`,
`ENUMS`, `RANGES`, `KEYS`, `MULTI_VALUE_FIELDS` dicts that used to live in
`runner_hook.py`. The template itself (extracted via the `kyc_config_template`
extractor profile) is now the source of truth for "what columns should the
SFD have, which are required, what types, what formats, what enums…".

What stays hardcoded (intentionally, because not template-expressible):
  - CARDINALITY     (minimum row counts — project policy, not template fact)
  - FORMAT_PATTERNS (regex interpretation of "YYYY-MM-DD" etc.)
  - ENTITY_ORDER    (the Excel checklist's fixed column layout)

Usage:
    from core.extractor import extract
    template_data, _ = extract("kyc_config_template", template_xlsx, out_dir=...)
    schema = build_schema(template_data)
    expected_cols = schema.expected_columns["NiveauRisque"]
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any


# ── Schema container ──────────────────────────────────────────────────────

@dataclass
class Schema:
    """Derived from a parsed kyc_config_template YAML dict."""

    # entity → ordered list of expected column names in the SFD
    expected_columns:        dict[str, list[str]]                  = field(default_factory=dict)

    # entity → list of column names that are unconditionally required
    required_unconditional:  dict[str, list[str]]                  = field(default_factory=dict)

    # entity → {column → (dep_field, op, dep_value)} for "<Field> = <Value>" rules
    # op is "==" or "!=". The legacy tuple form (dep_field, dep_value) maps to op="=="
    required_conditional:    dict[str, dict[str, tuple[str, str, str]]] = field(default_factory=dict)

    # entity → {column → declared type: string|integer|boolean|date|long|decimal|double}
    field_types:             dict[str, dict[str, str]]             = field(default_factory=dict)

    # entity → {column → format code, e.g. "YYYY-MM-DD" or "HH:MM"}
    format_codes:            dict[str, dict[str, str]]             = field(default_factory=dict)

    # entity → {column → set of allowed enum values} (from Reference like "a;b;c")
    enums:                   dict[str, dict[str, set[str]]]        = field(default_factory=dict)

    # entity → {column → LIST target sheet name} (from Reference like "LIST: LQT_X")
    list_refs:               dict[str, dict[str, str]]             = field(default_factory=dict)

    # entity → set of column names that accept multi-values (Separator non-empty)
    multi_value_fields:      dict[str, set[str]]                   = field(default_factory=dict)

    # entity → {column → (min, max)} for numeric range constraints
    ranges:                  dict[str, dict[str, tuple[Any, Any]]] = field(default_factory=dict)

    # entity → list of column names forming the primary key (Unique=true rows)
    keys:                    dict[str, list[str]]                  = field(default_factory=dict)

    # entity → source sheet name in the template workbook (e.g. "10.1 Roles").
    # Used by C11 to resolve `LIST:<sheet>` foreign-key references back to the
    # target entity (QA Lot C — schema-derived FKs).
    entity_sheets:           dict[str, str]                        = field(default_factory=dict)

    # FicheProjet only — Field name → full row metadata (used by C12 module scope etc.)
    fiche_projet_meta:       dict[str, dict[str, Any]]             = field(default_factory=dict)


# ── Derivation ────────────────────────────────────────────────────────────

_TRUE_STRINGS = {"true", "1", "yes", "oui"}
_LIST_PREFIX = re.compile(r"^\s*LIST\s*:\s*", re.IGNORECASE)
_COND_RX = re.compile(r"^\s*(?P<field>.+?)\s*(?P<op>==|!=|=)\s*(?P<value>.+?)\s*$")


def build_schema(template_data: dict) -> Schema:
    """Derive a Schema from the parsed kyc_config_template YAML dict."""
    sch = Schema()
    entities = template_data.get("entities") or {}

    for entity_name, sheet in entities.items():
        rows = sheet.get("rows") or []
        cols: list[str]                  = []
        req_uncond: list[str]            = []
        req_cond: dict[str, tuple]       = {}
        types: dict[str, str]            = {}
        fmts: dict[str, str]             = {}
        enums: dict[str, set[str]]       = {}
        lists: dict[str, str]            = {}
        multi: set[str]                  = set()
        rngs: dict[str, tuple[Any, Any]] = {}
        keys: list[str]                  = []

        for row in rows:
            fname = _stripped(row.get("Field"))
            if not fname:
                continue
            cols.append(fname)

            # Type
            t = _stripped(row.get("Type"))
            if t:
                types[fname] = t.lower()

            # Format
            fmt = _stripped(row.get("Format"))
            if fmt:
                fmts[fname] = fmt

            # Separator → multi-value flag
            sep = _stripped(row.get("Separator"))
            if sep:
                multi.add(fname)

            # Required: True / False / "<Field> = <Value>"
            req = row.get("Required")
            if _is_truthy(req):
                req_uncond.append(fname)
            elif isinstance(req, str) and req.strip().lower() not in ("false", "no", "", "0"):
                m = _COND_RX.match(req)
                if m:
                    dep_field = m.group("field").strip()
                    op_raw    = m.group("op")
                    op        = "!=" if op_raw == "!=" else "=="
                    dep_value = m.group("value").strip()
                    req_cond[fname] = (dep_field, op, dep_value)

            # Reference: "LIST: <sheet>" → list_refs ; "a;b;c" → enums
            ref = row.get("Reference")
            if isinstance(ref, str) and ref.strip():
                ref_s = ref.strip()
                m = _LIST_PREFIX.match(ref_s)
                if m:
                    target = ref_s[m.end():].strip()
                    if target:
                        lists[fname] = target
                elif ";" in ref_s:
                    enums[fname] = {v.strip() for v in ref_s.split(";") if v.strip()}
                # single-value Reference (rare) is ignored — not enough info

            # Unique → part of the primary key
            if _is_truthy(row.get("Unique")):
                keys.append(fname)

            # Min_value / Max_value
            mn = row.get("Min_value")
            mx = row.get("Max_value")
            if mn is not None or mx is not None:
                rngs[fname] = (mn, mx)

        sch.entity_sheets[entity_name]          = _stripped(sheet.get("source_sheet"))
        sch.expected_columns[entity_name]       = cols
        sch.required_unconditional[entity_name] = req_uncond
        sch.required_conditional[entity_name]   = req_cond
        sch.field_types[entity_name]            = types
        sch.format_codes[entity_name]           = fmts
        sch.enums[entity_name]                  = enums
        sch.list_refs[entity_name]              = lists
        sch.multi_value_fields[entity_name]     = multi
        sch.ranges[entity_name]                 = rngs
        sch.keys[entity_name]                   = keys

    # FicheProjet metadata (full row per Field) — used by checks that look up
    # per-field metadata on FicheProjet beyond the simple "is required" question.
    fp_rows = (entities.get("FicheProjet") or {}).get("rows") or []
    for row in fp_rows:
        fname = _stripped(row.get("Field"))
        if not fname:
            continue
        sch.fiche_projet_meta[fname] = {
            "type":      row.get("Type"),
            "format":    row.get("Format"),
            "separator": row.get("Separator"),
            "required":  row.get("Required"),
            "reference": row.get("Reference"),
        }

    return sch


# ── helpers ───────────────────────────────────────────────────────────────

def _stripped(v: Any) -> str:
    """Trim + normalise typographic apostrophes (’ U+2019 → ') so template
    names match SFD headers regardless of which glyph the author typed."""
    if v is None:
        return ""
    return str(v).replace("’", "'").strip()


def _is_truthy(v: Any) -> bool:
    """True if v is Python True, or a string that decodes to true. False
    on Python False, on strings like 'false' / '' / 'no', and on conditional
    expressions (those contain '=' and are handled separately)."""
    if v is True:
        return True
    if v is False or v is None:
        return False
    s = str(v).strip().lower()
    if s in _TRUE_STRINGS:
        return True
    # 'true' but with extra whitespace also matched above; a conditional
    # expression like 'Module = KYC' must not be treated as truthy.
    return False
