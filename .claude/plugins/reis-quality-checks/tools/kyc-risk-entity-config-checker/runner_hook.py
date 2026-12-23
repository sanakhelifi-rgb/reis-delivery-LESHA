# -*- coding: utf-8 -*-
"""
risk_entity_config_checker.py — Orchestrator
=============================================
Compares Reis KYC risk-entity configuration (risk_entity / risk_value tables)
against the SFD KYC specification. Produces an Excel conformity report.

See SKILL.md for CLI usage.
"""

import argparse
import json
import re
import sys
import unicodedata
from datetime import datetime
from pathlib import Path

THIS = Path(__file__).resolve().parent
sys.path.insert(0, str(THIS))
sys.path.insert(0, str(THIS / "lib"))

import source_csv
import source_sfd_xlsx
import source_sfd_pdf
import report_writer


# ── Criticality ────────────────────────────────────────────────────────────────
# Option 3 — split des critères valeur-level (C5a/b/c/d + C6) pour des findings
# actionnables à unit près. C5/C7 anciens restent en alias pour compat éventuelle.
CRIT = {
    "C1":  "Bloquant",
    "C2":  "Bloquant",
    "C3":  "Majeur",
    "C4":  "Bloquant",
    "C5a": "Majeur",   # valeur réellement absente en DB
    "C5b": "Mineur",   # valeur DB non prévue par le SFD
    "C5c": "Bloquant", # code divergent (même label, code différent) — casse l'interop clé DB/SFD
    "C5d": "Mineur",   # libellé divergent (même code, label différent)
    "C6":  "Bloquant", # niveau de risque divergent
    "C8":  "Mineur",   # valeur DB désactivée (is_enabled=false) — réserve de nettoyage
    # Aliases legacy (rapports antérieurs)
    "C5":  "Majeur",
    "C7":  "Mineur",
}


# ── Risk level code equivalence (FR / EN calibration) ─────────────────────────
# Convention officielle retenue pour toute revue DPS05/DPS16 future :
#   RF (Risque Faible)       ≡ LR (Low Risk)
#   RM (Risque Moyen)        ≡ MR (Medium Risk)
#   RE (Risque Élevé)        ≡ HR (High Risk)
#   RI (Risque Indéterminé)  ≡ IR (Indeterminate / Unknown Risk)
# La comparaison des niveaux de risque passe par `norm_risk_level()` qui ramène
# tous les alias vers la forme canonique française (RF/RM/RE/RI).
RISK_LEVEL_ALIASES = {
    "rf": "RF", "lr": "RF",
    "rm": "RM", "mr": "RM",
    "re": "RE", "hr": "RE",
    "ri": "RI", "ir": "RI",
}


# ── Normalisation helpers ──────────────────────────────────────────────────────
def _strip_accents(s: str) -> str:
    return ''.join(c for c in unicodedata.normalize('NFKD', s)
                   if not unicodedata.combining(c))


def norm_key(s) -> str:
    if s is None:
        return ""
    return _strip_accents(str(s)).strip().lower()


def norm_label(s) -> str:
    if s is None:
        return ""
    return " ".join(_strip_accents(str(s)).strip().split()).lower()


def norm_risk_level(code) -> str:
    """Ramène un code de niveau (FR ou EN) à sa forme canonique FR.
    Inconnu → retourné normalisé tel-quel (préserve la diagnostic)."""
    k = norm_key(code)
    return RISK_LEVEL_ALIASES.get(k, k)


# Mots-clés de secours quand le code de niveau n'est pas un alias connu —
# cas projet : table risk_level avec des codes numériques ("1"/"2"/"3").
# Le nom/libellé du niveau porte alors la sémantique ("High risk",
# "Risque Élevé", …). Sans cette résolution, build_risk_level_map()
# retombait sur l'alignement par ordre → mapping faux (3/HR lu comme LR).
_LEVEL_NAME_KEYWORDS = [
    ("RE", {"eleve", "elevee", "high", "haut", "haute", "fort", "forte"}),
    ("RF", {"faible", "low", "bas", "basse"}),
    ("RM", {"moyen", "moyenne", "medium", "modere", "moderee", "intermediaire"}),
    ("RI", {"indetermine", "indeterminee", "indeterminate", "unknown", "inconnu"}),
]


def canonical_risk_level(code, name=None) -> str:
    """Forme canonique (RF/RM/RE/RI) d'un niveau de risque, déterminée par
    le code (alias FR/EN) puis, à défaut, par mots-clés dans le nom/libellé.
    Retourne "" si indéterminable (jamais un faux positif)."""
    cc = norm_risk_level(code)
    if cc in ("RF", "RM", "RE", "RI"):
        return cc
    tokens = set(_norm_full(name or "").split()) | set(_norm_full(code or "").split())
    matches = [canon for canon, kws in _LEVEL_NAME_KEYWORDS if tokens & kws]
    return matches[0] if len(matches) == 1 else ""


def approx_equal_float(a, b, tol=1e-6) -> bool:
    if a is None or b is None:
        return a is None and b is None
    try:
        return abs(float(a) - float(b)) <= tol
    except (TypeError, ValueError):
        return str(a).strip() == str(b).strip()


# ── Matching helpers (combined heuristics) ─────────────────────────────────────
_APOSTROPHES = "[\u2018\u2019\u201B\u2032\u02BC]"
_STOPWORDS   = {"de", "d", "la", "le", "les", "du", "en", "a", "l",
                "des", "et", "par", "pour", "au", "aux"}


def _norm_full(s) -> str:
    """Aggressive normalization: accents + apostrophes + non-alnum → spaces, lowered."""
    if s is None:
        return ""
    s = _strip_accents(str(s))
    s = re.sub(_APOSTROPHES, "'", s)
    s = re.sub(r"[^a-zA-Z0-9]+", " ", s.lower()).strip()
    return s


def _stem(tok: str) -> str:
    if len(tok) > 4 and tok.endswith("s"):
        return tok[:-1]
    return tok


def _stem_tokens(s: str) -> set:
    return {_stem(t) for t in _norm_full(s).split() if t and t not in _STOPWORDS}


def _base_name(api_key: str) -> str:
    """Strip trailing _pp / _pm (case-insensitive)."""
    return re.sub(r"_(pp|pm)$", "", api_key or "", flags=re.IGNORECASE)


def match_one(sfd_entity: dict, db_entities: list) -> tuple:
    """Return (db_entity or None, strategy, confidence).

    Strategies, in order of priority:
      NAME_EXACT   — SFD api_key == DB name
      NAME_BASE    — SFD api_key stripped of _pp/_pm == DB name
      LABEL_EXACT  — SFD label fully normalized == DB label fully normalized
      STEM_FUZZY   — stemmed-token Jaccard(label|name) ≥ 0.5
      BASE_SUBSET  — every base-name token is contained in DB tokens
      NONE         — no automatic match
    """
    sk   = norm_key(sfd_entity.get("api_key"))
    sbk  = norm_key(_base_name(sfd_entity.get("api_key") or ""))
    slab = _norm_full(sfd_entity.get("label"))

    for e in db_entities:
        if norm_key(e.get("name")) == sk:
            return e, "NAME_EXACT", 1.0

    for e in db_entities:
        if norm_key(e.get("name")) == sbk:
            return e, "NAME_BASE", 0.9

    for e in db_entities:
        if slab and _norm_full(e.get("label")) == slab:
            return e, "LABEL_EXACT", 0.9

    best = None
    best_score = 0.0
    sfd_toks = _stem_tokens(sfd_entity.get("label") or "") \
               | _stem_tokens(_base_name(sfd_entity.get("api_key") or ""))
    for e in db_entities:
        db_toks = _stem_tokens(e.get("label") or "") | _stem_tokens(e.get("name") or "")
        if not sfd_toks or not db_toks:
            continue
        j = len(sfd_toks & db_toks) / len(sfd_toks | db_toks)
        if j > best_score:
            best_score, best = j, e
    if best and best_score >= 0.5:
        return best, "STEM_FUZZY", round(best_score, 2)

    sfd_base = _stem_tokens(_base_name(sfd_entity.get("api_key") or ""))
    if sfd_base:
        for e in db_entities:
            db_toks = _stem_tokens(e.get("label") or "") | _stem_tokens(e.get("name") or "")
            if sfd_base <= db_toks:
                return e, "BASE_SUBSET", 0.6

    return None, "NONE", 0.0


# ── Tier 2 : interactive prompt ────────────────────────────────────────────────
def _fmt_entity(e: dict, coef_key: str) -> str:
    coef = e.get(coef_key)
    lbl  = e.get("label") or ""
    return f"coef={coef}  label={lbl!r}"


