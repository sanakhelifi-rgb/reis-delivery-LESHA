#!/usr/bin/env python3
"""
aml_spec_checker.py  —  AML Spec Conformity Checker
=====================================================

Runs conformity checks on an AML SFD Excel file against the
Config_Template_AML_V1.1 spec (hard cutover — V1.0 SFDs are no longer
accepted).

The expected schema (sheet names, column lists, types, required fields,
LOV references, cross-references) is **derived at module-import time**
from the bundled `data/Config_Template_AML_V1.1.xlsx` via the
`aml_config_template` extractor profile + the
`lib/template_schema.build_schema()` helper. The module-level dicts
`SHEET_LOOKUP` / `EXPECTED_COLUMNS` / `REQUIRED_FIELDS` / `LOV_VALUES` /
`MULTI_VALUE_FIELDS` / `CROSS_REFS` / `TYPES_MAP` are populated from that
schema (keyed by V1.0 logical names via `LEGACY_ENTITY_ALIAS` so the 15
check functions don't need to learn V1.1 entity names). If the template
can't be loaded, `ImportError` is raised — there is no V1.0 fallback.

To change a rule, edit the bundled template — *not* this file.

Modes (controlled by CLI flags):
  (no flag)   Full check: C1–C7 template compliance + CQ1–CQ8 quality
  --dry       Template compliance only: C1–C7
  --quality   Quality checks only: CQ1–CQ8

HOW TO USE
----------
    python aml_spec_checker.py --sfd MyProject_AML_SFD.xlsx
    python aml_spec_checker.py --sfd MyProject_AML_SFD.xlsx --dry
    python aml_spec_checker.py --sfd MyProject_AML_SFD.xlsx --quality
    python aml_spec_checker.py --sfd MyProject_AML_SFD.xlsx --output report.xlsx

REQUIREMENTS
------------
Python 3.8+  and  openpyxl  (pip install openpyxl)
"""

import argparse
import re
import sys
import unicodedata
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from openpyxl import Workbook
from openpyxl import load_workbook
from openpyxl.styles import Alignment, Font, PatternFill, Border, Side
from openpyxl.utils import get_column_letter

# ── V1.1 schema loading ───────────────────────────────────────────────────
# `lib/template_schema.py` reads the bundled V1.1 template via the
# `aml_config_template` extractor profile and returns a structured `Schema`
# object. Phase 1: load and expose it; check functions still use the old
# hardcoded constants below. Phase 2 (follow-up): rewire each check to
# read from the schema.

_TOOL_DIR = Path(__file__).resolve().parent
_LIB_DIR = _TOOL_DIR / "lib"
if str(_LIB_DIR) not in sys.path:
    sys.path.insert(0, str(_LIB_DIR))

# Singleton: the loaded V1.1 schema (None until `_ensure_schema_loaded()`
# is called from `run(ctx)`).
_TEMPLATE_SCHEMA: Optional[Any] = None


def _ensure_schema_loaded(verbose: bool = False) -> Optional[Any]:
    """Lazy-load the V1.1 schema from the bundled template. Returns the
    Schema object on success, None when the template / extractor isn't
    available (e.g. running outside the toolkit). Idempotent."""
    global _TEMPLATE_SCHEMA
    if _TEMPLATE_SCHEMA is not None:
        return _TEMPLATE_SCHEMA
    template_path = _TOOL_DIR / "data" / "Config_Template_AML_V1.2.xlsx"
    if not template_path.exists():
        if verbose:
            print(f"[WARN] V1.1 template not bundled at {template_path}; "
                  "schema-driven checks unavailable.", file=sys.stderr)
        return None
    try:
        # Late imports so import-time failures (missing extractors) don't
        # crash standalone CLI usage that doesn't need the schema yet.
        from core.extractors import aml_config_template as _profile
        import template_schema as _ts
    except ImportError as e:
        if verbose:
            print(f"[WARN] Could not import schema modules: {e}", file=sys.stderr)
        return None
    try:
        wb = load_workbook(str(template_path), read_only=True)
        parsed = _profile.parse(wb)
        _TEMPLATE_SCHEMA = _ts.build_schema(parsed)
        if verbose:
            n_entities = len(_TEMPLATE_SCHEMA.expected_columns)
            print(f"[INFO] V1.1 schema loaded: {n_entities} entities "
                  f"({', '.join(sorted(_TEMPLATE_SCHEMA.expected_columns.keys())[:5])}, …)")
        return _TEMPLATE_SCHEMA
    except Exception as e:
        if verbose:
            print(f"[WARN] V1.1 schema load failed: {type(e).__name__}: {e}",
                  file=sys.stderr)
        return None


# =============================================================================
# SCHEMA DEFINITIONS  —  schema-driven (V1.1)
#
# The constants below (SHEET_LOOKUP / EXPECTED_COLUMNS / REQUIRED_FIELDS /
# LOV_VALUES / MULTI_VALUE_FIELDS / CROSS_REFS / TYPES_MAP) are *derived at
# module-import time* from `data/Config_Template_AML_V1.1.xlsx` via
# `core.extractors.aml_config_template` + `lib/template_schema.build_schema`.
#
# To change the schema, edit the bundled template — not this file. The 12
# check functions (check_c1..check_c6, check_cq1..check_cq6) reference these
# dicts via their V1.0 logical entity names (FicheProjet, Indicateurs, …);
# `LEGACY_ENTITY_ALIAS` below maps each V1.0 logical name to the V1.1 entity
# name the template now uses (ProjectInfo, Indicator, …).
# =============================================================================

# V1.0 logical name (used throughout this file's check functions) →
# V1.1 entity name (declared in the template). Hard cutover — the V1.0
# template is no longer accepted; this map exists purely to avoid renaming
# strings inside the 15 check functions.
#
# 17 entries total: the first 12 are legacy V1.0 entities (kept under
# their V1.0 logical names so check functions don't need rewriting); the
# last 5 are V1.1-only entities (no V1.0 equivalent — same key as the
# extractor's logical name produced by
# `core/extractors/aml_sfd.py:ENTITY_PROFILE`).
LEGACY_ENTITY_ALIAS: Dict[str, str] = {
    "FicheProjet":         "ProjectInfo",
    "Segments":            "Segment",
    "SegmentCriteres":     "SegmentCriterion",
    "Indicateurs":         "Indicator",
    "SeuilsIndicateurs":   "SeuilIndicateur",
    "WF_AML":              "WFAML",
    "WF_FORMS":            "WFAMLFormField",
    "Mail_Templates":      "MailTemplate",
    "Reportings":          "Report",
    "ReportFields":        "ReportFieldDef",
    "Roles":               "Role",
    "Sections_Access":     "SectionAccess",
    # V1.1-only entities (Lot A — added 2026-06-05).
    "Queues":              "Queue",
    "QueueRules":          "QueueRule",
    "CaseConfigurations":  "CaseConfiguration",
    "CaseTaskAccessModes": "CaseTaskAccessMode",
    "Stock":               "Stock",
}

# Entity names that changed across template revisions. The alias is
# resolved against the entities the loaded template actually declares, so
# either revision can drive the checker (V1.2 rev renamed the 5.2 entity
# WFAMLFormField → AMLFormField along with the sheet WF_AML_Forms →
# AML_Forms). First variant found in the schema wins.
_ENTITY_NAME_VARIANTS: Dict[str, List[str]] = {
    "WF_FORMS": ["AMLFormField", "WFAMLFormField"],
}

# SFD sheet-name synonyms per logical entity — SFDs in the field carry
# whichever 5.2 name their template generation used; the sheet lookup
# must find both regardless of which template revision is bundled.
_SHEET_NAME_SYNONYMS: Dict[str, List[str]] = {
    "WF_FORMS": ["5.2 AML_Forms", "5.2 WF_AML_Forms"],
}


def _resolve_entity_aliases(schema) -> None:
    """Point LEGACY_ENTITY_ALIAS at the entity-name variant the bundled
    template actually declares (in place, before the schema derives).
    Loud when no variant matches — a silently missing entity would
    disable all its checks."""
    declared = set(schema.expected_columns)
    for legacy, variants in _ENTITY_NAME_VARIANTS.items():
        if LEGACY_ENTITY_ALIAS.get(legacy) in declared:
            continue
        for v in variants:
            if v in declared:
                LEGACY_ENTITY_ALIAS[legacy] = v
                break
        else:
            print(f"[WARN] Bundled template declares none of {variants} for "
                  f"logical entity {legacy!r} — its checks are disabled.",
                  file=sys.stderr)

# Mandatory vs conditional sheets for C1. C1 alone treats conditional
# sheets as warnings; C7 promotes them to blockers when the corresponding
# ProjectInfo flag is TRUE or the Mode value demands them.
MANDATORY_SHEETS: Set[str] = {
    "FicheProjet", "Segments", "SegmentCriteres",
    "Indicateurs", "SeuilsIndicateurs", "Roles",
}
CONDITIONAL_SHEETS: Set[str] = {
    "WF_AML", "WF_FORMS", "Mail_Templates",
    "Reportings", "ReportFields", "Sections_Access",
    # V1.1-only — promoted to required by C7 based on Mode / Balayage AML.
    "Queues", "QueueRules", "CaseConfigurations", "CaseTaskAccessModes",
    "Stock",
}

# Entities whose SFD layout is vertical (one parameter per row, two
# columns: Paramètre|Valeur). The `aml_sfd` extractor pivots them into a
# single wide row before they reach the checker, but the checker still
# needs to know they have a single conceptual record so it doesn't print
# "row 2" for what the consultant sees as the only data row.
VERTICAL_ENTITIES: Set[str] = {"FicheProjet", "Stock"}

# C7 driver — for each ProjectInfo boolean flag, the V1.0 logical entity
# names whose presence + non-emptiness it implies. Flag=TRUE & sheet
# absent/empty ⇒ KO bloquant. Flag=FALSE & sheet populated ⇒ avertissement.
FEATURE_FLAG_SHEETS: Dict[str, List[str]] = {
    "Segmentation clients": ["Segments", "SegmentCriteres"],
    "Indicateurs AML":      ["Indicateurs"],
    "Seuils alertes":       ["SeuilsIndicateurs"],
    "Workflow AML":         ["WF_AML", "WF_FORMS"],
    "Reportings":           ["Reportings", "ReportFields"],
    "Balayage AML":         ["Stock"],
}

# C7 driver — `Mode de traitement AML` value → entity names required.
# Workflow = WF only ; Queues = queue/case family ; Hybride = every 5.x sheet.
MODE_SHEETS: Dict[str, List[str]] = {
    "Workflow":  ["WF_AML", "WF_FORMS"],
    "Queues":    ["Queues", "QueueRules", "CaseConfigurations",
                  "CaseTaskAccessModes"],
    "Hybride":   ["WF_AML", "WF_FORMS", "Mail_Templates",
                  "Queues", "QueueRules", "CaseConfigurations",
                  "CaseTaskAccessModes"],
}

# V1.1 declared `Type` → discriminator the C6 check function expects.
# Values not listed (e.g. "string") are skipped (no type check applies).
_V11_TYPE_ALIAS: Dict[str, str] = {
    "boolean":  "boolean",
    "integer":  "integer",
    "long":     "integer",
    "decimal":  "numeric",
    "double":   "numeric",
    "date":     "date",
    "duration": "duration",
}


def _derive_sheet_lookup(schema) -> Dict[str, List[str]]:
    """V1.0 logical → list of substring keywords for `_find_sheet_name`.

    The keyword is the V1.1 sheet name normalised (lowercase, no spaces /
    dots / underscores) — `_find_sheet_name` applies the same normalisation
    to candidate sheets, so this gives an exact match against the V1.1
    workbook regardless of accent variation.
    """
    entity_to_sheet = {v: k for k, v in schema.sheet_to_entity.items()}
    out: Dict[str, List[str]] = {}
    for legacy, v11 in LEGACY_ENTITY_ALIAS.items():
        sheet_name = entity_to_sheet.get(v11)
        if not sheet_name:
            continue
        names = [sheet_name] + [s for s in _SHEET_NAME_SYNONYMS.get(legacy, [])
                                if s != sheet_name]
        out[legacy] = [s.lower().replace(" ", "").replace(".", "").replace("_", "")
                       for s in names]
    return out


def _derive_expected_columns(schema) -> Dict[str, List[str]]:
    """V1.0 logical → expected column list (with leading 'Entity').

    Every SFD entity sheet carries an 'Entity' column as its leftmost
    field; the template definition lists only the data fields, so we
    prepend 'Entity' to preserve the V1.0 invariant that EXPECTED_COLUMNS
    starts with 'Entity'.
    """
    out: Dict[str, List[str]] = {}
    for legacy, v11 in LEGACY_ENTITY_ALIAS.items():
        cols = schema.expected_columns.get(v11)
        if cols is None:
            continue
        out[legacy] = ["Entity"] + list(cols)
    return out


