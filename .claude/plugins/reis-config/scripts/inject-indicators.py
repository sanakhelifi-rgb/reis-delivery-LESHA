#!/usr/bin/env python3
"""
REIS AML Indicators Injector
============================
Injects AML ML-TF indicators and the objects they depend on.

AN INDICATOR IS FOUR KINDS OF OBJECT, and the order below is the dependency
order. Injecting out of order leaves rules that reference names which do not yet
resolve — and REIS does not error on an unresolved #name, it just never fires.

  1. thresholds        threshold_entity        the named constants (#MaxTotalAmount_X)
  2. threshold-values  threshold_entity_value  per-SEGMENT overrides of those constants
  3. assignments       rules (type 5)          aggregations that MEASURE (#Sum_X)
  4. indicators        rules (type 3)          the boolean that ALERTS

CLIENT-AGNOSTIC: names, formulas, values and scores come from CSV produced from
an Olfa SFD plus the AML catalogue. The constants below are PRODUCT facts.

VERIFIED AGAINST A LIVE 5.3.0 INSTALL (2026-08-19) by creating one of each
through the UI and reading the rows back:
    ASSIGNMENT             rules.type = 5
    TRANSACTION_MONITORING rules.type = 3
    CLIENT_CATEGORY        rules.type = 2   (see inject-segments.py)
  The cached schema doc `.claude/knowledge/db-reference/database-schema.md` says
  0=ASSIGNMENT, 5=CLIENT_CATEGORY. BOTH ARE WRONG. Only type 3 is right there.
  Take rule type integers from the install, never from that file.

    aml_entity_type        = 'customer'  (lowercase; 'Customer' is the UI label)
    is_expression_language = true
    builder_type           = 0
    score                  stays 0.0 — the weight is carried by scoring_level_id
    scoring_level_id       FK to scoring_level; the UI's "100 - High" wrote 4

THRESHOLDS: threshold_entity is keyed BY NAME (threshold_entity_value.
threshold_entity_name references it). EXACTLY ONE of long/int/decimal/percentage
carries the value — the UI enforces this and so does this injector. Use LONG for
monetary amounts; the product documentation explicitly says not to use decimal
for money. PERCENTAGE is 0-100, not 0-1.

THRESHOLD VALUES: threshold_entity_value.category holds the SEGMENT NAME as a
PLAIN VARCHAR WITH NO FOREIGN KEY. A value naming a segment that does not exist
injects cleanly and silently applies to nobody, so segments must be configured
first and the names must match exactly.

CSV contracts (headers; DictReader, so column order is free):
  thresholds        name,type,value,priority
                    # type: LONG|INT|DECIMAL|PERCENTAGE
  threshold-values  threshold_name,segment,type,value,priority
  assignments       name,description,code,status,validation_start_date,validation_end_date
  indicators        name,description,code,score,status,validation_start_date,validation_end_date
                    # score: the scoring_level NAME or its numeric min (1/5/25/100/300)

Usage:
  python scripts/inject-indicators.py all modules/tm/generated/<CLIENT>/csv [--dry-run]
  python scripts/inject-indicators.py thresholds 30-thresholds.csv [--dry-run]

Environment:
  DATABASE_URL  PostgreSQL connection string (see reis_inject_common).
"""

import re
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from reis_inject_common import (  # noqa: E402
    read_data, find_file, run_steps, parse_flags, classify, Changes,
)

RULE_TYPE_ASSIGNMENT = 5
RULE_TYPE_MONITORING = 3

# aml_entity_type is the REFERENCE BASE a rule evaluates against, and it is NOT
# always 'customer'. The SFD's `Type Indicateur` column decides it: a unit-value
# rule ("this single transaction exceeds X") is a TRANSACTION rule, while a
# cumulative one ("this customer's monthly total exceeds X") is a CUSTOMER rule.
# Getting it wrong does not error — the rule is simply evaluated against the
# wrong base and never fires as intended. Values accepted by the engine
# (get_supported_aml_entities): customer, contract, operation, transaction.
DEFAULT_AML_ENTITY_TYPE = "customer"
VALID_ENTITY_TYPES = ("customer", "contract", "operation", "transaction")
IS_EXPRESSION_LANGUAGE = True
BUILDER_TYPE = 0

