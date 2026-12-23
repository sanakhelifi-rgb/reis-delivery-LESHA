# -*- coding: utf-8 -*-
"""
source_csv.py — Load risk_entity / risk_value / risk_level from CSV exports
============================================================================
Parses the CSV exports produced by `COPY (SELECT …) TO STDOUT WITH CSV HEADER`
on the Reis KYC database.

Returns a normalized snapshot dict compatible with source_db.py output.
"""

import csv
from pathlib import Path


def _parse_bool(v):
    if v is None:
        return None
    s = str(v).strip().lower()
    if s in ("true", "t", "1", "yes", "y"):
        return True
    if s in ("false", "f", "0", "no", "n"):
        return False
    return None


def _parse_num(v):
    if v is None or v == "":
        return None
    try:
        f = float(v)
        return int(f) if f.is_integer() else f
    except (TypeError, ValueError):
        return None


def _load_csv(path: Path) -> list[dict]:
    with open(path, "r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        return [dict(row) for row in reader]


def load_risk_entity(path: Path) -> list[dict]:
    rows = _load_csv(path)
    out = []
    for r in rows:
        if not r.get("id"):
            continue
        out.append({
            "id":           _parse_num(r.get("id")),
            "name":         (r.get("name") or "").strip(),
            "label":        (r.get("label") or "").strip(),
            "coef":         _parse_num(r.get("coef")),
            "format":       (r.get("format") or "").strip(),
            "is_enabled":   _parse_bool(r.get("is_enabled")),
            "min_interval": _parse_num(r.get("min_interval")),
            "max_interval": _parse_num(r.get("max_interval")),
        })
    return out


def load_risk_value(path: Path) -> list[dict]:
    rows = _load_csv(path)
    out = []
    for r in rows:
        if not r.get("id"):
            continue
        out.append({
            "id":                r.get("id"),
            "risk_entity_id":    _parse_num(r.get("risk_entity_id")),
            "risk_entity_type":  (r.get("risk_entity_type") or "").strip(),
            "name":              (r.get("name") or "").strip(),
            "value":             (r.get("value") or "").strip(),
            "risk_level_id":     _parse_num(r.get("risk_level_id")),
            "is_enabled":        _parse_bool(r.get("is_enabled")),
            "start_interval":    _parse_num(r.get("start_interval")),
            "end_interval":      _parse_num(r.get("end_interval")),
            "risk_formula":      (r.get("risk_formula") or "").strip(),
            "risk_score":        _parse_num(r.get("risk_score")),
            "has_risk_score":    _parse_bool(r.get("has_risk_score")),
            "risk_entity_category_id": _parse_num(r.get("risk_entity_category_id")),
        })
    return out


def load_risk_level(path: Path | None) -> list[dict]:
    if path is None or not Path(path).exists():
        return []
    rows = _load_csv(path)
    out = []
    for r in rows:
        if not r.get("id"):
            continue
        out.append({
            "id":    _parse_num(r.get("id")),
            "name":  (r.get("name") or r.get("code") or "").strip(),
            # Emit `code` too so build_risk_level_map()'s Pass 0 (deterministic
            # code match) works for CSV runs, keeping them in parity with the DB
            # loader instead of falling back to order-based matching.
            "code":  (r.get("code") or "").strip(),
            # DB column is `risk_level_value`; accept the plain `value` too so
            # both a raw table dump and a hand-made CSV work.
            "value": _parse_num(r.get("value") if r.get("value") is not None
                                else r.get("risk_level_value")),
        })
    return out


def load_snapshot(entity_csv: str, value_csv: str, level_csv: str | None = None) -> dict:
    return {
        "risk_entity": load_risk_entity(Path(entity_csv)),
        "risk_value":  load_risk_value(Path(value_csv)),
        "risk_level":  load_risk_level(Path(level_csv) if level_csv else None),
    }