def _derive_required_fields(schema) -> Dict[str, List[str]]:
    """V1.0 logical → list of unconditionally-required columns."""
    out: Dict[str, List[str]] = {}
    for legacy, v11 in LEGACY_ENTITY_ALIAS.items():
        req = schema.required_unconditional.get(v11)
        if not req:
            continue
        out[legacy] = list(req)
    return out


def _derive_lov_values(schema) -> Dict[str, Dict[str, Set[str]]]:
    """V1.0 logical → {column → set of accepted values}.

    Sources both forms of enum the template encodes: inline `a;b;c`
    references and `LIST: LQT_Lists[Liste=<bucket>]` bucket references
    (the schema builder resolves both upstream and lands the codes in
    `schema.enums`).
    """
    out: Dict[str, Dict[str, Set[str]]] = {}
    for legacy, v11 in LEGACY_ENTITY_ALIAS.items():
        enums = schema.enums.get(v11) or {}
        sub = {col: set(vals) for col, vals in enums.items() if vals}
        if sub:
            out[legacy] = sub
    return out


def _derive_cross_refs(schema) -> List[Tuple[str, str, str, str, Optional[str]]]:
    """List of (source_legacy, source_field, target_legacy, target_pk, sep).

    Generated from each entity's `Reference` column when the value points
    to another entity sheet (form `LIST: <SheetName>`). LQT bucket
    references resolve to LOV_VALUES instead, so they are skipped here.

    The target primary-key column is derived from the target entity's
    column list — by AML convention it's the first non-Entity column
    (e.g. `Code` for Segments, `Code Etape` for WF_AML, `Code Rôle` for
    Roles, `Code WF TASK` for Mail_Templates, `Code Rapport` for
    Reportings). V1.2 introduced an explicit-column form —
    `LIST:<Sheet>[<Column>]` (e.g. `LIST:5.2 WF_AML_Forms[Code AML FORM]`)
    — which overrides that convention with the named column.
    """
    v11_to_legacy = {v: k for k, v in LEGACY_ENTITY_ALIAS.items()}
    refs: List[Tuple[str, str, str, str, Optional[str]]] = []
    for legacy, v11 in LEGACY_ENTITY_ALIAS.items():
        multi = schema.multi_value_fields.get(v11) or set()
        lists = schema.list_refs.get(v11) or {}
        for src_field, target in lists.items():
            if target.startswith("LQT_Lists["):
                continue
            # V1.2 explicit-column form: `<Sheet>[<Column>]`.
            explicit_col = None
            m = re.fullmatch(r"(?P<sheet>[^\[\]]+?)\s*\[\s*(?P<col>[^\]]+?)\s*\]", target)
            if m:
                target = m.group("sheet").strip()
                explicit_col = m.group("col")
            # `target` may be either a V1.1 entity name (when the template
            # writer typed the entity directly) or a sheet name. Try entity
            # first, fall back to sheet→entity reverse-lookup.
            target_v11 = target if target in v11_to_legacy else \
                schema.sheet_to_entity.get(target)
            target_legacy = v11_to_legacy.get(target_v11 or "")
            if not target_legacy:
                continue
            target_cols = schema.expected_columns.get(target_v11) or []
            if not target_cols:
                continue
            if explicit_col and explicit_col in target_cols:
                target_pk = explicit_col
            else:
                if explicit_col:
                    print(f"[WARN] cross-ref {legacy}.{src_field}: column "
                          f"{explicit_col!r} not found in {target!r} — "
                          f"falling back to first column {target_cols[0]!r}.")
                target_pk = target_cols[0]
            sep = ";" if src_field in multi else None
            refs.append((legacy, src_field, target_legacy, target_pk, sep))
    return refs


def _derive_types_map(schema) -> Dict[str, Dict[str, str]]:
    """V1.0 logical → {column → check discriminator}."""
    out: Dict[str, Dict[str, str]] = {}
    for legacy, v11 in LEGACY_ENTITY_ALIAS.items():
        types = schema.field_types.get(v11) or {}
        mapped = {col: _V11_TYPE_ALIAS[t] for col, t in types.items()
                  if t in _V11_TYPE_ALIAS}
        if mapped:
            out[legacy] = mapped
    return out


def _derive_multi_value_fields(schema) -> Set[str]:
    """Union of multi-value field names across all aliased entities."""
    out: Set[str] = set()
    for v11 in LEGACY_ENTITY_ALIAS.values():
        out.update(schema.multi_value_fields.get(v11) or set())
    return out


# ── Bootstrap ───────────────────────────────────────────────────────────────
# Load the schema once at module-import time and populate the legacy-keyed
# dicts the check functions consume. Hard cutover: if the bundled template
# is unavailable, fail loudly — there is no V1.0 fallback.
_TEMPLATE_SCHEMA = _ensure_schema_loaded(verbose=False)
if _TEMPLATE_SCHEMA is None:
    raise ImportError(
        "aml-spec-checker requires the V1.2 schema. Failed to load "
        f"{_TOOL_DIR / 'data' / 'Config_Template_AML_V1.2.xlsx'} via "
        "core.extractors.aml_config_template — confirm the template is "
        "bundled and the toolkit package is on PYTHONPATH."
    )

_resolve_entity_aliases(_TEMPLATE_SCHEMA)

SHEET_LOOKUP:       Dict[str, List[str]]                             = _derive_sheet_lookup(_TEMPLATE_SCHEMA)
EXPECTED_COLUMNS:   Dict[str, List[str]]                             = _derive_expected_columns(_TEMPLATE_SCHEMA)
REQUIRED_FIELDS:    Dict[str, List[str]]                             = _derive_required_fields(_TEMPLATE_SCHEMA)
LOV_VALUES:         Dict[str, Dict[str, Set[str]]]                   = _derive_lov_values(_TEMPLATE_SCHEMA)
MULTI_VALUE_FIELDS: Set[str]                                         = _derive_multi_value_fields(_TEMPLATE_SCHEMA)
CROSS_REFS:         List[Tuple[str, str, str, str, Optional[str]]]   = _derive_cross_refs(_TEMPLATE_SCHEMA)
TYPES_MAP:          Dict[str, Dict[str, str]]                        = _derive_types_map(_TEMPLATE_SCHEMA)

# ISO-8601 duration pattern (e.g., P5D, P2DT6H, PT30M)
_DURATION_RE = re.compile(r"^P(\d+Y)?(\d+M)?(\d+W)?(\d+D)?(T(\d+H)?(\d+M)?(\d+S)?)?$", re.I)
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_VERSION_RE = re.compile(r"^\d+(\.\d+)+$")


# =============================================================================
# UTILITY FUNCTIONS
# =============================================================================

def _norm(s: Any) -> str:
    """Normalize: strip accents, lowercase, strip whitespace."""
    if s is None:
        return ""
    t = unicodedata.normalize("NFD", str(s))
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")
    return t.strip().lower()


# Column-header matching must also survive the "special characters" that
# Word/Excel autocorrect introduces: curly apostrophes/quotes, en/em dashes,
# non-breaking spaces, œ/æ ligatures (NFD leaves them intact) and doubled
# internal spaces. The template is moreover distributed with accent-less
# headers, so an accent-only difference is not a spelling anomaly (R21).
_HEADER_CHAR_MAP = str.maketrans({
    "’": "'", "‘": "'", "‛": "'", "`": "'",
    "“": '"', "”": '"',
    "–": "-", "—": "-", "‑": "-",
    " ": " ", " ": " ", " ": " ",   # NBSP / narrow NBSP / figure space
    "œ": "oe", "æ": "ae",
})


def _norm_header(s: Any) -> str:
    """`_norm` hardened for header comparison: unify apostrophes, quotes,
    dashes, ligatures and NBSP variants, collapse internal whitespace runs."""
    t = _norm(s).translate(_HEADER_CHAR_MAP)
    return " ".join(t.split())


def _is_empty(v: Any) -> bool:
    return v is None or str(v).strip() == ""


def _parse_bool(v: Any) -> Optional[bool]:
    """Return True/False or None if unparseable."""
    if isinstance(v, bool):
        return v
    if v is None:
        return None
    s = str(v).strip().lower()
    if s in ("true", "oui", "o", "1", "yes"):
        return True
    if s in ("false", "non", "n", "0", "no"):
        return False
    return None


def _is_integer(v: Any) -> bool:
    if isinstance(v, int):
        return True
    if isinstance(v, float):
        return v == int(v)
    try:
        int(str(v).split(".")[0].strip())
        return True
    except (ValueError, AttributeError):
        return False


def _is_numeric(v: Any) -> bool:
    if isinstance(v, (int, float)):
        return True
    try:
        float(str(v).replace(",", ".").strip())
        return True
    except (ValueError, AttributeError):
        return False


# =============================================================================
# SFD SHEET READER
# =============================================================================

class SheetData:
    """Lightweight container for one entity sheet."""

    def __init__(self, logical_name: str, sheet_name: str,
                 header: Dict[str, int], rows: List[tuple]):
        self.logical_name = logical_name
        self.sheet_name   = sheet_name
        self.header       = header    # column_name → column_index (original case)
        self.norm_header  = {_norm_header(k): v for k, v in header.items()}  # normalized → index
        self.rows         = rows      # list of data tuples

    def col_idx(self, field: str) -> Optional[int]:
        """Return column index by exact or normalized match."""
        if field in self.header:
            return self.header[field]
        return self.norm_header.get(_norm_header(field))

    def val(self, row: tuple, field: str) -> Any:
        idx = self.col_idx(field)
        if idx is None or idx >= len(row):
            return None
        return row[idx]

    def col_values(self, field: str) -> List[Any]:
        idx = self.col_idx(field)
        if idx is None:
            return []
        return [r[idx] for r in self.rows if idx < len(r) and r[idx] is not None]


def _find_sheet_name(wb_sheetnames: List[str], keywords: List[str]) -> Optional[str]:
    """Find first sheet whose normalized name contains any of the keywords."""
    for name in wb_sheetnames:
        n = _norm(name).replace(" ", "").replace(".", "").replace("_", "")
        for kw in keywords:
            kw_norm = kw.replace(" ", "").replace(".", "").replace("_", "")
            if kw_norm in n:
                return name
    return None


def _build_sheets_from_extracted(extracted: dict) -> Tuple[Dict[str, Optional[SheetData]], Dict[str, str]]:
    """Adapter — rebuild (sheets, found_names) from the qcheck extractor's
    YAML dict (aml_sfd profile). Produces the exact shape `read_sfd()` returns
    so C1-C6 + CQ1-CQ6 don't need to change.

    The extractor's logical entity names are the same as SHEET_LOOKUP keys
    (same substring-match strategy, lifted into core/extractors/aml_sfd.py).
    """
    ext_entities = extracted.get("entities") or {}
    result: Dict[str, Optional[SheetData]] = {}
    found_names: Dict[str, str] = {}

    for logical in SHEET_LOOKUP.keys():
        sheet = ext_entities.get(logical)
        if not sheet:
            result[logical] = None
            continue
        source_sheet = sheet.get("source_sheet") or logical
        columns      = sheet.get("columns") or []
        header       = {col: i for i, col in enumerate(columns)}
        row_dicts    = sheet.get("rows") or []
        rows         = [tuple(rd.get(col) for col in columns) for rd in row_dicts]
        rows         = [r for r in rows if any(v is not None for v in r)]
        result[logical] = SheetData(logical, source_sheet, header, rows)
        found_names[logical] = source_sheet
    return result, found_names


def read_sfd(path: str) -> Tuple[Dict[str, Optional[SheetData]], Dict[str, str]]:
    """
    Load all entity sheets from the SFD Excel file.

    Returns:
        sheets: logical_name → SheetData (or None if not found)
        found_names: logical_name → actual sheet name (for C1 reporting)
    """
    wb = load_workbook(path, read_only=True, data_only=True)
    sheetnames = wb.sheetnames
    result: Dict[str, Optional[SheetData]] = {}
    found_names: Dict[str, str] = {}

    for logical, keywords in SHEET_LOOKUP.items():
        actual = _find_sheet_name(sheetnames, keywords)
        if actual is None:
            result[logical] = None
            continue

        found_names[logical] = actual
        ws = wb[actual]
        all_rows = [r for r in ws.iter_rows(values_only=True) if any(v is not None for v in r)]
        if len(all_rows) < 1:
            result[logical] = None
            continue

        hdr_row = all_rows[0]
        header = {str(v).strip(): i for i, v in enumerate(hdr_row) if v is not None}
        data_rows = all_rows[1:]  # skip header
        # Filter out fully-None rows and separator rows
        data_rows = [r for r in data_rows if any(v is not None for v in r)]

        result[logical] = SheetData(logical, actual, header, data_rows)

    wb.close()
    return result, found_names


