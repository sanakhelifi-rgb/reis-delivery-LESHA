#!/usr/bin/env python3
"""
REIS AML Queues & Case Management Injector
==========================================
Injects the queue-based alert handling chain: queues, their role grants, case
type versions, and per-task access modes.

WHAT THIS PART MODELS
  A queue chain is a MAKER-CHECKER control implemented WITHOUT a workflow:
      analyst queue  --next_queue-->  director queue  --exit_rule-->  Completed
  `exclude_user = true` on the analyst queue is what stops the same person
  acting as their own checker. That flag IS the four-eyes control here; without
  it the chain still runs and the control silently does not exist.

TABLES, in dependency order:
  1. queues        batch_queues                        the queue itself
  2. queue-roles   batch_queue_in_roles(queue_id, role_id)   who may work it
  3. case-configs  case_config                         a case type VERSION
  4. access-modes  case_access_mode                    one mode per role
  5. task-perms    case_config_task_permission_level   per-task visibility

WHERE THE VALUES COME FROM
  The SFD, and only the SFD. Every label it carries is resolved through
  `scripts/aml_vocab.py`, which keys on the Olfa template's own LOV — the same
  list `aml-spec-checker` validates against — so an SFD that passes qcheck is an
  SFD this injector accepts. A label that is legitimate but whose stored integer
  has never been confirmed is NOT guessed: the run stops and says what to
  confirm, or keeps the installed value on a queue that already exists.

  Task types are read from the live `case_task` catalogue at run time. They are
  product, cannot be created, and differ between builds.

  A shape worth recognising but NOT copying: on a maker-checker chain the maker
  exits Active/for verification with exclude_user and a next_queue, and the
  checker exits Completed/completed. That is what platform trap AML-29 requires
  (a hand-off queue must not exit COMPLETED). It is a review heuristic — the
  SFD still decides, and this file never substitutes the pattern for what the
  SFD says.

CASE TYPE VERSIONS: a `case_config` row IS a version. The product allows several
per case type but only ONE deployed at a time, so injecting a new version must
retire the previous one — otherwise two configurations claim the same case type
and which one applies is undefined. This injector refuses to leave two deployed.

CSV contracts (headers; DictReader, so column order is free):
  queues        name,case_type,type,roles,description,finish_button_mode,
                exiting_alert_status,exiting_alert_sub_status,exclude_user,
                validity,next_queue,exit_rule,exit_access_mode,is_enabled
                (exit_access_mode names a case_access_mode and is applied by the
                 queue-exit-modes stage, which runs after those rows exist)
  case-configs  case_type,version,description,status
                (there is NO initial_queue: `case_config` has no such column and
                 nothing reads one. A newly created case lands in the seeded
                 "Default" queue for its case type and no setting redirects it.)
  access-modes  case_type,version,mode_name,start_mode,task_order,task_name,access_mode

Usage:
  python scripts/inject-aml-queues.py all modules/tm/generated/<CLIENT>/csv [--dry-run]

Environment:
  DATABASE_URL  PostgreSQL connection string (see reis_inject_common).
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from reis_inject_common import (  # noqa: E402
    read_data, find_file, run_steps, parse_flags, classify, Changes,
)

# VOCABULARY LIVES IN scripts/aml_vocab.py, NOT HERE.
#
# These four maps used to be local, and their keys came from one client's
# pre-template SFD ("pending", "enable button after processing all alerts").
# An SFD written to the Olfa template — the only kind that passes qcheck — hit
# `_lookup` and aborted on its first queue row. Generation mapped the same
# columns with DIFFERENT keys, so the two halves of the pipeline disagreed about
# what the SFD was allowed to say.
#
# aml_vocab keys on the TEMPLATE LOV, carries each value's provenance, and
# reports legacy vocabulary instead of silently accepting it. Add a value THERE,
# with its source — never re-introduce a map in this file.
import aml_vocab  # noqa: E402

# SFD `Task Name` -> case_task.task_type.
#
# TASK TYPES CANNOT BE CREATED. They are a product catalogue, so the ONLY
# authority for what exists is the live `case_task` table on the install being
# configured — which is why the catalogue is READ at run time (`_task_catalogue`)
# and not frozen here. It used to be a static list of "the 13 task types on this
# install"; on an install with a different build that list is quietly wrong, and
# a consultant with a perfectly good SFD gets every access-mode row skipped.
#
# What stays static is only the part the database cannot tell us: how a HUMAN
# LABEL in the SFD relates to a machine name. These are aliases, applied after
# an exact match against the live catalogue fails:
#   "Initial Review & Details"  -> DS_INITIAL_REVIEW   (extra word; DS_ prefix)
#   "Final decision & Approval" -> DS_FINAL_DECISION
# Deliberately NOT fuzzy. A wrong match grants a role the wrong task and is
# silent; no match is reported and costs one question.
#
# The SFD may legitimately carry either the LQT_Lists CODE (FORM_SUBMISSION_DS,
# INITIAL_REVIEW) or the label beside it ("Form submission"), because the
# template puts no LOV on `Task Name`. Both resolve.
TASK_ALIASES = {
    "form submission ds":             "FORM_SUBMISSION",
    "initial review":                 "DS_INITIAL_REVIEW",
    "initial review & details":       "DS_INITIAL_REVIEW",
    "initial review and details":     "DS_INITIAL_REVIEW",
    "alerts (ds_alerts)":             "DS_ALERTS",
    "transactions (ds_transactions)": "DS_TRANSACTIONS",
    "final decision":                 "DS_FINAL_DECISION",
    "final decision & approval":      "DS_FINAL_DECISION",
    "final decision and approval":    "DS_FINAL_DECISION",
    "screening results":              "SCREENING_RESULTS_ASSESSMENT",
    "screening results assessment":   "SCREENING_RESULTS_ASSESSMENT",
}

_TASK_CATALOGUE = None


def _task_catalogue(cur):
    """`case_task.task_type` as it exists on THIS install, lowercased -> exact.

    Read once per run. A task type absent here cannot be configured at all, so
    reporting it is the whole point — never approximate to the nearest name.
    """
    global _TASK_CATALOGUE
    if _TASK_CATALOGUE is None:
        cur.execute("SELECT task_type FROM case_task WHERE task_type IS NOT NULL")
        _TASK_CATALOGUE = {r[0].strip().lower(): r[0] for r in cur.fetchall()}
    return _TASK_CATALOGUE


def _task_type(cur, label):
    """Resolve one SFD `Task Name` to a live task type, or None.

    Order: exact catalogue match (the SFD carried the machine name), then the
    alias table (it carried a human label or an LQT code), then give up.
    """
    key = " ".join(str(label or "").split()).strip().lower()
    if not key:
        return None
    cat = _task_catalogue(cur)
    if key in cat:
        return cat[key]
    aliased = TASK_ALIASES.get(key)
    if aliased and aliased.lower() in cat:
        return cat[aliased.lower()]
    # An alias that names a type this install does not have is still a miss:
    # the caller reports it with the catalogue, so the consultant can see what
    # the install actually offers instead of guessing at the spelling.
    return None


_SKIP_EXISTING = False
_PENDING_QUEUES = set()
# The csv/ directory this run is reading from. A form's `content_file` is stored
# relative to its parent (the generated/{CLIENT} directory), so the CSV stays
# portable between machines instead of carrying an absolute path.
_CSV_DIR = None
# Objects an earlier stage of THIS run creates. In a dry run nothing is written,
# so a later stage would report every dependency as missing and understate the
# change — the third time this pattern has bitten in this plugin.
_PENDING_FORMS = set()
_PENDING_TASKS = {}      # (case_type, taskName) -> True


def _b(v, default=False):
    s = str(v).strip().lower()
    if s in ("true", "1", "yes", "y", "oui", "vrai"):
        return True
    if s in ("false", "0", "no", "n", "non", "faux"):
        return False
    return default


def _case_type(code, where):
    """SFD short code (LQT_Lists[CaseType_AML]) -> (REIS case_type, type ordinal)."""
    r = aml_vocab.resolve("case_type", code, blank_ok=False)
    if r.usable:
        return r.value
    # Accept the full REIS name too, so a CSV written straight against the DB
    # still injects. The short code stays the SFD's vocabulary.
    key = (code or "").strip().upper()
    for term in aml_vocab.CASE_TYPES.values():
        if key == term.value[0]:
            return term.value
    raise SystemExit(f"ERROR: {where}\n  {r.message}\n  Nothing was written.")


def _queue_current(cur, name, case_type):
    """The queue's installed column values, or {} when it does not exist yet.

    Only consulted to KEEP a value whose label is valid but whose integer is not
    grounded (see `_vocab`). Never used as a source of truth for what the SFD
    should say — the reference install's own queue rows were written from a
    pre-template SFD, so reading configuration back out of them and calling it
    grounding is exactly the circularity aml_vocab.py warns about.
    """
    try:
        cur.execute(
            "SELECT finish_button_mode, exiting_alert_status, exiting_alert_sub_status "
            "FROM batch_queues WHERE name = %s AND case_type = %s",
            (name, case_type))
        r = cur.fetchone()
    except Exception:
        return {}
    if not r:
        return {}
    return {"finish_button_mode": r[0],
            "exiting_alert_status": r[1],
            "exiting_alert_sub_status": r[2]}


def _vocab(field, value, where, keep=None):
    """Resolve one SFD label to the integer/string REIS stores.

    Injection is the point where refusing to write is right, so unlike
    generation this does NOT continue on a bad value:

      verified / legacy  -> the value (legacy is announced, and announced every
                            run until the SFD is corrected, because a legacy
                            label that keeps working is a label nobody fixes)
      ungrounded         -> STOP. The label is legitimate but the integer it
                            maps to has never been confirmed. `keep` lets the
                            caller offer the installed value instead, which is
                            the honest no-op for a queue that already exists.
      unknown / missing  -> STOP. The SFD says something the template does not
                            offer; that is fixed in the SFD, not mapped here.

    Stopping prints what to do next, because the consultant running this is a
    domain expert who did not write the pipeline.
    """
    r = aml_vocab.resolve(field, value)
    if r.status == aml_vocab.LEGACY:
        print(f"  [legacy] {where}: {r.message}")
        return r.value
    if r.usable or (r.value is None and r.status == aml_vocab.VERIFIED):
        return r.value
    if r.status == aml_vocab.UNGROUNDED and keep is not None:
        print(f"  [keep]   {where}: {r.message}")
        print(f"           Keeping the installed value ({keep}) rather than guessing. "
              f"Confirm it in the queue admin UI and record it in aml_vocab.py.")
        return keep
    raise SystemExit(
        f"ERROR: {where}\n"
        f"  {r.message}\n"
        f"  Nothing was written. Fix the SFD (or ground the value in "
        f"scripts/aml_vocab.py) and re-run.")


def _queue_id(cur, name, case_type=None):
    """Resolve a queue by name, SCOPED BY CASE TYPE.

    QUEUE NAMES ARE NOT UNIQUE. A REIS install seeds one queue called "Default"
    per case type -- four of them here (KYC_SCREENING_ALERT, TFS_ALERT,
    TRANSACTION_MONITORING_ALERT, DS_ALERT). Matching on name alone returns
    whichever has the lowest id, so configuring the DS "Default" would silently
    rewrite the TFS one: case_type and type overwritten, the real TFS default
    queue destroyed, and every diff line looking plausible.

    case_type is optional only because `next_queue` is stored as a bare name and
    is therefore resolved within its own case type by the caller.
    """
    if case_type:
        cur.execute("SELECT id FROM batch_queues WHERE name=%s AND case_type=%s",
                    (name, case_type))
    else:
        cur.execute("SELECT id FROM batch_queues WHERE name=%s", (name,))
    rows = cur.fetchall()
    if len(rows) > 1:
        raise SystemExit(
            f"ERROR: {len(rows)} queues are named '{name}'"
            + (f" for case type {case_type}" if case_type else "")
            + ". Refusing to guess which one the CSV means.")
    return rows[0][0] if rows else None


def _role_id(cur, name):
    cur.execute("SELECT id FROM roles WHERE name = %s", (name,))
    r = cur.fetchone()
    return r[0] if r else None


def _next_id(cur, table):
    cur.execute(f"SELECT COALESCE(MAX(id), 0) + 1 FROM {table}")
    return cur.fetchone()[0]


# ==================================================================
# 1. batch_queues
# ==================================================================

def _maxlen(cur, table, column):
    """Live max length of a varchar column, or None if unbounded."""
    cur.execute("""SELECT character_maximum_length FROM information_schema.columns
                    WHERE table_name=%s AND column_name=%s""", (table, column))
    r = cur.fetchone()
    return r[0] if r else None


def inject_queues(cur, rows, dry_run=False):
    ch = Changes("queues")
    # batch_queues.description is varchar(255). An over-long value raises
    # StringDataRightTruncation at COMMIT time only, so a dry run reported the
    # change as fine and the real run aborted the whole stage mid-way -- after
    # the later stages had already been applied. Check it up front, where the
    # dry run can see it, and report rather than silently truncating a value the
    # consultant wrote in the SFD.
    desc_max = _maxlen(cur, "batch_queues", "description")
    # Pre-scan EVERY name before validating any row. A chain is written
    # analyst-first, so the analyst names a director queue that appears LATER in
    # the file; populating this as we go would reject the first row of every
    # correctly-ordered chain.
    _PENDING_QUEUES.update((r.get("name") or "").strip()
                           for r in rows if (r.get("name") or "").strip())
    for row in rows:
        name = (row.get("name") or "").strip()
        if not name:
            continue
        case_type, qtype = _case_type(row.get("case_type"), f"queue '{name}'")
        # What this queue looks like on the install RIGHT NOW. Used only to keep
        # a value that the SFD states legitimately but whose integer is not yet
        # grounded — better an unchanged row than a guessed one.
        installed = _queue_current(cur, name, case_type)
        fbm = _vocab("finish_button_mode", row.get("finish_button_mode"),
                     f"queue '{name}' finish_button_mode",
                     keep=installed.get("finish_button_mode"))
        st = _vocab("exiting_alert_status", row.get("exiting_alert_status"),
                    f"queue '{name}' exiting_alert_status",
                    keep=installed.get("exiting_alert_status"))
        sub = _vocab("exiting_alert_sub_status", row.get("exiting_alert_sub_status"),
                     f"queue '{name}' exiting_alert_sub_status",
                     keep=installed.get("exiting_alert_sub_status"))
        excl = _b(row.get("exclude_user"))
        # `is_enabled` was hardcoded true on both paths, so a queue could be
        # created and edited through this pipeline but never RETIRED through it.
        # Retiring one matters: superseding a queue while leaving it enabled
        # leaves two queues competing for the same case type, and cases split
        # between them. Blank still means enabled, so existing CSVs are unchanged.
        raw_en = (row.get("is_enabled") or "").strip()
        enabled = True if raw_en == "" else _b(raw_en)
        validity = int(row["validity"]) if (row.get("validity") or "").strip() else None
        nxt = (row.get("next_queue") or "").strip() or None
        desc = (row.get("description") or "").strip() or None
        if desc and desc_max and len(desc) > desc_max:
            ch.skip(name, f"description is {len(desc)} characters; the column holds "
                          f"{desc_max}. Shorten it in the SFD — truncating here would "
                          f"silently change what the spec says.")
            continue

        # A next_queue that resolves to nothing breaks the chain SILENTLY: the
        # case simply never moves on, and REIS reports no error.
        if nxt and nxt not in _PENDING_QUEUES and _queue_id(cur, nxt, case_type) is None:
            ch.skip(name, f"next_queue '{nxt}' does not exist and is not created by "
                          f"this run — the chain would dead-end here")
            continue

        exit_rule_name = (row.get("exit_rule") or "").strip()
        exit_rule_id = None
        if exit_rule_name:
            cur.execute("SELECT id FROM rules WHERE name = %s", (exit_rule_name,))
            r = cur.fetchone()
            if r is None:
                ch.skip(name, f"exit rule '{exit_rule_name}' not found in `rules` — "
                              f"inject the queue rules first")
                continue
            exit_rule_id = r[0]

        existing = _queue_id(cur, name, case_type)
        if existing is not None and _SKIP_EXISTING:
            ch.skip(name, "already exists — left untouched (--skip-existing)")
            continue

        desired = {"case_type": case_type, "type": qtype, "description": desc,
                   "finish_button_mode": fbm, "exiting_alert_status": st,
                   "exiting_alert_sub_status": sub, "exclude_user": excl,
                   "validity": validity, "next_queue": nxt, "exit_rule": exit_rule_id,
                   "is_enabled": enabled}
        if existing is not None:
            # Key on the ID we already resolved, NOT on the name: names are not
            # unique across case types, so a name-keyed diff can describe a
            # different row than the one the UPDATE below actually writes.
            action, changes = classify(cur, "batch_queues", {"id": existing}, desired)
            ch.add(name, action, changes)
        else:
            ch.add(name, "insert")
        if dry_run:
            continue

        if existing is not None:
            cur.execute("""
                UPDATE batch_queues SET case_type=%s, type=%s, description=%s,
                    finish_button_mode=%s, exiting_alert_status=%s,
                    exiting_alert_sub_status=%s, exclude_user=%s, validity=%s,
                    next_queue=%s, exit_rule=%s, is_enabled=%s,
                    last_modified_on=NOW()
                WHERE id=%s
            """, (case_type, qtype, desc, fbm, st, sub, excl, validity, nxt,
                  exit_rule_id, enabled, existing))
        else:
            cur.execute("""
                INSERT INTO batch_queues (id, name, case_type, type, description,
                    finish_button_mode, exiting_alert_status, exiting_alert_sub_status,
                    exclude_user, validity, next_queue, exit_rule, is_enabled, created_on)
                VALUES (%s,%s,%s,%s,%s, %s,%s,%s, %s,%s,%s,%s, %s, NOW())
            """, (_next_id(cur, "batch_queues"), name, case_type, qtype, desc,
                  fbm, st, sub, excl, validity, nxt, exit_rule_id, enabled))
    ch.render(dry_run=dry_run)
    return ch.touched, ch.unchanged


# ==================================================================
# 2. batch_queue_in_roles
# ==================================================================

def inject_queue_roles(cur, rows, dry_run=False):
    """Grant roles on each queue. A queue with no role is invisible to everyone."""
    ch = Changes("queue-roles")
    for row in rows:
        qname = (row.get("name") or "").strip()
        roles = [r.strip() for r in (row.get("roles") or "").split(";") if r.strip()]
        # scoped: several case types seed a queue called "Default"
        qcase = _case_type(row.get("case_type"), f"queue '{qname}'")[0] if qname else None
        if not qname:
            continue
        if not roles:
            ch.skip(qname, "no roles — the queue would be invisible to every user")
            continue
        qid = _queue_id(cur, qname, qcase)
        for rname in roles:
            key = f"{qname} -> {rname}"
            rid = _role_id(cur, rname)
            if rid is None:
                ch.skip(key, f"role '{rname}' not found on this install")
                continue
            if qid is None:
                ch.add(key, "insert")   # queue arrives earlier in this same run
                continue
            cur.execute("SELECT 1 FROM batch_queue_in_roles WHERE queue_id=%s AND role_id=%s",
                        (qid, rid))
            if cur.fetchone():
                ch.add(key, "unchanged")
                continue
            ch.add(key, "insert")
            if not dry_run:
                cur.execute("INSERT INTO batch_queue_in_roles (queue_id, role_id) "
                            "VALUES (%s, %s)", (qid, rid))
    ch.render(dry_run=dry_run)
    return ch.touched, ch.unchanged


# ==================================================================
# 3. case_config  (a row IS a case type VERSION)
# ==================================================================

def inject_case_configs(cur, rows, dry_run=False):
    """Create a new case type version and retire the one it replaces.

    Only ONE version may be deployed per case type. Injecting a new version
    without retiring the old one leaves two rows claiming the same case type,
    and which one REIS applies is undefined — so this disables the previous
    DEPLOYED version and says so.
    """
    ch = Changes("case-configs")
    for row in rows:
        code = (row.get("case_type") or "").strip()
        if not code:
            continue
        case_type, _ = _case_type(code, f"case config '{code}'")
        version = (row.get("version") or "").strip()
        desc = (row.get("description") or "").strip() or None
        key = f"{code} v{version}"

        # Same description+case_type twice means the version already landed.
        cur.execute("SELECT id FROM case_config WHERE case_type=%s AND description=%s",
                    (case_type, desc))
        found = cur.fetchone()
        if found and _SKIP_EXISTING:
            ch.skip(key, "already exists — left untouched (--skip-existing)")
            continue
        if found:
            ch.add(key, "unchanged")
            continue

        cur.execute("""SELECT id FROM case_config
                        WHERE case_type=%s AND is_enabled=true""", (case_type,))
        superseded = [r[0] for r in cur.fetchall()]
        note = (f"new version; retires {len(superseded)} enabled version(s): "
                f"{superseded}") if superseded else "new version; none enabled yet"
        ch.add(key, "insert", [("note", "", note)])
        if dry_run:
            continue

        for old in superseded:
            cur.execute("UPDATE case_config SET is_enabled=false, "
                        "last_modified_on=NOW() WHERE id=%s", (old,))
        cur.execute("""
            INSERT INTO case_config (id, case_type, description, status,
                                     is_enabled, created_on)
            VALUES (%s, %s, %s, 'DEPLOYED', true, NOW())
        """, (_next_id(cur, "case_config"), case_type, desc))
    ch.render(dry_run=dry_run)
    return ch.touched, ch.unchanged


# ==================================================================
# 4. case_access_mode + case_config_task_permission_level
# ==================================================================

def inject_access_modes(cur, rows, dry_run=False):
    """One access mode per role, and a permission row per (mode, task).

    Task names in the SFD are DISPLAY LABELS ("Final decision & Approval"); the
    database keys tasks by `case_task.task_type` (FINAL_DECISION). A label that
    resolves to no task is REPORTED, never guessed: a missing permission row
    silently leaves that task invisible to that role.
    """
    ch = Changes("access-modes")

    # group the flat CSV into (case_type, version, mode) -> [(order, task, perm)]
    modes = {}
    for row in rows:
        code = (row.get("case_type") or "").strip()
        mode = (row.get("mode_name") or "").strip()
        if not code or not mode:
            continue
        key = (code, (row.get("version") or "").strip(), mode)
        modes.setdefault(key, {"start": _b(row.get("start_mode")), "tasks": []})
        modes[key]["tasks"].append((
            (row.get("task_order") or "").strip(),
            (row.get("task_name") or "").strip(),
            # No silent default: an access mode is a PERMISSION. Defaulting a
            # blank to VIEW hides a maker-checker row the SFD forgot, and an
            # inverted grant is invisible once injected.
            _vocab("access_mode", row.get("access_mode"),
                   f"access mode '{mode}' task '{row.get('task_name')}'"),
        ))

    for (code, version, mode), spec in modes.items():
        case_type, _ = _case_type(code, f"access mode '{mode}'")
        label = f"{code} v{version} / {mode}"

        cur.execute("""SELECT id FROM case_config
                        WHERE case_type=%s AND is_enabled=true
                     ORDER BY id DESC LIMIT 1""", (case_type,))
        cfg = cur.fetchone()
        if cfg is None:
            ch.skip(label, f"no enabled case_config for {case_type} — inject the "
                           f"case configs first")
            continue
        config_id = cfg[0]

        cur.execute("""SELECT id FROM case_access_mode
                        WHERE config_id=%s AND name=%s""", (config_id, mode))
        found = cur.fetchone()
        if found and _SKIP_EXISTING:
            ch.skip(label, "already exists — left untouched (--skip-existing)")
            continue
        existing_mode_id = found[0] if found else None

        # Resolve every task label BEFORE writing anything, so a mode is never
        # created with only some of its permissions.
        cur.execute("""
            SELECT ct.task_type, t.id, t.parameters FROM case_config_task t
              JOIN case_task ct ON ct.id = t.task_id
             WHERE t.config_id = %s
        """, (config_id,))
        wired, by_task_name = {}, {}
        for ttype_, tid_, params_ in cur.fetchall():
            wired.setdefault(ttype_, tid_)
            # A case type may carry the SAME task_type more than once — the STR
            # is two FORM_SUBMISSION tasks, one per role, told apart only by the
            # form bound to each. So index by the taskName in `parameters` too,
            # or the second one is unreachable and its permissions land on the
            # first.
            if params_:
                # psycopg2 returns jsonb ALREADY DECODED as a dict; json.loads on
                # it raises, which silently left this index empty and made every
                # form-bound task unresolvable.
                try:
                    d = params_ if isinstance(params_, dict) else json.loads(params_)
                    tn = (d or {}).get("taskName")
                    if tn:
                        by_task_name[" ".join(str(tn).lower().split())] = tid_
                except (ValueError, TypeError):
                    pass

        resolved, missing = [], []
        for order, task_label, perm in spec["tasks"]:
            key = " ".join(task_label.lower().split())
            if key in by_task_name:            # a specific form-bound task
                resolved.append((by_task_name[key], perm))
                continue
            if (code, key) in _PENDING_TASKS:  # created earlier in this same run
                resolved.append((None, perm))
                continue
            ttype = _task_type(cur, task_label)
            if ttype is None:
                # Show what the install DOES offer. "unknown label" alone sends
                # the consultant back to the SFD to guess at spellings; the
                # catalogue is the answer they actually need.
                offered = ", ".join(sorted(_task_catalogue(cur).values()))
                missing.append((f"{task_label} (no such task type on this install; "
                                f"available: {offered})", perm))
            elif ttype not in wired:
                missing.append((f"{task_label} -> {ttype} (not wired to this "
                                f"case config)", perm))
            else:
                resolved.append((wired[ttype], perm))
        if missing:
            ch.skip(label, f"{len(missing)} task label(s) resolve to no task on this "
                           f"config: {[m[0] for m in missing]}. The role would not see "
                           f"them at all.")
            continue

        # A NEW mode: create it and all of its permissions in one go.
        if existing_mode_id is None:
            ch.add(label, "insert", [("tasks", "", f"{len(resolved)} permission(s), "
                                                   f"start_mode={spec['start']}")])
            if dry_run:
                continue
            mode_id = _next_id(cur, "case_access_mode")
            cur.execute("""
                INSERT INTO case_access_mode (id, case_type, name, start_mode, is_default,
                                              config_id, is_enabled, created_on)
                VALUES (%s, %s, %s, %s, false, %s, true, NOW())
            """, (mode_id, case_type, mode, spec["start"], config_id))
            for task_id, perm in resolved:
                if task_id is None:
                    # Only reachable in a dry run, where the task was counted as
                    # pending rather than actually created.
                    continue
                cur.execute("""
                    INSERT INTO case_config_task_permission_level
                           (id, permission_level, case_access_mode_id, case_config_task_id)
                    VALUES (%s, %s, %s, %s)
                """, (_next_id(cur, "case_config_task_permission_level"), perm,
                      mode_id, task_id))
            continue

        # An EXISTING mode still has to have its permission rows reconciled, one
        # per (mode, task). Reporting the whole mode "unchanged" and moving on --
        # which is what this did -- meant a task ADDED to a live case config
        # never got a permission row, and was therefore invisible to that role in
        # the UI while every dry run reported success. Growing a case config by a
        # task is the normal way this configuration evolves, so this path matters
        # more than the create-from-nothing one.
        mode_id = existing_mode_id
        for task_id, perm in resolved:
            if task_id is None:
                # dry run: the task is created earlier in this same run
                ch.add(f"{label} / (pending task)", "insert", [("permission", "", perm)])
                continue
            cur.execute("""SELECT id, permission_level
                             FROM case_config_task_permission_level
                            WHERE case_access_mode_id=%s AND case_config_task_id=%s""",
                        (mode_id, task_id))
            prow = cur.fetchone()
            if prow is None:
                ch.add(f"{label} / task {task_id}", "insert", [("permission", "", perm)])
                if dry_run:
                    continue
                cur.execute("""
                    INSERT INTO case_config_task_permission_level
                           (id, permission_level, case_access_mode_id, case_config_task_id)
                    VALUES (%s, %s, %s, %s)
                """, (_next_id(cur, "case_config_task_permission_level"), perm,
                      mode_id, task_id))
            elif prow[1] != perm:
                ch.add(f"{label} / task {task_id}", "update",
                       [("permission", prow[1], perm)])
                if dry_run:
                    continue
                cur.execute("""UPDATE case_config_task_permission_level
                                  SET permission_level=%s WHERE id=%s""", (perm, prow[0]))
            else:
                ch.add(f"{label} / task {task_id}", "unchanged")
    ch.render(dry_run=dry_run)
    return ch.touched, ch.unchanged


def inject_queue_exit_modes(cur, rows, dry_run=False):
    """Point each queue at the access mode a case takes when it LEAVES that queue.

    WHY THIS IS ITS OWN STAGE, RUN LAST
    `batch_queues.exit_access_mode` is a foreign key into `case_access_mode`, and
    those rows are created by the access-modes stage. The queues stage runs first
    -- it has to, because case configs name an initial queue -- so it cannot
    resolve this yet. Wiring it here, after the modes exist, is the only ordering
    that works on a first run.

    WHAT GOES WRONG WITHOUT IT
    The case still hops to the next queue, so the chain LOOKS correct. But it
    arrives carrying the mode it had in the previous queue, so a director opens
    the case in Analyst mode: EDIT on the analyst's form, VIEW on their own. The
    permissions are exactly inverted and nothing reports an error.
    """
    ch = Changes("queue-exit-modes")
    for row in rows:
        name = (row.get("name") or "").strip()
        mode_name = (row.get("exit_access_mode") or "").strip()
        if not name:
            continue
        if not mode_name:
            # A terminal queue has nowhere to send the case, so no exit mode.
            if (row.get("next_queue") or "").strip():
                ch.skip(name, "has a next_queue but no exit_access_mode — the case "
                              "will arrive there in the PREVIOUS queue's mode, "
                              "inverting the permissions")
            continue

        qcase = _case_type(row.get("case_type"), f"queue '{name}'")[0]
        qid = _queue_id(cur, name, qcase)
        if qid is None:
            ch.skip(name, "queue does not exist")
            continue

        cur.execute("""SELECT am.id FROM case_access_mode am
                         JOIN batch_queues q ON q.case_type = am.case_type
                        WHERE q.id = %s AND am.name = %s AND am.is_enabled = true
                          AND am.config_id = (SELECT id FROM case_config
                                               WHERE case_type = q.case_type
                                                 AND is_enabled = true
                                            ORDER BY id DESC LIMIT 1)""",
                    (qid, mode_name))
        m = cur.fetchone()
        if m is None:
            ch.skip(name, f"no enabled access mode named '{mode_name}' on the "
                          f"deployed case config for this queue")
            continue
        mode_id = m[0]

        cur.execute("SELECT exit_access_mode FROM batch_queues WHERE id=%s", (qid,))
        current = cur.fetchone()[0]
        if current == mode_id:
            ch.add(name, "unchanged")
            continue
        ch.add(name, "update", [("exit_access_mode", str(current), f"{mode_name} ({mode_id})")])
        if dry_run:
            continue
        cur.execute("UPDATE batch_queues SET exit_access_mode=%s WHERE id=%s",
                    (mode_id, qid))
    ch.render(dry_run=dry_run)
    return ch.touched, ch.unchanged


# ==================================================================
# 3b. forms + the FORM_SUBMISSION tasks that host them
# ==================================================================

FORM_TYPE_CASE_TASK = 8      # verified: forms 3/4 on this install are type 8


def inject_forms(cur, rows, dry_run=False):
    """Upsert case-task forms (type 8) from FormIO JSON files.

    The form is keyed by CODE, because that is what a FORM_SUBMISSION task
    references: case_config_task.parameters = {"formCode": ..., "taskName": ...}.
    A form whose code does not match the task's formCode injects fine and the
    task then opens nothing.
    """
    ch = Changes("forms")
    for row in rows:
        code = (row.get("code") or "").strip()
        if not code:
            continue
        name = (row.get("name") or "").strip() or code
        rel = (row.get("content_file") or "").strip()
        # content_file is relative to the generated/{CLIENT} directory, which is
        # the parent of the csv/ directory the CSV was read from.
        path = (_CSV_DIR.parent / rel) if _CSV_DIR else Path(rel)
        if not path.exists():
            ch.skip(code, f"content file not found: {path}")
            continue
        content = path.read_text(encoding="utf-8")
        ftype = int(row.get("type") or FORM_TYPE_CASE_TASK)
        etype = int(row.get("entity_type") or 0)
        status = int(row.get("status") or 1)

        _PENDING_FORMS.add(code)
        cur.execute("SELECT id FROM forms WHERE code = %s", (code,))
        found = cur.fetchone()
        if found and _SKIP_EXISTING:
            ch.skip(code, "already exists — left untouched (--skip-existing)")
            continue
        if found:
            action, changes = classify(cur, "forms", {"code": code},
                                       {"name": name, "type": ftype,
                                        "entity_type": etype, "status": status})
            ch.add(code, action, changes)
        else:
            ch.add(code, "insert", [("fields", "", f"{content.count('\"key\"')} field(s)")])
        if dry_run:
            continue

        if found:
            cur.execute("""UPDATE forms SET name=%s, content=%s, type=%s,
                           entity_type=%s, status=%s, is_enabled=true WHERE code=%s""",
                        (name, content, ftype, etype, status, code))
        else:
            cur.execute("""
                INSERT INTO forms (id, code, name, content, type, entity_type,
                                   status, is_enabled, created_on)
                VALUES (%s,%s,%s,%s,%s,%s,%s, true, NOW())
            """, (_next_id(cur, "forms"), code, name, content, ftype, etype, status))
    ch.render(dry_run=dry_run)
    return ch.touched, ch.unchanged


def inject_case_tasks(cur, rows, dry_run=False):
    """Add a task to a case type version, binding a form when it is a
    FORM_SUBMISSION task.

    This CHANGES THE CASE'S TASK LIST, not just its permissions — which is why
    it is a deliberate, separate step rather than a side effect of the access
    modes.
    """
    ch = Changes("case-tasks")
    for row in rows:
        code = (row.get("case_type") or "").strip()
        ttype = (row.get("task_type") or "").strip().upper()
        if not code or not ttype:
            continue
        case_type, _ = _case_type(code, f"case task '{ttype}'")
        key = f"{code} / {ttype}"

        cur.execute("""SELECT id FROM case_config WHERE case_type=%s AND is_enabled=true
                     ORDER BY id DESC LIMIT 1""", (case_type,))
        cfg = cur.fetchone()
        if cfg is None:
            ch.skip(key, f"no enabled case_config for {case_type}")
            continue
        config_id = cfg[0]

        cur.execute("SELECT id FROM case_task WHERE task_type=%s", (ttype,))
        t = cur.fetchone()
        if t is None:
            ch.skip(key, f"task type '{ttype}' does not exist on this install")
            continue
        task_id = t[0]

        form_code = (row.get("form_code") or "").strip()
        task_name = (row.get("task_name") or "").strip()
        params = None
        if form_code:
            cur.execute("SELECT 1 FROM forms WHERE code=%s", (form_code,))
            if cur.fetchone() is None and form_code not in _PENDING_FORMS:
                ch.skip(key, f"form '{form_code}' does not exist and is not created "
                             f"by this run — the task would open nothing")
                continue
            params = json.dumps({"formCode": form_code, "taskName": task_name or form_code})
            if task_name:
                _PENDING_TASKS[(code, " ".join(task_name.lower().split()))] = True

        order = int(row["display_order"]) if (row.get("display_order") or "").strip() else 99
        # `parameters` is jsonb: COALESCE(parameters,'') fails because '' is not
        # valid JSON. Compare as text, and match on the taskName rather than the
        # whole blob so key order or whitespace does not create a duplicate.
        cur.execute("""SELECT id FROM case_config_task
                        WHERE config_id=%s AND task_id=%s
                          AND COALESCE(parameters::text,'') = COALESCE(%s,'')""",
                    (config_id, task_id, params))
        if cur.fetchone():
            ch.add(key, "unchanged")
            continue
        ch.add(key, "insert", [("form", "", form_code or "(none)")])
        if dry_run:
            continue
        cur.execute("""
            INSERT INTO case_config_task (id, config_id, task_id, display_order,
                                          parameters, show_customer_card,
                                          is_enabled, created_on)
            VALUES (%s,%s,%s,%s,%s, false, true, NOW())
        """, (_next_id(cur, "case_config_task"), config_id, task_id, order, params))
    ch.render(dry_run=dry_run)
    return ch.touched, ch.unchanged


SUBTYPES = {
    "queues":       (inject_queues,       ["40-queues.csv"]),
    "queue-roles":  (inject_queue_roles,  ["40-queues.csv"]),
    "case-configs": (inject_case_configs, ["42-case-configs.csv"]),
    "forms":        (inject_forms,        ["44-forms.csv"]),
    "case-tasks":   (inject_case_tasks,   ["45-case-tasks.csv"]),
    "access-modes": (inject_access_modes, ["43-access-modes.csv"]),
    "queue-exit-modes": (inject_queue_exit_modes, ["40-queues.csv"]),
}
# forms before case-tasks (a task binds a form by code), case-tasks before
# access-modes (a permission row needs the task to exist), and queue-exit-modes
# DEAD LAST because it points a queue at a case_access_mode row that the
# access-modes stage has only just created.
ORDER = ["queues", "queue-roles", "case-configs", "forms", "case-tasks",
         "access-modes", "queue-exit-modes"]


def main():
    global _SKIP_EXISTING, _CSV_DIR
    raw = sys.argv[1:]
    _SKIP_EXISTING = "--skip-existing" in raw
    argv, dry_run, _reset = parse_flags([a for a in raw if a != "--skip-existing"])

    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return
    if len(argv) < 2:
        print("Usage: inject-aml-queues.py <queues|queue-roles|all> <file-or-dir> "
              "[--dry-run] [--skip-existing]")
        sys.exit(1)
    subtype, target = argv[0], argv[1]
    if dry_run:
        print("  Mode: DRY RUN (no commit)")
    if _SKIP_EXISTING:
        print("  Mode: SKIP EXISTING")

    if subtype == "all":
        directory = Path(target)
        _CSV_DIR = directory.resolve()
        steps = []
        for st in ORDER:
            f = find_file(directory, SUBTYPES[st][1])
            if f:
                steps.append((st, SUBTYPES[st][0], read_data(f)))
            else:
                print(f"  {st:<14} (no file — skipped)")
        if not steps:
            print("ERROR: no queue CSVs found in directory."); sys.exit(1)
        print(f"Injecting AML queues from {directory} ...")
        ins, skip = run_steps(steps, dry_run=dry_run)
        print(f"Done: {ins} applied, {skip} skipped.")
        return

    if subtype not in SUBTYPES:
        print(f"ERROR: unknown subtype '{subtype}'. Use: {', '.join(ORDER)} | all")
        sys.exit(1)
    f = Path(target)
    if f.is_dir():
        _CSV_DIR = f.resolve()
        found = find_file(f, SUBTYPES[subtype][1])
        if not found:
            print(f"ERROR: no {subtype} CSV in {f}"); sys.exit(1)
        f = found
    else:
        _CSV_DIR = f.resolve().parent
    if not f.exists():
        print(f"ERROR: file not found: {f}"); sys.exit(1)
    print(f"Injecting {subtype} from {f} ...")
    ins, skip = run_steps([(subtype, SUBTYPES[subtype][0], read_data(f))], dry_run=dry_run)
    print(f"Done: {ins} applied, {skip} skipped.")


if __name__ == "__main__":
    main()