def prompt_interactive(pairs: list, db_entities: list, used_db_ids: set,
                       no_tty_check: bool = False) -> dict:
    """Interactive CLI loop. Returns a dict {sfd_api_key_lower: override}
    compatible with load_mapping_file() output.

    Shown only for pairs where the auto-match is not NAME_EXACT (confidence < 1.0)
    or the db counterpart is None.
    """
    import sys
    if not no_tty_check and not sys.stdin.isatty():
        print("[WARN] --interactive requires a TTY. Falling back to auto matching.",
              file=sys.stderr)
        return {}

    db_list = list(db_entities)
    overrides = {}
    to_review = [p for p in pairs if p["strategy"] != "NAME_EXACT"]
    total = len(to_review)
    print()
    print("═" * 78)
    print(f" REVUE INTERACTIVE DU MAPPING — {total} entité(s) à confirmer")
    print("═" * 78)
    print(" Commandes : [Entrée] accepter  |  [n] aucune (rejet)  |  [1-N] choisir DB")
    print("             [s] sauter le reste  |  [q] quitter sans sauvegarder")
    print()

    skip_rest = False
    for i, p in enumerate(to_review, 1):
        if skip_rest:
            break
        sfd = p["sfd"]
        db  = p["db"]
        api_key = sfd.get("api_key") or ""
        print(f"─── [{i}/{total}]  SFD  {api_key}  "
              f"coef={sfd.get('ponderation')}  label={sfd.get('label')!r}")
        if db:
            print(f"    Suggestion auto : {db.get('name')}  "
                  f"[{p['strategy']}, conf={p['confidence']:.2f}]  "
                  f"{_fmt_entity(db, 'coef')}")
        else:
            print(f"    Suggestion auto : (aucune)  [{p['strategy']}]")
        print(f"    Candidats DB :")
        for n, e in enumerate(db_list, 1):
            tag = "← orphan" if e.get("id") not in used_db_ids else ""
            marker = " ★" if db and e.get("id") == db.get("id") else "  "
            print(f"      {n:>2}){marker} {e.get('name'):<22} {_fmt_entity(e, 'coef')} {tag}")
        while True:
            choice = input(f"    Action [accept/n/1-{len(db_list)}/s/q] ? ").strip().lower()
            if choice == "" or choice in ("a", "accept", "y", "o"):
                if db:
                    overrides[norm_key(api_key)] = {
                        "risk_entity_name": db.get("name"),
                        "status":           "validated",
                        "note":             "accepté manuellement",
                    }
                else:
                    print("    (aucune suggestion — tapez un numéro ou 'n')")
                    continue
                break
            if choice in ("n", "none", "reject", "r"):
                overrides[norm_key(api_key)] = {
                    "risk_entity_name": None,
                    "status":           "rejected",
                    "note":             "explicitement non-mappée",
                }
                break
            if choice in ("s", "skip"):
                skip_rest = True
                break
            if choice in ("q", "quit"):
                print("[ABORT] Sortie sans sauvegarder.")
                raise SystemExit(2)
            try:
                idx = int(choice)
                if 1 <= idx <= len(db_list):
                    chosen = db_list[idx - 1]
                    overrides[norm_key(api_key)] = {
                        "risk_entity_name": chosen.get("name"),
                        "status":           "validated",
                        "note":             f"choisi manuellement ({chosen.get('name')})",
                    }
                    break
            except ValueError:
                pass
            print("    → entrée invalide")
        print()
    print(f"[OK] {len(overrides)} décision(s) enregistrée(s).")
    return overrides


def _names_of(entities: list) -> list[str]:
    """Flat sorted list of risk_entity.name values (drops empties / duplicates)."""
    return sorted({str(e.get("name")) for e in entities if e.get("name")})


def save_mapping_file(overrides: dict, pairs: list, output_path: str,
                      project_name: str = "", reviewer: str = "",
                      db_entities: list | None = None) -> None:
    """Persist validated overrides as a Tier 1 compatible mapping JSON.

    When `db_entities` is provided, the JSON carries the full
    `available_risk_entities` list so the dashboard's autocomplete keeps
    working after the reviewer's interactive session.
    """
    mappings = []
    for p in pairs:
        sfd = p["sfd"]
        db  = p["db"]
        key = norm_key(sfd.get("api_key") or "")
        ov  = overrides.get(key)
        if ov:
            risk_entity_name = ov.get("risk_entity_name")
            status  = ov.get("status")
            note    = ov.get("note") or ""
            strategy = "INTERACTIVE"
            conf = 1.0 if status == "validated" else 0.0
        else:
            risk_entity_name = (db.get("name") if db else None)
            status  = ("auto_accepted" if db else "to_review")
            note    = p.get("note") or ""
            strategy = p["strategy"]
            conf = p["confidence"]
        mappings.append({
            "sfd_api_key":       sfd.get("api_key"),
            "sfd_label":         sfd.get("label"),
            "risk_entity_name":  risk_entity_name,
            "risk_entity_label": (db.get("label") if db else None),
            "status":            status,
            "strategy":          strategy,
            "confidence":        conf,
            "note":              note,
        })
    out = {
        "project":      project_name,
        "reviewed_at":  datetime.now().isoformat(timespec="seconds"),
        "reviewed_by":  reviewer,
        "mode":         "interactive",
        "instructions": [
            "Produced by --interactive mode.",
            "Re-inject with --mapping to replay the review without re-prompting.",
            "`risk_entity_name` / `risk_entity_label` are pulled from the Reis `risk_entity` table.",
        ],
        "mappings": mappings,
        "available_risk_entities": _names_of(db_entities or []),
    }
    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    Path(output_path).write_text(json.dumps(out, indent=2, ensure_ascii=False),
                                 encoding="utf-8")


# ── Tier 1 : mapping file ──────────────────────────────────────────────────────
def load_mapping_file(path: str | None) -> dict:
    """Load a user-provided mapping JSON.

    Returns dict {sfd_api_key_lower: {risk_entity_name, status, note}}.
    Entries with status="rejected" or risk_entity_name=null are treated as
    explicitly unmatched.

    Accepts both the current field names (`risk_entity_name`,
    `risk_entity_label`) and the legacy generic names (`db_name`,
    `db_label`) so mapping files the reviewer has already edited still
    load cleanly after the rename.
    """
    if not path:
        return {}
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    entries = data.get("mappings") or []
    out = {}
    for m in entries:
        k = m.get("sfd_api_key")
        if not k:
            continue
        # Prefer the current explicit name; fall back to the legacy `db_name`.
        risk_entity_name = m.get("risk_entity_name")
        if risk_entity_name is None:
            risk_entity_name = m.get("db_name")
        out[norm_key(k)] = {
            "risk_entity_name": risk_entity_name,
            "status":           (m.get("status") or "validated").strip().lower(),
            "note":             m.get("note") or "",
        }
    return out


def build_effective_pairs(sfd_entities: list, db_entities: list,
                          user_mapping: dict) -> tuple:
    """Return (pairs, unmatched_db).

    pairs = list of dicts:
      {sfd, db, strategy, confidence, source, note}
    source ∈ {"auto", "mapping"}

    unmatched_db = list of db_entities not paired to any sfd_entity.
    """
    pairs = []
    used_db_ids = set()

    db_by_name = {norm_key(e.get("name")): e for e in db_entities}

    for s in sfd_entities:
        api_key = s.get("api_key") or ""
        override = user_mapping.get(norm_key(api_key))
        if override:
            risk_entity_name = override.get("risk_entity_name")
            if override.get("status") == "rejected" or risk_entity_name in (None, "", "null"):
                pairs.append({
                    "sfd": s, "db": None,
                    "strategy": "MAPPING_REJECTED",
                    "confidence": 1.0,
                    "source": "mapping",
                    "note": override.get("note") or "rejeté par revue",
                })
                continue
            db_e = db_by_name.get(norm_key(risk_entity_name))
            if db_e:
                used_db_ids.add(db_e.get("id"))
                pairs.append({
                    "sfd": s, "db": db_e,
                    "strategy": "MAPPING_VALIDATED",
                    "confidence": 1.0,
                    "source": "mapping",
                    "note": override.get("note") or "validé par revue",
                })
                continue
            # risk_entity_name not found in the Reis risk_entity table
            pairs.append({
                "sfd": s, "db": None,
                "strategy": "MAPPING_INVALID",
                "confidence": 0.0,
                "source": "mapping",
                "note": f"risk_entity.name '{risk_entity_name}' introuvable en base",
            })
            continue

        db_e, strat, conf = match_one(s, db_entities)
        if db_e:
            used_db_ids.add(db_e.get("id"))
        pairs.append({
            "sfd": s, "db": db_e,
            "strategy": strat,
            "confidence": conf,
            "source": "auto",
            "note": "",
        })

    unmatched_db = [e for e in db_entities if e.get("id") not in used_db_ids]
    return pairs, unmatched_db