# =============================================================================
# CHECK C1 — SHEET PRESENCE
# =============================================================================

def check_c1(sheets: Dict[str, Optional[SheetData]]) -> Tuple[str, List[dict]]:
    """
    Returns (verdict, detail_rows).
    verdict: "OK" | "KO"
    detail_rows: list of {sheet, type, status, notes}
    """
    rows = []
    has_blocking = False

    for name in list(MANDATORY_SHEETS) + list(CONDITIONAL_SHEETS):
        found = sheets.get(name) is not None
        is_mandatory = name in MANDATORY_SHEETS
        if found:
            status = "OK"
            notes = "Présente"
        elif is_mandatory:
            status = "KO - Bloquant"
            notes = "Feuille obligatoire absente"
            has_blocking = True
        else:
            status = "Avertissement"
            notes = "Feuille conditionnelle absente (vérifier si applicable)"

        rows.append({
            "Feuille":     name,
            "Type":        "Obligatoire" if is_mandatory else "Conditionnelle",
            "Statut":      status,
            "Notes":       notes,
        })

    verdict = "KO" if has_blocking else "OK"
    return verdict, rows


# =============================================================================
# CHECK C2 — COLUMN STRUCTURE
# =============================================================================

def check_c2(sheets: Dict[str, Optional[SheetData]]) -> Tuple[str, List[dict]]:
    rows = []
    has_blocking = False
    has_minor = False

    for entity, expected_cols in EXPECTED_COLUMNS.items():
        sdata = sheets.get(entity)
        if sdata is None:
            continue  # already flagged in C1

        found_norm = set(sdata.norm_header.keys())
        found_orig = set(sdata.header.keys())

        for col in expected_cols:
            if col == "Entity":
                continue  # internal column, skip
            col_norm = _norm_header(col)
            if col in found_orig:
                # Exact match
                status, notes = "OK", "Présente (correspondance exacte)"
            elif col_norm in found_norm:
                # Accent / case / special-character variant — tolerated (R21):
                # the template itself is distributed with accent-less headers,
                # so this is not a spelling anomaly. Informational note only.
                orig = next(k for k in sdata.header if _norm_header(k) == col_norm)
                status = "OK"
                notes = f"Présente (variante d'orthographe tolérée : '{orig}')"
            else:
                status = "KO - Bloquant"
                notes = "Colonne attendue absente"
                has_blocking = True

            rows.append({
                "Feuille":   entity,
                "Colonne attendue": col,
                "Statut":    status,
                "Notes":     notes,
            })

        # Detect extra columns
        for orig_col in found_orig:
            if orig_col == "Entity":
                continue
            expected_norms = {_norm_header(c) for c in expected_cols}
            if _norm_header(orig_col) not in expected_norms:
                rows.append({
                    "Feuille":   entity,
                    "Colonne attendue": f"(extra) {orig_col}",
                    "Statut":    "Avertissement",
                    "Notes":     "Colonne supplémentaire non définie dans le template",
                })
                has_minor = True

    verdict = "KO" if has_blocking else ("Mineur" if has_minor else "OK")
    return verdict, rows


# =============================================================================
# CHECK C3 — REQUIRED FIELDS
# =============================================================================

def _norm_cond_value(v: Any) -> str:
    """Normalise a value for `required_conditional` comparison.
    Strip, lowercase. None / "" both collapse to ""."""
    if v is None:
        return ""
    return str(v).strip().lower()


def _evaluate_conditional_rule(
    entity: str, r_idx: int, sdata: "SheetData", row: tuple,
    target_field: str, rule: tuple,
) -> Tuple[dict, bool]:
    """Apply one schema-derived conditional-required rule to a single row.

    Rule shape: `(dep_field, op, dep_value)` produced by
    `lib/template_schema.build_schema` from a template cell like
    `Required: Type de projet=GR`.

    Returns `(detail_row, is_anomaly)` — the caller appends `detail_row` to
    the C3 detail list and ORs `is_anomaly` into its KO accumulator.
    """
    dep_field, op, dep_value = rule
    dep_actual = sdata.val(row, dep_field)
    actual_n = _norm_cond_value(dep_actual)
    # V1.2 allows a value list: `Required: Task Name = A;B` means the target
    # is required when the dependency matches ANY of the listed values.
    expected_set = {_norm_cond_value(v) for v in str(dep_value).split(";") if str(v).strip()} \
        or {_norm_cond_value(dep_value)}
    if op == "!=":
        condition_met = actual_n not in expected_set
    else:  # "==" (default)
        condition_met = actual_n in expected_set

    target_val = sdata.val(row, target_field)

    # Condition not met → target is not required on this row.
    if not condition_met:
        if _is_empty(target_val):
            note = f"(non requis — {dep_field}={dep_actual})"
        else:
            note = str(target_val)[:50]
        return ({
            "Feuille": entity, "Ligne": r_idx,
            "Champ": target_field, "Statut": "OK",
            "Notes": note,
        }, False)

    # Condition met → target must be non-empty.
    if _is_empty(target_val):
        return ({
            "Feuille": entity, "Ligne": r_idx,
            "Champ": target_field, "Statut": "KO - Bloquant",
            "Notes": f"Champ requis quand {dep_field}={dep_value}",
        }, True)
    return ({
        "Feuille": entity, "Ligne": r_idx,
        "Champ": target_field, "Statut": "OK",
        "Notes": str(target_val)[:50],
    }, False)


def check_c3(sheets: Dict[str, Optional[SheetData]]) -> Tuple[str, List[dict]]:
    rows = []
    has_issues = False

    for entity, req_fields in REQUIRED_FIELDS.items():
        sdata = sheets.get(entity)
        if sdata is None:
            continue

        # Conditional rules derived from the V1.1 template (`Required: <Field>=<Value>`).
        # E.g. ProjectInfo: `Nombre d'entités` required when `Type de projet == GR`;
        # SeuilIndicateur: `Code Segment` required when `Seuil par Défaut == FALSE`.
        # Empty for entities with no Required-conditional cells in the template.
        v11_name = LEGACY_ENTITY_ALIAS.get(entity)
        cond_rules = _TEMPLATE_SCHEMA.required_conditional.get(v11_name, {}) if v11_name else {}

        if entity in VERTICAL_ENTITIES:
            # Vertical single-record sheet (extractor has pivoted it to one wide row).
            if not sdata.rows:
                rows.append({
                    "Feuille": entity, "Ligne": 1,
                    "Champ": "(toute)", "Statut": "KO - Bloquant",
                    "Notes": f"Aucune donnée dans {entity}",
                })
                has_issues = True
                continue
            data_row = sdata.rows[0]
            for field in req_fields:
                val = sdata.val(data_row, field)
                if _is_empty(val):
                    rows.append({
                        "Feuille": entity, "Ligne": 1,
                        "Champ": field, "Statut": "KO - Bloquant",
                        "Notes": "Champ obligatoire vide",
                    })
                    has_issues = True
                else:
                    rows.append({
                        "Feuille": entity, "Ligne": 1,
                        "Champ": field, "Statut": "OK",
                        "Notes": str(val)[:50],
                    })
            for target_field, rule in cond_rules.items():
                detail, anomaly = _evaluate_conditional_rule(
                    entity, 1, sdata, data_row, target_field, rule)
                rows.append(detail)
                if anomaly:
                    has_issues = True
        else:
            for r_idx, row in enumerate(sdata.rows, start=2):
                for field in req_fields:
                    val = sdata.val(row, field)

                    # Boolean fields: False is a valid value (not empty).
                    # `Seuil par Défaut` is the canonical example.
                    if field == "Seuil par Défaut":
                        if val is None:
                            rows.append({
                                "Feuille": entity, "Ligne": r_idx,
                                "Champ": field, "Statut": "KO - Bloquant",
                                "Notes": "Champ obligatoire vide",
                            })
                            has_issues = True
                        else:
                            rows.append({
                                "Feuille": entity, "Ligne": r_idx,
                                "Champ": field, "Statut": "OK",
                                "Notes": str(val),
                            })
                    elif _is_empty(val):
                        rows.append({
                            "Feuille": entity, "Ligne": r_idx,
                            "Champ": field, "Statut": "KO - Bloquant",
                            "Notes": "Champ obligatoire vide",
                        })
                        has_issues = True
                    else:
                        rows.append({
                            "Feuille": entity, "Ligne": r_idx,
                            "Champ": field, "Statut": "OK",
                            "Notes": str(val)[:50],
                        })
                for target_field, rule in cond_rules.items():
                    detail, anomaly = _evaluate_conditional_rule(
                        entity, r_idx, sdata, row, target_field, rule)
                    rows.append(detail)
                    if anomaly:
                        has_issues = True

    verdict = "KO" if has_issues else "OK"
    return verdict, rows


# =============================================================================
# CHECK C4 — LOV COMPLIANCE
# =============================================================================

def check_c4(sheets: Dict[str, Optional[SheetData]]) -> Tuple[str, List[dict]]:
    rows = []
    has_issues = False

    for entity, field_lovs in LOV_VALUES.items():
        sdata = sheets.get(entity)
        if sdata is None:
            continue

        if entity in VERTICAL_ENTITIES:
            # Vertical single-record sheet (extractor pivoted it to one row).
            data_rows = sdata.rows[:1] if sdata.rows else []
            row_offset = 1
        else:
            data_rows = sdata.rows
            row_offset = 2

        for r_idx, row in enumerate(data_rows, start=row_offset):
            for field, valid_set in field_lovs.items():
                val = sdata.val(row, field)
                if val is None or str(val).strip() == "":
                    continue  # empty — handled by C3

                raw = str(val).strip()
                if field in MULTI_VALUE_FIELDS:
                    parts = [p.strip() for p in raw.split(";") if p.strip()]
                else:
                    parts = [raw]

                for part in parts:
                    if part not in valid_set:
                        rows.append({
                            "Feuille":         entity,
                            "Ligne":           r_idx,
                            "Colonne":         field,
                            "Valeur trouvée":  part,
                            "Valeurs acceptées": ", ".join(sorted(valid_set)),
                            "Statut":          "KO - Bloquant",
                        })
                        has_issues = True
                    else:
                        rows.append({
                            "Feuille":         entity,
                            "Ligne":           r_idx,
                            "Colonne":         field,
                            "Valeur trouvée":  part,
                            "Valeurs acceptées": ", ".join(sorted(valid_set)),
                            "Statut":          "OK",
                        })

    verdict = "KO" if has_issues else "OK"
    return verdict, rows


# =============================================================================
# CHECK C5 — CROSS-SHEET REFERENCES
# =============================================================================

def check_c5(sheets: Dict[str, Optional[SheetData]]) -> Tuple[str, List[dict]]:
    rows = []
    has_issues = False

    for src_entity, src_field, tgt_entity, tgt_field, sep in CROSS_REFS:
        src = sheets.get(src_entity)
        tgt = sheets.get(tgt_entity)

        if src is None:
            continue  # already flagged in C1

        if tgt is None:
            rows.append({
                "Feuille source":  src_entity,
                "Ligne":           "—",
                "Champ":           src_field,
                "Valeur":          "—",
                "Feuille cible":   tgt_entity,
                "Statut":          "KO - Bloquant",
                "Notes":           f"Feuille cible '{tgt_entity}' absente",
            })
            has_issues = True
            continue

        valid_vals: Set[str] = set()
        for v in tgt.col_values(tgt_field):
            if v is not None:
                valid_vals.add(str(v).strip())

        for r_idx, row in enumerate(src.rows, start=2):
            raw = src.val(row, src_field)
            if _is_empty(raw):
                continue  # empty optional ref (e.g. Code Segment in Seuils)

            parts = [p.strip() for p in str(raw).split(sep)] if sep else [str(raw).strip()]
            for part in parts:
                if not part:
                    continue
                if part not in valid_vals:
                    rows.append({
                        "Feuille source": src_entity,
                        "Ligne":          r_idx,
                        "Champ":          src_field,
                        "Valeur":         part,
                        "Feuille cible":  tgt_entity,
                        "Statut":         "KO - Bloquant",
                        "Notes":          f"'{part}' introuvable dans {tgt_entity}.{tgt_field}",
                    })
                    has_issues = True
                else:
                    rows.append({
                        "Feuille source": src_entity,
                        "Ligne":          r_idx,
                        "Champ":          src_field,
                        "Valeur":         part,
                        "Feuille cible":  tgt_entity,
                        "Statut":         "OK",
                        "Notes":          "",
                    })

    verdict = "KO" if has_issues else "OK"
    return verdict, rows


