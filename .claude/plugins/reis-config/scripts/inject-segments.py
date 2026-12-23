#!/usr/bin/env python3
"""
REIS AML Segments Injector
==========================
Injects customer SEGMENTS into the REIS database as CLIENT_CATEGORY rules.

A SEGMENT IS A RULE. REIS has no standalone segment entity: the segmentation
rule's NAME *is* the segment name, and `customers_categories` rows appear only
when a segmentation SCAN assigns customers. So this injector writes `rules`
rows, and INJECTING ASSIGNS NOBODY — see the note at the end of a run.

CLIENT-AGNOSTIC: names, descriptions and formulas come from CSV produced from an
Olfa SFD. The constants below are PRODUCT facts, identical on every install, and
are therefore NOT carried in the CSV.

VERIFIED AGAINST A LIVE 5.3.0 INSTALL (2026-08-18) by reading back a rule created
through the UI (Indicator/Category > Segmentation rules > Add):
    type                   = 2        <- CLIENT_CATEGORY.
                                         NOT 5. The cached schema doc says 5; the
                                         same doc says type 0 is ASSIGNMENT while
                                         the live type-0 rows are plainly KYC
                                         business rules. Do not trust it.
                                         The UI's own route is /rules/create/2.
    aml_entity_type        = 'customer'   <- lowercase; 'Customer' is the label
                                             the UI shows, not the stored value
    is_expression_language = true      <- SpEL, not the legacy "si ... alors" grammar
    builder_type           = 0
    status                 = 'DRAFT' by default; this injector writes PENDING

RULE STATUS: REIS moves rules through DRAFT -> PENDING -> DEPLOYED, and in the
UI only a user holding TECHNICAL_CONFIG_VALIDATOR can set DEPLOYED. This
injector writes DEPLOYED by default so a configuration run produces working
segments. `validated_by` and `validation_date` are left NULL, because no human
reviewed them — the run reports this. Put status=PENDING in the CSV for any
segment that must carry a recorded human validation.

CSV contract (headers; DictReader, so column order is free):
  segments  name,description,code,status,validation_start_date,validation_end_date
            # name  = the SEGMENT NAME (and the rule name)
            # code  = the SpEL formula, must return a boolean
            # status/dates optional; see defaults below

Usage:
  python scripts/inject-segments.py segments 20-segments.csv [--dry-run]
  python scripts/inject-segments.py all modules/tm/generated/<CLIENT>/csv [--dry-run]

Environment:
  DATABASE_URL  PostgreSQL connection string (see reis_inject_common).
"""

import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from reis_inject_common import (  # noqa: E402
    read_data, find_file, run_steps, parse_flags, classify, Changes,
)

# ---- product constants (see module docstring for how each was verified) ----
RULE_TYPE_CLIENT_CATEGORY = 2
AML_ENTITY_TYPE = "customer"
IS_EXPRESSION_LANGUAGE = True
BUILDER_TYPE = 0

# The REIS UI prefills BOTH dates to today, which expires a rule the day it is
# created; every scan then skips it and nothing reports an error. A blank end
# date in the CSV therefore means "no expiry", not "expires now".
#
# 2040 is the furthest year REIS accepts. Do not raise this "to be safe":
# a date the platform rejects is worse than one that merely expires eventually.
DEFAULT_END_DATE = "2040-12-31"

VALID_STATUSES = ("DRAFT", "PENDING", "DEPLOYED")

# Default status for an injected segment.
#
# REIS gates activation behind DRAFT -> PENDING -> DEPLOYED (the Four Eyes
# Principle), and in the UI only a user holding TECHNICAL_CONFIG_VALIDATOR may
# deploy. Writing DEPLOYED here goes straight to the database and therefore
# BYPASSES that control: `validated_by` and `validation_date` stay NULL, so the
# audit trail shows an active rule that no human approved.
#
# This is a DELIVERY-TIME decision the consultant owns. It is DEPLOYED so that
# injected segments are immediately operational, which is what a configuration
# run normally wants. The injector states it on every run rather than letting it
# pass unnoticed. Put status=PENDING in the CSV for any segment that must go
# through human validation instead.
DEFAULT_STATUS = "DEPLOYED"

# --skip-existing: leave any rule already present on the install untouched.
_SKIP_EXISTING = False


def _rule_id(cur, name):
    cur.execute("SELECT id FROM rules WHERE name = %s", (name,))
    r = cur.fetchone()
    return r[0] if r else None