# 2040 is the furthest year REIS accepts; the UI prefills both dates to today,
# which expires a rule the day it is created and makes every scan skip it.
DEFAULT_END_DATE = "2040-12-31"
DEFAULT_STATUS = "DEPLOYED"
VALID_STATUSES = ("DRAFT", "PENDING", "DEPLOYED")

# Exactly one of these carries a threshold's value.
VALUE_COLUMNS = {
    "LONG": "long_threshold",
    "INT": "int_threshold",
    "DECIMAL": "decimal_threshold",
    "PERCENTAGE": "percentage_threshold",
}

_SKIP_EXISTING = False

# Threshold names this run is about to create. Thresholds are injected before
# threshold values, so on a REAL run the parent exists by the time the value is
# written — but on a DRY RUN nothing is inserted, and without this the dry run
# reports every value as "threshold does not exist" and understates what will
# actually happen. A dry run that cries wolf is worse than none.
_PENDING_THRESHOLDS = set()


# ==================================================================
# helpers
# ==================================================================

def _rule_id(cur, name):
    cur.execute("SELECT id FROM rules WHERE name = %s", (name,))
    r = cur.fetchone()
    return r[0] if r else None


def _next_rule_id(cur):
    """rules.id is NOT NULL with no default and no owning sequence (rules_id_seq
    sits at 1 while live ids are far past it). The application assigns small
    sequential ids, so max(id)+1 is the only collision-free choice. Inject when
    nobody is working in the AML UI."""
    cur.execute("SELECT COALESCE(MAX(id), 0) + 1 FROM rules")
    return cur.fetchone()[0]


def _default_created_by(cur):
    cur.execute("SELECT MIN(id) FROM users")
    r = cur.fetchone()
    return r[0] if r and r[0] is not None else None


def _scoring_level_id(cur, score):
    """Resolve a score to scoring_level.id.

    The UI offers '1 - Very low' ... '300 - Very high'; those numbers are
    scoring_level.min_score. Accept either the level NAME or the number, and
    resolve against the install rather than assuming ids — a fresh install may
    have seeded them differently or not at all.
    """
    s = (score or "").strip()
    if not s:
        return None
    cur.execute("SELECT id FROM scoring_level WHERE lower(name) = lower(%s)", (s,))
    r = cur.fetchone()
    if r:
        return r[0]
    try:
        n = float(s)
    except ValueError:
        raise SystemExit(
            f"ERROR: score '{score}' is neither a scoring_level name nor a number.")
    cur.execute("SELECT id FROM scoring_level WHERE min_score = %s", (n,))
    r = cur.fetchone()
    if not r:
        cur.execute("SELECT name, min_score FROM scoring_level ORDER BY min_score")
        have = ", ".join(f"{nm}={mn:g}" for nm, mn in cur.fetchall()) or "(none seeded)"
        raise SystemExit(
            f"ERROR: score '{score}' matches no scoring_level on this install.\n"
            f"  Available: {have}\n"
            f"  Seed scoring levels before injecting indicators, or correct the SFD.")
    return r[0]


def _status(raw, name):
    s = (raw or "").strip().upper() or DEFAULT_STATUS
    if s not in VALID_STATUSES:
        raise SystemExit(f"ERROR: '{name}' has status '{raw}'. "
                         f"Valid: {', '.join(VALID_STATUSES)}.")
    return s


def _value_column(ttype, name):
    t = (ttype or "LONG").strip().upper()
    if t not in VALUE_COLUMNS:
        raise SystemExit(
            f"ERROR: threshold '{name}' has type '{ttype}'. "
            f"Valid: {', '.join(VALUE_COLUMNS)}.")
    return t, VALUE_COLUMNS[t]


# ==================================================================
# 1. threshold_entity
# ==================================================================

