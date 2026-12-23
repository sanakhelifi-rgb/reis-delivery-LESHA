# -*- coding: utf-8 -*-
"""
source_sfd_xlsx.py — Parse SFD KYC xlsx + optional Annex LOV-Risk
==================================================================
Extracts from the SFD (format Config_Template_KYC_V1.1) :
  - `risk_levels`             : list[{code, label, value, min, max}]
  - `expected_entities`       : list[{api_key, label, ponderation, entity_type,
                                      obligatoire, ref_valeurs}]
  - `expected_values[api_key]`: list[{code, label, risque_code}]   (from annex)

All sheet/column discovery is **dynamic** — no hard-coded sheet names — using
fuzzy header matching (similar logic to kyc-lov-risk-checker).
"""

from pathlib import Path
from openpyxl import load_workbook


# ── Header variants (fuzzy matched) ────────────────────────────────────────────
ENTITE_VARIANTS     = ["Entité de Risque", "Entite de Risque", "Entité",
                       "Entite", "Risk Entity", "Libellé", "Libelle"]
API_KEY_VARIANTS    = ["API Key", "APIKey", "Clé API", "Cle API", "api_key"]
PONDERATION_VAR     = ["Pondération", "Ponderation", "Weight", "Poids", "Coef",
                       "Coefficient"]
ENTITY_TYPE_VAR     = ["Entity Type", "Type d'entité", "Type entité", "Type"]
OBLIGATOIRE_VAR     = ["Obligatoire", "Required", "Mandatory"]
REF_VALEURS_VAR     = ["Référence Valeurs", "Reference Valeurs", "Référence valeurs",
                       "Reference valeurs", "ReferenceValeurs", "Référence",
                       "Reference", "Sheet"]

CODE_VAR            = ["Code", "code", "Value", "Valeur"]
LIBELLE_VAR         = ["Libellé", "Libelle", "Label", "Description", "Name"]
RISQUE_VAR          = ["Risque", "Risk", "Niveau", "Niveau de risque", "Level"]

# Niveaux Risque
NIV_CODE_VAR        = ["Code", "code", "Niveau"]
NIV_LIBELLE_VAR     = ["Libellé", "Libelle", "Label", "Nom"]
NIV_VALEUR_VAR      = ["Valeur", "Value", "Poids", "valeur"]
NIV_MIN_VAR         = ["valeurMin", "Min_value", "Min", "Minimum"]
NIV_MAX_VAR         = ["valeurMax", "Max_value", "Max", "Maximum"]


# ── Fuzzy helpers ──────────────────────────────────────────────────────────────
def norm(s) -> str:
    return str(s).strip() if s is not None else ""


def _clean(s: str) -> str:
    return s.lower().replace(" ", "").replace("_", "").replace("-", "")


def fuzzy_match(target: str, candidates: list) -> int | None:
    t = _clean(target)
    for i, c in enumerate(candidates):
        cn = _clean(norm(c))
        if cn == t:
            return i
        if len(cn) == len(t) and len(t) >= 4 and sum(a != b for a, b in zip(cn, t)) <= 1:
            return i
    return None


def find_col(header: list, variants: list) -> int | None:
    for v in variants:
        idx = fuzzy_match(v, header)
        if idx is not None:
            return idx
    return None


def find_header_row(rows: list, required_variants_list: list[list]) -> tuple[int, list] | None:
    """
    Scan rows and find the first row that contains a column matching each
    variant list. Returns (row_index, header_values) or None.
    """
    for i, row in enumerate(rows):
        header = [norm(c) for c in row]
        if all(find_col(header, variants) is not None for variants in required_variants_list):
            return i, header
    return None


# ── Sheet discovery ────────────────────────────────────────────────────────────
def _find_sheet_matching(wb, required_variants_list: list[list]) -> tuple | None:
    """Return (sheet, header_row_idx, header) for the first sheet that contains
    a header row satisfying all required_variants_list."""
    for sh in wb.worksheets:
        rows = list(sh.iter_rows(values_only=True, max_row=30))
        found = find_header_row(rows, required_variants_list)
        if found:
            return (sh, found[0], found[1])
    return None


