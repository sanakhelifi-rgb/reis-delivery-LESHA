#!/usr/bin/env python3
"""
REIS LOV Injector
=================
Injects Lists of Values (dropdown options) into the REIS database.
Split out of the monolithic config-loader.py; CLIENT-AGNOSTIC — tags, values and
labels are read from the CSV, which is produced from an Olfa SFD / the client's
reference data. Nothing about any specific client is hardcoded here.

Targets: lov, lov_tags, lov_in_tag  (a value is a `lov` row linked to a `lov_tags`
row via the `lov_in_tag` junction).

CSV contract (headers; DictReader, so column order is free):
  lov   tag,name,value[,translate]
        tag        = lov_tags.name (the category a form field fetches: /lov/fetch/<tag>)
        name       = display label (primary language)
        value      = code stored on the record / referenced by risk values
        translate  = optional secondary-language label (left NULL if absent)

Usage:
  python scripts/inject-lov.py lov.csv                         [--dry-run]
  python scripts/inject-lov.py modules/kyc/generated/<CLIENT>/csv [--dry-run]   # finds *lov.csv

Environment:
  DATABASE_URL  PostgreSQL connection string (see reis_inject_common).
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from reis_inject_common import (  # noqa: E402
    read_data, find_file, run_steps, parse_flags,
)


# ==================================================================
# Handler  (cur, rows, dry_run) -> (inserted, skipped)
# ==================================================================

def _get_or_create_tag(cur, tag):
    cur.execute("SELECT id FROM lov_tags WHERE name = %s", (tag,))
    r = cur.fetchone()
    if r:
        return r[0]
    cur.execute("INSERT INTO lov_tags (name, created_on, is_enabled) VALUES (%s, NOW(), true) RETURNING id", (tag,))
    return cur.fetchone()[0]


def _get_or_create_lov(cur, name, value, translate):
    """Find lov by (name, value); create if missing. Returns (id, is_new)."""
    cur.execute("SELECT id FROM lov WHERE name = %s AND value = %s", (name, value))
    r = cur.fetchone()
    if r:
        if translate:
            cur.execute("UPDATE lov SET translate = %s WHERE id = %s", (translate, r[0]))
        return r[0], False
    cur.execute("""
        INSERT INTO lov (name, value, translate, created_on, is_enabled)
        VALUES (%s, %s, %s, NOW(), true) RETURNING id
    """, (name, value, translate))
    return cur.fetchone()[0], True


def inject_lov(cur, rows, dry_run=False):
    """Idempotent LOV load: get-or-create each tag, get-or-create each value, then
    ensure the (lov, tag) link exists. Re-runs are no-ops; a value may belong to
    several tags. `translate` backfilled when provided."""
    if dry_run:
        # Nothing here can dangle (every tag/value/link is get-or-create), so the
        # useful signal is WHAT CHANGES: values added to a tag people already use
        # are what alters behaviour for users mid-flight.
        new_tags, new_vals, new_links = set(), 0, 0
        touched = 0     # rows that would cause ANY write
        for row in rows:
            tag, value = (row.get("tag") or "").strip(), (row.get("value") or "").strip()
            if not tag or not value:
                continue
            cur.execute("SELECT id FROM lov_tags WHERE name = %s", (tag,))
            tr = cur.fetchone()
            if tr is None:
                new_tags.add(tag); new_vals += 1; new_links += 1; touched += 1
                continue
            cur.execute("SELECT id FROM lov WHERE value = %s", (value,))
            vr = cur.fetchone()
            if vr is None:
                new_vals += 1; new_links += 1; touched += 1
                continue
            cur.execute("SELECT 1 FROM lov_in_tag WHERE lov_id=%s AND tags_id=%s", (vr[0], tr[0]))
            if cur.fetchone() is None:
                new_links += 1; touched += 1
        print(f"    {len(new_tags)} new tag(s), {new_vals} new value(s), "
              f"{new_links} new link(s); the rest already match")
        if new_tags:
            print(f"    new tags: {', '.join(sorted(new_tags))}")
        # Return what would actually be WRITTEN, not how many CSV rows were read.
        # Returning len(rows) made the roll-up line contradict the detail line
        # right above it ("0 new ... the rest already match" vs "22 to apply").
        # Found 2026-07-29 running /config:lov against a live install.
        return touched, len(rows) - touched
    tag_ids = {}
    inserted = 0
    for row in rows:
        tag, name, value = row["tag"], row["name"], row["value"]
        translate = (row.get("translate") or "").strip() or None
        if tag not in tag_ids:
            tag_ids[tag] = _get_or_create_tag(cur, tag)
        lov_id, is_new = _get_or_create_lov(cur, name, value, translate)
        cur.execute("SELECT 1 FROM lov_in_tag WHERE lov_id = %s AND tags_id = %s", (lov_id, tag_ids[tag]))
        if not cur.fetchone():
            cur.execute("INSERT INTO lov_in_tag (lov_id, tags_id) VALUES (%s, %s)", (lov_id, tag_ids[tag]))
        inserted += 1 if is_new else 0
    return inserted, len(rows) - inserted


# ==================================================================
# CLI
# ==================================================================

CANDIDATES = ["lov.csv", "04-lov.csv", "lov_values.csv"]


def main():
    argv, dry_run, _reset = parse_flags(sys.argv[1:])
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return

    target = Path(argv[0])
    if target.is_dir():
        f = find_file(target, CANDIDATES)
        if not f:
            print(f"ERROR: no LOV CSV found in {target} (looked for {CANDIDATES}).")
            sys.exit(1)
    else:
        f = target
        if not f.exists():
            print(f"ERROR: file not found: {f}")
            sys.exit(1)

    if dry_run:
        print("  Mode: DRY RUN (no commit)")
    print(f"Injecting LOV from {f} ...")
    ins, skip = run_steps([("lov", inject_lov, read_data(f))], dry_run=dry_run)
    print(f"Done: {ins} inserted, {skip} skipped (existing).")


if __name__ == "__main__":
    main()