def inject_thresholds(cur, rows, dry_run=False):
    ch = Changes("thresholds")
    for row in rows:
        name = (row.get("name") or "").strip()
        if not name:
            continue
        if " " in name:
            raise SystemExit(
                f"ERROR: threshold name '{name}' contains a space. REIS forbids it — "
                f"the name is referenced in DSL as #{name.replace(' ', '')}.")
        ttype, col = _value_column(row.get("type"), name)
        raw = (row.get("value") or "").strip()
        if raw == "":
            ch.skip(name, "no value — a threshold with no value makes every rule "
                          "referencing it evaluate to nothing")
            continue
        value = float(raw) if ttype in ("DECIMAL", "PERCENTAGE") else int(float(raw))
        if ttype == "PERCENTAGE" and not (0 <= value <= 100):
            raise SystemExit(
                f"ERROR: threshold '{name}' is PERCENTAGE with value {value}. "
                f"REIS percentages are 0-100, not 0-1. A ratio of 0.8 is 80.")
        priority = int(row["priority"]) if (row.get("priority") or "").strip() else 0

        _PENDING_THRESHOLDS.add(name)
        cur.execute("SELECT 1 FROM threshold_entity WHERE name = %s", (name,))
        exists = cur.fetchone() is not None
        if exists and _SKIP_EXISTING:
            ch.skip(name, "already exists — left untouched (--skip-existing)")
            continue
        if exists:
            action, changes = classify(cur, "threshold_entity", {"name": name},
                                       {col: value, "priority": priority})
            ch.add(name, action, changes)
        else:
            ch.add(name, "insert")
        if dry_run:
            continue

        if exists:
            cur.execute(f"UPDATE threshold_entity SET {col} = %s, priority = %s, "
                        f"is_enabled = true WHERE name = %s", (value, priority, name))
        else:
            cur.execute(f"""
                INSERT INTO threshold_entity (name, label, {col}, priority,
                                              is_enabled, created_on)
                VALUES (%s, '', %s, %s, true, NOW())
            """, (name, value, priority))
    ch.render(dry_run=dry_run)
    return ch.touched, ch.unchanged


# ==================================================================
# 2. threshold_entity_value  (per-segment overrides)
# ==================================================================

def inject_threshold_values(cur, rows, dry_run=False):
    ch = Changes("threshold-values")
    for row in rows:
        tname = (row.get("threshold_name") or "").strip()
        segment = (row.get("segment") or "").strip()
        if not tname or not segment:
            continue
        key = f"{tname} / {segment}"

        cur.execute("SELECT 1 FROM threshold_entity WHERE name = %s", (tname,))
        if cur.fetchone() is None and tname not in _PENDING_THRESHOLDS:
            ch.skip(key, f"threshold '{tname}' does not exist and is not created by this "
                         f"run — the override would apply to nothing")
            continue
        # category is a PLAIN VARCHAR with no FK: a segment name that does not
        # exist injects cleanly and applies to nobody. Check it ourselves.
        cur.execute("SELECT 1 FROM rules WHERE name = %s AND type = 2", (segment,))
        if cur.fetchone() is None:
            ch.skip(key, f"segment '{segment}' is not a CLIENT_CATEGORY rule on this "
                         f"install — the override would apply to nobody")
            continue

        ttype, col = _value_column(row.get("type"), key)
        raw = (row.get("value") or "").strip()
        if raw == "":
            ch.skip(key, "no value")
            continue
        value = float(raw) if ttype in ("DECIMAL", "PERCENTAGE") else int(float(raw))
        priority = int(row["priority"]) if (row.get("priority") or "").strip() else 0

        cur.execute("SELECT id FROM threshold_entity_value "
                    "WHERE threshold_entity_name = %s AND category = %s", (tname, segment))
        found = cur.fetchone()
        if found and _SKIP_EXISTING:
            ch.skip(key, "already exists — left untouched (--skip-existing)")
            continue
        if found:
            action, changes = classify(cur, "threshold_entity_value", {"id": found[0]},
                                       {col: value, "priority": priority})
            ch.add(key, action, changes)
        else:
            ch.add(key, "insert")
        if dry_run:
            continue

        if found:
            cur.execute(f"UPDATE threshold_entity_value SET {col} = %s, priority = %s, "
                        f"is_enabled = true WHERE id = %s", (value, priority, found[0]))
        else:
            cur.execute("SELECT COALESCE(MAX(id), 0) + 1 FROM threshold_entity_value")
            new_id = cur.fetchone()[0]
            cur.execute(f"""
                INSERT INTO threshold_entity_value (id, threshold_entity_name, category,
                                                    {col}, priority, is_enabled, created_on)
                VALUES (%s, %s, %s, %s, %s, true, NOW())
            """, (new_id, tname, segment, value, priority))
    ch.render(dry_run=dry_run)
    return ch.touched, ch.unchanged


# ==================================================================
# 3 & 4. rules
# ==================================================================