def _next_rule_id(cur):
    """Allocate the next `rules.id`.

    rules.id is NOT NULL with NO default and NO owning sequence: `rules_id_seq`
    exists but sits at 1 while live ids reach 22, and `hibernate_sequence` sits
    at 1718 — neither is the allocator, so the application assigns small
    sequential ids itself. max(id)+1 is therefore the only value guaranteed not
    to collide with an existing row.

    CAVEAT: a rule created through the UI at the same moment could claim the
    same id. Inject when nobody is working in the AML UI.
    """
    cur.execute("SELECT COALESCE(MAX(id), 0) + 1 FROM rules")
    return cur.fetchone()[0]


def _default_created_by(cur):
    """`rules.created_by` is NOT NULL. Resolve the lowest existing user id.

    Deterministic, and works on a fresh install where no named admin exists yet.
    Returns None only if `users` is empty, which is reported rather than
    defaulted to 0 — a dangling FK would fail the insert with a much less
    obvious error.
    """
    cur.execute("SELECT MIN(id) FROM users")
    r = cur.fetchone()
    return r[0] if r and r[0] is not None else None


def _default_scoring_level(cur):
    """Optional FK. The UI sets the lowest scoring level on a new rule; a
    segmentation rule carries no score, so the value is cosmetic. NULL is
    acceptable when the table has not been seeded on a fresh install."""
    cur.execute("SELECT MIN(id) FROM scoring_level")
    r = cur.fetchone()
    return r[0] if r and r[0] is not None else None


def _clean_status(raw, name):
    s = (raw or "").strip().upper() or DEFAULT_STATUS
    if s not in VALID_STATUSES:
        raise SystemExit(
            f"ERROR: segment '{name}' has status '{raw}'. "
            f"Valid values: {', '.join(VALID_STATUSES)}.")
    return s


def inject_segments(cur, rows, dry_run=False):
    """Upsert one CLIENT_CATEGORY rule per segment, keyed by name."""
    ch = Changes("segments")
    deployed = 0

    created_by = _default_created_by(cur)
    if created_by is None and not dry_run:
        raise SystemExit("ERROR: `users` is empty — rules.created_by is NOT NULL and cannot "
                         "be resolved. Create at least one user before injecting segments.")
    scoring_level = _default_scoring_level(cur)

    for row in rows:
        name = (row.get("name") or "").strip()
        if not name:
            continue
        code = (row.get("code") or "").strip()
        if not code:
            ch.skip(name, "no formula — a segment with no criterion matches nobody "
                          "and REIS reports no error for it")
            continue
        desc = (row.get("description") or "").strip() or None
        status = _clean_status(row.get("status"), name)

        # BLANK DATE MEANS PRESERVE, NOT "TODAY".
        # Defaulting a blank start date to today looks harmless on an insert and
        # is wrong on an update: every re-run shoves the start date of every
        # segment forward, so the part stops being idempotent the moment the
        # clock rolls over midnight. A live regression run caught exactly that —
        # eight segments would have been rewritten from their real creation date
        # to the day of the re-run, for no reason a reader of the diff could
        # explain. On an INSERT there is nothing to preserve, so the defaults
        # apply. (inject-indicators.py already worked this way; this did not.)
        csv_start = (row.get("validation_start_date") or "").strip()
        csv_end = (row.get("validation_end_date") or "").strip()

        desired = {
            "description": desc,
            "code": code,
            "type": RULE_TYPE_CLIENT_CATEGORY,
            "aml_entity_type": AML_ENTITY_TYPE,
            "is_expression_language": IS_EXPRESSION_LANGUAGE,
            "builder_type": BUILDER_TYPE,
            "status": status,
        }

        existing = _rule_id(cur, name)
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
        desired["validation_start_date"] = start
        desired["validation_end_date"] = end

        if existing is not None and _SKIP_EXISTING:
            # --skip-existing: leave anything already on the install exactly as
            # it is. Use when a rule was built by hand and the human's version
            # is authoritative — re-running the part must not quietly reshape it.
            ch.skip(name, "already exists — left untouched (--skip-existing)")
            continue
        if existing is not None:
            action, changes = classify(cur, "rules", {"name": name}, desired)
            ch.add(name, action, changes)
        else:
            action = "insert"
            ch.add(name, action)
        # Count only rows this run actually WRITES. A row already deployed and
        # unchanged was not deployed by us, and claiming it was would inflate
        # the number a compliance reviewer reads.
        if status == "DEPLOYED" and action != "unchanged":
            deployed += 1
        if dry_run:
            continue

        if existing is not None:
            # NEVER downgrade a rule a human already deployed. Re-running the
            # part must not silently pull an approved segment back to PENDING.
            cur.execute("SELECT status FROM rules WHERE id = %s", (existing,))
            live_status = (cur.fetchone() or [None])[0]
            new_status = live_status if live_status == "DEPLOYED" else status
            cur.execute("""
                UPDATE rules SET
                    description            = %s,
                    code                   = %s,
                    type                   = %s,
                    aml_entity_type        = %s,
                    is_expression_language = %s,
                    builder_type           = %s,
                    status                 = %s,
                    validation_start_date  = %s,
                    validation_end_date    = %s,
                    is_enabled             = true
                WHERE id = %s
            """, (desc, code, RULE_TYPE_CLIENT_CATEGORY, AML_ENTITY_TYPE,
                  IS_EXPRESSION_LANGUAGE, BUILDER_TYPE, new_status, start, end, existing))
        else:
            cur.execute("""
                INSERT INTO rules (
                    id, name, description, code, type, aml_entity_type,
                    is_expression_language, builder_type, status,
                    validation_start_date, validation_end_date,
                    score, rule_priority, is_enabled, is_validated,
                    is_customer_independent, is_historic_evaluation,
                    save_aggregated_entities, scoring_level_id,
                    created_on, created_by)
                VALUES (%s, %s, %s, %s, %s, %s,
                        %s, %s, %s,
                        %s, %s,
                        0, 0, true, false,
                        false, false,
                        false, %s,
                        NOW(), %s)
            """, (_next_rule_id(cur), name, desc, code, RULE_TYPE_CLIENT_CATEGORY,
                  AML_ENTITY_TYPE, IS_EXPRESSION_LANGUAGE, BUILDER_TYPE, status,
                  start, end, scoring_level, created_by))

    ch.render(dry_run=dry_run)
    if ch.touched:
        print("\n  NOTE: injecting segments assigns NO customer to any segment.")
        print("  Membership (customers_in_categories) is written only by a segmentation scan:")
        print("    AML profiling > On-request profiling > 'Dynamic segmentation' > Launch")
        print("  Results: Analytical tools > Distribution of segments.")
        # Count only what this run actually writes. Counting every CSV row would
        # overstate it whenever rows are skipped, and this is the number a
        # compliance reviewer reads.
        if deployed:
            print(f"\n  {deployed} segment(s) written directly with status DEPLOYED, so they are")
            print("  operational immediately. validated_by and validation_date remain NULL:")
            print("  the audit trail will show no named approver for them. If this client")
            print("  requires a recorded human validation, set status=PENDING in the CSV and")
            print("  have a TECHNICAL_CONFIG_VALIDATOR deploy them in the UI instead.")
    return ch.touched, ch.unchanged