def emit_mapping_template(pairs: list, output_path: str,
                          project_name: str = "",
                          force: bool = False,
                          db_entities: list | None = None) -> str:
    """Write a JSON template with auto-detected mappings, ready to be edited.

    Safe-by-default: if `output_path` already exists, preserve it as-is (the user
    may have edited it) and return a status string; only overwrite when
    `force=True`. This prevents silently erasing human validations.

    When `db_entities` is provided, the JSON also carries a flat
    `available_risk_entities: [name1, name2, ...]` list at the top level so
    the dashboard's MappingReviewPanel can populate its autocomplete
    dropdown with every Reis-side risk_entity, not just the ones already
    auto-matched. This replaces the verbose `orphan_db` section we removed
    earlier — same use case, lighter shape.
    """
    target = Path(output_path)
    if target.exists() and not force:
        return f"SKIPPED (file exists) — {output_path}. Use --force-emit to overwrite."

    mappings = []
    for p in pairs:
        sfd = p["sfd"]
        db  = p["db"]
        mappings.append({
            "sfd_api_key":       sfd.get("api_key"),
            "sfd_label":         sfd.get("label"),
            "risk_entity_name":  (db.get("name") if db else None),
            "risk_entity_label": (db.get("label") if db else None),
            "status":            ("auto_accepted" if db else "to_review"),
            "strategy":          p["strategy"],
            "confidence":        p["confidence"],
            "note":              p.get("note") or "",
        })

    out = {
        "project":       project_name,
        "generated_at":  datetime.now().isoformat(timespec="seconds"),
        "instructions":  [
            "Each entry maps an SFD risk-entity row to a row in the Reis `risk_entity` table.",
            "`risk_entity_name` / `risk_entity_label` are pulled from that table — they are NOT generic DB column dumps.",
            "Edit each mapping: set 'status' to 'validated' or 'rejected'.",
            "To override the match, change `risk_entity_name`. Set it to null to declare explicitly unmatched.",
            "Then re-run the checker with --mapping <this-file> (WITHOUT --emit-mapping).",
            "--emit-mapping writes a fresh template; it does NOT load user edits.",
            "Re-running with --emit-mapping would overwrite this file — use --force-emit only if that is intended.",
        ],
        "mappings":  mappings,
        "available_risk_entities": _names_of(db_entities or []),
    }
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(out, indent=2, ensure_ascii=False),
                      encoding="utf-8")
    return f"WRITTEN — {output_path}"


def _mapping_summary(pairs: list, unmatched_db: list) -> dict:
    """Per-status counts over the entity-level mapping (for CLI summary).

    Mirrors the `status` field semantics of the emitted mapping JSON:
      auto_accepted   — heuristic matched an SFD entity to a DB risk_entity row
      to_review       — heuristic found no DB counterpart (reviewer must decide)
      validated       — reviewer confirmed the match in --mapping
      rejected        — reviewer explicitly marked the SFD entity unmappable
      mapping_invalid — --mapping points at a DB name that no longer exists
    """
    n_auto = n_review = n_validated = n_rejected = n_invalid = 0
    for p in pairs:
        source = p.get("source")
        strat  = p.get("strategy")
        db_paired = p.get("db") is not None
        if source == "mapping":
            if strat == "MAPPING_VALIDATED":
                n_validated += 1
            elif strat == "MAPPING_REJECTED":
                n_rejected += 1
            else:
                n_invalid += 1
        else:
            if db_paired:
                n_auto += 1
            else:
                n_review += 1
    total = len(pairs)
    matched = n_auto + n_validated
    pct = (100.0 * matched / total) if total else 0.0
    return {
        "total":           total,
        "matched":         matched,
        "pct":             round(pct, 1),
        "auto_accepted":   n_auto,
        "to_review":       n_review,
        "validated":       n_validated,
        "rejected":        n_rejected,
        "mapping_invalid": n_invalid,
        "orphan_db":       len(unmatched_db),
    }


# ── Source loading ─────────────────────────────────────────────────────────────
def load_db_snapshot(args) -> dict:
    if args.db_mode == "csv":
        return source_csv.load_snapshot(
            args.risk_entity_csv, args.risk_value_csv, args.risk_level_csv)
    if args.db_mode == "db":
        if args.db_snapshot:
            return json.loads(Path(args.db_snapshot).read_text(encoding="utf-8"))
        if args.db_url:
            return _query_db(args.db_url, args.db_schema or "public")
        raise SystemExit("--db-mode db requires either --db-url <postgresql://…> "
                         "or --db-snapshot <path to JSON file>.")
    raise SystemExit(f"Unknown --db-mode: {args.db_mode}")


def _format_db_source(db_url: str | None, db_schema: str | None) -> str:
    """Human-readable DB source line for the report header.

    Example: `db (database=reis_db, schema=bsic_capital)`. Falls back
    gracefully when db_url is missing or unparseable.
    """
    schema = (db_schema or "public").strip() or "public"
    dbname = None
    if db_url:
        try:
            from urllib.parse import urlparse
            parsed = urlparse(db_url)
            # Path is '/<dbname>' for a well-formed postgresql URL.
            dbname = (parsed.path or "").lstrip("/").strip() or None
        except Exception:
            dbname = None
    if dbname:
        return f"db (database={dbname}, schema={schema})"
    return f"db (schema={schema})"


def _query_db(db_url: str, schema: str) -> dict:
    try:
        import psycopg2
        from psycopg2.extras import RealDictCursor
    except ImportError:
        raise SystemExit("--db-mode db with --db-url requires psycopg2. "
                         "Install with: pip install psycopg2-binary")
    conn = psycopg2.connect(db_url)
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(f'SELECT id, name, label, coef, format, is_enabled, '
                        f'min_interval, max_interval FROM "{schema}".risk_entity '
                        f'ORDER BY id;')
            risk_entity = [dict(r) for r in cur.fetchall()]
            cur.execute(f'SELECT id, risk_entity_id, risk_entity_type, name, value, '
                        f'risk_level_id, is_enabled, start_interval, end_interval, '
                        f'risk_entity_category_id FROM "{schema}".risk_value '
                        f'ORDER BY risk_entity_id, id;')
            risk_value = [dict(r) for r in cur.fetchall()]
            risk_level = []
            try:
                # The numeric level is stored in `risk_level_value` (NOT `value`).
                # Alias it to `value` so the snapshot matches the CSV loader and
                # build_risk_level_map(), which both key on `value`.
                cur.execute(f'SELECT id, name, code, risk_level_value AS value '
                            f'FROM "{schema}".risk_level '
                            f'ORDER BY risk_level_value;')
                risk_level = [dict(r) for r in cur.fetchall()]
            except Exception as e:
                # Loud, not silent: an empty risk_level table sends
                # build_risk_level_map() into its order-based fallback, which
                # produces a *confidently wrong* level mapping (C6 KO on nearly
                # every value). Surface the failure so it can't be mistaken for
                # a genuine divergence.
                conn.rollback()
                print(f"[WARN] Could not load \"{schema}\".risk_level: {e}\n"
                      f"       Falling back to order-based level mapping — "
                      f"C6 (risk-level) results will be unreliable.")
    finally:
        conn.close()
    # Normalise: cast Decimal/numeric to int/float
    def _norm(rows):
        for r in rows:
            for k, v in list(r.items()):
                if hasattr(v, "is_integer"):
                    r[k] = int(v) if v.is_integer() else float(v)
                elif hasattr(v, "__float__") and not isinstance(v, (bool, int, float, str)):
                    try:
                        f = float(v)
                        r[k] = int(f) if f.is_integer() else f
                    except (TypeError, ValueError):
                        r[k] = str(v)
        return rows
    return {"risk_entity": _norm(risk_entity),
            "risk_value":  _norm(risk_value),
            "risk_level":  _norm(risk_level)}


def load_sfd(args) -> dict:
    if args.sfd_mode == "xlsx":
        if not args.sfd_xlsx:
            raise SystemExit("--sfd-mode xlsx requires --sfd-xlsx.")
        return source_sfd_xlsx.parse(args.sfd_xlsx, args.annex)
    if args.sfd_mode == "pdf":
        if not args.sfd_pdf:
            raise SystemExit("--sfd-mode pdf requires --sfd-pdf.")
        return source_sfd_pdf.parse(args.sfd_pdf, args.sfd_pdf_override)
    raise SystemExit(f"Unknown --sfd-mode: {args.sfd_mode}")