# =============================================================================
# CHECK C6 — DATA TYPES & FORMATS
# =============================================================================

def check_c6(sheets: Dict[str, Optional[SheetData]]) -> Tuple[str, List[dict]]:
    rows = []
    has_issues = False

    for entity, field_types in TYPES_MAP.items():
        sdata = sheets.get(entity)
        if sdata is None:
            continue

        if entity in VERTICAL_ENTITIES:
            data_rows = sdata.rows[:1] if sdata.rows else []
            row_offset = 1
        else:
            data_rows = sdata.rows
            row_offset = 2

        for r_idx, row in enumerate(data_rows, start=row_offset):
            for field, ftype in field_types.items():
                val = sdata.val(row, field)
                if val is None:
                    continue  # empty — handled by C3

                error = None
                if ftype == "boolean":
                    if _parse_bool(val) is None:
                        error = f"attendu boolean (TRUE/FALSE), trouvé: {val!r}"
                elif ftype == "integer":
                    if not _is_integer(val):
                        error = f"attendu integer, trouvé: {val!r}"
                elif ftype == "numeric":
                    if not _is_numeric(val):
                        error = f"attendu numérique, trouvé: {val!r}"
                elif ftype == "date":
                    if not _DATE_RE.match(str(val).strip()):
                        error = f"attendu YYYY-MM-DD, trouvé: {val!r}"
                elif ftype == "duration":
                    if not _DURATION_RE.match(str(val).strip()):
                        error = f"attendu ISO-8601 durée (ex: P5D, P2DT6H), trouvé: {val!r}"

                if error:
                    rows.append({
                        "Feuille": entity, "Ligne": r_idx,
                        "Colonne": field, "Valeur": str(val)[:50],
                        "Type attendu": ftype,
                        "Statut": "KO - Majeur",
                        "Notes": error,
                    })
                    has_issues = True
                else:
                    rows.append({
                        "Feuille": entity, "Ligne": r_idx,
                        "Colonne": field, "Valeur": str(val)[:50],
                        "Type attendu": ftype,
                        "Statut": "OK",
                        "Notes": "",
                    })

    verdict = "KO" if has_issues else "OK"
    return verdict, rows


# =============================================================================
# CHECK C7 — FEATURE FLAGS ↔ SHEET COHERENCE
# =============================================================================

def _sheet_presence(sheets: Dict[str, Optional["SheetData"]], entity: str) -> Tuple[str, int]:
    """Return (state, row_count) for `entity`. state ∈ {'absente', 'vide', 'présente'}."""
    sd = sheets.get(entity)
    if sd is None:
        return "absente", 0
    n = len(sd.rows)
    if n == 0:
        return "vide", 0
    return "présente", n


def check_c7(sheets: Dict[str, Optional[SheetData]]) -> Tuple[str, List[dict]]:
    """C7 — Cohérence fonctionnalités ↔ feuilles.

    Reads the ProjectInfo (FicheProjet) record and enforces that, for each
    feature flag the consultant marked TRUE, the entity sheets it implies
    are present with at least one row. Mirrors `Mode de traitement AML` to
    the appropriate workflow / queues / hybrid family.

    Rules:
      flag = TRUE  & sheet absent/empty   → KO bloquant.
      flag = FALSE & sheet populated       → Avertissement (incohérence).
      Mode value → required entities       → KO bloquant if any absent/empty.
      Mode value not in {Workflow, Queues, Hybride} & non-empty → KO bloquant
        (C4 already flags it as a LOV violation; surfaced here for context).
    """
    rows: List[dict] = []
    has_blocking = False
    has_minor = False

    fp = sheets.get("FicheProjet")
    if fp is None or not fp.rows:
        rows.append({
            "Origine":      "FicheProjet",
            "Valeur Projet": "",
            "Feuille":      "(toutes)",
            "État":         "FicheProjet absente",
            "Statut":       "KO - Bloquant",
            "Notes":        "Impossible d'évaluer les drapeaux fonctionnels (cf. C1).",
        })
        return "KO", rows
    fp_row = fp.rows[0]

    # 1. Boolean flags.
    for flag_name, required_entities in FEATURE_FLAG_SHEETS.items():
        flag_val = fp.val(fp_row, flag_name)
        flag_bool = _parse_bool(flag_val)

        if flag_bool is None:
            # Empty / unparseable — C3 already flags missing required values.
            for entity in required_entities:
                rows.append({
                    "Origine":      flag_name,
                    "Valeur Projet": "" if flag_val is None else str(flag_val),
                    "Feuille":      entity,
                    "État":         "Drapeau non renseigné",
                    "Statut":       "Avertissement",
                    "Notes":        "Drapeau Projet vide — cohérence non évaluable (cf. C3).",
                })
                has_minor = True
            continue

        for entity in required_entities:
            state, n = _sheet_presence(sheets, entity)
            human = f"{state.capitalize()} ({n} ligne(s))" if state != "absente" else "Absente"
            if flag_bool is True:
                if state == "présente":
                    rows.append({
                        "Origine":      flag_name,
                        "Valeur Projet": "TRUE",
                        "Feuille":      entity,
                        "État":         human,
                        "Statut":       "OK",
                        "Notes":        "Fonctionnalité activée — feuille remplie.",
                    })
                else:
                    rows.append({
                        "Origine":      flag_name,
                        "Valeur Projet": "TRUE",
                        "Feuille":      entity,
                        "État":         human,
                        "Statut":       "KO - Bloquant",
                        "Notes":        f"Fonctionnalité activée mais la feuille requise est {state}.",
                    })
                    has_blocking = True
            else:  # flag_bool is False
                if state == "présente":
                    rows.append({
                        "Origine":      flag_name,
                        "Valeur Projet": "FALSE",
                        "Feuille":      entity,
                        "État":         human,
                        "Statut":       "Avertissement",
                        "Notes":        "Fonctionnalité désactivée mais la feuille contient des données — incohérence à confirmer.",
                    })
                    has_minor = True
                else:
                    rows.append({
                        "Origine":      flag_name,
                        "Valeur Projet": "FALSE",
                        "Feuille":      entity,
                        "État":         human,
                        "Statut":       "OK",
                        "Notes":        "Fonctionnalité désactivée — feuille non remplie, cohérent.",
                    })

    # 2. Mode de traitement AML.
    mode_val = fp.val(fp_row, "Mode de traitement AML")
    mode_str = str(mode_val).strip() if mode_val is not None else ""
    mode_key = next((k for k in MODE_SHEETS if k.lower() == mode_str.lower()), None)

    if not mode_str:
        rows.append({
            "Origine":      "Mode de traitement AML",
            "Valeur Projet": "",
            "Feuille":      "—",
            "État":         "Mode non renseigné dans FicheProjet",
            "Statut":       "KO - Bloquant",
            "Notes":        "Le champ Mode de traitement AML est lu depuis "
                            "1.1 FicheProjet et doit valoir Workflow / Queues "
                            "/ Hybride (cf. C3).",
        })
        has_blocking = True
    elif mode_key is None:
        rows.append({
            "Origine":      "Mode de traitement AML",
            "Valeur Projet": mode_str,
            "Feuille":      "—",
            "État":         "Valeur de mode inconnue (lue depuis FicheProjet)",
            "Statut":       "KO - Bloquant",
            "Notes":        "Le champ Mode de traitement AML est sur "
                            "1.1 FicheProjet ; valeurs attendues : Workflow / "
                            "Queues / Hybride (cf. C4).",
        })
        has_blocking = True
    else:
        for entity in MODE_SHEETS[mode_key]:
            state, n = _sheet_presence(sheets, entity)
            human = f"{state.capitalize()} ({n} ligne(s))" if state != "absente" else "Absente"
            if state == "présente":
                rows.append({
                    "Origine":      "Mode de traitement AML",
                    "Valeur Projet": mode_key,
                    "Feuille":      entity,
                    "État":         human,
                    "Statut":       "OK",
                    "Notes":        f"Mode '{mode_key}' — feuille remplie.",
                })
            else:
                rows.append({
                    "Origine":      "Mode de traitement AML",
                    "Valeur Projet": mode_key,
                    "Feuille":      entity,
                    "État":         human,
                    "Statut":       "KO - Bloquant",
                    "Notes":        f"Mode '{mode_key}' requiert la feuille — actuellement {state}.",
                })
                has_blocking = True

    verdict = "KO" if has_blocking else ("Mineur" if has_minor else "OK")
    return verdict, rows


# =============================================================================
# CHECK CQ1 — FICHEPROJET METADATA QUALITY
# =============================================================================

def check_cq1(sheets: Dict[str, Optional[SheetData]]) -> Tuple[str, List[dict]]:
    rows = []
    has_major = False

    sdata = sheets.get("FicheProjet")
    if sdata is None or not sdata.rows:
        return "N/A", [{"Champ": "(FicheProjet absente)", "Valeur": "", "Statut": "N/A", "Notes": "Feuille absente (cf. C1)"}]

    row = sdata.rows[0]

    checks = [
        ("Client",   "Client non renseigné — nom du client requis"),
        ("Version",  None),  # special handling below
        ("Date",     "Date de création absente"),
    ]

    for field, errmsg in checks:
        val = sdata.val(row, field)
        if field == "Version":
            if _is_empty(val):
                rows.append({"Champ": field, "Valeur": "", "Statut": "KO - Mineur",
                              "Notes": "Version absente"})
                has_major = True
            elif not _VERSION_RE.match(str(val).strip()):
                rows.append({"Champ": field, "Valeur": str(val), "Statut": "KO - Mineur",
                              "Notes": f"Version '{val}' ne suit pas le format numérique (ex: 1.0, 2.2)"})
                has_major = True
            else:
                rows.append({"Champ": field, "Valeur": str(val), "Statut": "OK", "Notes": ""})
        elif _is_empty(val):
            rows.append({"Champ": field, "Valeur": "", "Statut": "KO - Mineur",
                          "Notes": errmsg})
            has_major = True
        else:
            rows.append({"Champ": field, "Valeur": str(val), "Statut": "OK", "Notes": ""})

    verdict = "KO" if has_major else "OK"
    return verdict, rows


# =============================================================================
# CHECK CQ2 — SEGMENTATION QUALITY
# =============================================================================

def check_cq2(sheets: Dict[str, Optional[SheetData]]) -> Tuple[str, List[dict]]:
    rows = []
    has_major = False

    seg = sheets.get("Segments")
    crit = sheets.get("SegmentCriteres")

    if seg is None:
        return "N/A", [{"Segment": "(Segments absent)", "Règles": "", "Cohérence ET": "", "Statut": "N/A", "Notes": "Feuille absente (cf. C1)"}]

    if not seg.rows:
        rows.append({"Segment": "(aucun)", "Règles": "0", "Cohérence ET": "",
                     "Statut": "KO - Majeur", "Notes": "Aucun segment défini"})
        return "KO", rows

    # Build segment → rules mapping
    seg_codes: Dict[str, str] = {}  # code → entity type
    for r in seg.rows:
        code = seg.val(r, "Code")
        etype = seg.val(r, "Entity Type")
        if code:
            seg_codes[str(code).strip()] = str(etype).strip() if etype else ""

    rules_per_seg: Dict[str, List[str]] = {c: [] for c in seg_codes}
    if crit:
        for r in crit.rows:
            code = crit.val(r, "Code Segment")
            formule = crit.val(r, "Formule") or ""
            if code and str(code).strip() in rules_per_seg:
                rules_per_seg[str(code).strip()].append(str(formule).strip())

    # Check each segment
    for seg_code, entity_type in seg_codes.items():
        seg_rules = rules_per_seg.get(seg_code, [])
        issues = []
        status = "OK"

        if not seg_rules:
            issues.append("Aucune règle de critère")
            status = "KO - Majeur"
            has_major = True
        else:
            # Check for entity type contradiction in formulas
            if entity_type in ("PP", "PM"):
                opposite = "PM" if entity_type == "PP" else "PP"
                for f in seg_rules:
                    if f"entityType=='{opposite}'" in f or f'entityType=="{opposite}"' in f:
                        issues.append(
                            f"Formule référence entityType='{opposite}' "
                            f"mais segment déclaré '{entity_type}'"
                        )
                        status = "Avertissement"

            # Check for duplicate formulas with other segments
            all_other_rules = [
                (other_code, f)
                for other_code, frms in rules_per_seg.items()
                if other_code != seg_code
                for f in frms
            ]
            for f in seg_rules:
                if f:
                    dups = [c for c, of in all_other_rules if of == f and f]
                    if dups:
                        issues.append(f"Formule identique au segment '{dups[0]}'")
                        if status == "OK":
                            status = "Avertissement"

        rows.append({
            "Segment":      seg_code,
            "Entity Type":  entity_type,
            "Nb Règles":    len(seg_rules),
            "Statut":       status,
            "Notes":        "; ".join(issues) if issues else "",
        })

    # Check for default/fallback rule presence
    has_default_hint = False
    if crit:
        for r in crit.rows:
            f = str(crit.val(r, "Formule") or "").strip()
            if not f:
                continue
            # Heuristic: formula with no entityType or nature filter, or trivially true
            if ("entityType" not in f and "nature" not in f and "customer." not in f):
                has_default_hint = True
                break

    if not has_default_hint:
        rows.append({
            "Segment":     "(avertissement global)",
            "Entity Type": "",
            "Nb Règles":   "",
            "Statut":      "Avertissement",
            "Notes":       "Aucune règle de segment par défaut détectée (segment catch-all recommandé si données incomplètes possibles)",
        })

    verdict = "KO" if has_major else "OK"
    return verdict, rows


