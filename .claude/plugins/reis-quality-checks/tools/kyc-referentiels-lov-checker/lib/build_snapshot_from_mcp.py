# -*- coding: utf-8 -*-
"""
build_snapshot_from_mcp.py — Helper to serialize MCP query results into the
snapshot JSON expected by lov_config_checker (db mode).

Usage (in the agent workflow):

  1. Agent runs the MCP queries below via `mcp__delivery-db__query_database`.
  2. Agent calls write_snapshot() with each query's `data` list.

MCP queries to run (adjust `{schema}` if not `public`):

  Q_LOV       : SELECT id, name, value, translate, is_enabled
                FROM {schema}.lov ORDER BY id;
  Q_LOV_TAGS  : SELECT id, name, is_enabled
                FROM {schema}.lov_tags ORDER BY id;
  Q_LOV_IN_T  : SELECT lov_id, tags_id FROM {schema}.lov_in_tag;
  Q_TABLES    : SELECT table_name, column_name FROM information_schema.columns
                WHERE table_schema = '{schema}' ORDER BY table_name, ordinal_position;
  Q_EXTRA     : One SELECT per extra table needed by resolution (run lazily
                after Phase 2 determines which tables to fetch).
"""

from __future__ import annotations

import json
from pathlib import Path


def build_tables_catalog(columns_rows: list[dict]) -> dict[str, list[str]]:
    """Convert information_schema.columns rows into {table: [columns]}."""
    out: dict[str, list[str]] = {}
    for r in columns_rows:
        out.setdefault(r["table_name"], []).append(r["column_name"])
    return out


def write_snapshot(path: str,
                   lov: list[dict],
                   lov_tags: list[dict],
                   lov_in_tag: list[dict],
                   tables_catalog: dict[str, list[str]],
                   extra_tables: dict[str, list[dict]] | None = None) -> None:
    payload = {
        "lov": lov,
        "lov_tags": lov_tags,
        "lov_in_tag": lov_in_tag,
        "tables_catalog": tables_catalog,
        "extra_tables": extra_tables or {},
    }
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