# ── Mapping risk_level_id ↔ SFD code ───────────────────────────────────────────
def build_risk_level_map(db_snapshot: dict, sfd: dict) -> dict:
    """Return {risk_level_id (int): sfd_code (str)}.

    Heuristic :
      0. Deterministic match by canonical code (RF/RM/RE/RI ↔ LR/MR/HR/IR)
         when both sides expose a `code`.
      1. Match by numeric `value` if both sides expose it.
      2. Otherwise match by ordered index (sorted ascending on value, else id).
    """
    db_levels = db_snapshot.get("risk_level") or []
    sfd_levels = sfd.get("risk_levels") or []

    db_sorted = sorted(db_levels, key=lambda r: (r.get("value") if r.get("value") is not None
                                                 else r.get("id") or 0))
    sfd_sorted = sorted(sfd_levels, key=lambda r: (r.get("value") if r.get("value") is not None
                                                   else r.get("min") or r.get("max") or 0))

    mapping = {}
    # Pass 0: deterministic match by canonical semantics — code aliases
    # (RF/RM/RE/RI ↔ LR/MR/HR/IR) first, then name/label keywords. Covers
    # projects whose risk_level table uses numeric codes ("1"/"2"/"3") but
    # meaningful names ("High risk"), which previously fell through to the
    # order-based alignment and produced an inverted mapping (R26).
    sfd_by_canon = {}
    for s in sfd_levels:
        canon = canonical_risk_level(s.get("code"), s.get("label"))
        if canon and canon not in sfd_by_canon:
            sfd_by_canon[canon] = s
    for d in db_levels:
        canon = canonical_risk_level(d.get("code"), d.get("name"))
        if canon and canon in sfd_by_canon and d.get("id") not in mapping:
            mapping[d.get("id")] = sfd_by_canon[canon].get("code")

    # Pass 1: exact value match (never overrides a Pass-0 semantic match)
    sfd_by_value = {s.get("value"): s for s in sfd_sorted if s.get("value") is not None}
    for d in db_sorted:
        v = d.get("value")
        if d.get("id") not in mapping and v is not None and v in sfd_by_value:
            mapping[d.get("id")] = sfd_by_value[v].get("code")

    # Pass 2: align by order for those still unmapped — against the SFD
    # levels not already consumed by Pass 0/1 (aligning against the full
    # list re-assigned already-mapped codes and rotated the rest). Loud:
    # order-based guessing is a last resort whose result must be reviewed.
    unmapped_db = [d for d in db_sorted if d.get("id") not in mapping]
    mapped_codes = set(mapping.values())
    unmapped_sfd = [s for s in sfd_sorted if s.get("code") not in mapped_codes]
    if unmapped_db and unmapped_sfd:
        print(f"[WARN] build_risk_level_map: {len(unmapped_db)} niveau(x) DB sans "
              f"correspondance déterministe (code/nom/valeur) — alignement par ordre "
              f"utilisé. Vérifier le mapping avant d'exploiter les résultats C6.")
        for i, d in enumerate(unmapped_db):
            if i < len(unmapped_sfd):
                mapping[d.get("id")] = unmapped_sfd[i].get("code")

    # Fallback — no DB risk_level table supplied: build from risk_value distribution
    if not db_levels:
        # Distinct (risk_level_id, earliest value) pairs
        seen = {}
        for v in db_snapshot.get("risk_value") or []:
            lid = v.get("risk_level_id")
            if lid and lid not in seen:
                seen[lid] = len(seen)
        sorted_ids = sorted(seen, key=seen.get)
        for i, lid in enumerate(sorted_ids):
            if i < len(sfd_sorted):
                mapping[lid] = sfd_sorted[i].get("code")

    return mapping


# ── Check logic ────────────────────────────────────────────────────────────────
def evaluate(db_snapshot: dict, sfd: dict, args) -> dict:
    risk_entities = db_snapshot.get("risk_entity") or []
    risk_values   = db_snapshot.get("risk_value")  or []
    expected_entities = sfd.get("expected_entities") or []
    expected_values   = sfd.get("expected_values")   or {}
    has_annex = sfd.get("meta", {}).get("has_annex", False) or sfd.get("meta", {}).get("source") == "pdf"

    db_values_by_entity_id: dict[int, list] = {}
    for v in risk_values:
        db_values_by_entity_id.setdefault(v.get("risk_entity_id"), []).append(v)

    # Build risk_level_id → SFD code
    level_map = build_risk_level_map(db_snapshot, sfd)

    # Combined matching + user overrides
    user_mapping = load_mapping_file(getattr(args, "mapping", None))
    pairs, unmatched_db = build_effective_pairs(
        expected_entities, risk_entities, user_mapping)

    entity_rows = []
    cq2_rows = []
    entity_findings = []
    values_detail = {}
    counters = {"B": 0, "M": 0, "m": 0, "OK": 0, "NA": 0}

    def add_finding(code, entity, message, level_override: str | None = None):
        level = level_override or CRIT[code]
        entity_findings.append({"code": code, "level": level,
                                "entity": entity, "message": message})
        counters["B" if level == "Bloquant" else ("M" if level == "Majeur" else "m")] += 1

    # C4 — CQ-2 : coef=0|NULL on any enabled entity
    for e in risk_entities:
        if e.get("is_enabled") and (e.get("coef") is None or e.get("coef") == 0):
            cq2_rows.append({
                "id": e.get("id"),
                "name": e.get("name"),
                "label": e.get("label"),
                "coef": e.get("coef"),
                "is_enabled": e.get("is_enabled"),
            })
            add_finding("C4", e.get("name") or f"id={e.get('id')}",
                        f"Entité activée avec coef={e.get('coef')} — "
                        f"aucune contribution au calcul de risque.")

    # ── Per-pair comparison (SFD-side) ─────────────────────────────────────
    for pair in pairs:
        sfd_e  = pair["sfd"]
        db_e   = pair["db"]
        strat  = pair["strategy"]
        conf   = pair["confidence"]
        source = pair["source"]

        api_key = sfd_e.get("api_key")
        display_name = api_key

        # C1 — SFD entity missing in DB (or explicitly rejected by reviewer)
        if not db_e:
            if strat == "MAPPING_REJECTED":
                add_finding("C1", display_name,
                            f"Entité SFD marquée comme non-mappée par revue : {pair.get('note')}")
            else:
                add_finding("C1", display_name,
                            "Entité présente dans le SFD mais absente de risk_entity en DB "
                            f"(strat={strat}).")

        coef_sfd = sfd_e.get("ponderation")
        coef_db  = db_e.get("coef") if db_e else None
        label_sfd = sfd_e.get("label") or ""
        label_db  = (db_e.get("label") if db_e else "") or ""

        # C2 — coefficient divergence
        if db_e and not approx_equal_float(coef_sfd, coef_db):
            add_finding("C2", display_name,
                        f"Pondération divergente : SFD={coef_sfd} vs DB={coef_db}.")

        # C3 — label divergence (only when strategy is not already LABEL-based and we have both)
        if db_e and label_sfd and label_db and norm_label(label_sfd) != norm_label(label_db):
            add_finding("C3", display_name,
                        f"Label divergent : SFD='{label_sfd}' vs DB='{label_db}'.")

        # Value-level checks
        vals_detail_rows = []
        db_vals = db_values_by_entity_id.get(db_e.get("id"), []) if db_e else []
        sfd_vals = expected_values.get(api_key)

        if sfd_vals is None and not has_annex:
            counters["NA"] += 5   # C5a, C5b, C5c, C5d, C6 non évalués
        elif db_e:
            vals_detail_rows, vc = _compare_values(db_vals, sfd_vals or [], level_map)
            if vc["missing_db"]:
                add_finding("C5a", display_name,
                            f"{vc['missing_db']} valeur(s) SFD réellement absente(s) de risk_value.")
            if vc["missing_sfd"]:
                add_finding("C5b", display_name,
                            f"{vc['missing_sfd']} valeur(s) DB non prévue(s) par le SFD.")
            if vc["code_divergent"]:
                add_finding("C5c", display_name,
                            f"{vc['code_divergent']} valeur(s) avec code divergent "
                            f"(même label, codes différents).")
            if vc["label_divergent"]:
                add_finding("C5d", display_name,
                            f"{vc['label_divergent']} libellé(s) divergent(s) "
                            f"(même code, label différent).")
            if vc["level_divergent"]:
                add_finding("C6", display_name,
                            f"{vc['level_divergent']} valeur(s) avec niveau de risque divergent "
                            f"(équivalences FR/EN tolérées).")
            if vc.get("disabled_db"):
                add_finding("C8", display_name,
                            f"{vc['disabled_db']} valeur(s) DB désactivée(s) "
                            f"(is_enabled=false) écartée(s) de la comparaison — "
                            f"recommandation de nettoyer la configuration.")
        if vals_detail_rows:
            values_detail[api_key] = vals_detail_rows

        status = _status_for_entity(
            True, bool(db_e), coef_sfd, coef_db, label_sfd, label_db,
            vals_detail_rows, db_e.get("is_enabled") if db_e else None)
        entity_rows.append({
            "api_key":     api_key,
            "db_name":     db_e.get("name") if db_e else "",
            "label_sfd":   label_sfd,
            "label_db":    label_db,
            "coef_sfd":    coef_sfd,
            "coef_db":     coef_db,
            "n_vals_sfd":  len(sfd_vals) if isinstance(sfd_vals, list) else ("N/A" if sfd_vals is None else 0),
            "n_vals_db":   len(db_vals),
            "strategy":    strat,
            "source":      source,
            "confidence":  conf,
            "status":      status,
        })
        if status == "CONFORME":
            counters["OK"] += 1

    # ── DB orphans (present in DB, no SFD counterpart) ─────────────────────
    for db_e in unmatched_db:
        display_name = db_e.get("name") or f"id={db_e.get('id')}"
        add_finding("C1", display_name,
                    f"Entité '{db_e.get('name')}' présente en DB mais non référencée par le SFD.",
                    level_override="Mineur")
        entity_rows.append({
            "api_key":     "",
            "db_name":     db_e.get("name"),
            "label_sfd":   "",
            "label_db":    db_e.get("label") or "",
            "coef_sfd":    None,
            "coef_db":     db_e.get("coef"),
            "n_vals_sfd":  "N/A",
            "n_vals_db":   len(db_values_by_entity_id.get(db_e.get("id"), [])),
            "strategy":    "DB_ORPHAN",
            "source":      "auto",
            "confidence":  0.0,
            "status":      "MINEUR — absente du SFD",
        })

    # C9 — technical anomalies
    tech = _detect_tech_anomalies(risk_values)

    verdict = _global_verdict(counters)
    return {
        "project_name":    args.project_name or Path(args.output).stem,
        "sources": {
            "db":  args.risk_entity_csv if args.db_mode == "csv"
                   else _format_db_source(args.db_url, args.db_schema),
            "sfd": args.sfd_xlsx if args.sfd_mode == "xlsx" else args.sfd_pdf,
            "annex": args.annex,
        },
        "entity_rows":     entity_rows,
        "cq2_rows":        cq2_rows,
        "entity_findings": entity_findings,
        "values_detail":   values_detail,
        "tech_anomalies":  tech,
        "counters":        counters,
        "verdict":         verdict,
    }


