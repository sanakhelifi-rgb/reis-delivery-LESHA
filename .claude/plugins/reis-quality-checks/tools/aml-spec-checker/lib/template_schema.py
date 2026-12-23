"""template_schema.py — derive AML validation rules from Config_Template_AML.

Mirrors `tools/kyc-sfd-xlsx-checker/lib/template_schema.py` so reviewers
of either AML or KYC code only have to learn one pattern. Reads the
output of the `aml_config_template` extractor profile and builds a
structured `Schema` object that replaces the hardcoded
`SHEET_LOOKUP` / `EXPECTED_COLUMNS` / `REQUIRED_FIELDS` / `LOV_VALUES` /
`TYPES_MAP` / `CROSS_REFS` dicts that lived in `runner_hook.py`.

Reference column conventions recognised (V1.1 / V1.2):

  • `LIST: <sheet name>`                 → cross-sheet FK to another entity
  • `LIST: <sheet name>[<column>]`       → cross-sheet FK targeting an
                                            explicit column (V1.2 — e.g.
                                            `LIST:5.2 WF_AML_Forms[Code AML FORM]`).
                                            Stored raw in `list_refs`; the
                                            consumer (`_derive_cross_refs`)
                                            parses the bracket.
  • `LIST: LQT_Lists[Liste=<name>]`      → enum drawn from one bucket of
                                            the consolidated LQT_Lists sheet
  • `a;b;c` (semicolon-separated)        → inline enum

`Required` conditional cells may carry a value list (V1.2):
`<Field> = A;B` → required when the field matches ANY listed value.

Usage:
    from core.extractor import extract
    template_data, _ = extract("aml_config_template", template_xlsx, out_dir=...)
    schema = build_schema(template_data)
    cols = schema.expected_columns["Indicator"]
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any


@dataclass
class Schema:
    """Derived from a parsed aml_config_template dict."""

    # entity → ordered list of expected column names in the SFD
    expected_columns:        dict[str, list[str]]                  = field(default_factory=dict)

    # entity → list of column names that are unconditionally required
    required_unconditional:  dict[str, list[str]]                  = field(default_factory=dict)

    # entity → {column → (dep_field, op, dep_value)} for "<Field> = <Value>" rules
    required_conditional:    dict[str, dict[str, tuple[str, str, str]]] = field(default_factory=dict)

    # entity → {column → declared type: string|integer|boolean|date|long|decimal|double}
    field_types:             dict[str, dict[str, str]]             = field(default_factory=dict)

    # entity → {column → format code, e.g. "YYYY-MM-DD" or "P5D"}
    format_codes:            dict[str, dict[str, str]]             = field(default_factory=dict)

    # entity → {column → set of allowed enum values} (inline `a;b;c` or LQT bucket)
    enums:                   dict[str, dict[str, set[str]]]        = field(default_factory=dict)

    # entity → {column → LIST target sheet/entity name} (cross-sheet FKs)
    list_refs:               dict[str, dict[str, str]]             = field(default_factory=dict)

    # entity → set of column names that accept multi-values (Separator non-empty)
    multi_value_fields:      dict[str, set[str]]                   = field(default_factory=dict)

    # entity → {column → (min, max)} for numeric range constraints
    ranges:                  dict[str, dict[str, tuple[Any, Any]]] = field(default_factory=dict)

    # FicheProjet/ProjectInfo only — Field name → full row metadata
    fiche_projet_meta:       dict[str, dict[str, Any]]             = field(default_factory=dict)

    # Sheet name → entity name (for sheet-by-name lookups in the SFD)
    sheet_to_entity:         dict[str, str]                        = field(default_factory=dict)

    # The LQT_Lists buckets, exposed for the runtime LOV resolver
    lqt_lists:               dict[str, list[dict[str, str]]]       = field(default_factory=dict)


# ── Derivation ────────────────────────────────────────────────────────────

_TRUE_STRINGS = {"true", "1", "yes", "oui"}
_LIST_PREFIX = re.compile(r"^\s*LIST\s*:\s*", re.IGNORECASE)
# Capture `LQT_Lists[Liste=<bucket>]` — case-insensitive, allows spaces
_LQT_BRACKET = re.compile(
    r"^\s*LQT_Lists\s*\[\s*Liste\s*=\s*(?P<bucket>[^\]]+?)\s*\]\s*$",
    re.IGNORECASE,
)
_COND_RX = re.compile(r"^\s*(?P<field>.+?)\s*(?P<op>==|!=|=)\s*(?P<value>.+?)\s*$")


def build_schema(template_data: dict) -> Schema:
    """Derive a Schema from the parsed aml_config_template dict."""
    sch = Schema()
    entities = template_data.get("entities") or {}
    lookups = template_data.get("lookups") or {}

    # LQT_Lists buckets — used both for direct LOV enum resolution and as a
    # backing store the runtime can consult when checking values.
    lqt = (lookups.get("LQT_Lists") or {}).get("by_liste") or {}
    sch.lqt_lists = {k: list(v) for k, v in lqt.items()}

    for entity_name, sheet in entities.items():
        rows = sheet.get("rows") or []
        sname = sheet.get("source_sheet") or ""
        if sname:
            sch.sheet_to_entity[sname] = entity_name

        cols: list[str]                  = []
        req_uncond: list[str]            = []
        req_cond: dict[str, tuple]       = {}
        types: dict[str, str]            = {}
        fmts: dict[str, str]             = {}
        enums: dict[str, set[str]]       = {}
        lists: dict[str, str]            = {}
        multi: set[str]                  = set()
        rngs: dict[str, tuple[Any, Any]] = {}

        for row in rows:
            fname = _stripped(row.get("Field"))
            if not fname:
                continue
            cols.append(fname)

            t = _stripped(row.get("Type"))
            if t:
                types[fname] = t.lower()

            fmt = _stripped(row.get("Format"))
            if fmt:
                fmts[fname] = fmt

            sep = _stripped(row.get("Separator"))
            if sep:
                multi.add(fname)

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

            # Reference resolution: four forms
            #   • `LIST: <sheet>`                   → cross-sheet FK
            #   • `LIST: LQT_Lists[Liste=<bucket>]` → enum from LQT bucket
            #   • `a;b;c`                           → inline enum
            #   • `<literal>`                       → single-value enum
            #     (Document=SFD, Module=AML,
            #      Stock.Profondeur historique contrats='Tous contrats actifs')
            ref = row.get("Reference")
            if isinstance(ref, str) and ref.strip():
                ref_s = ref.strip()
                m = _LIST_PREFIX.match(ref_s)
                if m:
                    target = ref_s[m.end():].strip()
                    if target:
                        # Bracket form: LQT_Lists[Liste=<bucket>]
                        b = _LQT_BRACKET.match(target)
                        if b:
                            bucket = b.group("bucket").strip()
                            codes = {row["code"] for row in sch.lqt_lists.get(bucket, [])}
                            if codes:
                                enums[fname] = codes
                            # Also expose the raw LQT reference so the
                            # runtime can re-resolve dynamically if needed.
                            lists[fname] = f"LQT_Lists[{bucket}]"
                        else:
                            # Simple cross-sheet reference
                            lists[fname] = target
                elif ";" in ref_s:
                    enums[fname] = {v.strip() for v in ref_s.split(";") if v.strip()}
                else:
                    # Single literal — exactly-one accepted value.
                    enums[fname] = {ref_s}

            mn = row.get("Min_value")
            mx = row.get("Max_value")
            if mn is not None or mx is not None:
                rngs[fname] = (mn, mx)

        sch.expected_columns[entity_name]       = cols
        sch.required_unconditional[entity_name] = req_uncond
        sch.required_conditional[entity_name]   = req_cond
        sch.field_types[entity_name]            = types
        sch.format_codes[entity_name]           = fmts
        sch.enums[entity_name]                  = enums
        sch.list_refs[entity_name]              = lists
        sch.multi_value_fields[entity_name]     = multi
        sch.ranges[entity_name]                 = rngs

    # ProjectInfo metadata (full row per Field) — surfaced under the legacy
    # `fiche_projet_meta` name for consistency with the KYC version.
    fp_rows = (entities.get("ProjectInfo") or entities.get("FicheProjet") or {}).get("rows") or []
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
    if v is None:
        return ""
    return str(v).strip()


def _is_truthy(v: Any) -> bool:
    if v is True:
        return True
    if v is False or v is None:
        return False
    s = str(v).strip().lower()
    return s in _TRUE_STRINGS