def _assignment_defines_its_variable(name, code):
    """An ASSIGNMENT rule must assign to its own name: `<name> = <expression>`.

    WHY THIS IS CHECKED RATHER THAN ASSUMED
    An assignment rule's whole purpose is to DEFINE a variable that indicators
    then reference as `#<name>`. A rule body that is only the right-hand side --
    a bare `aggregate(query(...)...)` -- is still valid DSL and still injects
    cleanly, but it defines NOTHING. Every `#<name>` pointing at it then resolves
    to nothing, and REIS does not error on an unresolved name: the indicator just
    never fires. Ten of eleven rules were written that way once, and the install
    looked entirely healthy.

    `=` only, never `==`: the latter is a comparison, which is an indicator's job.
    """
    body = " ".join(str(code or "").split())
    return re.match(r"^" + re.escape(name) + r"\s*=(?!=)", body) is not None


def _inject_rules(cur, rows, rule_type, label, dry_run, want_score):
    ch = Changes(label)
    created_by = _default_created_by(cur)
    if created_by is None and not dry_run:
        raise SystemExit("ERROR: `users` is empty — rules.created_by is NOT NULL.")

    for row in rows:
        name = (row.get("name") or "").strip()
        code = (row.get("code") or "").strip()
        if not name:
            continue
        if not code:
            ch.skip(name, "no formula")
            continue
        if rule_type == RULE_TYPE_ASSIGNMENT and not _assignment_defines_its_variable(name, code):
            ch.skip(name, f"formula does not assign to '{name}'. An assignment rule "
                          f"must read `{name} = <expression>`; a bare expression "
                          f"defines no variable, so every #{name} resolves to "
                          f"nothing and the indicators using it never fire.")
            continue
        desc = (row.get("description") or "").strip() or None
        status = _status(row.get("status"), name)
        scoring = _scoring_level_id(cur, row.get("score")) if want_score else None
        entity = (row.get("entity_type") or "").strip().lower() or DEFAULT_AML_ENTITY_TYPE
        if entity not in VALID_ENTITY_TYPES:
            raise SystemExit(
                f"ERROR: '{name}' has entity_type '{row.get('entity_type')}'. "
                f"Valid: {', '.join(VALID_ENTITY_TYPES)}.")

        existing = _rule_id(cur, name)
        if existing is not None and _SKIP_EXISTING:
            ch.skip(name, "already exists — left untouched (--skip-existing)")
            continue

        # BLANK DATE MEANS PRESERVE, NOT "TODAY".
        # Defaulting a blank start date to today looks harmless on an insert and
        # is wrong on an update: every re-run would shove the start date of every
        # rule with a blank CSV date forward, so the part stopped being
        # idempotent the moment the clock rolled over midnight. On an INSERT
        # there is nothing to preserve, so the defaults apply.
        csv_start = (row.get("validation_start_date") or "").strip()
        csv_end = (row.get("validation_end_date") or "").strip()
        if existing is not None:
            cur.execute("SELECT validation_start_date, validation_end_date "
                        "FROM rules WHERE id = %s", (existing,))
            live_start, live_end = cur.fetchone()
            start = csv_start or (live_start.isoformat() if live_start
                                  else date.today().isoformat())
            end = csv_end or (live_end.isoformat() if live_end else DEFAULT_END_DATE)
        else:
            start = csv_start or date.today().isoformat()
            end = csv_end or DEFAULT_END_DATE

        desired = {"description": desc, "code": code, "type": rule_type,
                   "aml_entity_type": entity, "status": status,
                   "validation_start_date": start, "validation_end_date": end}
        if want_score:
            desired["scoring_level_id"] = scoring

        if existing is not None:
            action, changes = classify(cur, "rules", {"name": name}, desired)
            ch.add(name, action, changes)
        else:
            ch.add(name, "insert")
        if dry_run:
            continue

        if existing is not None:
            cur.execute("SELECT status FROM rules WHERE id = %s", (existing,))
            live = (cur.fetchone() or [None])[0]
            new_status = live if live == "DEPLOYED" else status
            cur.execute("""
                UPDATE rules SET description=%s, code=%s, type=%s, aml_entity_type=%s,
                    is_expression_language=%s, builder_type=%s, status=%s,
                    validation_start_date=%s, validation_end_date=%s,
                    scoring_level_id=COALESCE(%s, scoring_level_id), is_enabled=true
                WHERE id=%s
            """, (desc, code, rule_type, entity, IS_EXPRESSION_LANGUAGE,
                  BUILDER_TYPE, new_status, start, end, scoring, existing))
        else:
            cur.execute("""
                INSERT INTO rules (id, name, description, code, type, aml_entity_type,
                    is_expression_language, builder_type, status,
                    validation_start_date, validation_end_date,
                    score, rule_priority, is_enabled, is_validated,
                    is_customer_independent, is_historic_evaluation,
                    save_aggregated_entities, scoring_level_id, created_on, created_by)
                VALUES (%s,%s,%s,%s,%s,%s, %s,%s,%s, %s,%s,
                        0, 0, true, false, false, false, false, %s, NOW(), %s)
            """, (_next_rule_id(cur), name, desc, code, rule_type, entity,
                  IS_EXPRESSION_LANGUAGE, BUILDER_TYPE, status, start, end,
                  scoring, created_by))
    ch.render(dry_run=dry_run)
    return ch.touched, ch.unchanged