def _is_disabled_value(v: dict) -> bool:
    """True si la valeur DB est explicitement désactivée. is_enabled
    absent/NULL (ex. CSV sans la colonne) = actif — jamais écarté par défaut."""
    e = v.get("is_enabled")
    if e is None:
        return False
    if isinstance(e, bool):
        return not e
    return str(e).strip().lower() in ("false", "f", "0", "no", "non")


def _compare_values(db_vals: list, sfd_vals: list, level_map: dict):
    """Option 3 — 2-pass matching :
      1) Match primaire par `code` (SFD.code == DB.value, normalisé).
      2) Pour les singletons restants, pair par `label` normalisé → CODE DIVERGENT.

    Findings par ligne (colonne `conformite`) et niveau de criticité :
      CONFORME                   — OK
      LIBELLÉ ÉCART              — C5d Mineur (même code, label ≠)
      CODE DIVERGENT             — C5c Majeur (même label, code ≠)
      CODE DIVERGENT + NIVEAU KO — C5c + C6 Bloquant
      NIVEAU KO                  — C6 Bloquant (même code, niveau ≠)
      MANQUANT EN DB             — C5a Majeur (ni code ni label dans DB)
      EN DB HORS SFD             — C5b Mineur (ni code ni label dans SFD)

    Les codes de niveau FR/EN sont considérés équivalents (cf. RISK_LEVEL_ALIASES).

    Les valeurs DB désactivées (is_enabled=false) sont écartées de la
    comparaison stricte et reportées « DÉSACTIVÉE EN DB » — réserve mineure
    C8 avec recommandation de nettoyage (R26). is_enabled absent/NULL est
    traité comme actif.

    Return (rows, counters) avec counters:
      {missing_db, missing_sfd, code_divergent, label_divergent,
       level_divergent, disabled_db}
    """
    active_db   = [v for v in db_vals if not _is_disabled_value(v)]
    disabled_db = [v for v in db_vals if _is_disabled_value(v)]

    db_by_code  = {norm_key(v.get("value")): v for v in active_db}
    sfd_by_code = {norm_key(v.get("code")):  v for v in sfd_vals}
    disabled_by_code = {norm_key(v.get("value")): v for v in disabled_db}

    rows: list = []
    c = {"missing_db": 0, "missing_sfd": 0,
         "code_divergent": 0, "label_divergent": 0, "level_divergent": 0,
         "disabled_db": 0}

    # ── Pass 1 : match by code ───────────────────────────────────────────
    common_codes = set(db_by_code) & set(sfd_by_code)
    for code in sorted(common_codes):
        rows.append(_value_row_paired(
            sfdv=sfd_by_code[code], dbv=db_by_code[code],
            level_map=level_map, pair_mode="code", counters=c))

    # ── Pass 2 : pair leftovers by normalized label ──────────────────────
    leftover_sfd = {k: v for k, v in sfd_by_code.items() if k not in common_codes}
    leftover_db  = {k: v for k, v in db_by_code.items()  if k not in common_codes}

    sfd_by_label: dict[str, list] = {}
    for k, v in leftover_sfd.items():
        lbl = norm_label(v.get("label"))
        if lbl:
            sfd_by_label.setdefault(lbl, []).append(k)
    db_by_label: dict[str, list] = {}
    for k, v in leftover_db.items():
        lbl = norm_label(v.get("name"))
        if lbl:
            db_by_label.setdefault(lbl, []).append(k)

    paired_sfd: set = set()
    paired_db: set = set()
    for lbl in sorted(set(sfd_by_label) & set(db_by_label)):
        sfd_codes = sfd_by_label[lbl]
        db_codes  = db_by_label[lbl]
        # 1:1 zip in order (first-come first-served ; rares ambiguïtés signalées en note)
        for i in range(min(len(sfd_codes), len(db_codes))):
            sc, dc = sfd_codes[i], db_codes[i]
            rows.append(_value_row_paired(
                sfdv=leftover_sfd[sc], dbv=leftover_db[dc],
                level_map=level_map, pair_mode="label", counters=c))
            paired_sfd.add(sc)
            paired_db.add(dc)

    # ── Truly missing in DB — C5a ───────────────────────────────────────
    for k, v in leftover_sfd.items():
        if k in paired_sfd:
            continue
        note = "Valeur SFD absente de risk_value (ni code ni label équivalent)."
        if k in disabled_by_code:
            note = ("Valeur présente en DB au même code mais désactivée "
                    "(is_enabled=false) — fonctionnellement absente.")
        rows.append({
            "code":       v.get("code"),
            "label_sfd":  v.get("label", ""),
            "label_db":   "",
            "niveau_sfd": v.get("risque_code", ""),
            "niveau_db":  "",
            "conformite": "MANQUANT EN DB",
            "note":       note,
        })
        c["missing_db"] += 1

    # ── Truly extra in DB — C5b ─────────────────────────────────────────
    for k, v in leftover_db.items():
        if k in paired_db:
            continue
        rows.append({
            "code":       v.get("value"),
            "label_sfd":  "",
            "label_db":   v.get("name", ""),
            "niveau_sfd": "",
            "niveau_db":  level_map.get(v.get("risk_level_id"), ""),
            "conformite": "EN DB HORS SFD",
            "note":       "Valeur en DB non prévue par le SFD.",
        })
        c["missing_sfd"] += 1

    # ── Disabled DB values — C8 (réserve mineure, nettoyage) ────────────
    for v in disabled_db:
        rows.append({
            "code":       v.get("value"),
            "label_sfd":  "",
            "label_db":   v.get("name", ""),
            "niveau_sfd": "",
            "niveau_db":  level_map.get(v.get("risk_level_id"), ""),
            "conformite": "DÉSACTIVÉE EN DB",
            "note":       "Valeur désactivée (is_enabled=false) — écartée de la "
                          "comparaison. Recommandation : nettoyer la configuration.",
        })
        c["disabled_db"] += 1

    return rows, c


def _value_row_paired(sfdv: dict, dbv: dict, level_map: dict,
                      pair_mode: str, counters: dict) -> dict:
    """Build a row for a successfully paired (SFD, DB) value. Updates counters."""
    niv_sfd = sfdv.get("risque_code", "")
    niv_db  = level_map.get(dbv.get("risk_level_id"), "") if dbv else ""
    # Compare via the canonical form so free-text levels ("High risk",
    # "Risque Élevé") on either side don't false-KO against RF/RM/RE codes.
    canon_sfd = canonical_risk_level(niv_sfd) or norm_risk_level(niv_sfd)
    canon_db  = canonical_risk_level(niv_db)  or norm_risk_level(niv_db)
    level_ko = bool(niv_sfd and niv_db and canon_sfd != canon_db)
    label_ko = (sfdv.get("label") and dbv.get("name")
                and norm_label(sfdv.get("label")) != norm_label(dbv.get("name")))

    if pair_mode == "code":
        code_display = dbv.get("value")
    else:
        code_display = f"{sfdv.get('code')} ≠ {dbv.get('value')}"

    row = {
        "code":       code_display,
        "label_sfd":  sfdv.get("label", ""),
        "label_db":   dbv.get("name", ""),
        "niveau_sfd": niv_sfd,
        "niveau_db":  niv_db,
        "conformite": "",
        "note":       "",
    }

    if pair_mode == "label":
        # C5c CODE DIVERGENT — primary classification for label-pairing
        row["conformite"] = "CODE DIVERGENT"
        row["note"] = (f"Même label, codes différents : SFD={sfdv.get('code')!r} "
                       f"/ DB={dbv.get('value')!r}.")
        counters["code_divergent"] += 1
        if level_ko:
            row["conformite"] = "CODE DIVERGENT + NIVEAU KO"
            row["note"] += f" Niveau SFD={niv_sfd} ≠ DB={niv_db}."
            counters["level_divergent"] += 1
    else:  # pair_mode == "code"
        if level_ko:
            row["conformite"] = "NIVEAU KO"
            row["note"] = f"Niveau SFD={niv_sfd} ≠ DB={niv_db}."
            counters["level_divergent"] += 1
        elif label_ko:
            row["conformite"] = "LIBELLÉ ÉCART"
            row["note"] = "Même code, libellés différents (après normalisation accents/casse)."
            counters["label_divergent"] += 1
        else:
            row["conformite"] = "CONFORME"
    return row


