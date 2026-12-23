# -*- coding: utf-8 -*-
"""
source_db.py — Load Reis snapshot produced from MCP `delivery-db` queries.

Expected JSON layout:

{
  "lov":         [{"id": 1, "name": "...", "value": "...", "translate": null, "is_enabled": true}, ...],
  "lov_tags":    [{"id": 1, "name": "identity_type", "is_enabled": true}, ...],
  "lov_in_tag":  [{"lov_id": 1, "tags_id": 1}, ...],
  "tables_catalog": {
    "agency":         ["id", "code", "name", "is_enabled", ...],
    "client_segment": ["id", "name", "description", "is_enabled", ...]
  },
  "extra_tables": {
    "agency":         [{"id": 1, "code": "001", "name": "...", "is_enabled": true}, ...],
    "client_segment": [{"id": 1, "name": "GIE", "description": "...", "is_enabled": true}, ...]
  }
}
"""

from __future__ import annotations

import json
from pathlib import Path


def load_snapshot(path: str) -> dict:
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    # Defensive defaults
    data.setdefault("lov", [])
    data.setdefault("lov_tags", [])
    data.setdefault("lov_in_tag", [])
    data.setdefault("tables_catalog", {})
    data.setdefault("extra_tables", {})
    return data


# ── Live PostgreSQL fetch (via psycopg2) ──────────────────────────────────────

def _normalize(rows: list[dict]) -> list[dict]:
    """Cast psycopg2 Decimal/numeric to int/float, keep the rest as-is."""
    for r in rows:
        for k, v in list(r.items()):
            if isinstance(v, (bool, int, float, str)) or v is None:
                continue
            if hasattr(v, "is_integer"):
                r[k] = int(v) if v.is_integer() else float(v)
            elif hasattr(v, "__float__"):
                try:
                    f = float(v)
                    r[k] = int(f) if f.is_integer() else f
                except (TypeError, ValueError):
                    r[k] = str(v)
            else:
                r[k] = str(v)
    return rows


def query_base_snapshot(db_url: str, schema: str = "public") -> dict:
    """Hit the live DB and return {lov, lov_tags, lov_in_tag, tables_catalog}.

    `extra_tables` is left empty — call `query_extra_table` per resolved source.
    """
    try:
        import psycopg2
        from psycopg2.extras import RealDictCursor
    except ImportError:
        raise SystemExit("--db-url requires psycopg2. Install with: pip install psycopg2-binary")
    conn = psycopg2.connect(db_url)
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(f'SELECT id, name, value, translate, is_enabled '
                        f'FROM "{schema}".lov ORDER BY id;')
            lov = [dict(r) for r in cur.fetchall()]
            cur.execute(f'SELECT id, name, is_enabled '
                        f'FROM "{schema}".lov_tags ORDER BY id;')
            lov_tags = [dict(r) for r in cur.fetchall()]
            cur.execute(f'SELECT lov_id, tags_id FROM "{schema}".lov_in_tag;')
            lov_in_tag = [dict(r) for r in cur.fetchall()]
            cur.execute(
                "SELECT table_name, column_name FROM information_schema.columns "
                "WHERE table_schema = %s ORDER BY table_name, ordinal_position;",
                (schema,),
            )
            col_rows = [dict(r) for r in cur.fetchall()]
    finally:
        conn.close()
    tables_catalog: dict[str, list[str]] = {}
    for r in col_rows:
        tables_catalog.setdefault(r["table_name"], []).append(r["column_name"])
    return {
        "lov":            _normalize(lov),
        "lov_tags":       _normalize(lov_tags),
        "lov_in_tag":     _normalize(lov_in_tag),
        "tables_catalog": tables_catalog,
        "extra_tables":   {},
        "_db_url":        db_url,
        "_schema":        schema,
    }


def query_extra_table(db_url: str, schema: str, table: str,
                      columns: list[str]) -> list[dict]:
    """Return every row of a specific table, restricted to the given columns.

    Used after Phase 2 resolution to fetch tables identified by R3/R4.
    """
    try:
        import psycopg2
        from psycopg2.extras import RealDictCursor
    except ImportError:
        raise SystemExit("--db-url requires psycopg2. Install with: pip install psycopg2-binary")
    # Sanitize identifiers: only [A-Za-z0-9_] allowed — reject anything else.
    import re
    safe = re.compile(r"^[A-Za-z0-9_]+$")
    if not safe.match(table):
        raise ValueError(f"Unsafe table name: {table!r}")
    for c in columns:
        if not safe.match(c):
            raise ValueError(f"Unsafe column name: {c!r}")
    col_list = ", ".join(f'"{c}"' for c in columns)
    conn = psycopg2.connect(db_url)
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(f'SELECT {col_list} FROM "{schema}"."{table}";')
            rows = [dict(r) for r in cur.fetchall()]
    finally:
        conn.close()
    return _normalize(rows)


# ── View builders ─────────────────────────────────────────────────────────────

def lov_tag_names(snapshot: dict) -> list[str]:
    return [t["name"] for t in snapshot["lov_tags"] if t.get("name")]


def tables_catalog(snapshot: dict) -> dict[str, list[str]]:
    return {name: list(cols) for name, cols in snapshot["tables_catalog"].items()}


def values_by_tag(snapshot: dict, tag_name: str) -> list[dict]:
    """Return [{code, label, translate, is_enabled, id}] for a given LOV tag."""
    tag_id = next((t["id"] for t in snapshot["lov_tags"]
                   if t.get("name") == tag_name), None)
    if tag_id is None:
        return []
    lov_ids = {l["lov_id"] for l in snapshot["lov_in_tag"]
               if l.get("tags_id") == tag_id}
    out = []
    for lov in snapshot["lov"]:
        if lov.get("id") in lov_ids:
            out.append({
                "id":         lov.get("id"),
                "code":       "" if lov.get("value") is None else str(lov["value"]).strip(),
                "label":      "" if lov.get("name") is None else str(lov["name"]).strip(),
                "translate":  "" if lov.get("translate") is None else str(lov["translate"]).strip(),
                "is_enabled": lov.get("is_enabled"),
            })
    return out


def values_by_table(snapshot: dict, table: str,
                    code_col: str, label_col: str,
                    is_enabled_col: str | None = "is_enabled") -> list[dict]:
    rows = snapshot["extra_tables"].get(table, [])
    out = []
    for r in rows:
        code_val = r.get(code_col)
        label_val = r.get(label_col)
        out.append({
            "id":         r.get("id"),
            "code":       "" if code_val is None else str(code_val).strip(),
            "label":      "" if label_val is None else str(label_val).strip(),
            "translate":  "",
            "is_enabled": r.get(is_enabled_col) if is_enabled_col else True,
        })
    return out


# ── Snapshot writer (used by the orchestrator to serialize MCP query results) ─

def write_snapshot(path: str, lov: list[dict], lov_tags: list[dict],
                   lov_in_tag: list[dict], tables_catalog: dict[str, list[str]],
                   extra_tables: dict[str, list[dict]]) -> None:
    payload = {
        "lov": lov,
        "lov_tags": lov_tags,
        "lov_in_tag": lov_in_tag,
        "tables_catalog": tables_catalog,
        "extra_tables": extra_tables,
    }
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