def _extract_entite_risque_sheet(wb) -> list[dict]:
    """Parse the EntiteRisque sheet — identified by presence of
    'Référence Valeurs' + 'API Key' columns."""
    found = _find_sheet_matching(wb, [REF_VALEURS_VAR, API_KEY_VARIANTS])
    if not found:
        return []
    sh, header_idx, header = found

    col_entite = find_col(header, ENTITE_VARIANTS)
    col_api    = find_col(header, API_KEY_VARIANTS)
    col_pond   = find_col(header, PONDERATION_VAR)
    col_type   = find_col(header, ENTITY_TYPE_VAR)
    col_obl    = find_col(header, OBLIGATOIRE_VAR)
    col_ref    = find_col(header, REF_VALEURS_VAR)

    rows = list(sh.iter_rows(values_only=True, min_row=header_idx + 2))
    entities = []
    for row in rows:
        if not any(c for c in row):
            continue
        api_key = norm(row[col_api]) if col_api is not None and col_api < len(row) else ""
        if not api_key:
            continue
        label = norm(row[col_entite]) if col_entite is not None and col_entite < len(row) else ""
        pond_raw = row[col_pond] if col_pond is not None and col_pond < len(row) else None
        try:
            ponderation = float(pond_raw) if pond_raw not in (None, "") else None
        except (TypeError, ValueError):
            ponderation = None
        entity_type = norm(row[col_type]) if col_type is not None and col_type < len(row) else ""
        oblig_raw   = row[col_obl] if col_obl is not None and col_obl < len(row) else None
        obligatoire = None
        if isinstance(oblig_raw, bool):
            obligatoire = oblig_raw
        elif oblig_raw is not None:
            s = str(oblig_raw).strip().lower()
            obligatoire = s in ("true", "1", "yes", "oui", "o")
        ref_valeurs = norm(row[col_ref]) if col_ref is not None and col_ref < len(row) else ""

        entities.append({
            "api_key":      api_key,
            "label":        label,
            "ponderation":  ponderation,
            "entity_type":  entity_type,
            "obligatoire":  obligatoire,
            "ref_valeurs":  ref_valeurs,
        })
    return entities


def _extract_niveau_risque_sheet(wb) -> list[dict]:
    """Parse the NiveauRisque sheet — identified by Code + Libellé + valeurMin/Max
    OR by sheet name containing 'niveau' + 'risque'."""
    # Try via headers first
    found = _find_sheet_matching(wb, [NIV_MIN_VAR, NIV_MAX_VAR])
    if not found:
        # Fallback: sheet name heuristic
        for sh in wb.worksheets:
            name = sh.title.lower()
            if ("niveau" in name or "niv" in name) and ("risque" in name or "risk" in name):
                rows = list(sh.iter_rows(values_only=True, max_row=30))
                # use first non-empty row as header
                for i, row in enumerate(rows):
                    if any(row):
                        found = (sh, i, [norm(c) for c in row])
                        break
                break
    if not found:
        return []
    sh, header_idx, header = found

    col_code    = find_col(header, NIV_CODE_VAR)
    col_libelle = find_col(header, NIV_LIBELLE_VAR)
    col_valeur  = find_col(header, NIV_VALEUR_VAR)
    col_min     = find_col(header, NIV_MIN_VAR)
    col_max     = find_col(header, NIV_MAX_VAR)

    rows = list(sh.iter_rows(values_only=True, min_row=header_idx + 2))
    levels = []
    for row in rows:
        if not any(c for c in row):
            continue
        code = norm(row[col_code]) if col_code is not None and col_code < len(row) else ""
        if not code or code.lower() in ("niveaurisque", "code"):
            continue
        def num(c):
            if c is None or c == "":
                return None
            try:
                f = float(c)
                return int(f) if f.is_integer() else f
            except (TypeError, ValueError):
                return None
        levels.append({
            "code":   code,
            "label":  norm(row[col_libelle]) if col_libelle is not None and col_libelle < len(row) else "",
            "value":  num(row[col_valeur]) if col_valeur is not None and col_valeur < len(row) else None,
            "min":    num(row[col_min])    if col_min    is not None and col_min    < len(row) else None,
            "max":    num(row[col_max])    if col_max    is not None and col_max    < len(row) else None,
        })
    return levels