def _status_for_entity(in_sfd, in_db, coef_sfd, coef_db, label_sfd, label_db,
                       vals_rows, is_enabled):
    if in_sfd and not in_db:
        return "BLOQUANT — absente de DB"
    if in_db and not in_sfd:
        return "MINEUR — absente du SFD"
    if in_db and (coef_db is None or coef_db == 0) and is_enabled:
        return "BLOQUANT — coef nul"
    if in_sfd and in_db and not approx_equal_float(coef_sfd, coef_db):
        return "BLOQUANT — pondération"
    if label_sfd and label_db and norm_label(label_sfd) != norm_label(label_db):
        return "MAJEUR — label"
    # value-level (Option 3 — 5 critères)
    # C5c CODE DIVERGENT = Bloquant (casse la clé d'intégration DB/SFD)
    any_blocker = any(r.get("conformite") in (
        "NIVEAU KO", "CODE DIVERGENT", "CODE DIVERGENT + NIVEAU KO"
    ) for r in vals_rows)
    any_major   = any(r.get("conformite") in ("MANQUANT EN DB",) for r in vals_rows)
    any_minor   = any(r.get("conformite") in ("EN DB HORS SFD", "LIBELLÉ ÉCART",
                                              "DÉSACTIVÉE EN DB")
                      for r in vals_rows)
    if any_blocker:
        return "BLOQUANT — valeurs"
    if any_major:
        return "MAJEUR — valeurs"
    if any_minor:
        return "MINEUR — valeurs"
    return "CONFORME"


def _detect_tech_anomalies(risk_values: list) -> list:
    anomalies = []

    # Typos on risk_entity_type
    bad_types = {}
    for v in risk_values:
        t = (v.get("risk_entity_type") or "").strip()
        if t and t.lower() != t and t.upper() == t:
            bad_types.setdefault(t, 0)
            bad_types[t] += 1
        elif t and t.lower() not in ("enumerated", "numeric", "boolean", "date", ""):
            bad_types.setdefault(t, 0)
            bad_types[t] += 1
    for t, cnt in bad_types.items():
        anomalies.append({
            "category": "risk_entity_type",
            "count": cnt,
            "description": f"{cnt} ligne(s) avec risk_entity_type='{t}'.",
            "recommendation": "Normaliser : UPDATE risk_value SET risk_entity_type='enumerated' "
                              "WHERE risk_entity_type ILIKE 'enumarated' OR risk_entity_type='ENUMARATED';",
        })

    # Replacement / mojibake chars (U+FFFD etc.)
    bad_chars_count = sum(1 for v in risk_values
                          if v.get("name") and ("\ufffd" in v["name"] or "\u00bf" in v["name"]
                                                or "Ã" in (v["name"] or "")))
    if bad_chars_count:
        anomalies.append({
            "category": "Encodage caractères",
            "count": bad_chars_count,
            "description": f"{bad_chars_count} libellé(s) contiennent des caractères "
                           "de remplacement Unicode (U+FFFD) ou des séquences mojibake.",
            "recommendation": "Réexporter en UTF-8 strict, corriger les libellés affectés.",
        })

    return anomalies


def _global_verdict(counters: dict) -> str:
    if counters.get("B", 0) > 0:
        return "BLOQUANT"
    if counters.get("M", 0) > 0:
        return "MAJEUR"
    if counters.get("m", 0) > 0:
        return "MINEUR"
    return "CONFORME"


# ── Main ───────────────────────────────────────────────────────────────────────
def parse_args():
    p = argparse.ArgumentParser(description="Check Reis KYC risk-entity config vs SFD.")
    p.add_argument("--db-mode", choices=("db", "csv"), required=True)
    p.add_argument("--db-schema", default="public")
    p.add_argument("--db-url",
                   help="postgresql://user:pass@host:port/dbname (mode db, via psycopg2)")
    p.add_argument("--db-snapshot",
                   help="JSON snapshot produced by MCP delivery-db (mode db)")
    p.add_argument("--risk-entity-csv")
    p.add_argument("--risk-value-csv")
    p.add_argument("--risk-level-csv")
    p.add_argument("--sfd-mode", choices=("xlsx", "pdf"), required=True)
    p.add_argument("--sfd-xlsx")
    p.add_argument("--annex")
    p.add_argument("--sfd-pdf")
    p.add_argument("--sfd-pdf-override", help="JSON file with explicit mapping for PDF mode")
    p.add_argument("--output", required=True)
    p.add_argument("--project-name")
    # ── Tier 1 mapping (validation/override manuelle) ────────────────────
    p.add_argument("--mapping",
                   help="JSON d'overrides produit par revue humaine (cf. --emit-mapping).")
    p.add_argument("--emit-mapping",
                   help="Sortie JSON pré-remplie par l'heuristique (à éditer puis réinjecter).")
    p.add_argument("--force-emit", action="store_true",
                   help="Écrase le fichier --emit-mapping s'il existe déjà (par défaut: refus pour protéger les éditions manuelles).")
    # ── Tier 2 : mode interactif ─────────────────────────────────────────
    p.add_argument("--interactive", action="store_true",
                   help="Prompt CLI pour valider/choisir chaque mapping ambigu ; "
                        "sauvegarde le résultat (Tier 1 format) avant de générer le rapport.")
    p.add_argument("--reviewer",
                   help="Nom inscrit dans le mapping produit en mode --interactive.")
    p.add_argument("--no-tty-check", action="store_true",
                   help="Autorise --interactive même quand stdin n'est pas un TTY (tests/CI).")
    return p.parse_args()


