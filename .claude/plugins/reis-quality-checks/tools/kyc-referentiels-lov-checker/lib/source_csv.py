# -*- coding: utf-8 -*-
"""
source_csv.py — Load Reis LOV data from CSV exports.

Produces the same snapshot shape as source_db.load_snapshot, so the rest of
the pipeline is source-agnostic.
"""

from __future__ import annotations

import csv
from pathlib import Path


def _parse_bool(v):
    if v is None:
        return None
    s = str(v).strip().lower()
    if s in ("true", "t", "1", "yes", "y", "o", "oui"):
        return True
    if s in ("false", "f", "0", "no", "n", "non"):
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


def _load_csv(path: str) -> list[dict]:
    with open(path, "r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        return [dict(row) for row in reader]


def build_snapshot(lov_csv: str, lov_tags_csv: str, lov_in_tag_csv: str,
                   extra_table_csvs: dict[str, str] | None = None) -> dict:
    """Build the same snapshot structure as source_db.load_snapshot.

    `extra_table_csvs`: optional dict mapping table_name -> csv path.
    The first row of each CSV is used to populate tables_catalog (column list).
    """
    lov_raw = _load_csv(lov_csv)
    lov = [{
        "id": _parse_num(r.get("id")),
        "name": (r.get("name") or "").strip(),
        "value": (r.get("value") or "").strip(),
        "translate": (r.get("translate") or "").strip(),
        "is_enabled": _parse_bool(r.get("is_enabled")),
    } for r in lov_raw if r.get("id")]

    tags_raw = _load_csv(lov_tags_csv)
    lov_tags = [{
        "id": _parse_num(r.get("id")),
        "name": (r.get("name") or "").strip(),
        "is_enabled": _parse_bool(r.get("is_enabled")),
    } for r in tags_raw if r.get("id")]

    lit_raw = _load_csv(lov_in_tag_csv)
    lov_in_tag = [{
        "lov_id":  _parse_num(r.get("lov_id")),
        "tags_id": _parse_num(r.get("tags_id")),
    } for r in lit_raw if r.get("lov_id")]

    tables_catalog: dict[str, list[str]] = {}
    extra_tables: dict[str, list[dict]] = {}
    for tname, path in (extra_table_csvs or {}).items():
        rows = _load_csv(path)
        if not rows:
            tables_catalog[tname] = []
            extra_tables[tname] = []
            continue
        tables_catalog[tname] = list(rows[0].keys())
        # Parse is_enabled as bool if present; leave other fields as strings
        parsed = []
        for r in rows:
            rec = dict(r)
            if "is_enabled" in rec:
                rec["is_enabled"] = _parse_bool(rec["is_enabled"])
            if "id" in rec:
                rec["id"] = _parse_num(rec["id"])
            parsed.append(rec)
        extra_tables[tname] = parsed

    return {
        "lov": lov,
        "lov_tags": lov_tags,
        "lov_in_tag": lov_in_tag,
        "tables_catalog": tables_catalog,
        "extra_tables": extra_tables,
    }


def parse_extra_table_arg(specs: list[str]) -> dict[str, str]:
    """Parse `--extra-table-csv name=path` arguments into a dict."""
    out: dict[str, str] = {}
    for spec in specs or []:
        if "=" not in spec:
            raise ValueError(f"--extra-table-csv expects NAME=PATH, got: {spec!r}")
        name, path = spec.split("=", 1)
        if not Path(path).exists():
            raise FileNotFoundError(f"Extra table CSV not found: {path}")
        out[name.strip()] = path.strip()
    return out
