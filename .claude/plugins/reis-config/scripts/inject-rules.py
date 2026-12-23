#!/usr/bin/env python3
"""
REIS Rules Injector
===================
Injects rule definitions (business / scan / queue) into the REIS database from
csv/11-rules.csv, then reconciles what is there against what the SFD specifies.

Targets: rules.

TWO-STEP DEPLOYMENT — THIS SCRIPT DOES STEP 1
---------------------------------------------
  1. INJECT (here)     the rule row: name, code, type, priority, score.
                       Seeded as status=DRAFT, is_enabled=false, with
                       parsed_rule and branch_id left NULL.
  2. COMPILE (in REIS) the consultant opens the rule in the editor for its
                       family and saves. REIS compiles the formula into
                       `parsed_rule` and creates a baseline in `branch_version`,
                       then it can be deployed and enabled.

A rule is NOT running until step 2. The row exists and the formula is visible,
but `parsed_rule` is what the engine executes. `verify` reports exactly which
rules are still waiting on it, so a half-finished part cannot look complete.

WHY NEW ROWS ARE SEEDED DISABLED
--------------------------------
An enabled rule with no compiled form is a rule the engine is asked to run and
cannot. Seeding DRAFT + disabled makes the pending work visible instead of
producing a live rule that silently does nothing. The consultant enables it in
REIS after compiling.

WHY AN ALREADY-COMPILED RULE IS NOT OVERWRITTEN
-----------------------------------------------
If a rule already has `parsed_rule`, changing only its `code` would leave the
engine running the OLD compiled form while the UI displays the NEW text — a
divergence nothing reports. Those rules are SKIPPED with an explanation. Use
--force only when you will immediately recompile them in REIS.

CSV contract (headers; DictReader, so column order is free):
  rules   name,family,type,priority,score,condition,action,code
          # family/type: business=0, scan_during=11, scan_post=12, queue=13
          # rows with no name or no family are SKIPPED — ask the consultant first

Usage:
  python inject-rules.py rules  <csv-dir-or-file> [--dry-run] [--force]
  python inject-rules.py all    <csv-dir>         [--dry-run] [--force]
  python inject-rules.py verify <csv-dir>         [--strict]

Environment:
  DATABASE_URL  PostgreSQL connection string (see reis_inject_common).
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from reis_inject_common import (  # noqa: E402
    read_data, find_file, db_cursor, parse_flags, classify, Changes,
)

# rules.type -> family. Each family is a SEPARATE List page in the REIS UI;
# a rule filed under the wrong one never fires and nothing reports it.
TYPE_TO_FAMILY = {0: "business", 11: "scan_during", 12: "scan_post", 13: "queue"}
FAMILY_TO_TYPE = {v: k for k, v in TYPE_TO_FAMILY.items()}

CSV_CANDIDATES = ["11-rules.csv", "rules.csv"]

# Defaults for a seeded row, taken from the live install (verified 2026-07-28):
# every rule there carries builder_type 0 and grammar_version 1.6.
DEFAULT_BUILDER_TYPE = 0
DEFAULT_GRAMMAR_VERSION = 1.6
DEFAULT_CREATED_BY = 2


def _norm(s):
    return " ".join(str(s or "").split()).strip().lower()


def _int(v, default=None):
    s = str(v or "").strip()
    if not s:
        return default
    try:
        return int(float(s))
    except ValueError:
        return default


def _resolve_type(row):
    """type column wins; else derive from family. None when neither is usable."""
    t = _int(row.get("type"))
    if t in TYPE_TO_FAMILY:
        return t
    fam = (row.get("family") or "").strip()
    return FAMILY_TO_TYPE.get(fam)


def inject_rules(cur, rows, dry_run=False, force=False):
    """Seed rule rows. Returns (applied, skipped)."""
    cur.execute("SELECT lower(btrim(name)), id, type, status, is_enabled, "
                "parsed_rule IS NOT NULL, rule_priority FROM rules")
    live = {r[0]: {"id": r[1], "type": r[2], "status": r[3], "enabled": r[4],
                   "compiled": r[5], "priority": r[6]} for r in cur.fetchall()}

    _ch = Changes("rules")
    applied = skipped = 0
    for row in rows:
        name = (row.get("name") or "").strip()
        rtype = _resolve_type(row)
        code = (row.get("code") or "").strip()

        # --- rows the consultant still has to settle ----------------------
        if not name:
            _ch.skip("(unnamed)", "sheet 3.3 has no Nom column — ask the consultant to name it")
            print("    ! skipped: a rule with no name — sheet 3.3 has no Nom column; "
                  "ask the consultant to name it before injecting")
            skipped += 1
            continue
        if rtype is None:
            _ch.skip(name, "family/type blank — ask which of the three families it is")
            print(f"    ! skipped '{name}': family/type is blank — ask the consultant which "
                  f"family it belongs to (a rule in the wrong family never fires)")
            skipped += 1
            continue
        if not code:
            _ch.skip(name, "no formula — rules-agent must draft `code` first")
            print(f"    ! skipped '{name}': no formula. rules-agent drafts `code`; "
                  f"an empty rule would be meaningless")
            skipped += 1
            continue

        prio = _int(row.get("priority"), 0)
        score = _int(row.get("score"), 0)
        hit = live.get(_norm(name))

        # --- existing, already compiled -> do not silently diverge ---------
        if hit and hit["compiled"] and not force:
            _ch.skip(name, "already compiled — changing code alone would leave stale bytecode running")
            print(f"    ! skipped '{name}': already compiled on this install "
                  f"(id {hit['id']}, {hit['status']}). Overwriting `code` here would leave the "
                  f"engine running the old compiled form while the UI shows the new text — "
                  f"edit it in REIS, or re-run with --force and recompile immediately")
            skipped += 1
            continue

        if hit and hit["type"] != rtype:
            print(f"    ! '{name}': install has type {hit['type']} "
                  f"({TYPE_TO_FAMILY.get(hit['type'], '?')}) but the SFD says {rtype} "
                  f"({TYPE_TO_FAMILY[rtype]}) — updating the family")

        if dry_run:
            what = "update" if hit else "insert"
            extra = " (was compiled; --force)" if (hit and hit["compiled"]) else ""
            print(f"    would {what} '{name}'  type={rtype} "
                  f"({TYPE_TO_FAMILY[rtype]}) priority={prio} score={score}{extra}")
            changes = []
            if hit:
                # Show the RENUMBERING. Priority decides which rule fires first
                # within a family, so silently moving a live rule from 0 to 3 is a
                # behaviour change even though the formula is untouched.
                if hit.get("priority") is not None and hit["priority"] != prio:
                    changes.append(("rule_priority", hit["priority"], prio))
                if hit["type"] != rtype:
                    changes.append(("type (FAMILY)", hit["type"], rtype))
            _ch.add(name, what, changes)
            applied += 1
            continue

        if hit:
            # Changing the formula invalidates any compiled form: clear it so the
            # rule cannot run stale bytecode, and force a visit to the editor.
            cur.execute("""
                UPDATE rules SET code=%s, type=%s, rule_priority=%s, score=%s,
                    parsed_rule=NULL, status='DRAFT', is_enabled=false,
                    last_modified_by=%s
                WHERE id=%s
            """, (code, rtype, prio, score, DEFAULT_CREATED_BY, hit["id"]))
        else:
            cur.execute("""
                INSERT INTO rules (name, code, type, rule_priority, score,
                    status, is_enabled, builder_type, grammar_version,
                    created_by, last_modified_by, created_on)
                VALUES (%s, %s, %s, %s, %s, 'DRAFT', false, %s, %s, %s, %s, NOW())
            """, (name, code, rtype, prio, score, DEFAULT_BUILDER_TYPE,
                  DEFAULT_GRAMMAR_VERSION, DEFAULT_CREATED_BY, DEFAULT_CREATED_BY))
        applied += 1

    if dry_run:
        _ch.render(dry_run=True)
        # `skipped` must survive: 9 refused rules reported as "0 skipped" reads as
        # "nothing to do" when it actually means "nothing could be injected".
        return _ch.touched, skipped
    return applied, skipped


def verify(cur, rows, strict=False):
    """Reconcile the SFD against the live rules table."""
    cur.execute("SELECT id, name, type, is_enabled, status, "
                "code IS NOT NULL AND length(btrim(code)) > 0, "
                "parsed_rule IS NOT NULL, branch_id FROM rules")
    live = {}
    for rid, name, rtype, enabled, status, has_code, compiled, branch in cur.fetchall():
        live[_norm(name)] = {"id": rid, "name": name, "type": rtype, "enabled": enabled,
                             "status": status, "has_code": has_code,
                             "compiled": compiled, "branch": branch}

    f = {"missing": [], "family": [], "await_compile": [], "disabled": [],
         "extra": [], "unmatchable": [], "ok": []}

    for r in rows:
        name = (r.get("name") or "").strip()
        fam = (r.get("family") or "").strip()
        want = _resolve_type(r)
        if not name:
            f["missing"].append("(unnamed rule) — ask the consultant to name it in sheet 3.3")
            continue
        hit = live.get(_norm(name))
        if hit is None:
            f["missing"].append(f"'{name}' ({fam or '?'}) — not on this install; inject it")
            continue
        if want is not None and hit["type"] != want:
            f["family"].append(
                f"'{name}' — SFD says {fam} (type {want}), install has type {hit['type']} "
                f"({TYPE_TO_FAMILY.get(hit['type'], '?')}). A rule in the wrong family never fires.")
            continue
        if not (hit["compiled"] and hit["branch"]):
            f["await_compile"].append(
                f"'{name}' (id {hit['id']}, {hit['status']}) — injected but NOT COMPILED. "
                f"Open it in the REIS '{TYPE_TO_FAMILY.get(hit['type'], '?')}' rule editor and "
                f"save to compile, then deploy and enable it.")
            continue
        if not hit["enabled"]:
            f["disabled"].append(
                f"'{name}' (id {hit['id']}, {hit['status']}) — compiled but is_enabled=false. "
                f"Enable it in REIS.")
            continue
        f["ok"].append(f"'{name}' ({TYPE_TO_FAMILY.get(hit['type'], '?')}, "
                       f"type {hit['type']}, id {hit['id']})")

    # UNNAMED SFD ROWS ARE NOT ABSENT ROWS. Sheet 3.3 carries no Nom column, so
    # every business rule the SFD declares arrives nameless and can never be
    # matched by name. Reporting the corresponding install rules as "absent from
    # the SFD" overstates the drift enormously — on this delivery it turned ONE
    # genuinely undeclared rule into a list of six, burying the one that mattered.
    # A reconciliation nobody trusts is worse than none, so the two cases are
    # separated and the unmatchable family is called out explicitly.
    unnamed_by_type = {}
    for r in rows:
        if not (r.get("name") or "").strip():
            t = _resolve_type(r)
            unnamed_by_type[t] = unnamed_by_type.get(t, 0) + 1

    spec = {_norm(r.get("name")) for r in rows if (r.get("name") or "").strip()}
    for k, h in sorted(live.items(), key=lambda kv: kv[1]["id"]):
        if k in spec or not h["enabled"]:
            continue
        if unnamed_by_type.get(h["type"]):
            f["unmatchable"].append(
                f"'{h['name']}' (type {h['type']} {TYPE_TO_FAMILY.get(h['type'], '?')}, "
                f"id {h['id']}) — the SFD declares {unnamed_by_type[h['type']]} UNNAMED rule(s) "
                f"of this family, so this may well be one of them. Name them in 3.3 (or confirm "
                f"the mapping) before treating this as drift.")
        else:
            f["extra"].append(
                f"'{h['name']}' (type {h['type']} {TYPE_TO_FAMILY.get(h['type'], '?')}, "
                f"id {h['id']}) — ENABLED on the install but absent from the SFD. Either the SFD "
                f"is incomplete or it should be retired — ask the consultant. Never delete here.")

    for key, title in [("missing", "NOT ON THIS INSTALL"), ("family", "WRONG FAMILY"),
                       ("await_compile", "AWAITING COMPILATION IN REIS"),
                       ("disabled", "COMPILED BUT DISABLED"),
                       ("extra", "ON THE INSTALL BUT NOT IN THE SFD"),
                       ("unmatchable", "CANNOT BE MATCHED — THE SFD HAS NO NAME FOR THEM")]:
        if f[key]:
            print(f"\n  {title} ({len(f[key])}):")
            for x in f[key]:
                print(f"    ! {x}")
    if f["ok"]:
        print(f"\n  LIVE AND RUNNING ({len(f['ok'])}):")
        for x in f["ok"]:
            print(f"    OK {x}")

    drift = sum(len(f[k]) for k in ("missing", "family", "await_compile", "disabled", "extra"))
    print(f"\n  {len(f['ok'])} rule(s) live, {drift} item(s) need attention.")
    if f["await_compile"]:
        print("  Injection creates the rule; only compiling it in REIS makes it run.")
    return 1 if (drift and strict) else 0


def main():
    argv, dry_run, _reset = parse_flags(sys.argv[1:])
    force = "--force" in argv
    strict = "--strict" in argv
    argv = [a for a in argv if a not in ("--force", "--strict")]

    if len(argv) < 2:
        print(__doc__)
        sys.exit(1)
    sub, target = argv[0], Path(argv[1])
    if sub not in ("rules", "all", "verify"):
        print(f"ERROR: unknown subcommand '{sub}'. Use: rules | all | verify")
        sys.exit(1)
    if not target.exists():
        print(f"ERROR: not found: {target}")
        sys.exit(1)
    if target.is_dir():
        found = find_file(target, CSV_CANDIDATES)
        if not found:
            print(f"ERROR: no rules CSV in {target} "
                  f"(looked for: {', '.join(CSV_CANDIDATES)})")
            sys.exit(1)
        target = found

    rows = read_data(target)

    if sub == "verify":
        print(f"Verifying {len(rows)} specified rule(s) from {target} ...")
        with db_cursor(dry_run=True) as cur:          # read-only, never commits
            sys.exit(verify(cur, rows, strict=strict))

    if dry_run:
        print("  Mode: DRY RUN (no commit)")
    if force:
        print("  Mode: --force (compiled rules WILL be overwritten and reset to DRAFT)")
    print(f"Injecting {len(rows)} rule(s) from {target} ...")
    with db_cursor(dry_run=dry_run) as cur:
        applied, skipped = inject_rules(cur, rows, dry_run=dry_run, force=force)
    print(f"Done: {applied} applied, {skipped} skipped.")
    if applied:
        print("\n  Rules are seeded as DRAFT and DISABLED. They do NOT run yet.")
        print("  Open each in the REIS rule editor for its family, save to compile,")
        print("  then deploy and enable. Re-run `verify` to confirm.")


if __name__ == "__main__":
    main()