def main():
    args = parse_args()
    if args.db_mode == "csv":
        if not (args.risk_entity_csv and args.risk_value_csv):
            raise SystemExit("--db-mode csv requires --risk-entity-csv and --risk-value-csv")
    db_snapshot = load_db_snapshot(args)
    sfd = load_sfd(args)

    # Tier 1 — emit mapping template (heuristic only, no overrides)
    if args.emit_mapping and not args.interactive:
        pairs_preview, _ = build_effective_pairs(
            sfd.get("expected_entities") or [],
            db_snapshot.get("risk_entity") or [],
            {},
        )
        status = emit_mapping_template(pairs_preview, args.emit_mapping,
                                       project_name=args.project_name or "",
                                       force=bool(args.force_emit),
                                       db_entities=db_snapshot.get("risk_entity") or [])
        print(f"[INFO] {status}")
        if (args.emit_mapping and not args.mapping
                and Path(args.emit_mapping).exists() and "SKIPPED" in status):
            print("[HINT] Fichier pré-existant : vos éditions manuelles ont été préservées. "
                  "Pour qu'elles soient appliquées, ajoutez `--mapping <fichier>`.")

    # Tier 2 — interactive prompt
    if args.interactive:
        seed_mapping = load_mapping_file(args.mapping) if args.mapping else {}
        sfd_entities = sfd.get("expected_entities") or []
        db_entities  = db_snapshot.get("risk_entity") or []
        pairs0, unmatched0 = build_effective_pairs(sfd_entities, db_entities, seed_mapping)
        used_db_ids = {p["db"].get("id") for p in pairs0 if p["db"]}
        overrides = prompt_interactive(pairs0, db_entities, used_db_ids,
                                       no_tty_check=bool(args.no_tty_check))
        # Merge overrides into seed_mapping (interactive wins over seed)
        for k, v in overrides.items():
            seed_mapping[k] = v

        # Persist mapping : prefer --emit-mapping, then --mapping, then default path
        save_path = args.emit_mapping or args.mapping \
            or str(Path(args.output).with_suffix("")) + ".mapping.json"
        # Rebuild pairs once more for saving (with full overrides applied)
        pairs_final, _ = build_effective_pairs(
            sfd_entities, db_entities, seed_mapping)
        save_mapping_file(overrides, pairs_final, save_path,
                          project_name=args.project_name or "",
                          reviewer=args.reviewer or "",
                          db_entities=db_entities)
        print(f"[INFO] Mapping interactif sauvegardé : {save_path}")
        # Point evaluate() to that file
        args.mapping = save_path

    # ── Évaluation + écriture du rapport (robuste) ─────────────────────
    # On garantit qu'un bloc VERDICT est TOUJOURS imprimé pour que le parser
    # côté serveur (routes.ts) puisse alimenter la synthèse UI.
    # Exit codes : 0 = conforme, 1 = anomalies détectées OU erreur non-fatale
    # (le serveur spawnPlugin traite 0/1 comme "succès" pour onSuccess parser).
    exit_code = 0
    try:
        results = evaluate(db_snapshot, sfd, args)
    except Exception as e:
        import traceback
        traceback.print_exc()
        results = {
            "verdict": "ERREUR",
            "counters": {"B": 1, "M": 0, "m": 0, "OK": 0, "NA": 0},
            "entity_findings": [{"level": "Bloquant", "code": "SYS",
                                  "entity": "evaluate",
                                  "message": f"{type(e).__name__}: {e}"}],
        }
        exit_code = 2

    if results.get("verdict") != "ERREUR":
        try:
            report_writer.write_report(args.output, results)
        except PermissionError:
            print(f"[ERROR] Écriture du rapport impossible : '{args.output}' est "
                  f"verrouillé (fichier ouvert dans Excel ?).")
            print(f"[HINT]  Fermez le fichier puis relancez.")
            results["verdict"] = "ERREUR"
            results["counters"] = {"B": 1, "M": 0, "m": 0, "OK": 0, "NA": 0}
            results["entity_findings"].insert(0, {
                "level": "Bloquant", "code": "IO", "entity": "report",
                "message": "Fichier de sortie verrouillé — fermez Excel et relancez.",
            })
            exit_code = 2
        except Exception as e:
            import traceback
            traceback.print_exc()
            print(f"[ERROR] Écriture du rapport a échoué : {type(e).__name__}: {e}")
            results["verdict"] = "ERREUR"
            results["counters"] = {"B": 1, "M": 0, "m": 0, "OK": 0, "NA": 0}
            exit_code = 2

    # Console summary (toujours imprimé)
    print("="*70)
    print(f"  VERDICT : {results['verdict']}")
    print(f"  Bloquants={results['counters']['B']}  "
          f"Majeurs={results['counters']['M']}  "
          f"Mineurs={results['counters']['m']}  "
          f"Conformes={results['counters']['OK']}  "
          f"NonEval={results['counters']['NA']}")
    print("="*70)
    print(f"  Entités DB  : {len(db_snapshot.get('risk_entity') or [])}")
    print(f"  Entités SFD : {len(sfd.get('expected_entities') or [])}")
    print(f"  Rapport     : {args.output}")
    print("="*70)
    if results.get("entity_findings"):
        print("Top findings :")
        for f in results["entity_findings"][:8]:
            tag = ("B" if f["level"] == "Bloquant"
                   else "M" if f["level"] == "Majeur" else "m")
            print(f"  [{tag}] {f['code']} {f['entity']}: {f['message']}")

    if exit_code:
        sys.exit(exit_code)


# ── qcheck dispatch entry (Phase B — consumes ctx.args["sfd_data"]) ────────

def _build_sfd_dict_from_extracted(extracted: dict, sfd_file: str) -> dict:
    """Adapt the qcheck extractor's YAML shape → the tool's legacy `sfd` dict.

    The extractor (core/extractors/kyc_sfd.py) emits row dicts keyed by raw
    column names (e.g. "API Key", "Pondération"). The tool's check logic
    expects normalized keys (api_key, ponderation, ...). This adapter
    bridges the two without touching evaluate() or _compare_values().
    """
    entities = extracted.get("entities") or {}
    # V1.1 entity names are RiskEntity / RiskLevel; legacy V2.2 SFDs used
    # EntiteRisque / NiveauRisque. Probe both so hand-edited workbooks of
    # either generation still work.
    rev_rows = ((entities.get("RiskEntity") or entities.get("EntiteRisque") or {})
                .get("rows") or [])
    niv_rows = ((entities.get("RiskLevel") or entities.get("NiveauRisque") or {})
                .get("rows") or [])
    rxv      = extracted.get("risk_entity_values") or {}

    def _num(v):
        if v is None or v == "":
            return None
        try:
            f = float(v)
            return int(f) if f.is_integer() else f
        except (TypeError, ValueError):
            return v

    expected_entities = []
    for row in rev_rows:
        expected_entities.append({
            "api_key":     row.get("API Key") or row.get("api_key"),
            "label":       row.get("Entité de Risque") or row.get("Entite de Risque") or row.get("Libellé"),
            "ponderation": _num(row.get("Pondération") or row.get("Ponderation")),
            "entity_type": row.get("Entity Type"),
            "obligatoire": row.get("Obligatoire"),
            "ref_valeurs": row.get("Référence Valeurs") or row.get("Reference Valeurs"),
        })

    risk_levels = []
    for row in niv_rows:
        risk_levels.append({
            "code":  row.get("Code"),
            "label": row.get("Libellé") or row.get("Libelle"),
            "value": _num(row.get("Valeur")),
            "min":   _num(row.get("valeurMin") or row.get("Min_value")),
            "max":   _num(row.get("valeurMax") or row.get("Max_value")),
        })

    # Match each RiskEntity row to its per-entity values:
    #   • V1.1 client SFDs: `risk_entity_values` is keyed by `RSK_Code` (the
    #     RSK_Lists first column), which matches the entity's `api_key`.
    #   • V2.2 client SFDs: keyed by the R<n>-<Label> sheet's <Label> part,
    #     which matches the entity's `label` ("Country") or `ref_valeurs`
    #     ("R1-Country") column verbatim.
    # Try each candidate (case-insensitive fallback) so both shapes work
    # without per-shape branching downstream.
    rxv_index = {str(k).lower(): k for k in rxv}    # for case-insensitive lookup
    expected_values: dict[str, list] = {}
    has_inline_values = bool(rxv)
    for e in expected_entities:
        api_key = e.get("api_key")
        if not api_key:
            continue
        rxv_rows = None
        candidates = [e.get("api_key"), e.get("label"), e.get("ref_valeurs")]
        for candidate in candidates:
            if not candidate:
                continue
            if candidate in rxv:
                rxv_rows = rxv[candidate]["rows"]
                break
            ci = str(candidate).lower()
            if ci in rxv_index:
                rxv_rows = rxv[rxv_index[ci]]["rows"]
                break
        if rxv_rows is not None:
            expected_values[api_key] = [
                {
                    "code":        r.get("Code"),
                    "label":       r.get("Label FR") or r.get("Libellé") or r.get("Label") or r.get("Label EN (doc only)"),
                    "risque_code": r.get("Risk level") or r.get("Niveau de risque") or r.get("Risque"),
                }
                for r in rxv_rows
                if r.get("Code")
            ]

    return {
        "risk_levels":       risk_levels,
        "expected_entities": expected_entities,
        "expected_values":   expected_values,
        "meta": {
            # Treat inline R-sheets as "annex equivalent" so evaluate() runs C5/C6.
            "has_annex":  has_inline_values,
            "sfd_file":   sfd_file,
            "annex_file": None,
            "source":     "extracted-yaml" if has_inline_values else "extracted-yaml-no-values",
        },
    }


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


def _ctx_to_argparse_namespace(ctx, tool_id: str):
    """Build the argparse-like Namespace expected by evaluate() / load_db_snapshot().
    Pulls values out of ctx.args, with sensible defaults for required fields.

    If the user is in --db-mode db with no --db-snapshot and no --db-url, but
    `ctx.db` is configured in project.yaml, auto-build the DB URL from it.
    """
    import argparse
    from datetime import datetime
    a = ctx.args
    stamp = datetime.now().strftime("%Y-%m-%d_%Hh%Mm%S")
    _default = ctx.outputs_dir_for(tool_id) / f"qcheck-report-{tool_id}-{stamp}.xlsx"
    # `--output` may be a full file path OR just a destination folder.
    output = _resolve_output_path(a.get("output"), _default)

    db_url = a.get("db_url")
    if (not db_url
            and (a.get("db_mode") or "csv") == "db"
            and not a.get("db_snapshot")
            and getattr(ctx, "db", None) is not None):
        try:
            db_url = ctx.db.url()  # uses DATABASE_PASSWORD from .env
        except Exception:
            db_url = None

    return argparse.Namespace(
        db_mode          = a.get("db_mode") or "csv",
        db_schema        = a.get("db_schema") or "public",
        db_url           = db_url,
        db_snapshot      = a.get("db_snapshot"),
        risk_entity_csv  = a.get("risk_entity_csv"),
        risk_value_csv   = a.get("risk_value_csv"),
        risk_level_csv   = a.get("risk_level_csv"),
        sfd_mode         = a.get("sfd_mode") or "xlsx",
        sfd_xlsx         = a.get("sfd_xlsx"),
        sfd_pdf          = a.get("sfd_pdf"),
        sfd_pdf_override = a.get("sfd_pdf_override"),
        annex            = a.get("annex"),
        output           = output,
        project_name     = a.get("project_name") or getattr(ctx, "project", ""),
        mapping          = a.get("mapping"),
        emit_mapping     = a.get("emit_mapping"),
        force_emit       = bool(a.get("force_emit")),
        interactive      = False,
        reviewer         = a.get("reviewer"),
        no_tty_check     = True,
    )