# ── Annex sheet resolution (hybrid pipeline) ──────────────────────────────────
# Patterns de préfixes fréquents (ANNEXE N, Liste des, Tableau N, List of, …).
# Stripping itératif : on réapplique jusqu'à convergence pour gérer « ANNEXE 1 - Liste des X ».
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
import re as _re
_PREFIX_RE = [_re.compile(p, _re.IGNORECASE) for p in _PREFIX_PATTERNS]


def _strip_prefixes(s: str) -> str:
    if not s:
        return ""
    prev = None
    cur  = s
    while prev != cur:
        prev = cur
        for rx in _PREFIX_RE:
            cur = rx.sub("", cur, count=1)
    return cur.strip()


_STOPWORDS = {"de", "d", "la", "le", "les", "du", "des", "en", "a", "l",
              "et", "par", "pour", "au", "aux", "sur", "the", "of"}


def _tokens_fr(s: str) -> set:
    """Tokenize + strip accents + remove short stopwords.
    NB: utiliser `norm` + split via regex sur non-alphanum — `_clean` supprimerait
    les espaces et produirait un seul blob."""
    if not s:
        return set()
    # Strip accents, lowercase, then split on any non-alphanum char
    flat = _re.sub(r"[^a-zA-Z0-9]+", " ",
                   _re.sub(r"[\u2018\u2019\u201B\u2032\u02BC]", "'",
                           _strip_accents_str(str(s)).lower())).strip()
    return {t for t in flat.split() if len(t) >= 2 and t not in _STOPWORDS}


def _strip_accents_str(s: str) -> str:
    import unicodedata
    return "".join(c for c in unicodedata.normalize("NFKD", s)
                   if not unicodedata.combining(c))


def _jaccard(a: set, b: set) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def _find_sommaire_sheet(wb):
    """Locate TOC/Sommaire sheet by name heuristic."""
    keys = ("sommaire", "table des matières", "toc", "contents", "index", "overview")
    for s in wb.worksheets:
        t = s.title.lower().strip()
        if any(k in t for k in keys):
            return s
    return None


def _split_parenthetical(s: str) -> list:
    """Extract alias candidates from a label with optional parentheses.
    Ex: 'Pays (Nationalité & Pays de résidence)' →
        ['Pays (Nationalité & Pays de résidence)', 'Pays', 'Nationalité & Pays de résidence',
         'Nationalité', 'Pays de résidence']
    """
    out = [s.strip()]
    m = _re.match(r"^([^(]+)\(([^)]*)\)\s*$", s.strip())
    if m:
        main, inside = m.group(1).strip(), m.group(2).strip()
        if main:   out.append(main)
        if inside: out.append(inside)
        # Split parenthetical on common separators (&, /, comma, "et")
        for part in _re.split(r"\s*(?:&|/|,|\bet\b)\s*", inside):
            part = part.strip()
            if part and part not in out:
                out.append(part)
    return out