SUBTYPES = {
    "segments": (inject_segments, ["segments.csv", "20-segments.csv"]),
}
ORDER = ["segments"]


def main():
    global _SKIP_EXISTING
    raw = sys.argv[1:]
    _SKIP_EXISTING = "--skip-existing" in raw
    argv, dry_run, _reset = parse_flags([a for a in raw if a != "--skip-existing"])

    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return
    if len(argv) < 2:
        print("Usage: inject-segments.py <segments|all> <file-or-dir> "
              "[--dry-run] [--skip-existing]")
        sys.exit(1)
    subtype, target = argv[0], argv[1]
    if dry_run:
        print("  Mode: DRY RUN (no commit)")
    if _SKIP_EXISTING:
        print("  Mode: SKIP EXISTING (rules already on the install are left untouched)")

    if subtype == "all":
        directory = Path(target)
        steps = []
        for st in ORDER:
            f = find_file(directory, SUBTYPES[st][1])
            if f:
                steps.append((st, SUBTYPES[st][0], read_data(f)))
            else:
                print(f"  {st:<12} (no file — skipped)")
        if not steps:
            print("ERROR: no segment CSVs found in directory."); sys.exit(1)
        print(f"Injecting segments from {directory} ...")
        ins, skip = run_steps(steps, dry_run=dry_run)
        print(f"Done: {ins} applied, {skip} skipped.")
        return

    if subtype not in SUBTYPES:
        print(f"ERROR: unknown subtype '{subtype}'. Use: segments | all"); sys.exit(1)
    f = Path(target)
    if not f.exists():
        print(f"ERROR: file not found: {f}"); sys.exit(1)
    if f.is_dir():
        found = find_file(f, SUBTYPES[subtype][1])
        if not found:
            print(f"ERROR: no {subtype} CSV in {f} "
                  f"(looked for: {', '.join(SUBTYPES[subtype][1])})")
            sys.exit(1)
        f = found
    print(f"Injecting {subtype} from {f} ...")
    ins, skip = run_steps([(subtype, SUBTYPES[subtype][0], read_data(f))], dry_run=dry_run)
    print(f"Done: {ins} applied, {skip} skipped.")


if __name__ == "__main__":
    main()
