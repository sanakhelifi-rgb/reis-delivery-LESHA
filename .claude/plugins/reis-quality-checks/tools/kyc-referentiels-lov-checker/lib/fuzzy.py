# -*- coding: utf-8 -*-
"""
fuzzy.py — Normalization, tokenization, sheet resolution helpers.

Shares algorithms with kyc-risk-entity-config-checker to keep behaviour
consistent across plugins.
"""

import re
import unicodedata


# ── Basic string normalization ────────────────────────────────────────────────

def strip_accents(s: str) -> str:
    if s is None:
        return ""
    return "".join(c for c in unicodedata.normalize("NFKD", str(s))
                   if not unicodedata.combining(c))


def norm_code(s) -> str:
    """Lowercase, strip accents, collapse whitespace. For exact code matching."""
    if s is None:
        return ""
    t = strip_accents(str(s)).lower().strip()
    t = re.sub(r"\s+", " ", t)
    return t


def norm_label(s) -> str:
    """Same as norm_code for now — labels compared after the same normalization."""
    return norm_code(s)


# ── Prefix stripping (ANNEXE, Liste des, Tableau …) ───────────────────────────

_PREFIX_PATTERNS = [
    r"^\s*annexes?\s*\d*\s*[:\-–_/.]?\s*",
    r"^\s*annex\s*\d*\s*[:\-–_/.]?\s*",
    r"^\s*tableau\s*\d*\s*[:\-–_/.]?\s*",
    r"^\s*table\s*\d*\s*[:\-–_/.]?\s*",
    r"^\s*listes?\s+des?\s+",
    r"^\s*list\s+of\s+",
    r"^\s*liste\s+",
    r"^\s*feuille\s*\d*\s*[:\-–_/.]?\s*",
    r"^\s*sheet\s*\d*\s*[:\-–_/.]?\s*",
]
_PREFIX_RE = [re.compile(p, re.IGNORECASE) for p in _PREFIX_PATTERNS]


def strip_prefixes(s: str) -> str:
    if not s:
        return ""
    prev, cur = None, s
    while prev != cur:
        prev = cur
        for rx in _PREFIX_RE:
            cur = rx.sub("", cur, count=1)
    return cur.strip()


# ── Tokenization (FR stopwords + accent stripping) ────────────────────────────

_STOPWORDS = {"de", "d", "la", "le", "les", "du", "des", "en", "a", "l",
              "et", "par", "pour", "au", "aux", "sur", "the", "of"}


def tokens_fr(s) -> set:
    if not s:
        return set()
    s2 = re.sub(r"[\u2018\u2019\u201B\u2032\u02BC]", "'", strip_accents(str(s)).lower())
    flat = re.sub(r"[^a-zA-Z0-9]+", " ", s2).strip()
    return {t for t in flat.split() if len(t) >= 2 and t not in _STOPWORDS}


def jaccard(a: set, b: set) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


# ── Sheet resolution (hybrid pipeline, same as risk_entity checker) ───────────

def _split_parenthetical(s: str) -> list:
    out = [s.strip()]
    m = re.match(r"^([^(]+)\(([^)]*)\)\s*$", s.strip())
    if m:
        main, inside = m.group(1).strip(), m.group(2).strip()
        if main:
            out.append(main)
        if inside:
            out.append(inside)
        for part in re.split(r"\s*(?:&|/|,|\bet\b)\s*", inside):
            part = part.strip()
            if part and part not in out:
                out.append(part)
    return out


def find_sommaire_sheet(wb):
    keys = ("sommaire", "table des matières", "toc", "contents", "index", "overview")
    for s in wb.worksheets:
        t = s.title.lower().strip()
        if any(k in t for k in keys):
            return s
    return None


def build_sheet_aliases(wb) -> dict:
    """Return {sheet_name: [alias strings]} from the SOMMAIRE.

    Unlike risk_entity checker, we don't filter by Type here — callers that
    need per-type filtering do it upstream. This returns a full alias map.
    """
    sheet_names = [s.title.strip() for s in wb.worksheets]
    aliases: dict = {name: [] for name in sheet_names}

    toc = find_sommaire_sheet(wb)
    if toc is None:
        return aliases

    rows = list(toc.iter_rows(values_only=True))

    def _attach(label: str):
        for candidate in _split_parenthetical(label):
            cand_toks = tokens_fr(candidate)
            if not cand_toks:
                continue
            best, best_score = None, 0.0
            for name in sheet_names:
                s = jaccard(cand_toks, tokens_fr(name))
                if s > best_score:
                    best_score, best = s, name
            if best and best_score >= 0.3 and candidate != best \
                    and candidate not in aliases[best]:
                aliases[best].append(candidate)

    for row in rows:
        for cell in row:
            if isinstance(cell, str):
                t = cell.strip()
                if len(t) >= 3:
                    _attach(t)
    return aliases


def resolve_sheet(ref: str, sheets: dict, aliases: dict,
                  min_fuzzy: float = 0.4):
    """Resolve a user-facing reference string to one of `sheets.keys()`.

    Returns (sheet_name, strategy, score) or (None, "NONE", 0.0).

    Strategies:
      EXACT              — ref matches a sheet title verbatim
      CASE_INSENSITIVE   — matches ignoring case
      PREFIX_STRIPPED    — matches after removing ANNEXE/Liste des/etc.
      FUZZY_SHEET        — Jaccard tokens match on sheet title
      FUZZY_SOMMAIRE     — Jaccard match via SOMMAIRE-derived alias
    """
    if not ref:
        return None, "NONE", 0.0
    ref_lc = ref.strip().lower()

    if ref in sheets:
        return ref, "EXACT", 1.0
    lower_map = {k.lower(): k for k in sheets}
    if ref_lc in lower_map:
        return lower_map[ref_lc], "CASE_INSENSITIVE", 1.0

    stripped = strip_prefixes(ref)
    if stripped and stripped != ref:
        if stripped in sheets:
            return stripped, "PREFIX_STRIPPED", 0.95
        if stripped.lower() in lower_map:
            return lower_map[stripped.lower()], "PREFIX_STRIPPED_CI", 0.95

    ref_toks = tokens_fr(stripped or ref)
    best, best_score, best_via = None, 0.0, "FUZZY_SHEET"
    for name in sheets:
        s = jaccard(ref_toks, tokens_fr(name))
        if s > best_score:
            best_score, best, best_via = s, name, "FUZZY_SHEET"
    for name, alts in aliases.items():
        for alt in alts:
            s = jaccard(ref_toks, tokens_fr(alt))
            if s > best_score:
                best_score, best, best_via = s, name, "FUZZY_SOMMAIRE"
    if best and best_score >= min_fuzzy:
        return best, best_via, round(best_score, 2)

    return None, "NONE", 0.0