def _build_sheet_aliases(wb) -> dict:
    """Return {sheet_name: [aliases...]} extracted from the SOMMAIRE/TOC.

    Stratégie :
      1. Détecter la colonne "Type" (si présente) pour filtrer les Risk Entity.
         → contrôle de qualité : on évite de polluer les feuilles LOV.
      2. Pour chaque ligne pertinente :
         - Extraire le label + les alias entre parenthèses.
         - Fuzzy-matcher avec la meilleure feuille (Jaccard tokens).
         - Attacher tous les alias à cette feuille.
      3. Fallback : parcours générique des cellules texte si la structure
         Type n'est pas détectable.
    """
    sheet_names = [s.title.strip() for s in wb.worksheets]
    aliases: dict[str, list] = {name: [] for name in sheet_names}

    toc = _find_sommaire_sheet(wb)
    if toc is None:
        return aliases

    # Try to detect column indices from header (Label / Type / …)
    rows = list(toc.iter_rows(values_only=True))
    label_col, type_col = None, None
    for row in rows[:15]:
        for j, cell in enumerate(row):
            if not isinstance(cell, str):
                continue
            ct = cell.strip().lower()
            if ct == "type" or ct.startswith("type "):
                type_col = j
            elif ct in ("libellé", "libelle", "label", "nom", "feuille", "sheet"):
                label_col = j
        if type_col is not None:
            break

    # Heuristic: if type_col found but no explicit label_col, pick the first
    # column before type_col that contains mostly strings.
    if type_col is not None and label_col is None:
        for j in range(type_col):
            if any(isinstance(r[j], str) and len(r[j].strip()) > 2
                   for r in rows if j < len(r)):
                label_col = j
                break

    def _is_risk_entity(type_val) -> bool:
        if not isinstance(type_val, str):
            return False
        t = _tokens_fr(type_val)
        return ("risk" in t and ("entity" in t or "entitity" in t)) \
            or ("risque" in t and ("entite" in t or "entity" in t))

    def _attach(label: str):
        """Find best fuzzy-matching sheet and attach all alias variants."""
        for candidate in _split_parenthetical(label):
            cand_toks = _tokens_fr(candidate)
            if not cand_toks:
                continue
            best, best_score = None, 0.0
            for name in sheet_names:
                s = _jaccard(cand_toks, _tokens_fr(name))
                if s > best_score:
                    best_score, best = s, name
            if best and best_score >= 0.3:
                if candidate not in aliases[best] and candidate != best:
                    aliases[best].append(candidate)

    if label_col is not None and type_col is not None:
        # Structured SOMMAIRE : only Risk Entity rows (avoid polluting with LOV).
        for row in rows:
            if label_col >= len(row) or type_col >= len(row):
                continue
            label = row[label_col]
            if not isinstance(label, str) or len(label.strip()) < 3:
                continue
            if _is_risk_entity(row[type_col]):
                _attach(label.strip())
    else:
        # Unstructured fallback : scan all text cells.
        for row in rows:
            for cell in row:
                if isinstance(cell, str):
                    t = cell.strip()
                    low = t.lower()
                    if len(t) >= 3 and not low.startswith(
                            ("sommaire", "source", "type", "état", "etat",
                             "contenu", "fiches kyc", "référentiels",
                             "referentiels", "calcul", "workflow")):
                        _attach(t)
    return aliases


def resolve_annex_sheet(ref: str, sheets: dict, aliases: dict,
                        min_fuzzy: float = 0.4):
    """Resolve a SFD Référence Valeurs string to an annex worksheet.

    Pipeline :
      1. Exact / case-insensitive match sur le titre de feuille.
      2. Strip préfixes sur ref, retry direct.
      3. Fuzzy Jaccard (tokens) contre les titres de feuilles.
      4. Fuzzy Jaccard contre les alias auto-détectés du SOMMAIRE.

    Returns (sheet_object, strategy, score) or (None, "NONE", 0.0).
    """
    if not ref:
        return None, "NONE", 0.0
    ref_lc = ref.strip().lower()

    # 1) direct
    if ref in sheets:
        return sheets[ref], "EXACT", 1.0
    lower_map = {k.lower(): v for k, v in sheets.items()}
    if ref_lc in lower_map:
        return lower_map[ref_lc], "CASE_INSENSITIVE", 1.0

    # 2) strip prefixes
    stripped = _strip_prefixes(ref)
    if stripped and stripped != ref:
        if stripped in sheets:
            return sheets[stripped], "PREFIX_STRIPPED", 0.95
        if stripped.lower() in lower_map:
            return lower_map[stripped.lower()], "PREFIX_STRIPPED_CI", 0.95

    # 3) fuzzy on sheet titles
    ref_toks = _tokens_fr(stripped or ref)
    best, best_score = None, 0.0
    for name, sh in sheets.items():
        s = _jaccard(ref_toks, _tokens_fr(name))
        if s > best_score:
            best_score, best = s, name
    if best and best_score >= min_fuzzy:
        # Try improvement via SOMMAIRE alias (may beat sheet-name score)
        for name, alts in aliases.items():
            for alt in alts:
                s = _jaccard(ref_toks, _tokens_fr(alt))
                if s > best_score:
                    best_score, best = s, name
        strategy = "FUZZY_SHEET" if best not in aliases \
                   or not any(_jaccard(ref_toks, _tokens_fr(a)) > best_score - 0.01
                              for a in aliases.get(best, [])) \
                   else "FUZZY_SOMMAIRE"
        return sheets[best], strategy, round(best_score, 2)

    # 4) fuzzy via SOMMAIRE only
    for name, alts in aliases.items():
        for alt in alts:
            s = _jaccard(ref_toks, _tokens_fr(alt))
            if s > best_score:
                best_score, best = s, name
    if best and best_score >= min_fuzzy:
        return sheets[best], "FUZZY_SOMMAIRE", round(best_score, 2)

    return None, "NONE", 0.0


