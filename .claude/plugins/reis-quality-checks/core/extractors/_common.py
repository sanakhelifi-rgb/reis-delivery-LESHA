"""Shared helpers for extractor profiles.

Consolidates the fuzzy header / sheet discovery logic that currently lives in
three near-duplicates:
  - tools/kyc-risk-entity-config-checker/lib/source_sfd_xlsx.py
  - tools/kyc-lov-risk-checker/lib/sfd_crosscheck.py
  - tools/kyc-referentiels-lov-checker/lib/discover.py

The tools keep their own copies until they migrate (Phase C); this module is
the new home for the canonical implementation.
"""
from __future__ import annotations

import unicodedata
from typing import Any, Iterable


# ── value normalization ────────────────────────────────────────────────────

def norm(s: Any) -> str:
    """Trim a cell value to a string. None → ''."""
    return str(s).strip() if s is not None else ""


def clean(s: str) -> str:
    """Lowercase, strip accents, drop spaces / underscores / hyphens.
    Used as a normalized key for fuzzy header / sheet-name matching."""
    s = unicodedata.normalize("NFD", str(s))
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")  # drop combining marks
    return s.lower().replace(" ", "").replace("_", "").replace("-", "").replace(".", "")


def to_bool(v: Any) -> bool | None:
    """Coerce a cell value to bool. Returns None if unparseable."""
    if isinstance(v, bool):
        return v
    if v is None or v == "":
        return None
    s = str(v).strip().lower()
    if s in ("true", "1", "yes", "oui", "o", "vrai", "x"):
        return True
    if s in ("false", "0", "no", "non", "n", "faux"):
        return False
    return None


def to_num(v: Any) -> int | float | None:
    """Coerce a cell value to int (preferred) or float. Returns None if unparseable."""
    if v is None or v == "":
        return None
    if isinstance(v, bool):  # bool is an int — exclude
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return int(f) if f.is_integer() else f


# ── fuzzy column / sheet matching ──────────────────────────────────────────

def fuzzy_match(target: str, candidates: Iterable[Any]) -> int | None:
    """Return the index in `candidates` of the first item whose normalized form
    matches `target` (also normalized). Allows a single-character difference
    for candidates of the same length (≥ 4 chars) — handles accents/typos."""
    t = clean(target)
    cands = list(candidates)
    for i, c in enumerate(cands):
        cn = clean(norm(c))
        if cn == t:
            return i
    for i, c in enumerate(cands):
        cn = clean(norm(c))
        if len(cn) == len(t) and len(t) >= 4 and sum(a != b for a, b in zip(cn, t)) <= 1:
            return i
    return None


def find_col(header: list, variants: list[str]) -> int | None:
    """Find a column in `header` matching any of `variants` (fuzzy)."""
    for v in variants:
        idx = fuzzy_match(v, header)
        if idx is not None:
            return idx
    return None


def find_header_row(
    rows: list[tuple],
    required_variants_list: list[list[str]],
    max_scan: int = 30,
) -> tuple[int, list[str]] | None:
    """Scan up to `max_scan` rows; return (row_index, header_values) for the
    first row that has a column matching each of the variant lists. None if no
    such row exists."""
    for i, row in enumerate(rows[:max_scan]):
        header = [norm(c) for c in row]
        if all(find_col(header, variants) is not None for variants in required_variants_list):
            return i, header
    return None


def find_sheet_matching(wb, required_variants_list: list[list[str]]):
    """Return (sheet, header_row_idx, header) for the first worksheet of `wb`
    that contains a header row satisfying all required_variants_list."""
    for sh in wb.worksheets:
        rows = list(sh.iter_rows(values_only=True, max_row=30))
        found = find_header_row(rows, required_variants_list)
        if found:
            return sh, found[0], found[1]
    return None


def find_sheet_by_name(wb, name_substrings: list[str]):
    """Return the first worksheet whose normalized title contains any of the
    substrings (also normalized). Used by AML SFD profile (sheet-name-based
    lookup). Returns None if no match."""
    for sh in wb.worksheets:
        title_n = clean(sh.title)
        for sub in name_substrings:
            if clean(sub) in title_n:
                return sh
    return None


# ── row → dict projection ──────────────────────────────────────────────────

def row_to_dict(row: tuple, header: dict[str, int]) -> dict[str, Any]:
    """Project a tuple row through a header map (column-name → column-index)
    into a dict keyed by column name. Cells past the row length become None."""
    out: dict[str, Any] = {}
    for col_name, idx in header.items():
        if idx < len(row):
            v = row[idx]
            out[col_name] = v if v is not None else None
        else:
            out[col_name] = None
    return out


def is_blank_row(row: tuple) -> bool:
    """True if every cell in the row is None or empty-string."""
    return not any((v is not None and v != "") for v in row)


def is_separator_row(row: tuple) -> bool:
    """True if the row has at most one non-None cell — typical pattern for
    section dividers in SFD sheets."""
    return sum(1 for v in row if v is not None) <= 1
