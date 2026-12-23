#!/usr/bin/env python3
"""
REIS Recertification Injector
============================
Injects recertification frequencies into the REIS database. These drive periodic
KYC review cadence and are typically tied to risk level (e.g. one frequency per
risk band). Split out of the monolithic config-loader.py and made reusable — the
config-loader version HARDCODED every time unit to 3 (months); here the units are
CSV-driven (default 3 = months) so a client using days/years is supported.

Targets: recertification_frequency, recertification_frequency_risk_levels.

The second table is what makes a frequency apply to anyone. REIS picks the customers
of a frequency by the risk levels LINKED to it: without a link the frequency exists,
is listed, and no customer ever becomes due for review. Nothing reports it.

Time-unit enum (verified against the live data): 3 = months (1 = days, 2 = weeks,
4 = years per REIS convention). Defaults to 3 when a *_unit column is blank.

CSV contract (headers; DictReader, so column order is free):
  name,description,first_recertification,periodic_recertification,reconciliation_time
  [,first_recertification_unit,periodic_recertification_unit,reconciliation_time_unit]
  [,client_type,is_constant,risk_level]
    risk_level                              = risk_level.name the frequency applies to, several
                                              separated by ';' (`risk_levels` is accepted too).
                                              The links become EXACTLY these. Blank or absent:
                                              the links already in REIS are kept, and a
                                              frequency that has none stops the run
    *_recertification / reconciliation_time = integer counts
    *_unit                                  = time unit (default 3 = months)
    client_type                             = optional entity filter (blank -> NULL)
    is_constant                             = optional bool (default false)

Usage:
  python scripts/inject-recertification.py recertification.csv                 [--dry-run]
  python scripts/inject-recertification.py modules/kyc/generated/<CLIENT>/csv  [--dry-run]

Environment:
  DATABASE_URL  PostgreSQL connection string (see reis_inject_common).
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from reis_inject_common import (  # noqa: E402
    read_data, find_file, run_steps, parse_flags, exists, classify, Changes,
)

DEFAULT_UNIT = 3  # months


def _int(row, key, default=0):
    v = (row.get(key) or "").strip()
    return int(v) if v else default


def _unit(row, key):
    v = (row.get(key) or "").strip()
    return int(v) if v else DEFAULT_UNIT


def _bool(row, key, default=False):
    v = (row.get(key) or "").strip().lower()
    if v in ("true", "1", "yes"):
        return True
    if v in ("false", "0", "no"):
        return False
    return default


def _wanted_levels(row):
    """Risk level names a row asks for, or None when it names none."""
    raw = row.get("risk_level") or row.get("risk_levels") or ""
    return sorted({v.strip() for v in raw.split(";") if v.strip()}) or None


def _linked_levels(cur, name):
    cur.execute("""SELECT l.name FROM recertification_frequency f
                   JOIN recertification_frequency_risk_levels x ON x.recertification_frequency_id = f.id
                   JOIN risk_level l ON l.id = x.risk_levels_id
                   WHERE f.name = %s ORDER BY l.name""", (name,))
    return sorted(r[0] for r in cur.fetchall())


def _level_ids(cur, rows):
    """{risk level name: id} for every level named in the CSV, and the problems found."""
    wanted = {lvl for row in rows for lvl in (_wanted_levels(row) or [])}
    cur.execute("SELECT name, id FROM risk_level WHERE name = ANY(%s)", (sorted(wanted),))
    found, problems = {}, []
    for name, level_id in cur.fetchall():
        if name in found:
            problems.append(f"risk level '{name}' exists more than once in risk_level")
        found[name] = level_id
    for row in rows:
        for lvl in _wanted_levels(row) or []:
            if lvl not in found:
                problems.append(f"'{row['name']}': risk level '{lvl}' does not exist")
    return found, problems


def _coverage_problems(cur, rows):
    """Frequencies that would apply to nobody, or share their customers with another one.

    Judged on the state AFTER the run: the CSV rows, plus the enabled frequencies it leaves alone.
    A frequency linked to client segments is narrower than its risk level, so it is never called a
    duplicate, and it needs no risk level.
    """
    cur.execute("""SELECT f.name, f.client_type, f.is_enabled IS NOT FALSE,
                          EXISTS (SELECT 1 FROM recertification_frequency_client_segments s
                                   WHERE s.recertification_frequency_id = f.id)
                     FROM recertification_frequency f""")
    live = {name: (client_type, enabled, segments) for name, client_type, enabled, segments in cur.fetchall()}
    after, problems = {}, []
    for row in rows:
        name = row["name"]
        segments = live.get(name, (None, None, False))[2]
        levels = _wanted_levels(row) or _linked_levels(cur, name)
        if not levels and not segments:
            problems.append(f"'{name}' has no risk level and no client segment: it would apply to NO customer "
                            f"(a CSV generated before the risk_level column must be generated again)")
        client_type = (row.get("client_type") or "").strip()
        after[name] = (int(client_type) if client_type else None, levels, segments)
    for name, (client_type, enabled, segments) in live.items():
        if enabled and name not in after:
            after[name] = (client_type, _linked_levels(cur, name), segments)
    owners = {}
    for name, (client_type, levels, segments) in after.items():
        for lvl in ([] if segments else levels):
            owners.setdefault((lvl, client_type), []).append(name)
    for (lvl, client_type), names in sorted(owners.items(), key=str):
        if len(names) > 1:
            problems.append(f"risk level '{lvl}', client_type {client_type} has {len(names)} frequencies: "
                            f"{', '.join(sorted(names))}. Keep one, and disable the other in REIS")
    return problems


def _link_levels(cur, name, level_ids):
    cur.execute("SELECT id FROM recertification_frequency WHERE name = %s", (name,))
    frequency_id = cur.fetchone()[0]
    cur.execute("DELETE FROM recertification_frequency_risk_levels WHERE recertification_frequency_id = %s",
                (frequency_id,))
    for level_id in level_ids:
        cur.execute("INSERT INTO recertification_frequency_risk_levels "
                    "(recertification_frequency_id, risk_levels_id) VALUES (%s, %s)", (frequency_id, level_id))


def inject_recertification(cur, rows, dry_run=False):
    """Upsert recertification frequencies by name, and link each to its risk levels.

    An unknown risk level, a repeated name, a frequency that would apply to nobody, or two frequencies for the
    same customers stop the run before anything is written: each looks configured and is not.
    """
    level_ids, problems = _level_ids(cur, rows)
    # The upsert key is NAME ALONE, while REIS keys a frequency by (risk level, client_type). It is
    # safe because the emitter suffixes the client type (<recert code>_PP / _PM). A repeated name
    # would OVERWRITE the earlier row, and its customers would quietly stop being recertified.
    names = [row["name"] for row in rows]
    problems += [f"'{n}' appears {names.count(n)} times in the CSV: each row would overwrite the one before. "
                 f"Give them distinct names, or one row with several risk levels"
                 for n in sorted(set(names)) if names.count(n) > 1]
    problems += _coverage_problems(cur, rows)

    ch = Changes("recertification")
    for row in rows:
        desired = {
            "description": row.get("description") or "",
            "first_recertification": _int(row, "first_recertification"),
            "periodic_recertification": _int(row, "periodic_recertification"),
            "periodic_recertification_unit": _unit(row, "periodic_recertification_unit"),
            "reconciliation_time": _int(row, "reconciliation_time"),
            "client_type": (row.get("client_type") or "").strip() or None,
            "is_enabled": True,         # the run enables every row: show it when REIS has it disabled
        }
        action, changes = classify(cur, "recertification_frequency",
                                   {"name": row["name"]}, desired)
        want, have = _wanted_levels(row), _linked_levels(cur, row["name"])
        if want is None:
            print(f"    ! '{row['name']}' names no risk level in the CSV. Links in REIS: "
                  f"{', '.join(have) or 'none'}. They are left as they are.")
        elif want != have and action != "insert":
            action, changes = "update", changes + [("risk levels", ";".join(have), ";".join(want))]
        ch.add(row["name"], action, changes)
    for p in problems:
        print(f"    ! {p}")
    if problems:
        print("      Correct this first (/config:risk, or sheet 7.1). A real run stops here and writes nothing.")
    if dry_run:
        if ch.update:
            print("      NOTE: changing a recertification period changes WHEN REAL "
                  "CUSTOMERS become due for review.")
        ch.render(dry_run=True)
        return ch.touched, ch.unchanged
    if problems:
        raise SystemExit("ERROR: " + "; ".join(problems) + ". Nothing was written.")
    done = 0
    for row in rows:
        name = row["name"]
        vals = (
            row.get("description") or "",
            _int(row, "first_recertification"), _unit(row, "first_recertification_unit"),
            _int(row, "periodic_recertification"), _unit(row, "periodic_recertification_unit"),
            _int(row, "reconciliation_time"), _unit(row, "reconciliation_time_unit"),
            (row.get("client_type") or "").strip() or None,
            _bool(row, "is_constant", False),
        )
        if exists(cur, "recertification_frequency", "name = %s", (name,)):
            cur.execute("""
                UPDATE recertification_frequency SET description=%s,
                    first_recertification=%s, first_recertification_unit=%s,
                    periodic_recertification=%s, periodic_recertification_unit=%s,
                    reconciliation_time=%s, reconciliation_time_unit=%s,
                    client_type=%s, is_constant=%s, is_enabled=true WHERE name=%s
            """, vals + (name,))
        else:
            cur.execute("""
                INSERT INTO recertification_frequency (name, description,
                    first_recertification, first_recertification_unit,
                    periodic_recertification, periodic_recertification_unit,
                    reconciliation_time, reconciliation_time_unit,
                    client_type, is_constant, created_on, is_enabled)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, NOW(), true)
            """, (name,) + vals)
        want = _wanted_levels(row)
        if want is not None:
            _link_levels(cur, name, [level_ids[lvl] for lvl in want])
        done += 1
    return done, 0


CANDIDATES = ["recertification.csv", "08-recertification.csv", "recertification_frequency.csv"]


def main():
    argv, dry_run, _reset = parse_flags(sys.argv[1:])
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return
    target = Path(argv[0])
    f = find_file(target, CANDIDATES) if target.is_dir() else target
    if not f or not f.exists():
        print(f"ERROR: recertification CSV not found at {target}")
        sys.exit(1)
    if dry_run:
        print("  Mode: DRY RUN (no commit)")
    print(f"Injecting recertification from {f} ...")
    ins, skip = run_steps([("recertification", inject_recertification, read_data(f))], dry_run=dry_run)
    print(f"Done: {ins} applied, {skip} skipped.")


if __name__ == "__main__":
    main()
