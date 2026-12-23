#!/usr/bin/env python3
"""
REIS Queues Injector
===================
Injects alert/scan queues (the post-scan case routing) into the REIS database:
the custom `batch_queues` and their role assignments. A queue chain routes a case
from one role to the next (next_queue), and a queue may run an exit_rule that
decides the case on finish.

New injector (config-loader had NO queue handler at all). CLIENT-AGNOSTIC: queue
names, chain, statuses and roles are read from CSV produced from an Olfa SFD.

Targets: batch_queues, batch_queue_in_roles.

Only CUSTOM queues are client config. REIS ships one "Default" queue per case_type
(KYC_SCREENING_ALERT, TRANSACTION_MONITORING_ALERT, TFS_ALERT, DS_ALERT) — do NOT
recreate those; the injector upserts by (name, case_type).

Enum reference (REIS 5.3; values observed in the live schema — see the REIS 5.3
docs / Confluence for the authoritative list):
  type: 0=KYC screening · 1=Transaction monitoring · 2=TFS · 4=DS
  exiting_alert_status / exiting_alert_sub_status: outgoing alert state codes
  finish_button_mode: 1=finish · 2=move-to-next-queue
  finish_action_confirmation: 0/1 confirm on finish

CSV contracts (headers; DictReader, so column order is free):
  queues       name,description,case_type,type,next_queue,exit_rule,expiration_rule,
               exiting_alert_status,exiting_alert_sub_status,finish_button_mode,
               finish_action_confirmation,exclude_user,user_can_move_to_any_queue,
               user_can_choose_any_sub_status,validity
      next_queue = the NEXT queue's name (stored as-is; that queue should exist)
      exit_rule  = a rule NAME (resolved to rules.id; blank -> NULL)
  queue-roles  queue,role[,case_type]      # both resolved by name

Usage:
  python scripts/inject-queues.py queues  queues.csv       [--dry-run]
  python scripts/inject-queues.py roles   queue-roles.csv  [--dry-run]
  python scripts/inject-queues.py all     modules/kyc/generated/<CLIENT>/csv [--dry-run]

Environment:
  DATABASE_URL  PostgreSQL connection string (see reis_inject_common).
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from reis_inject_common import (  # noqa: E402
    read_data, find_file, run_steps, parse_flags, classify, Changes,
)


def _int(row, key):
    v = (row.get(key) or "").strip()
    return int(v) if v else None


def _bool(row, key):
    v = (row.get(key) or "").strip().lower()
    if v in ("true", "1", "yes"):
        return True
    if v in ("false", "0", "no"):
        return False
    return None


def _queue_id(cur, name, case_type=None):
    if case_type:
        cur.execute("SELECT id FROM batch_queues WHERE name=%s AND case_type=%s", (name, case_type))
    else:
        cur.execute("SELECT id FROM batch_queues WHERE name=%s", (name,))
    rows = cur.fetchall()
    if len(rows) == 1:
        return rows[0][0]
    return None  # not found or ambiguous


def inject_queues(cur, rows, dry_run=False):
    """Upsert queues by (name, case_type). exit_rule resolved by rule name.

    A DRY RUN MUST MEAN SOMETHING: it resolves the same references the real
    path does and reports any row that would fail or be silently skipped.
    Counting CSV rows and returning would report success for a run that
    cannot work.
    """
    if dry_run:
        names = {(r.get("name") or "").strip() for r in rows}
        ch = Changes("queues")
        for row in rows:
            name = (row.get("name") or "").strip()
            ern = (row.get("exit_rule") or "").strip()
            if ern:
                cur.execute("SELECT id FROM rules WHERE name = %s", (ern,))
                if cur.fetchone() is None:
                    print(f"    ! queue '{name}': exit_rule '{ern}' does not exist in `rules` — "
                          f"it would be stored NULL and the queue could not decide a case")
            nq = (row.get("next_queue") or "").strip()
            if nq and nq not in names:
                cur.execute("SELECT 1 FROM batch_queues WHERE name = %s", (nq,))
                if cur.fetchone() is None:
                    print(f"    ! queue '{name}': next_queue '{nq}' exists neither in this CSV "
                          f"nor on the install — the chain would dead-end")
            # Compare the SAME fields the UPDATE below writes, resolved the SAME
            # way (exit_rule by name -> id). Reporting "would update" without
            # checking would be the very thing this diff exists to prevent.
            case_type = (row.get("case_type") or "").strip() or None
            exit_rule_id = None
            if ern:
                cur.execute("SELECT id FROM rules WHERE name = %s", (ern,))
                r = cur.fetchone()
                exit_rule_id = r[0] if r else None
            candidate = {
                "description": (row.get("description") or "").strip() or None,
                "case_type": case_type,
                "type": _int(row, "type"),
                "next_queue": nq or None,
                "exit_rule": exit_rule_id,
                "expiration_rule": _int(row, "expiration_rule"),
                "exiting_alert_status": _int(row, "exiting_alert_status"),
                "exiting_alert_sub_status": _int(row, "exiting_alert_sub_status"),
                "finish_button_mode": _int(row, "finish_button_mode"),
                "finish_action_confirmation": _int(row, "finish_action_confirmation"),
                "exclude_user": _bool(row, "exclude_user"),
                "user_can_move_to_any_queue": _bool(row, "user_can_move_to_any_queue"),
                "user_can_choose_any_sub_status": _bool(row, "user_can_choose_any_sub_status"),
                "validity": _int(row, "validity"),
            }
            # Mirror the COALESCE in the UPDATE: a blank preserves, so it is not a
            # change and must not appear in the diff. A preview that disagrees
            # with the write path is worse than no preview.
            desired = {k: v for k, v in candidate.items() if v is not None}
            cur.execute("SELECT id FROM batch_queues "
                        "WHERE name=%s AND case_type IS NOT DISTINCT FROM %s",
                        (name, case_type))
            ex = cur.fetchone()
            if ex is None:
                ch.add(name, "insert")
            else:
                action, changes = classify(cur, "batch_queues", {"id": ex[0]}, desired)
                ch.add(name, action, changes)
        ch.render(dry_run=True)
        return ch.touched, ch.unchanged
    done = skipped = 0
    for row in rows:
        name = row["name"]
        case_type = (row.get("case_type") or "").strip() or None
        exit_rule_id = None
        ern = (row.get("exit_rule") or "").strip()
        if ern:
            cur.execute("SELECT id FROM rules WHERE name = %s", (ern,))
            r = cur.fetchone()
            if r:
                exit_rule_id = r[0]
            else:
                print(f"    ~ queue '{name}': exit_rule '{ern}' not found in rules; left NULL")
        vals = (
            (row.get("description") or "").strip() or None,
            case_type, _int(row, "type"),
            (row.get("next_queue") or "").strip() or None,
            exit_rule_id, _int(row, "expiration_rule"),
            _int(row, "exiting_alert_status"), _int(row, "exiting_alert_sub_status"),
            _int(row, "finish_button_mode"), _int(row, "finish_action_confirmation"),
            _bool(row, "exclude_user"), _bool(row, "user_can_move_to_any_queue"),
            _bool(row, "user_can_choose_any_sub_status"), _int(row, "validity"),
        )
        cur.execute("SELECT id FROM batch_queues WHERE name=%s AND case_type IS NOT DISTINCT FROM %s",
                    (name, case_type))
        ex = cur.fetchone()
        if ex:
            # COALESCE: A BLANK CSV CELL PRESERVES THE LIVE VALUE, it never blanks
            # it. Without this, regenerating from an SFD that has no column for a
            # setting WIPES it — caught 2026-07-29, when a re-run would have reset
            # `validity` from 24 days to NULL on both live queues purely because
            # the SFD does not carry a validity column. Silent destruction of a
            # setting nobody asked to change.
            # Same semantics as inject-roles.py. To clear a value deliberately,
            # say so explicitly rather than leaving the cell empty.
            cur.execute("""UPDATE batch_queues SET
                description                    = COALESCE(%s, description),
                case_type                      = COALESCE(%s, case_type),
                type                           = COALESCE(%s, type),
                next_queue                     = COALESCE(%s, next_queue),
                exit_rule                      = COALESCE(%s, exit_rule),
                expiration_rule                = COALESCE(%s, expiration_rule),
                exiting_alert_status           = COALESCE(%s, exiting_alert_status),
                exiting_alert_sub_status       = COALESCE(%s, exiting_alert_sub_status),
                finish_button_mode             = COALESCE(%s, finish_button_mode),
                finish_action_confirmation     = COALESCE(%s, finish_action_confirmation),
                exclude_user                   = COALESCE(%s, exclude_user),
                user_can_move_to_any_queue     = COALESCE(%s, user_can_move_to_any_queue),
                user_can_choose_any_sub_status = COALESCE(%s, user_can_choose_any_sub_status),
                validity                       = COALESCE(%s, validity),
                is_enabled = true WHERE id=%s""", vals + (ex[0],))
        else:
            cur.execute("""INSERT INTO batch_queues (name, description, case_type, type,
                next_queue, exit_rule, expiration_rule, exiting_alert_status,
                exiting_alert_sub_status, finish_button_mode, finish_action_confirmation,
                exclude_user, user_can_move_to_any_queue, user_can_choose_any_sub_status,
                validity, created_on, is_enabled)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,NOW(),true)""",
                (name,) + vals)
        done += 1
    return done, skipped


def inject_queue_roles(cur, rows, dry_run=False):
    """Link queue -> role (both by name). queue resolved by name (+ optional case_type).

    A DRY RUN MUST MEAN SOMETHING: it resolves the same references the real
    path does and reports any row that would fail or be silently skipped.
    Counting CSV rows and returning would report success for a run that
    cannot work.
    """
    if dry_run:
        ch = Changes("queue roles")
        for row in rows:
            key = f"{row['queue']} -> {row['role']}"
            qid = _queue_id(cur, row["queue"], (row.get("case_type") or "").strip() or None)
            cur.execute("SELECT id FROM roles WHERE name = %s", (row["role"],))
            rr = cur.fetchone()
            if qid is None or rr is None:
                miss = row["queue"] if qid is None else row["role"]
                ch.skip(key, f"'{miss}' not found — this link WOULD BE SKIPPED, "
                             f"leaving the queue unworkable by that role")
                continue
            cur.execute("SELECT 1 FROM batch_queue_in_roles WHERE queue_id=%s AND role_id=%s",
                        (qid, rr[0]))
            ch.add(key, "unchanged" if cur.fetchone() else "insert")
        ch.render(dry_run=True)
        return ch.touched, ch.unchanged
    linked = skipped = 0
    for row in rows:
        qid = _queue_id(cur, row["queue"], (row.get("case_type") or "").strip() or None)
        cur.execute("SELECT id FROM roles WHERE name = %s", (row["role"],))
        rr = cur.fetchone()
        if qid is None or rr is None:
            miss = row["queue"] if qid is None else row["role"]
            print(f"    ! skip {row['queue']} -> {row['role']} (not found/ambiguous: {miss})")
            skipped += 1
            continue
        cur.execute("SELECT 1 FROM batch_queue_in_roles WHERE queue_id=%s AND role_id=%s", (qid, rr[0]))
        if not cur.fetchone():
            cur.execute("INSERT INTO batch_queue_in_roles (queue_id, role_id) VALUES (%s, %s)", (qid, rr[0]))
        linked += 1
    return linked, skipped


SUBTYPES = {
    "queues": (inject_queues,      ["queues.csv", "09-queues.csv", "batch_queues.csv"]),
    "roles":  (inject_queue_roles, ["queue-roles.csv", "10-queue-roles.csv"]),
}
ORDER = ["queues", "roles"]   # queues before role links (FK by name)


def main():
    argv, dry_run, _reset = parse_flags(sys.argv[1:])
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return
    if len(argv) < 2:
        print("Usage: inject-queues.py <queues|roles|all> <file-or-dir> [--dry-run]")
        sys.exit(1)
    subtype, target = argv[0], argv[1]
    if dry_run:
        print("  Mode: DRY RUN (no commit)")

    if subtype == "all":
        directory = Path(target)
        steps = []
        for st in ORDER:
            f = find_file(directory, SUBTYPES[st][1])
            if f:
                steps.append((st, SUBTYPES[st][0], read_data(f)))
            else:
                print(f"  {st:<8} (no file — skipped)")
        if not steps:
            print("ERROR: no queue CSVs found."); sys.exit(1)
        print(f"Injecting queues from {directory} ...")
        ins, skip = run_steps(steps, dry_run=dry_run)
        print(f"Done: {ins} applied, {skip} skipped.")
        return

    if subtype not in SUBTYPES:
        print(f"ERROR: unknown subtype '{subtype}'. Use: queues | roles | all"); sys.exit(1)
    f = Path(target)
    if not f.exists():
        print(f"ERROR: file not found: {f}"); sys.exit(1)
    print(f"Injecting queue {subtype} from {f} ...")
    ins, skip = run_steps([(subtype, SUBTYPES[subtype][0], read_data(f))], dry_run=dry_run)
    print(f"Done: {ins} applied, {skip} skipped.")


if __name__ == "__main__":
    main()
