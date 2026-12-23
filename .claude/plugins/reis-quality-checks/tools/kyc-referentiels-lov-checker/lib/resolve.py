# -*- coding: utf-8 -*-
"""
resolve.py — Phase 2 : resolve Reis source for each discovered LOV.

Chain of strategies R1 → R5:
  R1  OVERRIDE        — explicit user mapping JSON
  R2  LOV_TAG_FUZZY   — fuzzy match sheet_name vs lov_tags.name
  R3  TABLE_FUZZY     — fuzzy match sheet_name vs information_schema.tables
  R4  HINT_CATALOG    — curated catalog in data/lov_source_hints.json
  R5  NONE            — not resolved; suggest top-3 candidates

Each LOV → ResolvedSource (or None when unresolved).
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path

from fuzzy import jaccard, tokens_fr


# ── Data model ────────────────────────────────────────────────────────────────

@dataclass
class ResolvedSource:
    kind: str                    # "lov_tag" | "table"
    tag: str | None = None       # when kind == "lov_tag"
    table: str | None = None     # when kind == "table"
    code_col: str | None = None
    label_col: str | None = None
    is_enabled_col: str | None = None  # for tables that expose activation


@dataclass
class ResolutionResult:
    sheet_name: str
    strategy: str                # "R1_OVERRIDE" | "R2_LOV_TAG" | "R3_TABLE" | "R4_HINT" | "R5_NONE"
    confidence: float            # 0.0–1.0
    source: ResolvedSource | None = None
    candidates: list[str] = field(default_factory=list)  # top suggestions when R5
    note: str = ""


# ── Heuristics for table column detection ─────────────────────────────────────

_CODE_COL_PREFERENCES = ["code", "value", "key", "ref", "name"]
_LABEL_COL_PREFERENCES = ["label", "name", "description", "libelle", "libellé",
                          "translate"]


def _pick_column(columns: list[str], preferences: list[str]) -> str | None:
    """Pick the first matching column (case-insensitive) from a preference list."""
    lower = {c.lower(): c for c in columns}
    for pref in preferences:
        if pref in lower:
            return lower[pref]
    return None


# ── Strategies ────────────────────────────────────────────────────────────────

def _r1_override(sheet_name: str, override: dict) -> ResolutionResult | None:
    """Override semantics:
      • status == 'rejected'       → authoritative "no mapping" (R1_OVERRIDE, source=None)
      • source in {'lov_tag','table'} → authoritative mapping (R1_OVERRIDE, ResolvedSource)
      • anything else (e.g. source=null + status in {'to_review','auto_accepted'})
                                   → entry has no decision, fall through to R2–R5
    """
    entry = override.get("sheets", {}).get(sheet_name) if override else None
    if not entry:
        return None
    if entry.get("status") == "rejected":
        return ResolutionResult(
            sheet_name=sheet_name,
            strategy="R1_OVERRIDE",
            confidence=1.0,
            source=None,
            note=entry.get("note", "Explicitly rejected by reviewer"),
        )
    src_kind = entry.get("source")
    if src_kind == "lov_tag":
        if not entry.get("tag"):
            return None
        source = ResolvedSource(kind="lov_tag", tag=entry["tag"])
    elif src_kind == "table":
        if not entry.get("table") or not entry.get("code_col") or not entry.get("label_col"):
            return None
        source = ResolvedSource(
            kind="table",
            table=entry["table"],
            code_col=entry["code_col"],
            label_col=entry["label_col"],
            is_enabled_col=entry.get("is_enabled_col", "is_enabled"),
        )
    else:
        return None
    return ResolutionResult(
        sheet_name=sheet_name,
        strategy="R1_OVERRIDE",
        confidence=1.0,
        source=source,
        note=entry.get("note", ""),
    )


def _r2_lov_tag_fuzzy(sheet_name: str, lov_tags: list[str],
                      min_score: float = 0.5) -> ResolutionResult | None:
    if not lov_tags:
        return None
    sheet_toks = tokens_fr(sheet_name)
    best, best_score = None, 0.0
    for tag in lov_tags:
        s = jaccard(sheet_toks, tokens_fr(tag))
        if s > best_score:
            best_score, best = s, tag
    if best and best_score >= min_score:
        return ResolutionResult(
            sheet_name=sheet_name,
            strategy="R2_LOV_TAG",
            confidence=round(best_score, 2),
            source=ResolvedSource(kind="lov_tag", tag=best),
        )
    return None


def _r3_table_fuzzy(sheet_name: str, tables: dict[str, list[str]],
                    min_score: float = 0.5) -> ResolutionResult | None:
    """tables = {table_name: [column names...]}."""
    if not tables:
        return None
    sheet_toks = tokens_fr(sheet_name)
    best, best_score = None, 0.0
    for tname in tables:
        s = jaccard(sheet_toks, tokens_fr(tname))
        if s > best_score:
            best_score, best = s, tname
    if best and best_score >= min_score:
        cols = tables[best]
        code = _pick_column(cols, _CODE_COL_PREFERENCES)
        label = _pick_column(cols, _LABEL_COL_PREFERENCES)
        if not code or not label:
            return None
        return ResolutionResult(
            sheet_name=sheet_name,
            strategy="R3_TABLE",
            confidence=round(best_score, 2),
            source=ResolvedSource(
                kind="table", table=best,
                code_col=code, label_col=label,
                is_enabled_col="is_enabled" if "is_enabled" in cols else None,
            ),
        )
    return None


def _r4_hint_catalog(sheet_name: str, hints: list[dict],
                     lov_tags: list[str],
                     tables: dict[str, list[str]],
                     min_score: float = 0.5) -> ResolutionResult | None:
    if not hints:
        return None
    sheet_toks = tokens_fr(sheet_name)

    # 1) Find the best-matching hint by alias Jaccard
    best_hint, best_score = None, 0.0
    for h in hints:
        for alias in h.get("aliases", []):
            s = jaccard(sheet_toks, tokens_fr(alias))
            if s > best_score:
                best_score, best_hint = s, h
    if not best_hint or best_score < min_score:
        return None

    src = best_hint.get("source", {})
    kind = src.get("kind")
    # 2) Verify the candidate actually exists in the current snapshot
    if kind == "lov_tag":
        for tag in src.get("tag_candidates", []):
            if tag in lov_tags:
                return ResolutionResult(
                    sheet_name=sheet_name,
                    strategy="R4_HINT",
                    confidence=round(best_score, 2),
                    source=ResolvedSource(kind="lov_tag", tag=tag),
                )
    elif kind == "table":
        for tname in src.get("table_candidates", []):
            if tname in tables:
                cols = tables[tname]
                code = _pick_column(
                    cols,
                    src.get("code_col_candidates", []) + _CODE_COL_PREFERENCES,
                )
                label = _pick_column(
                    cols,
                    src.get("label_col_candidates", []) + _LABEL_COL_PREFERENCES,
                )
                if code and label:
                    return ResolutionResult(
                        sheet_name=sheet_name,
                        strategy="R4_HINT",
                        confidence=round(best_score, 2),
                        source=ResolvedSource(
                            kind="table", table=tname,
                            code_col=code, label_col=label,
                            is_enabled_col="is_enabled" if "is_enabled" in cols else None,
                        ),
                    )
    return None


def _r5_suggestions(sheet_name: str, lov_tags: list[str],
                    tables: dict[str, list[str]], top_k: int = 3) -> list[str]:
    sheet_toks = tokens_fr(sheet_name)
    scored: list[tuple[float, str]] = []
    for tag in lov_tags:
        s = jaccard(sheet_toks, tokens_fr(tag))
        if s > 0:
            scored.append((s, f"lov_tag:{tag}"))
    for tname in tables:
        s = jaccard(sheet_toks, tokens_fr(tname))
        if s > 0:
            scored.append((s, f"table:{tname}"))
    scored.sort(reverse=True)
    return [name for _, name in scored[:top_k]]


# ── Top-level resolver ────────────────────────────────────────────────────────

def load_hints(hints_path: str | None) -> list[dict]:
    if not hints_path:
        default = Path(__file__).parent.parent / "data" / "lov_source_hints.json"
        hints_path = str(default)
    try:
        with open(hints_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data.get("hints", [])
    except (FileNotFoundError, json.JSONDecodeError):
        return []


def _parse_referentiel_name(name: str | None) -> tuple[str, str] | None:
    """Parse composite "lov_tag:<tag>" or "table:<tbl>" into (kind, target)."""
    if not name:
        return None
    if name.startswith("lov_tag:"):
        return ("lov_tag", name[len("lov_tag:"):])
    if name.startswith("table:"):
        return ("table", name[len("table:"):])
    return None


def load_override(override_path: str | None) -> dict:
    """Load a mapping JSON. Supports two shapes:

      • Flat (preferred — the shape `emit_mapping_json` writes):
        { "mappings": [{"sfd_api_key": "<sheet>",
                        "referentiel_name": "lov_tag:foo"|"table:bar",
                        "referentiel_label"?, "status", "note"?, "strategy"?,
                        "confidence"?, "code_col"?, "label_col"?,
                        "is_enabled_col"?}, ...] }

      • Sheets (legacy, Python-native):
        { "sheets": { "<sheet>": {"source": "lov_tag"|"table", "tag"|"table",
                                   "code_col"?, "label_col"?, ...} } }

    Returns the sheets-keyed shape for internal consumption. Accepts the
    current `referentiel_name` field name AND the legacy `db_name` so
    mapping files reviewers edited before the rename still load cleanly.
    """
    if not override_path:
        return {}
    try:
        with open(override_path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}
    if "sheets" in data and isinstance(data["sheets"], dict):
        return data
    if "mappings" in data and isinstance(data["mappings"], list):
        sheets: dict[str, dict] = {}
        for m in data["mappings"]:
            key = m.get("sfd_api_key") or m.get("sheet_name")
            if not key:
                continue
            entry: dict = {
                "status":     m.get("status", "to_review"),
                "strategy":   m.get("strategy", ""),
                "confidence": m.get("confidence", 0.0),
                "note":       m.get("note", ""),
            }
            # Prefer the current field name; fall back to legacy `db_name`.
            ref_name = m.get("referentiel_name")
            if ref_name is None:
                ref_name = m.get("db_name")
            parsed = _parse_referentiel_name(ref_name)
            if parsed:
                kind, target = parsed
                entry["source"] = kind
                if kind == "lov_tag":
                    entry["tag"] = target
                else:
                    entry["table"] = target
                    entry["code_col"]       = m.get("code_col")
                    entry["label_col"]      = m.get("label_col")
                    entry["is_enabled_col"] = m.get("is_enabled_col", "is_enabled")
            else:
                entry["source"] = None
            sheets[key] = entry
        return {"sheets": sheets}
    return {}


def resolve_all(sheet_names: list[str],
                lov_tags: list[str],
                tables: dict[str, list[str]],
                hints: list[dict],
                override: dict) -> list[ResolutionResult]:
    out: list[ResolutionResult] = []
    for sheet in sheet_names:
        r = (_r1_override(sheet, override)
             or _r2_lov_tag_fuzzy(sheet, lov_tags)
             or _r3_table_fuzzy(sheet, tables)
             or _r4_hint_catalog(sheet, hints, lov_tags, tables))
        if r is None:
            r = ResolutionResult(
                sheet_name=sheet,
                strategy="R5_NONE",
                confidence=0.0,
                candidates=_r5_suggestions(sheet, lov_tags, tables),
            )
        out.append(r)
    return out


def emit_mapping_json(results: list[ResolutionResult], path: str,
                      project: str = "", force: bool = False,
                      lov_tags: list[str] | None = None,
                      tables: dict[str, list[str]] | None = None) -> str:
    """Emit the mapping JSON. Each entry pairs an SFD LOV sheet with the
    referentiel target in Reis (either a `lov_tag:<tag>` filter on the `lov`
    table or a dedicated `table:<name>`).

    Safe-by-default: if `path` already exists, leave it untouched (the reviewer
    may have edited it) and return a status string; only overwrite when
    `force=True`. Mirrors the kyc-risk-entity-config-checker convention.

    When `lov_tags` and/or `tables` are provided, the JSON also carries a
    flat `available_referentiels: ["lov_tag:t1", "table:T1", ...]` list at
    the top level. The dashboard's MappingReviewPanel reads it to populate
    its autocomplete dropdown with every Reis-side referentiel target —
    not just the ones currently auto-matched. Lighter shape than the old
    `orphan_db` section we removed, same use case.

    Returns a one-line status string suitable for printing.
    """
    from datetime import datetime
    from pathlib import Path

    target = Path(path)
    if target.exists() and not force:
        return f"SKIPPED (file exists) — {path}. Use --force-emit to overwrite."

    mappings: list[dict] = []
    for r in results:
        ref_name: str | None = None
        ref_label: str | None = None
        extra: dict = {}
        if r.source:
            if r.source.kind == "lov_tag":
                ref_name = f"lov_tag:{r.source.tag}"
                ref_label = f"tag '{r.source.tag}' (lov)"
            else:
                ref_name = f"table:{r.source.table}"
                ref_label = f"table '{r.source.table}' ({r.source.code_col} / {r.source.label_col})"
                extra["code_col"]       = r.source.code_col
                extra["label_col"]      = r.source.label_col
                extra["is_enabled_col"] = r.source.is_enabled_col or "is_enabled"
        entry: dict = {
            "sfd_api_key":       r.sheet_name,
            "sfd_label":         r.sheet_name,
            "referentiel_name":  ref_name,
            "referentiel_label": ref_label,
            "status":            "auto_accepted" if r.source else "to_review",
            "strategy":          r.strategy,
            "confidence":        r.confidence,
            "note":              r.note or "",
            **extra,
        }
        if not r.source and r.candidates:
            entry["candidates"] = r.candidates
        mappings.append(entry)

    available: list[str] = []
    for t in (lov_tags or []):
        if t:
            available.append(f"lov_tag:{t}")
    for tname in (tables or {}):
        if tname:
            available.append(f"table:{tname}")
    available = sorted(set(available))

    payload = {
        "project":       project,
        "generated_at":  datetime.now().isoformat(timespec="seconds"),
        "instructions": [
            "Each entry maps an SFD LOV sheet to its referentiel target in the Reis database.",
            "`referentiel_name` is either 'lov_tag:<tag>' (filter on the `lov` table) or 'table:<name>' (dedicated referentiel table).",
            "Edit each mapping: set 'status' to 'validated' or 'rejected'.",
            "To override the match, change `referentiel_name`. Set it to null to declare explicitly unmatched.",
            "Then re-run the checker with --mapping-json <this-file> (WITHOUT --emit-mapping).",
            "--emit-mapping writes a fresh template; it does NOT load user edits.",
            "Re-running with --emit-mapping would overwrite this file — use --force-emit only if that is intended.",
        ],
        "mappings": mappings,
        "available_referentiels": available,
    }
    target.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    return f"WRITTEN — {path}"