def inject_assignments(cur, rows, dry_run=False):
    return _inject_rules(cur, rows, RULE_TYPE_ASSIGNMENT, "assignments", dry_run, False)


def inject_indicators(cur, rows, dry_run=False):
    done = _inject_rules(cur, rows, RULE_TYPE_MONITORING, "indicators", dry_run, True)
    if done[0]:
        print("\n  NOTE: indicators generate alerts only when a scan runs.")
        print("  AML profiling > On-request profiling > (a monitoring scan) > Launch.")
        print("  With an empty aml_dm_transaction every aggregation returns 0, so no")
        print("  indicator can fire until the stock import has landed.")
    return done


# ==================================================================
# CLI
# ==================================================================

SUBTYPES = {
    "thresholds":       (inject_thresholds,       ["30-thresholds.csv"]),
    "threshold-values": (inject_threshold_values, ["31-threshold-values.csv"]),
    "assignments":      (inject_assignments,      ["32-assignment-rules.csv"]),
    "indicators":       (inject_indicators,       ["33-indicators.csv"]),
}
# Dependency order. Thresholds before values (FK by name), assignments before
# indicators (the indicator's #Sum_X must resolve).
ORDER = ["thresholds", "threshold-values", "assignments", "indicators"]


def main():
    global _SKIP_EXISTING
    raw = sys.argv[1:]
    _SKIP_EXISTING = "--skip-existing" in raw
    argv, dry_run, _reset = parse_flags([a for a in raw if a != "--skip-existing"])

    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return
    if len(argv) < 2:
        print("Usage: inject-indicators.py <thresholds|threshold-values|assignments|"
              "indicators|all> <file-or-dir> [--dry-run] [--skip-existing]")
        sys.exit(1)
    subtype, target = argv[0], argv[1]
    if dry_run:
        print("  Mode: DRY RUN (no commit)")
    if _SKIP_EXISTING:
        print("  Mode: SKIP EXISTING (objects already on the install are left untouched)")

    if subtype == "all":
        directory = Path(target)
        steps = []
        for st in ORDER:
            f = find_file(directory, SUBTYPES[st][1])
            if f:
                steps.append((st, SUBTYPES[st][0], read_data(f)))
            else:
                print(f"  {st:<18} (no file — skipped)")
        if not steps:
            print("ERROR: no indicator CSVs found in directory."); sys.exit(1)
        print(f"Injecting indicators from {directory} ...")
        ins, skip = run_steps(steps, dry_run=dry_run)
        print(f"Done: {ins} applied, {skip} skipped.")
        return

    if subtype not in SUBTYPES:
        print(f"ERROR: unknown subtype '{subtype}'. Use: {', '.join(ORDER)} | all")
        sys.exit(1)
    f = Path(target)
    if f.is_dir():
        found = find_file(f, SUBTYPES[subtype][1])
        if not found:
            print(f"ERROR: no {subtype} CSV in {f}"); sys.exit(1)
        f = found
    if not f.exists():
        print(f"ERROR: file not found: {f}"); sys.exit(1)
    print(f"Injecting {subtype} from {f} ...")
    ins, skip = run_steps([(subtype, SUBTYPES[subtype][0], read_data(f))], dry_run=dry_run)
    print(f"Done: {ins} applied, {skip} skipped.")


if __name__ == "__main__":
    main()