# ── Annex parsing ──────────────────────────────────────────────────────────────
def _extract_annex_values(annex_path: Path, ref_valeurs_by_entity: dict) -> dict:
    """For each entity, read the annex sheet pointed by ref_valeurs column
    and return {api_key: [{code, label, risque_code}, ...]}.

    Utilise `resolve_annex_sheet()` (pipeline hybride direct → strip → fuzzy → SOMMAIRE)
    pour s'adapter aux conventions de nommage spécifiques à chaque projet.
    """
    out: dict[str, list] = {}
    if not annex_path or not annex_path.exists():
        return out
    wb = load_workbook(annex_path, data_only=True)
    sheets_map = {s.title.strip(): s for s in wb.worksheets}
    aliases    = _build_sheet_aliases(wb)

    for api_key, ref in ref_valeurs_by_entity.items():
        sheet, strategy, score = resolve_annex_sheet(ref, sheets_map, aliases)
        if sheet is None:
            out[api_key] = None  # unresolved
            continue
        rows = list(sheet.iter_rows(values_only=True, max_row=sheet.max_row))
        # find header row
        header_pos = None
        for i, row in enumerate(rows[:20]):
            header = [norm(c) for c in row]
            if find_col(header, CODE_VAR) is not None and find_col(header, LIBELLE_VAR) is not None:
                header_pos = (i, header)
                break
        if not header_pos:
            out[api_key] = None
            continue
        h_idx, header = header_pos
        col_code    = find_col(header, CODE_VAR)
        col_libelle = find_col(header, LIBELLE_VAR)
        col_risque  = find_col(header, RISQUE_VAR)

        values = []
        for row in rows[h_idx + 1:]:
            if not any(c for c in row):
                continue
            code = norm(row[col_code]) if col_code is not None and col_code < len(row) else ""
            if not code:
                continue
            values.append({
                "code":         code,
                "label":        norm(row[col_libelle]) if col_libelle is not None and col_libelle < len(row) else "",
                "risque_code":  norm(row[col_risque])  if col_risque  is not None and col_risque  < len(row) else "",
            })
        out[api_key] = values
    return out


# ── Main entry point ───────────────────────────────────────────────────────────
def parse(sfd_xlsx: str, annex_xlsx: str | None = None) -> dict:
    """Main API. Returns
    {
      'risk_levels':        [...],
      'expected_entities':  [...],
      'expected_values':    {api_key: [...] | None},
      'meta':               {'has_annex': bool, 'sfd_file': ..., 'annex_file': ...}
    }
    """
    sfd_path = Path(sfd_xlsx)
    wb = load_workbook(sfd_path, data_only=True)

    expected_entities = _extract_entite_risque_sheet(wb)
    risk_levels       = _extract_niveau_risque_sheet(wb)

    annex_path = Path(annex_xlsx) if annex_xlsx else None
    ref_map = {e["api_key"]: e["ref_valeurs"] for e in expected_entities}
    expected_values = _extract_annex_values(annex_path, ref_map) if annex_path else {}

    return {
        "risk_levels":       risk_levels,
        "expected_entities": expected_entities,
        "expected_values":   expected_values,
        "meta": {
            "has_annex":  annex_path is not None and annex_path.exists(),
            "sfd_file":   str(sfd_path),
            "annex_file": str(annex_path) if annex_path else None,
        },
    }