# =============================================================================
# CHECK CQ3 — INDICATOR QUALITY
# =============================================================================

def check_cq3(sheets: Dict[str, Optional[SheetData]]) -> Tuple[str, List[dict]]:
    rows = []
    has_issues = False

    sdata = sheets.get("Indicateurs")
    if sdata is None:
        return "N/A", [{"Code": "(Indicateurs absent)", "Statut": "N/A",
                        "Notes": "Feuille absente (cf. C1)"}]

    for r_idx, row in enumerate(sdata.rows, start=2):
        code       = sdata.val(row, "Code")
        libelle    = sdata.val(row, "Libellé")
        desc       = sdata.val(row, "Description")
        freq       = sdata.val(row, "Fréquence Contrôle")
        score      = sdata.val(row, "Score")
        cumul      = sdata.val(row, "Cumul")
        periode    = sdata.val(row, "Période de Cumul")

        if not code:
            continue

        issues = []
        status = "OK"

        if _is_empty(libelle):
            issues.append("Libellé manquant")
            status = "KO - Majeur"; has_issues = True
        if _is_empty(desc):
            issues.append("Description manquante")
            status = "KO - Majeur"; has_issues = True
        if _is_empty(freq):
            issues.append("Fréquence de contrôle manquante")
            status = "KO - Majeur"; has_issues = True
        if _is_empty(score):
            issues.append("Score manquant")
            status = "KO - Majeur"; has_issues = True

        # Cumul=True requires Période de Cumul
        cumul_bool = _parse_bool(cumul)
        if cumul_bool is True and _is_empty(periode):
            issues.append("Cumul=True mais Période de Cumul absente")
            if status == "OK":
                status = "KO - Majeur"
            has_issues = True

        rows.append({
            "Ligne":               r_idx,
            "Code":                str(code),
            "Libellé":             str(libelle or ""),
            "Fréquence Contrôle":  str(freq or ""),
            "Score":               str(score or ""),
            "Cumul":               str(cumul or ""),
            "Période de Cumul":    str(periode or ""),
            "Statut":              status,
            "Notes":               "; ".join(issues),
        })

    verdict = "KO" if has_issues else "OK"
    return verdict, rows


# =============================================================================
# CHECK CQ4 — THRESHOLD COVERAGE
# =============================================================================

def check_cq4(sheets: Dict[str, Optional[SheetData]]) -> Tuple[str, List[dict]]:
    """
    Threshold coverage checks based on Code Seuil grouping (template v1.1+).

    A Code Seuil identifies a threshold variant (e.g. IND_02_X = amount-based,
    IND_02_Y = count-based). One indicator can have multiple Code Seuils.

    Rules:
    - Every indicator must have ≥1 Code Seuil
    - Each Code Seuil must have exactly 1 row with Seuil par Défaut=TRUE
    - Within each Code Seuil, (Code Seuil, Code Segment) must be unique
    - Within each Code Seuil, Priorité values must be unique among non-default rows
    """
    from collections import Counter

    rows = []
    has_issues = False

    ind = sheets.get("Indicateurs")
    seuils = sheets.get("SeuilsIndicateurs")

    if ind is None:
        return "N/A", [{"Code Seuil": "(Indicateurs absent)", "Indicateur": "",
                        "Nb lignes": "", "Nb Défaut": "", "Statut": "N/A", "Notes": ""}]
    if seuils is None:
        return "KO", [{"Code Seuil": "(SeuilsIndicateurs absent)", "Indicateur": "",
                       "Nb lignes": "", "Nb Défaut": "", "Statut": "KO - Majeur",
                       "Notes": "Aucun seuil défini"}]

    ind_codes = [str(v) for v in ind.col_values("Code") if v]

    # Build index: code_seuil → list of row dicts
    # Also track which indicators have at least one code_seuil
    seuil_groups: Dict[str, list] = {}           # code_seuil → rows
    ind_to_seuils: Dict[str, Set[str]] = {c: set() for c in ind_codes}

    for r in seuils.rows:
        code_ind   = seuils.val(r, "Code Indicateur")
        code_seg   = seuils.val(r, "Code Segment")
        code_seuil = seuils.val(r, "Code Seuil")
        prio       = seuils.val(r, "Priorité")
        defaut     = seuils.val(r, "Seuil par Défaut")
        if not code_ind:
            continue
        c_ind  = str(code_ind).strip()
        c_seg  = str(code_seg).strip() if code_seg else ""
        c_seuil = str(code_seuil).strip() if code_seuil else ""

        if c_seuil:
            seuil_groups.setdefault(c_seuil, []).append({
                "ind":     c_ind,
                "seg":     c_seg,
                "prio":    prio,
                "defaut":  _parse_bool(defaut),
            })
        if c_ind in ind_to_seuils and c_seuil:
            ind_to_seuils[c_ind].add(c_seuil)

    # 1. Check each indicator has at least one Code Seuil
    for ind_code in ind_codes:
        if not ind_to_seuils.get(ind_code):
            rows.append({
                "Code Seuil":  "(manquant)",
                "Indicateur":  ind_code,
                "Nb lignes":   0,
                "Nb Défaut":   0,
                "Statut":      "KO - Majeur",
                "Notes":       "Aucun seuil (Code Seuil) défini pour cet indicateur",
            })
            has_issues = True

    # 2. Check each Code Seuil group
    for code_seuil, entries in sorted(seuil_groups.items()):
        issues = []
        status = "OK"
        ind_code = entries[0]["ind"] if entries else "?"

        # Exactly 1 default per Code Seuil
        n_defaut = sum(1 for e in entries if e["defaut"] is True)
        if n_defaut == 0:
            issues.append("Aucun Seuil par Défaut=TRUE")
            status = "KO - Majeur"; has_issues = True
        elif n_defaut > 1:
            issues.append(f"{n_defaut} lignes Seuil par Défaut=TRUE (exactement 1 requis)")
            status = "KO - Majeur"; has_issues = True

        # (Code Seuil, Code Segment) uniqueness
        pair_counts = Counter((e["seg"],) for e in entries)
        dup_segs = [seg for (seg,), n in pair_counts.items() if n > 1]
        if dup_segs:
            issues.append(f"Segment(s) dupliqués dans ce Code Seuil: {dup_segs[:3]}")
            if status == "OK":
                status = "KO - Majeur"
            has_issues = True

        # Priority uniqueness among non-default rows
        prios = [str(e["prio"]) for e in entries if e["defaut"] is not True and e["prio"] is not None]
        prio_dups = [p for p, n in Counter(prios).items() if n > 1]
        if prio_dups:
            issues.append(f"Priorités dupliquées (hors défaut): {prio_dups}")
            if status == "OK":
                status = "KO - Majeur"
            has_issues = True

        rows.append({
            "Code Seuil":  code_seuil,
            "Indicateur":  ind_code,
            "Nb lignes":   len(entries),
            "Nb Défaut":   n_defaut,
            "Statut":      status,
            "Notes":       "; ".join(issues),
        })

    verdict = "KO" if has_issues else "OK"
    return verdict, rows


# =============================================================================
# CHECK CQ5 — WORKFLOW QUALITY
# =============================================================================

def check_cq5(sheets: Dict[str, Optional[SheetData]]) -> Tuple[str, List[dict]]:
    rows = []
    has_issues = False

    wf = sheets.get("WF_AML")
    forms = sheets.get("WF_FORMS")
    crit = sheets.get("SegmentCriteres")

    if wf is None or not wf.rows:
        return "N/A", [{"Élément": "(WF_AML absent ou vide)", "Statut": "N/A",
                        "Notes": "Workflow non renseigné — vérifier si applicable"}]

    # --- WF steps ---
    ordres_seen: List[Any] = []
    steps_humaine: List[str] = []
    steps_with_forms: Set[str] = set()

    for r_idx, row in enumerate(wf.rows, start=2):
        code   = wf.val(row, "Code Etape")
        role   = wf.val(row, "Rôle")
        ttype  = wf.val(row, "Type Tâche")
        ordre  = wf.val(row, "Ordre")
        issues = []
        status = "OK"

        if not code:
            continue

        code_s = str(code).strip()
        ttype_s = str(ttype).strip().upper() if ttype else ""

        if ttype_s == "HUMAINE":
            steps_humaine.append(code_s)
            if _is_empty(role):
                issues.append("Tâche HUMAINE sans rôle assigné")
                status = "KO - Majeur"; has_issues = True

        if ordre is not None:
            ordres_seen.append(str(ordre).strip())

        rows.append({
            "Élément":    f"WF_AML / {code_s}",
            "Type Tâche": ttype_s,
            "Ordre":      str(ordre or ""),
            "Statut":     status,
            "Notes":      "; ".join(issues),
        })

    # Check Ordre uniqueness
    from collections import Counter
    dup_ordres = [o for o, n in Counter(ordres_seen).items() if n > 1]
    if dup_ordres:
        rows.append({
            "Élément":    "WF_AML / Ordre",
            "Type Tâche": "",
            "Ordre":      "",
            "Statut":     "KO - Majeur",
            "Notes":      f"Valeurs Ordre dupliquées: {dup_ordres}",
        })
        has_issues = True

    # Check Ordre contiguity from 1 — L7. The sequence 1, 2, …, N must be
    # complete; missing integers (e.g. 1, 2, 4, 5) or not starting at 1 are
    # flagged. Skips this check when any Ordre value is non-integer (the
    # uniqueness check above and C6 type check already cover that).
    try:
        ordres_int = sorted(int(str(o).strip()) for o in ordres_seen if o is not None and str(o).strip())
    except ValueError:
        ordres_int = []
    if ordres_int:
        expected_seq = list(range(1, len(ordres_int) + 1))
        if ordres_int != expected_seq:
            missing = [n for n in expected_seq if n not in ordres_int]
            extra = [n for n in ordres_int if n not in expected_seq]
            note_parts = []
            if missing:
                note_parts.append(f"manquant(s): {missing}")
            if extra:
                note_parts.append(f"hors séquence: {extra}")
            rows.append({
                "Élément":    "WF_AML / Ordre",
                "Type Tâche": "",
                "Ordre":      "",
                "Statut":     "KO - Majeur",
                "Notes":      f"Séquence Ordre non contiguë depuis 1 — {'; '.join(note_parts)}",
            })
            has_issues = True

    # --- WF Forms coverage ---
    if forms and forms.rows:
        for r in forms.rows:
            # V1.2 renamed the key `Code KYC FORM` → `Code AML FORM`;
            # keep the old name as fallback for V1.1-era SFDs.
            step = forms.val(r, "Code AML FORM")
            if step is None:
                step = forms.val(r, "Code KYC FORM")
            if step:
                steps_with_forms.add(str(step).strip())

    for step in steps_humaine:
        if step not in steps_with_forms:
            rows.append({
                "Élément":    f"WF_FORMS / {step}",
                "Type Tâche": "HUMAINE",
                "Ordre":      "",
                "Statut":     "KO - Majeur",
                "Notes":      f"Tâche HUMAINE '{step}' sans formulaire dans WF_FORMS",
            })
            has_issues = True

    # --- SpEL parentheses balance in SegmentCriteres ---
    if crit and crit.rows:
        for r_idx, row in enumerate(crit.rows, start=2):
            formule = crit.val(row, "Formule")
            if not formule:
                continue
            f = str(formule).strip()
            opens = f.count("(")
            closes = f.count(")")
            if opens != closes:
                seg_code = crit.val(row, "Code Segment") or "?"
                rows.append({
                    "Élément":    f"SegmentCriteres / {seg_code} (ligne {r_idx})",
                    "Type Tâche": "SpEL",
                    "Ordre":      "",
                    "Statut":     "KO - Mineur",
                    "Notes":      f"Parenthèses non équilibrées ({opens} '(' vs {closes} ')')",
                })
                has_issues = True

    verdict = "KO" if has_issues else "OK"
    return verdict, rows


