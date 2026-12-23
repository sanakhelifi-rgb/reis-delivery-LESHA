#!/usr/bin/env python3
"""
REIS Risk Injector
==================
Injects the risk model (levels, entities, values) into the REIS database.
Split out of the monolithic config-loader.py; CLIENT-AGNOSTIC — every code,
label, band, weight and value is read from the CSVs, which are produced from an
Olfa SFD. Nothing about any specific client is hardcoded here.

Targets: risk_level, risk_entity, risk_value.

CSV contracts (headers; DictReader, so column order is free):
  levels    name,label,risk_level_start,risk_level_end,risk_level_value,color
  entities  name,label,coef[,format]                 # format defaults 'enumerated'
  values    name,value,entity,risk_level[,risk_entity_type][,risk_score]

Usage:
  # one part at a time
  python scripts/inject-risk.py levels   risk-levels.csv   [--reset] [--dry-run]
  python scripts/inject-risk.py entities risk-entities.csv [--dry-run]
  python scripts/inject-risk.py values   risk-values.csv   [--dry-run]

  # all three from a directory, in dependency order (levels+entities -> values)
  python scripts/inject-risk.py all modules/kyc/generated/<CLIENT>/csv [--reset] [--dry-run]

Environment:
  DATABASE_URL  PostgreSQL connection string (see reis_inject_common).
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from reis_inject_common import (  # noqa: E402
    read_data, exists, find_file, run_steps, parse_flags, classify, Changes,
)


# Names this run is about to create, populated by the `all` path before values
# are processed. Used only by the dry-run reference check, so it can tell a
# genuine dangling reference from one that resolves once the earlier steps of the
# same run have applied.
_PENDING = {"entities": set(), "levels": set()}


# ==================================================================
# Handlers  (cur, rows, dry_run) -> (inserted/updated, skipped)
# ==================================================================

def inject_risk_levels(cur, rows, dry_run=False, reset=False):
    """Upsert risk levels by name.

    Default: UPDATE ranges/value/color for an existing name, INSERT if new — so
    re-applying the SFD overwrites drift when names match.

    reset=True: if the table already holds exactly the same NUMBER of levels as
    the CSV, overwrite them in id order from the CSV. This repairs levels that
    were renamed/edited in the UI (names no longer match) WITHOUT changing ids,
    so existing risk_value FK links stay valid. Falls back to upsert-by-name if
    counts differ."""
    def _vals(row):
        return (row["name"], row["label"], int(row["risk_level_start"]),
                int(row["risk_level_end"]), int(row["risk_level_value"]), row["color"])

    ch = Changes("levels")
    for row in rows:
        desired = {"label": row["label"],
                   "risk_level_start": int(row["risk_level_start"]),
                   "risk_level_end": int(row["risk_level_end"]),
                   "risk_level_value": int(row["risk_level_value"]),
                   "color": row["color"]}
        action, changes = classify(cur, "risk_level", {"name": row["name"]}, desired)
        ch.add(row["name"], action, changes)

    if dry_run:
        if reset:
            print("      NOTE: --reset overwrites levels in ID ORDER when the counts "
                  "match, so a RENAMED level is repaired in place. The per-name diff "
                  "above will understate that case.")
        ch.render(dry_run=True)
        return ch.touched, ch.unchanged

    if reset:
        cur.execute("SELECT id FROM risk_level ORDER BY id")
        ids = [r[0] for r in cur.fetchall()]
        if len(ids) == len(rows):
            for ex_id, row in zip(ids, rows):
                cur.execute("""
                    UPDATE risk_level SET name=%s, label=%s, risk_level_start=%s,
                        risk_level_end=%s, risk_level_value=%s, color=%s, is_enabled=true
                    WHERE id=%s
                """, _vals(row) + (ex_id,))
            return len(rows), 0
        # counts differ -> fall through to upsert-by-name

    done = 0
    for row in rows:
        cur.execute("SELECT id FROM risk_level WHERE name = %s", (row["name"],))
        if cur.fetchone():
            cur.execute("""
                UPDATE risk_level SET label=%s, risk_level_start=%s, risk_level_end=%s,
                    risk_level_value=%s, color=%s, is_enabled=true WHERE name=%s
            """, (row["label"], int(row["risk_level_start"]), int(row["risk_level_end"]),
                  int(row["risk_level_value"]), row["color"], row["name"]))
        else:
            cur.execute("""
                INSERT INTO risk_level (name, label, risk_level_start, risk_level_end,
                    risk_level_value, color, created_on, is_enabled)
                VALUES (%s, %s, %s, %s, %s, %s, NOW(), true)
            """, _vals(row))
        done += 1
    return done, 0


def inject_risk_entities(cur, rows, dry_run=False):
    """Upsert risk entities by name (else by label, to allow renaming a display
    label into an api-key while keeping the id and its FK links).

    ALWAYS sets `format` (the discriminator the REIS UI requires); defaults to
    'enumerated' for level-based entities. `coef` is a raw coefficient (default
    read from CSV) — NOT a percentage."""
    ch = Changes("entities")
    for row in rows:
        fmt = (row.get("format") or "").strip() or "enumerated"
        coef = float(row.get("coef") or 1.0)
        desired = {"name": row["name"], "label": row["label"],
                   "coef": coef, "format": fmt}

        # Resolve the SAME way the write path does, so the preview cannot
        # disagree with what injection would actually do: by name, else by label
        # (which allows renaming a display label into an api-key while keeping
        # the id and every FK pointing at it).
        cur.execute("SELECT id FROM risk_entity WHERE name = %s", (row["name"],))
        found = cur.fetchone()
        matched_on = "name"
        if not found:
            cur.execute("SELECT id FROM risk_entity WHERE label = %s AND name <> %s",
                        (row["label"], row["name"]))
            found = cur.fetchone()
            matched_on = "label"

        if found:
            action, changes = classify(cur, "risk_entity", {"id": found[0]}, desired)
            if matched_on == "label" and action == "unchanged":
                action, changes = "update", [("name", "(matched by label)", row["name"])]
            ch.add(row["name"], action, changes)
        else:
            ch.add(row["name"], "insert")

        if dry_run:
            continue
        if found:
            cur.execute("""
                UPDATE risk_entity SET name=%s, label=%s, coef=%s, format=%s, is_enabled=true
                WHERE id=%s
            """, (row["name"], row["label"], coef, fmt, found[0]))
        else:
            cur.execute("""
                INSERT INTO risk_entity (name, label, coef, format, is_enabled)
                VALUES (%s, %s, %s, %s, true)
            """, (row["name"], row["label"], coef, fmt))
    ch.render(dry_run=dry_run)
    return ch.touched, ch.unchanged


def inject_risk_values(cur, rows, dry_run=False):
    """Insert risk values per entity using REIS admin-UI's native level-mode.

    Per row (level-mode, how the admin UI writes values):
      - risk_entity_type = row['risk_entity_type'] or 'enumerated'
        (Hibernate discriminator; UI uses 'enumerated', NOT class names)
      - has_risk_score = false ; risk_score = 0.0 (the row's risk_level drives calc)
      - risk_name / risk_formula = '' (empty string, not NULL — matches the UI)
      - risk_level_id resolved by the row's risk_level name; if absent, derived
        from risk_score via risk_level_start/end ranges.
      - risk_entity_id resolved by the row's entity name.
    ON CONFLICT DO NOTHING keeps re-runs idempotent."""
    # What already exists, fetched ONCE. Per-row existence checks would be 1300+
    # round-trips on a real risk model; this is a single query.
    # It matters because the INSERT below is ON CONFLICT DO NOTHING: a row that
    # already exists is a silent NO-OP, so counting it as "inserted" overstates
    # what the run does.
    cur.execute("""
        SELECT e.name, v.value FROM risk_value v
        JOIN risk_entity e ON e.id = v.risk_entity_id
    """)
    live_pairs = {(r[0], r[1]) for r in cur.fetchall()}

    ch = Changes("values")
    inserted = 0
    for row in rows:
        entity_type = row.get("risk_entity_type") or "enumerated"
        risk_level = row.get("risk_level")
        key = f"{row.get('entity')}/{row.get('value')}"
        if (row.get("entity"), row.get("value")) in live_pairs:
            ch.add(key, "unchanged")
        else:
            ch.add(key, "insert")
        if dry_run:
            # A dry run must MEAN something. Resolving nothing and reporting
            # "N inserted, 0 skipped" gave false confidence: the run below would
            # then abort on a NOT NULL violation for risk_entity_id, after the
            # consultant had already been told it was fine.
            # So resolve the same references the real path does, and report any
            # row that would fail as skipped rather than counting it as good.
            entity = row.get("entity")
            if entity not in _PENDING["entities"]:
                cur.execute("SELECT id FROM risk_entity WHERE name = %s", (entity,))
                if cur.fetchone() is None:
                    ch.skip(key, f"entity '{entity}' exists neither in the database "
                                 f"nor in this run's entities CSV — WOULD FAIL")
                    continue
            if risk_level and risk_level not in _PENDING["levels"]:
                cur.execute("SELECT id FROM risk_level WHERE name = %s", (risk_level,))
                if cur.fetchone() is None:
                    ch.skip(key, f"risk level '{risk_level}' exists neither in the "
                                 f"database nor in this run's levels CSV — WOULD FAIL")
                    continue
            inserted += 1
            continue
        if risk_level:
            cur.execute("""
                INSERT INTO risk_value (
                    name, value, risk_score, risk_entity_type,
                    is_enabled, has_risk_score, risk_entity_id, risk_level_id,
                    risk_name, risk_formula)
                VALUES (%s, %s, 0.0, %s, true, false,
                        (SELECT id FROM risk_entity WHERE name = %s),
                        (SELECT id FROM risk_level  WHERE name = %s),
                        '', '')
                ON CONFLICT DO NOTHING
            """, (row["name"], row["value"], entity_type, row["entity"], risk_level))
        else:
            score = float(row.get("risk_score") or 0)
            cur.execute("""
                INSERT INTO risk_value (
                    name, value, risk_score, risk_entity_type,
                    is_enabled, has_risk_score, risk_entity_id, risk_level_id,
                    risk_name, risk_formula)
                VALUES (%s, %s, 0.0, %s, true, false,
                        (SELECT id FROM risk_entity WHERE name = %s),
                        (SELECT id FROM risk_level
                         WHERE %s BETWEEN risk_level_start AND risk_level_end LIMIT 1),
                        '', '')
                ON CONFLICT DO NOTHING
            """, (row["name"], row["value"], entity_type, row["entity"], score))
        inserted += cur.rowcount
    ch.render(dry_run=dry_run)
    return len(ch.insert), ch.unchanged


# ==================================================================
# CLI
# ==================================================================

SUBTYPES = {
    "levels":   (inject_risk_levels,   ["risk-levels.csv", "risk_levels.csv"]),
    "entities": (inject_risk_entities, ["risk-entities.csv", "risk_entities.csv"]),
    "values":   (inject_risk_values,   ["risk-values.csv", "risk_values.csv"]),
}
# Dependency order: levels + entities must exist before values (FK by name).
ORDER = ["levels", "entities", "values"]


def _wrap(subtype, reset):
    """Bind reset into the levels handler so run_steps sees a uniform signature."""
    handler = SUBTYPES[subtype][0]
    if subtype == "levels":
        return lambda cur, rows, dry_run: handler(cur, rows, dry_run, reset)
    return handler


def main():
    argv, dry_run, reset = parse_flags(sys.argv[1:])
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return
    if len(argv) < 2:
        print("Usage: inject-risk.py <levels|entities|values|all> <file-or-dir> [--reset] [--dry-run]")
        sys.exit(1)

    subtype, target = argv[0], argv[1]
    if dry_run:
        print("  Mode: DRY RUN (no commit)")

    if subtype == "all":
        directory = Path(target)
        if not directory.is_dir():
            print(f"ERROR: '{target}' is not a directory (use with 'all').")
            sys.exit(1)
        steps = []
        for st in ORDER:
            f = find_file(directory, SUBTYPES[st][1])
            if not f:
                print(f"  {st:<16} (no file found — skipped)")
                continue
            data = read_data(f)
            # Tell the dry-run reference check what THIS run will create before
            # values are reached. Without it, a first-time install would report
            # every value as failing simply because its entity is not in the
            # database yet — a false alarm that would train people to ignore
            # the check.
            if st == "entities":
                _PENDING["entities"] = {r["name"] for r in data if r.get("name")}
            elif st == "levels":
                _PENDING["levels"] = {r["name"] for r in data if r.get("name")}
            steps.append((st, _wrap(st, reset), data))
        if not steps:
            print("ERROR: no risk CSVs found in directory.")
            sys.exit(1)
        print(f"Injecting risk model from {directory} ...")
        ins, skip = run_steps(steps, dry_run=dry_run)
        print(f"Done: {ins} to apply, {skip} unchanged.")
        return

    if subtype not in SUBTYPES:
        print(f"ERROR: unknown subtype '{subtype}'. Use: levels | entities | values | all")
        sys.exit(1)

    filepath = Path(target)
    if not filepath.exists():
        print(f"ERROR: file not found: {filepath}")
        sys.exit(1)
    print(f"Injecting risk {subtype} from {filepath} ...")
    ins, skip = run_steps([(subtype, _wrap(subtype, reset), read_data(filepath))], dry_run=dry_run)
    print(f"Done: {ins} to apply, {skip} unchanged.")


if __name__ == "__main__":
    main()