def _results_to_canonical_verdict(results: dict, tool_id: str) -> dict:
    """Map evaluate()'s rich results → the canonical {tool, phase, checks: [...]} shape."""
    checks = []
    for f in results.get("entity_findings") or []:
        level = f.get("level", "Mineur")
        # Severity → status mapping: Bloquant/Majeur/Mineur are all KO,
        # but criticality is preserved for the reporter.
        status = "KO"
        checks.append({
            "id":          f"{f.get('code', '?')}:{f.get('entity', '?')}",
            "status":      status,
            "expected":    f"{f.get('code', '?')} conforme",
            "actual":      f.get("message", ""),
            "criticality": level,
        })

    verdict = results.get("verdict", "?")
    counters = results.get("counters", {})
    checks.append({
        "id":          "VERDICT",
        "status":      "OK" if verdict == "CONFORME" else "KO",
        "expected":    "CONFORME",
        "actual":      verdict,
        "criticality": ("Bloquant" if verdict == "BLOQUANT"
                        else "Majeur" if verdict == "MAJEUR"
                        else "Mineur" if verdict == "MINEUR"
                        else "OK"),
    })

    return {
        "tool":   tool_id,
        "phase":  "BUILD",
        "checks": checks,
        "meta": {
            "counters": counters,
            "report_xlsx": results.get("sources", {}).get("output") if isinstance(results.get("sources"), dict) else None,
        },
    }


def run(ctx):
    """qcheck dispatch entry — Phase B migration.

    Reads the pre-extracted SFD dict from `ctx.args["sfd_data"]` (populated by
    core.runner._apply_extractors). Falls back to source_sfd_xlsx.parse() if
    extraction didn't run (e.g. the user ran an old-style invocation).
    """
    import traceback

    tool_id = "kyc-risk-entity-config-checker"
    args = _ctx_to_argparse_namespace(ctx, tool_id)

    # ── Load SFD ──────────────────────────────────────────────────────────
    try:
        extracted = ctx.args.get("sfd_data")
        if extracted:
            sfd = _build_sfd_dict_from_extracted(extracted, args.sfd_xlsx or "")
        elif args.sfd_mode == "xlsx" and args.sfd_xlsx:
            sfd = source_sfd_xlsx.parse(args.sfd_xlsx, args.annex)
        elif args.sfd_mode == "pdf" and args.sfd_pdf:
            sfd = source_sfd_pdf.parse(args.sfd_pdf, args.sfd_pdf_override)
        else:
            return {
                "tool":  tool_id,
                "phase": "BUILD",
                "checks": [{
                    "id":          "INPUT",
                    "status":      "ERROR",
                    "expected":    "ctx.args['sfd_data'] (extracted) or --sfd-xlsx or --sfd-pdf",
                    "actual":      "missing — no SFD source provided",
                    "criticality": "Bloquant",
                }],
            }
    except Exception as e:
        return {
            "tool":  tool_id,
            "phase": "BUILD",
            "checks": [{
                "id":       "SFD_LOAD",
                "status":   "ERROR",
                "expected": "SFD load succeeds",
                "actual":   f"{type(e).__name__}: {e}",
                "ecart":    traceback.format_exc(),
                "criticality": "Bloquant",
            }],
        }

    # ── Load DB snapshot ──────────────────────────────────────────────────
    try:
        db_snapshot = load_db_snapshot(args)
    except SystemExit as e:
        return {
            "tool":  tool_id,
            "phase": "BUILD",
            "checks": [{
                "id":       "DB_LOAD",
                "status":   "ERROR",
                "expected": "DB snapshot available (csv files or db snapshot)",
                "actual":   str(e),
                "criticality": "Bloquant",
            }],
        }
    except Exception as e:
        return {
            "tool":  tool_id,
            "phase": "BUILD",
            "checks": [{
                "id":       "DB_LOAD",
                "status":   "ERROR",
                "expected": "DB snapshot load succeeds",
                "actual":   f"{type(e).__name__}: {e}",
                "ecart":    traceback.format_exc(),
                "criticality": "Bloquant",
            }],
        }

    # ── Tier 1 — emit mapping template + console summary ─────────────────
    # Auto-default --emit-mapping to outputs/<tool-id>/mapping.json so the
    # reviewer always finds it under the project's quality-checks folder.
    # Safe-by-default: emit_mapping_template refuses to overwrite an existing
    # file (the reviewer's edits are kept across re-runs).
    emit_was_auto = False
    if not args.emit_mapping:
        args.emit_mapping = str(ctx.outputs_dir_for(tool_id) / "mapping.json")
        emit_was_auto = True

    # Pairs for the emitted template — heuristic only (no overrides), so the
    # file the reviewer opens always shows the raw auto-detection baseline.
    emit_status: str | None = None
    try:
        pairs_for_emit, _ = build_effective_pairs(
            sfd.get("expected_entities") or [],
            db_snapshot.get("risk_entity") or [],
            {},
        )
        emit_status = emit_mapping_template(
            pairs_for_emit, args.emit_mapping,
            project_name=args.project_name or "",
            force=bool(args.force_emit),
            db_entities=db_snapshot.get("risk_entity") or [],
        )
        print(f"[INFO] {emit_status}")
        if emit_was_auto:
            print(f"[INFO]   (auto-saved under the project's outputs folder; "
                  f"pass --emit-mapping <path> to override)")
    except Exception as e:
        emit_status = f"FAILED — {type(e).__name__}: {e}"
        print(f"[ERROR] emit-mapping failed: {emit_status}")

    # Pairs for the console summary — reflects --mapping if the reviewer
    # already validated the file. Without --mapping this matches the emitted
    # template; with --mapping it shows how many reviewer decisions are live.
    user_mapping = load_mapping_file(args.mapping) if args.mapping else {}
    pairs_summary, orphan_summary = build_effective_pairs(
        sfd.get("expected_entities") or [],
        db_snapshot.get("risk_entity") or [],
        user_mapping,
    )
    mapping_summary = _mapping_summary(pairs_summary, orphan_summary)
    if mapping_summary["total"]:
        s = mapping_summary
        print(f"[INFO] Mapping conformity   : {s['matched']}/{s['total']}  ({s['pct']:.1f}%)")
        print(f"[INFO]   auto-matched ........ {s['auto_accepted']}")
        if s['validated'] or args.mapping:
            print(f"[INFO]   validated (reviewed). {s['validated']}")
        print(f"[INFO]   unmatched (review) .. {s['to_review']}")
        if s['rejected']:
            print(f"[INFO]   rejected by reviewer. {s['rejected']}")
        if s['mapping_invalid']:
            print(f"[INFO]   invalid (DB row gone) {s['mapping_invalid']}")
        if s['orphan_db']:
            print(f"[INFO]   orphan DB entities .. {s['orphan_db']}")
        if (s['to_review'] or s['mapping_invalid']) and not args.mapping:
            print(f"[HINT] Edit {args.emit_mapping} (set statuses) then re-run "
                  f"with --mapping <that file>.")

    # ── Evaluate + write Excel report ─────────────────────────────────────
    try:
        results = evaluate(db_snapshot, sfd, args)
    except Exception as e:
        return {
            "tool":  tool_id,
            "phase": "BUILD",
            "checks": [{
                "id":       "EVALUATE",
                "status":   "ERROR",
                "expected": "evaluate() runs to completion",
                "actual":   f"{type(e).__name__}: {e}",
                "ecart":    traceback.format_exc(),
                "criticality": "Bloquant",
            }],
        }

    try:
        report_writer.write_report(args.output, results)
    except Exception as e:
        # Don't abort — the JSON verdict is still meaningful.
        results.setdefault("entity_findings", []).insert(0, {
            "level": "Mineur", "code": "IO", "entity": "report",
            "message": f"Could not write Excel report: {type(e).__name__}: {e}",
        })

    verdict = _results_to_canonical_verdict(results, tool_id)
    # Surface the Tier 1 emit-mapping outcome so the dashboard run log and
    # the JSON verdict tell the reviewer what file to edit next.
    if emit_status:
        meta = verdict.setdefault("meta", {})
        meta["emit_mapping"] = {
            "path":   args.emit_mapping,
            "status": emit_status,
            "auto":   emit_was_auto,
        }
    if mapping_summary.get("total"):
        verdict.setdefault("meta", {})["mapping_summary"] = mapping_summary
    return verdict


if __name__ == "__main__":
    main()