# =============================================================================
# CHECK CQ6 — HABILITATIONS
# =============================================================================

def check_cq6(sheets: Dict[str, Optional[SheetData]]) -> Tuple[str, List[dict]]:
    rows = []
    has_issues = False

    roles = sheets.get("Roles")
    access = sheets.get("Sections_Access")

    if roles is None:
        rows.append({"Entité": "Roles", "Nb lignes": 0, "Statut": "N/A",
                     "Notes": "Feuille 7.1 Roles absente (cf. C1)"})
    elif not roles.rows:
        rows.append({"Entité": "Roles", "Nb lignes": 0, "Statut": "KO - Majeur",
                     "Notes": "Aucun rôle défini dans 7.1 Roles"})
        has_issues = True
    else:
        rows.append({"Entité": "Roles", "Nb lignes": len(roles.rows),
                     "Statut": "OK",
                     "Notes": f"{len(roles.rows)} rôle(s) défini(s)"})

    if access is None:
        rows.append({"Entité": "Sections_Access", "Nb lignes": 0,
                     "Statut": "Avertissement",
                     "Notes": "Feuille 7.2 Sections_Access absente — matrice habilitations non définie"})
    elif not access.rows:
        rows.append({"Entité": "Sections_Access", "Nb lignes": 0,
                     "Statut": "KO - Majeur",
                     "Notes": "Feuille 7.2 Sections_Access présente mais vide"})
        has_issues = True
    else:
        rows.append({"Entité": "Sections_Access", "Nb lignes": len(access.rows),
                     "Statut": "OK",
                     "Notes": f"{len(access.rows)} entrée(s) dans la matrice"})

    # L11 — Workflow section role coverage. Every role used in WF_AML.Rôle
    # must appear in at least one Sections_Access row whose Section is
    # "Workflow". Section 'Workflow' missing entirely is a warning (not all
    # projects expose workflow administration to end users).
    wf = sheets.get("WF_AML")
    if access is not None and access.rows and wf is not None and wf.rows:
        wf_roles: Set[str] = set()
        for r in wf.rows:
            v = wf.val(r, "Rôle")
            if v is None:
                continue
            for part in str(v).split(";"):
                p = part.strip()
                if p:
                    wf_roles.add(p)

        wf_section_roles: Set[str] = set()
        wf_section_present = False
        for r in access.rows:
            sec = access.val(r, "Section")
            if sec is None or str(sec).strip().lower() != "workflow":
                continue
            wf_section_present = True
            roles_cell = access.val(r, "Rôles") or ""
            for part in str(roles_cell).split(";"):
                p = part.strip()
                if p:
                    wf_section_roles.add(p)

        if not wf_section_present:
            rows.append({
                "Entité": "Sections_Access / Workflow",
                "Nb lignes": 0,
                "Statut": "Avertissement",
                "Notes": "Section 'Workflow' absente — rôles des étapes WF "
                         "non couverts par la matrice d'accès.",
            })
        else:
            missing = sorted(wf_roles - wf_section_roles)
            if missing:
                rows.append({
                    "Entité": "Sections_Access / Workflow",
                    "Nb lignes": len(missing),
                    "Statut": "KO - Majeur",
                    "Notes": f"Rôle(s) WF sans accès à la section Workflow: "
                             f"{', '.join(missing)}",
                })
                has_issues = True
            else:
                rows.append({
                    "Entité": "Sections_Access / Workflow",
                    "Nb lignes": len(wf_roles),
                    "Statut": "OK",
                    "Notes": f"{len(wf_roles)} rôle(s) WF couvert(s) par la "
                             "section Workflow",
                })

    verdict = "KO" if has_issues else "OK"
    return verdict, rows


# =============================================================================
# CHECK CQ7 — PRIMARY KEY UNIQUENESS PER ENTITY
# =============================================================================

# Entities CQ7 should NOT scan. The PK convention "first non-Entity column"
# works for top-level entities (Segments.Code, Indicateurs.Code,
# WF_AML.Code Etape, Mail_Templates.Code WF TASK, Reportings.Code Rapport,
# Roles.Code Rôle, ...) — but not for the entities below, where the first
# column is either absent (vertical layout) or a parent FK rather than a PK.
#
#  - VERTICAL_ENTITIES  → no row-level PK (one record per sheet).
#  - SeuilsIndicateurs  → composite (Code Indicateur, Code Segment,
#                          Code Seuil, Priorité); CQ4 enforces uniqueness
#                          at the right granularity.
#  - SegmentCriteres    → 1ʳᵉ colonne `Code Segment` est une FK vers Segments
#                          (un segment peut légitimement avoir plusieurs
#                          critères / formules).
#  - WF_FORMS           → composite (Code KYC FORM, Field Name) — plusieurs
#                          champs de formulaire par étape WF.
#  - ReportFields       → composite (Code Rapport, Code Champ) — plusieurs
#                          champs par rapport.
#  - Sections_Access    → composite (Section, Sous-Section) — plusieurs
#                          sous-sections par section.
_CQ7_SKIP: Set[str] = VERTICAL_ENTITIES | {
    "SeuilsIndicateurs", "SegmentCriteres", "WF_FORMS",
    "ReportFields", "Sections_Access",
}

# Entities whose primary key spans several columns. CQ7 checks uniqueness
# on the tuple instead of the first column alone. Used for entities where
# the first column is a parent FK and the actual PK is `(<parent_fk>,
# <ordinal-or-discriminator>)`. SeuilsIndicateurs is omitted on purpose —
# CQ4 already enforces its composite uniqueness at the right granularity.
_CQ7_COMPOSITE_PKS: Dict[str, List[str]] = {
    # Tested on Axian V1.1 SFD: tasks are declared per case-type, so
    # `Code Case Type` repeats (TM×2 rows, DS×5 rows) — the real PK is
    # `(Code Case Type, Ordre Task)`.
    "CaseTaskAccessModes": ["Code Case Type", "Ordre Task"],
    # Template _Instructions (5.6, C1): "Composite key (Code Case Type,
    # Version) must be unique" — several versions of the same case type are
    # legitimate. First-column-only uniqueness raised a false PK anomaly in
    # Queues mode (task R25).
    "CaseConfigurations":  ["Code Case Type", "Version"],
}


def check_cq7(sheets: Dict[str, Optional[SheetData]]) -> Tuple[str, List[dict]]:
    """CQ7 — Unicité des clés primaires par entité.

    For each entity in EXPECTED_COLUMNS:
      * `_CQ7_SKIP` entities are skipped (vertical layout or covered elsewhere);
      * `_CQ7_COMPOSITE_PKS` entities are scanned on the declared tuple of
        columns;
      * every other entity defaults to "PK = first non-Entity column" (same
        convention as `_derive_cross_refs`'s target_pk).

    Emits one detail row per entity (OK) or per duplicate value (KO).
    """
    rows: List[dict] = []
    has_issues = False

    for entity, expected_cols in EXPECTED_COLUMNS.items():
        if entity in _CQ7_SKIP:
            continue
        sdata = sheets.get(entity)
        if sdata is None:
            continue

        if entity in _CQ7_COMPOSITE_PKS:
            pk_cols: List[str] = _CQ7_COMPOSITE_PKS[entity]
            pk_label = " + ".join(pk_cols)

            def _fmt(tup):
                return "(" + ", ".join(str(p) for p in tup) + ")"

            tuple_to_rows: Dict[Tuple[str, ...], List[int]] = {}
            for r_idx, row in enumerate(sdata.rows, start=2):
                vals = [sdata.val(row, c) for c in pk_cols]
                if all(_is_empty(v) for v in vals):
                    continue
                key = tuple(str(v).strip() if v is not None else "" for v in vals)
                tuple_to_rows.setdefault(key, []).append(r_idx)

            duplicates = {k: lns for k, lns in tuple_to_rows.items() if len(lns) > 1}
            n_distinct = len(tuple_to_rows)
            if duplicates:
                for tup, lns in sorted(duplicates.items()):
                    rows.append({
                        "Entité":         entity,
                        "Colonne PK":     pk_label,
                        "Valeur":         _fmt(tup),
                        "Nb occurrences": len(lns),
                        "Lignes":         ", ".join(f"L{i}" for i in lns),
                        "Statut":         "KO - Bloquant",
                        "Notes":          "Tuple dupliqué — la PK composite doit être unique",
                    })
                    has_issues = True
            else:
                rows.append({
                    "Entité":         entity,
                    "Colonne PK":     pk_label,
                    "Valeur":         "",
                    "Nb occurrences": "",
                    "Lignes":         "",
                    "Statut":         "OK",
                    "Notes":          f"{n_distinct} tuple(s) distinct(s), aucun doublon",
                })
            continue

        # Single-column PK path — default.
        # expected_cols always starts with "Entity"; the PK is the next one.
        # (See `_derive_expected_columns`.)
        if len(expected_cols) < 2:
            continue
        pk_col = expected_cols[1]

        # Group row indices by PK value (string-normalised, case-sensitive
        # — codes are conventionally typed deliberately).
        value_to_rows: Dict[str, List[int]] = {}
        for r_idx, row in enumerate(sdata.rows, start=2):
            val = sdata.val(row, pk_col)
            if _is_empty(val):
                continue
            key = str(val).strip()
            value_to_rows.setdefault(key, []).append(r_idx)

        duplicates = {v: lns for v, lns in value_to_rows.items() if len(lns) > 1}
        n_distinct = len(value_to_rows)

        if duplicates:
            for val, lns in sorted(duplicates.items()):
                rows.append({
                    "Entité":         entity,
                    "Colonne PK":     pk_col,
                    "Valeur":         val,
                    "Nb occurrences": len(lns),
                    "Lignes":         ", ".join(f"L{i}" for i in lns),
                    "Statut":         "KO - Bloquant",
                    "Notes":          "Valeur dupliquée — la PK doit être unique",
                })
                has_issues = True
        else:
            rows.append({
                "Entité":         entity,
                "Colonne PK":     pk_col,
                "Valeur":         "",
                "Nb occurrences": "",
                "Lignes":         "",
                "Statut":         "OK",
                "Notes":          f"{n_distinct} valeur(s) distincte(s), aucun doublon",
            })

    verdict = "KO" if has_issues else "OK"
    return verdict, rows


# =============================================================================
# CHECK CQ8 — MAIL TEMPLATE PLACEHOLDERS (L9)
# =============================================================================

# `${variable}` placeholders in Mail_Templates.Objet / Contenu.
#
# SCOPE — deliberately limited to "the placeholder names something"
# (quality-director decision, 08/2026): an SFD is a specification, not source
# code, and the template engine validates the expression itself at generation
# time. The previous version required a bare identifier, which rejected every
# legitimate engine construct — default values (`${x!""}`), dotted access
# (`${customer.firstName}`), built-ins (`${amount?string("0.00")}`) — and in
# particular flagged `!""`, the very idiom that PREVENTS a generation failure
# on missing data. Expression syntax is therefore no longer judged here.
#
# Two cases remain reported, both unambiguous and independent of the engine's
# grammar: a placeholder with nothing inside, and a `${` never closed (there
# is then no placeholder at all, only malformed text).
_MAIL_PLACEHOLDER = re.compile(r"\$\{([^}]*)\}")


def check_cq8(sheets: Dict[str, Optional[SheetData]]) -> Tuple[str, List[dict]]:
    """CQ8 — Placeholders non vides dans Mail_Templates.

    Ne juge pas la syntaxe de l'expression (assumé : validée par le moteur
    de templates à la génération). Relève uniquement un placeholder vide
    et un `${` non fermé.
    """
    rows: List[dict] = []
    has_issues = False

    mt = sheets.get("Mail_Templates")
    if mt is None or not mt.rows:
        return "N/A", [{
            "Code WF TASK": "(Mail_Templates)", "Champ": "", "Statut": "N/A",
            "Notes": "Feuille 5.3 Mail_Templates absente ou vide.",
        }]

    for r_idx, row in enumerate(mt.rows, start=2):
        code = str(mt.val(row, "Code WF TASK") or "").strip() or f"L{r_idx}"
        for field in ("Objet", "Contenu"):
            val = mt.val(row, field)
            if not val:
                continue
            text = str(val)

            # Stray `${` without a closing `}` → KO.
            stray = text.count("${") - len(_MAIL_PLACEHOLDER.findall(text))
            if stray > 0:
                rows.append({
                    "Code WF TASK": code, "Champ": field,
                    "Statut": "KO - Majeur",
                    "Notes": f"{stray} placeholder(s) non fermé(s) (manque '}}').",
                })
                has_issues = True
                continue

            names = _MAIL_PLACEHOLDER.findall(text)
            empty = sum(1 for name in names if not name.strip())
            if empty:
                rows.append({
                    "Code WF TASK": code, "Champ": field,
                    "Statut": "KO - Majeur",
                    "Notes": f"{empty} placeholder(s) vide(s) « ${{}} » — "
                             f"indiquer la variable attendue.",
                })
                has_issues = True
            else:
                rows.append({
                    "Code WF TASK": code, "Champ": field, "Statut": "OK",
                    "Notes": (f"{len(names)} placeholder(s) non vide(s)"
                              if names else "Aucun placeholder"),
                })

    verdict = "KO" if has_issues else "OK"
    return verdict, rows


# =============================================================================
# EXCEL REPORT BUILDER
# =============================================================================

# Color palette
HDR_FILL   = "1F3864"
HDR_FONT   = "FFFFFF"
OK_FILL    = "C6EFCE"
OK_FONT    = "006100"
KO_FILL    = "FFC7CE"
KO_FONT    = "9C0006"
WARN_FILL  = "FFEB9C"
WARN_FONT  = "9C6500"
MAJ_FILL   = "FFE699"
MAJ_FONT   = "7F6000"
SKIP_FILL  = "EDEDED"
SKIP_FONT  = "666666"
NA_FILL    = "D9D9D9"
NA_FONT    = "595959"


def _fill(hex_color: str) -> PatternFill:
    return PatternFill("solid", fgColor=hex_color)


def _font(hex_color: str, bold: bool = False) -> Font:
    return Font(color=hex_color, bold=bold)


def _thin_border() -> Border:
    s = Side(style="thin", color="CCCCCC")
    return Border(left=s, right=s, top=s, bottom=s)


def _status_style(status: str) -> Tuple[str, str]:
    """Return (fill_hex, font_hex) for a status string."""
    s = status.upper()
    if "BLOQUANT" in s or ("KO" in s and "MAJEUR" not in s and "MINEUR" not in s):
        return KO_FILL, KO_FONT
    if "MAJEUR" in s:
        return MAJ_FILL, MAJ_FONT
    if "MINEUR" in s or "AVERTISSEMENT" in s:
        return WARN_FILL, WARN_FONT
    if s.startswith("OK"):
        return OK_FILL, OK_FONT
    if s in ("N/A", ""):
        return NA_FILL, NA_FONT
    return SKIP_FILL, SKIP_FONT


def _write_header(ws, row_num: int, values: List[str],
                  fill: str = HDR_FILL, font_color: str = HDR_FONT) -> None:
    for col, val in enumerate(values, start=1):
        cell = ws.cell(row=row_num, column=col, value=val)
        cell.fill = _fill(fill)
        cell.font = _font(font_color, bold=True)
        cell.border = _thin_border()
        cell.alignment = Alignment(wrap_text=True, vertical="center")


def _write_row(ws, row_num: int, values: List[Any],
               fill: str = "FFFFFF", font_color: str = "000000") -> None:
    for col, val in enumerate(values, start=1):
        cell = ws.cell(row=row_num, column=col, value=val)
        cell.fill = _fill(fill)
        cell.font = _font(font_color)
        cell.border = _thin_border()
        cell.alignment = Alignment(wrap_text=True, vertical="center")


def _set_col_widths(ws, widths: List[int]) -> None:
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = w


def _add_detail_sheet(wb: Workbook, sheet_name: str,
                      headers: List[str], data_rows: List[dict],
                      widths: List[int]) -> None:
    ws = wb.create_sheet(sheet_name)
    ws.freeze_panes = "A2"
    _write_header(ws, 1, headers)
    _set_col_widths(ws, widths)

    for r_idx, row in enumerate(data_rows, start=2):
        values = [row.get(h, "") for h in headers]
        status = str(row.get("Statut", ""))
        fill, font_c = _status_style(status)
        _write_row(ws, r_idx, values, fill, font_c)

    ws.row_dimensions[1].height = 20


def build_report(output_path: str, sfd_path: str,
                 results: Dict[str, Any], mode: str) -> None:
    """
    Build the Excel report workbook.

    results: dict of criterion_id → (verdict, detail_rows)
    mode: "full" | "dry" | "quality"
    """
    wb = Workbook()
    wb.remove(wb.active)  # remove default sheet

    # --- Résumé sheet ---
    ws_sum = wb.create_sheet("Résumé", 0)
    ws_sum.freeze_panes = "A3"

    # Title block
    ws_sum["A1"] = f"Rapport Conformité AML SFD — {Path(sfd_path).name}"
    ws_sum["A1"].font = Font(size=13, bold=True, color="FFFFFF")
    ws_sum["A1"].fill = _fill(HDR_FILL)
    ws_sum["A1"].alignment = Alignment(vertical="center")
    ws_sum["B1"] = f"Généré le {datetime.now().strftime('%Y-%m-%d %H:%M')}  |  Mode: {mode}"
    ws_sum["B1"].font = Font(size=10, italic=True, color="595959")
    ws_sum.merge_cells("A1:A1")
    ws_sum.row_dimensions[1].height = 22

    sum_headers = ["Critère", "Description", "Sévérité", "Statut", "Nb Anomalies", "Action corrective"]
    _write_header(ws_sum, 2, sum_headers)
    _set_col_widths(ws_sum, [10, 52, 12, 14, 14, 52])

    CRITERIA_META = {
        "C1": ("Présence des feuilles",            "Bloquant",
               "Ajouter les feuilles manquantes selon le template Config_Template_AML_V1.2"),
        "C2": ("Structure des colonnes",           "Bloquant/Mineur",
               "Corriger les noms de colonnes manquants ou mal orthographiés"),
        "C3": ("Champs obligatoires",              "Bloquant",
               "Renseigner les champs requis vides signalés dans la feuille détail"),
        "C4": ("Conformité LOV",                   "Bloquant",
               "Remplacer les valeurs invalides par des codes issus des listes LQT_xxx"),
        "C5": ("Références croisées",              "Bloquant",
               "Vérifier que les codes référencés existent dans les feuilles cibles"),
        "C6": ("Types et formats",                 "Majeur",
               "Corriger les valeurs de type incorrect (boolean, integer, date, durée)"),
        "C7": ("Fonctionnalités ↔ feuilles",       "Bloquant",
               "Aligner les drapeaux Projet (TRUE/FALSE) et le Mode avec les feuilles 5.x/6.x/7.x peuplées"),
        "CQ1": ("FicheProjet — métadonnées",       "Mineur",
                "Renseigner Client, Version (format x.y), Date de création"),
        "CQ2": ("Segmentation — qualité",          "Majeur",
                "Ajouter les règles de critère manquantes; vérifier cohérences entityType"),
        "CQ3": ("Indicateurs — complétude",        "Majeur",
                "Compléter libellé, description, fréquence, score; ajouter Période si Cumul=True"),
        "CQ4": ("Seuils — couverture",             "Majeur",
                "Définir seuils pour tous les indicateurs; assurer exactement 1 défaut par indicateur"),
        "CQ5": ("Workflow — intégrité",            "Majeur",
                "Assigner des rôles aux tâches HUMAINE; créer formulaires WF_FORMS; corriger parenthèses SpEL"),
        "CQ6": ("Habilitations",                   "Majeur",
                "Définir au moins 1 rôle dans 7.1 Roles; remplir la matrice 7.2 Sections_Access"),
        "CQ7": ("Unicité des PK",                  "Bloquant",
                "Corriger les codes dupliqués (Code / Code Etape / Code Rôle / ...) signalés dans la feuille détail"),
        "CQ8": ("Mail_Templates — placeholders",   "Majeur",
                "Renseigner la variable attendue dans les placeholders ${} vides de Objet/Contenu"),
    }

    r = 3
    for crit_id, (verdict, _) in results.items():
        meta = CRITERIA_META.get(crit_id, (crit_id, "—", "—"))
        desc, sev, action = meta
        ko_count = 0
        if isinstance(verdict, str) and verdict.upper() == "KO":
            detail_rows = results[crit_id][1]
            ko_count = sum(1 for d in detail_rows if "KO" in str(d.get("Statut", "")).upper())

        status_display = verdict if verdict in ("OK", "N/A") else f"KO ({ko_count} anomalie(s))"
        fill, font_c = _status_style(status_display)
        if verdict == "N/A":
            fill, font_c = NA_FILL, NA_FONT
        elif verdict == "OK":
            fill, font_c = OK_FILL, OK_FONT
        elif "Mineur" in str(verdict):
            fill, font_c = WARN_FILL, WARN_FONT
        else:
            fill, font_c = KO_FILL, KO_FONT

        values = [crit_id, desc, sev, status_display,
                  ko_count if verdict not in ("OK", "N/A") else "",
                  action if verdict not in ("OK", "N/A") else "—"]
        _write_row(ws_sum, r, values, fill, font_c)
        r += 1

    ws_sum.row_dimensions[2].height = 18

    # --- Detail sheets ---
    c1_verdict, c1_rows = results.get("C1", ("N/A", []))
    if c1_rows:
        _add_detail_sheet(wb, "C1 Feuilles",
                          ["Feuille", "Type", "Statut", "Notes"],
                          c1_rows, [30, 16, 20, 55])

    c2_verdict, c2_rows = results.get("C2", ("N/A", []))
    if c2_rows:
        _add_detail_sheet(wb, "C2 Colonnes",
                          ["Feuille", "Colonne attendue", "Statut", "Notes"],
                          c2_rows, [24, 30, 20, 55])

    c3_verdict, c3_rows = results.get("C3", ("N/A", []))
    if c3_rows:
        _add_detail_sheet(wb, "C3 Champs Requis",
                          ["Feuille", "Ligne", "Champ", "Statut", "Notes"],
                          c3_rows, [24, 8, 28, 18, 55])

    c4_verdict, c4_rows = results.get("C4", ("N/A", []))
    if c4_rows:
        _add_detail_sheet(wb, "C4 LOV",
                          ["Feuille", "Ligne", "Colonne", "Valeur trouvée",
                           "Valeurs acceptées", "Statut"],
                          c4_rows, [22, 8, 26, 22, 45, 18])

    c5_verdict, c5_rows = results.get("C5", ("N/A", []))
    if c5_rows:
        _add_detail_sheet(wb, "C5 Références",
                          ["Feuille source", "Ligne", "Champ", "Valeur",
                           "Feuille cible", "Statut", "Notes"],
                          c5_rows, [22, 8, 24, 22, 22, 18, 45])

    c6_verdict, c6_rows = results.get("C6", ("N/A", []))
    if c6_rows:
        _add_detail_sheet(wb, "C6 Types",
                          ["Feuille", "Ligne", "Colonne", "Valeur",
                           "Type attendu", "Statut", "Notes"],
                          c6_rows, [22, 8, 24, 22, 14, 18, 45])

    c7_verdict, c7_rows = results.get("C7", ("N/A", []))
    if c7_rows:
        _add_detail_sheet(wb, "C7 Fonctionnalités",
                          ["Origine", "Valeur Projet", "Feuille",
                           "État", "Statut", "Notes"],
                          c7_rows, [24, 14, 22, 26, 18, 55])

    cq1_verdict, cq1_rows = results.get("CQ1", ("N/A", []))
    if cq1_rows:
        _add_detail_sheet(wb, "CQ1 FicheProjet",
                          ["Champ", "Valeur", "Statut", "Notes"],
                          cq1_rows, [22, 30, 18, 55])

    cq2_verdict, cq2_rows = results.get("CQ2", ("N/A", []))
    if cq2_rows:
        _add_detail_sheet(wb, "CQ2 Segmentation",
                          ["Segment", "Entity Type", "Nb Règles", "Statut", "Notes"],
                          cq2_rows, [24, 14, 12, 20, 65])

    cq3_verdict, cq3_rows = results.get("CQ3", ("N/A", []))
    if cq3_rows:
        _add_detail_sheet(wb, "CQ3 Indicateurs",
                          ["Ligne", "Code", "Libellé", "Fréquence Contrôle",
                           "Score", "Cumul", "Période de Cumul", "Statut", "Notes"],
                          cq3_rows, [7, 12, 30, 18, 10, 10, 18, 18, 55])

    cq4_verdict, cq4_rows = results.get("CQ4", ("N/A", []))
    if cq4_rows:
        _add_detail_sheet(wb, "CQ4 Seuils",
                          ["Code Seuil", "Indicateur", "Nb lignes", "Nb Défaut", "Statut", "Notes"],
                          cq4_rows, [18, 14, 10, 10, 18, 60])

    cq5_verdict, cq5_rows = results.get("CQ5", ("N/A", []))
    if cq5_rows:
        _add_detail_sheet(wb, "CQ5 Workflow",
                          ["Élément", "Type Tâche", "Ordre", "Statut", "Notes"],
                          cq5_rows, [40, 14, 10, 18, 65])

    cq6_verdict, cq6_rows = results.get("CQ6", ("N/A", []))
    if cq6_rows:
        _add_detail_sheet(wb, "CQ6 Habilitations",
                          ["Entité", "Nb lignes", "Statut", "Notes"],
                          cq6_rows, [24, 12, 18, 65])

    cq7_verdict, cq7_rows = results.get("CQ7", ("N/A", []))
    if cq7_rows:
        _add_detail_sheet(wb, "CQ7 Unicité PK",
                          ["Entité", "Colonne PK", "Valeur", "Nb occurrences",
                           "Lignes", "Statut", "Notes"],
                          cq7_rows, [22, 18, 28, 14, 22, 18, 55])

    cq8_verdict, cq8_rows = results.get("CQ8", ("N/A", []))
    if cq8_rows:
        _add_detail_sheet(wb, "CQ8 Mail Placeholders",
                          ["Code WF TASK", "Champ", "Statut", "Notes"],
                          cq8_rows, [22, 14, 18, 65])

    wb.save(output_path)


# =============================================================================
# MAIN ORCHESTRATOR
# =============================================================================

# ── canonical entry: run(ctx) ──────────────────────────────────────────────
# `run(ctx)` is the entry point invoked by `core.runner` when the tool is
# dispatched via `qcheck run --project <name> --tool aml-spec-checker`.
# It returns the canonical verdict shape consumed by `core.result_store` and
# `core.reporter`. The standalone CLI in `main()` below builds an in-process
# ctx and calls run(ctx) too, so logic isn't duplicated.

_PHASE = "DEF"
_TOOL_ID = "aml-spec-checker"

_CHECK_PLAN_TEMPLATE: List[Tuple[str, Any, str, str]] = [
    ("C1",  None, "bloquant", "Présence des feuilles obligatoires"),
    ("C2",  None, "bloquant", "Structure des colonnes"),
    ("C3",  None, "bloquant", "Champs obligatoires renseignés"),
    ("C4",  None, "bloquant", "Valeurs conformes aux LOV"),
    ("C5",  None, "bloquant", "Cohérence des références croisées"),
    ("C6",  None, "majeur",   "Types de données et formats"),
    ("C7",  None, "bloquant", "Cohérence fonctionnalités ↔ feuilles"),
    ("CQ1", None, "mineur",   "FicheProjet : Client, Version, Date"),
    ("CQ2", None, "majeur",   "Segmentation : règle par segment"),
    ("CQ3", None, "majeur",   "Indicateurs : libellé, fréquence, score, période"),
    ("CQ4", None, "majeur",   "Seuils : couverture + 1 défaut par indicateur"),
    ("CQ5", None, "majeur",   "Workflow : étapes, rôles, formulaires"),
    ("CQ6", None, "majeur",   "Habilitations : rôles + matrice d'accès"),
    ("CQ7", None, "bloquant", "Unicité des clés primaires par entité"),
    ("CQ8", None, "majeur",   "Mail_Templates : syntaxe des placeholders"),
]


def _check_plan(mode: str) -> List[Tuple[str, Any, str, str]]:
    fns = {
        "C1":  check_c1,  "C2":  check_c2,  "C3":  check_c3,
        "C4":  check_c4,  "C5":  check_c5,  "C6":  check_c6,
        "C7":  check_c7,
        "CQ1": check_cq1, "CQ2": check_cq2, "CQ3": check_cq3,
        "CQ4": check_cq4, "CQ5": check_cq5, "CQ6": check_cq6,
        "CQ7": check_cq7, "CQ8": check_cq8,
    }
    out: List[Tuple[str, Any, str, str]] = []
    for cid, _, crit, label in _CHECK_PLAN_TEMPLATE:
        is_compliance = cid.startswith("C") and not cid.startswith("CQ")
        is_quality    = cid.startswith("CQ")
        if mode == "dry" and not is_compliance:
            continue
        if mode == "quality" and not is_quality:
            continue
        out.append((cid, fns[cid], crit, label))
    return out


def _resolve_output_path(raw, default_path) -> str:
    """Resolve a user-supplied ``--output`` into a concrete file path.

    Accepts a full file path OR a directory — users often pass just the
    destination folder:
      • empty / None                          → ``default_path`` (auto location)
      • an existing dir, a trailing ``/``/``\\``,
        or a value with no file extension      → ``<folder>/<default basename>``
      • a full file path                       → used verbatim
    The parent directory is always created.
    """
    from pathlib import Path
    default_path = Path(default_path)
    if not raw:
        target = default_path
    else:
        p = Path(str(raw)).expanduser()
        raw_str = str(raw)
        if p.is_dir() or raw_str.endswith(("/", "\\")) or p.suffix == "":
            target = p / default_path.name
        else:
            target = p
    target.parent.mkdir(parents=True, exist_ok=True)
    return str(target)


def run(ctx: Any) -> Dict[str, Any]:
    """Canonical entry called by core.runner.

    Reads from ctx.args:
      - sfd:       required path to the AML SFD .xlsx
      - output:    optional output Excel path (default: outputs_dir/Rapport_Conformite_AML_<stem>.xlsx)
      - mode:      "full" (default) | "dry" (C1–C6 only) | "quality" (CQ1–CQ6 only)
      - dry/quality: boolean shortcuts (legacy CLI flags) overriding `mode`.
    """
    args = getattr(ctx, "args", {}) or {}

    # SHEET_LOOKUP / EXPECTED_COLUMNS / REQUIRED_FIELDS / LOV_VALUES /
    # CROSS_REFS / TYPES_MAP / MULTI_VALUE_FIELDS are populated at import
    # time from the bundled V1.1 template — see SCHEMA DEFINITIONS above.

    # --- resolve sfd path -------------------------------------------------
    sfd_arg = args.get("sfd")
    if not sfd_arg and args.get("_positional"):
        sfd_arg = args["_positional"][0]
    if not sfd_arg:
        raise ValueError("aml-spec-checker requires --sfd <path>.xlsx")
    sfd_path = str(Path(sfd_arg).expanduser().resolve())
    if not Path(sfd_path).exists():
        raise FileNotFoundError(f"SFD file not found: {sfd_path}")

    # --- resolve mode -----------------------------------------------------
    if args.get("dry"):
        mode = "dry"
    elif args.get("quality"):
        mode = "quality"
    else:
        mode = (args.get("mode") or "full").lower()
    if mode not in ("full", "dry", "quality"):
        raise ValueError(f"Unknown mode '{mode}'; expected full|dry|quality")

    # --- resolve output path ---------------------------------------------
    # Prefer ctx.outputs_dir_for(tool_id) (canonical per-tool location).
    # Falls back to ctx.outputs_dir, then the SFD's parent dir.
    if hasattr(ctx, "outputs_dir_for"):
        outputs_dir = ctx.outputs_dir_for("aml-spec-checker")
    else:
        outputs_dir = getattr(ctx, "outputs_dir", None) or Path(sfd_path).parent
    stamp = datetime.now().strftime("%Y-%m-%d_%Hh%Mm%S")
    _default = Path(outputs_dir) / f"qcheck-report-aml-spec-checker-{stamp}.xlsx"
    # `--output` may be a full file path OR just a destination folder.
    output_path = _resolve_output_path(args.get("output"), _default)

    # --- header -----------------------------------------------------------
    print()
    print("AML Spec Checker")
    print(f"  SFD    : {Path(sfd_path).name}")
    print(f"  Output : {Path(output_path).name}")
    print(f"  Mode   : {mode.upper()}")
    print()

    print("Chargement du SFD …", end=" ", flush=True)
    extracted = args.get("sfd_data")
    if isinstance(extracted, dict) and extracted.get("entities"):
        sheets, _ = _build_sheets_from_extracted(extracted)
        source_label = "extractor YAML"
    else:
        sheets, _ = read_sfd(sfd_path)
        source_label = "xlsx direct"
    found_count = sum(1 for v in sheets.values() if v is not None)
    print(f"{found_count} feuille(s) chargée(s) ({source_label}).")
    print()

    # --- run the checks --------------------------------------------------
    plan = _check_plan(mode)
    checks_out: List[Dict[str, Any]] = []
    results_for_excel: Dict[str, Any] = {}
    counters = {"OK": 0, "KO": 0, "NA": 0}
    section_printed = {"compliance": False, "quality": False}

    for check_id, fn, criticality, label in plan:
        # Section headers as they're encountered
        if not section_printed["compliance"] and not check_id.startswith("CQ"):
            print("Contrôles de conformité template (C1–C6):")
            section_printed["compliance"] = True
        if not section_printed["quality"] and check_id.startswith("CQ"):
            if section_printed["compliance"]:
                print()
            print("Critères qualité DPS10-DEF-AML-F (CQ1–CQ6):")
            section_printed["quality"] = True

        try:
            verdict, detail = fn(sheets)
        except Exception as e:
            verdict = "KO"
            detail = [{"Notes": f"[ERREUR] {type(e).__name__}: {e}"}]
        results_for_excel[check_id] = (verdict, detail)

        if verdict == "OK":
            status, flag = "OK", "✓"
        elif verdict == "N/A":
            status, flag = "NA", "-"
        else:
            status, flag = "KO", "✘"
        counters[status] += 1

        ko_anomalies = sum(1 for d in detail if "KO" in str(d.get("Statut", "")).upper())
        anomaly_txt = f"  ({ko_anomalies} anomalie(s))" if ko_anomalies else ""
        print(f"  {flag} {check_id}: {verdict}{anomaly_txt}")

        if hasattr(ctx, "expected_for"):
            expected = ctx.expected_for(_TOOL_ID, check_id, default="OK")
        else:
            expected = "OK"

        ecart = ""
        if status == "KO":
            base = f"{ko_anomalies} anomalie(s)" if ko_anomalies else "Critère non conforme"
            ecart = f"{base} — voir feuille {check_id} du rapport Excel"

        checks_out.append({
            "id":          check_id,
            "status":      status,
            "label":       label,
            "expected":    expected,
            "actual":      verdict,
            "ecart":       ecart,
            "criticality": criticality,
        })

    # --- summary ---------------------------------------------------------
    has_ko = any(c["status"] == "KO" for c in checks_out)
    print()
    print(f"Verdict global : {'KO' if has_ko else 'OK'}")
    print(f"  OK={counters['OK']}  KO={counters['KO']}  NA={counters['NA']}")
    print()

    print("Génération du rapport Excel …", end=" ", flush=True)
    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    build_report(output_path, sfd_path, results_for_excel, mode)
    print("OK")
    print(f"Rapport enregistré : {output_path}")

    return {
        "tool":  _TOOL_ID,
        "phase": _PHASE,
        "checks": checks_out,
        "meta": {
            "sfd": sfd_path,
            "excel_report": output_path,
            "mode": mode,
        },
    }


# ── standalone CLI ─────────────────────────────────────────────────────────
# Preserves the original argument names for back-compat with the old
# `python tools/aml-spec-checker/scripts/aml_spec_checker.py` invocation.

class _StandaloneCtx:
    """Minimal ctx for standalone CLI runs (no project.yaml)."""
    def __init__(self, args: Dict[str, Any], outputs_dir: Path):
        self.args = args
        self.outputs_dir = outputs_dir

    @staticmethod
    def expected_for(tool_id: str, check_id: str, default: Any = None) -> Any:
        return default


def main() -> None:
    parser = argparse.ArgumentParser(description="AML SFD Config Conformity Checker")
    parser.add_argument("--sfd",    required=True,  help="Chemin du SFD AML Excel (.xlsx)")
    parser.add_argument("--output", required=False, help="Chemin du rapport Excel de sortie")
    g = parser.add_mutually_exclusive_group()
    g.add_argument("--dry",     action="store_true", help="Conformité template uniquement (C1–C6)")
    g.add_argument("--quality", action="store_true", help="Qualité DPS10-DEF-AML-F uniquement (CQ1–CQ6)")
    args = parser.parse_args()

    sfd_path = str(Path(args.sfd).resolve())
    if not Path(sfd_path).exists():
        print(f"ERREUR: Fichier SFD introuvable: {sfd_path}", file=sys.stderr)
        sys.exit(1)

    output_path = args.output
    if not output_path:
        sfd_stem = Path(sfd_path).stem
        output_path = str(Path(sfd_path).parent / f"Rapport_Conformite_AML_{sfd_stem}.xlsx")

    mode = "dry" if args.dry else "quality" if args.quality else "full"

    ctx = _StandaloneCtx(
        args={"sfd": sfd_path, "output": output_path, "mode": mode},
        outputs_dir=Path(output_path).parent,
    )
    result = run(ctx)
    rc = 0 if all(c["status"] in ("OK", "NA") for c in result["checks"]) else 1
    sys.exit(rc)


if __name__ == "__main__":
    main()
