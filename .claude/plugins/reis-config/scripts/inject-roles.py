#!/usr/bin/env python3
"""
REIS Roles Injector
==================
Injects CLIENT roles into the REIS database: the custom business roles and their
composite memberships (which existing default roles each aggregates), plus
optional separation-of-duties (denied) pairs.

Split out of the monolithic config-loader.py and EXTENDED — config-loader's role
handler only inserted flat role rows; it did NOT wire `composite_roles`, which is
where a business role actually gets its menu/API permissions. CLIENT-AGNOSTIC:
role names, memberships and flags are read from CSV produced from an Olfa SFD.

IMPORTANT: only CUSTOM business roles are client config. The REIS platform ships
hundreds of default roles (RCS_* API perms, SUBMENU_* menu perms, TECHNICAL_*,
AgentKYC/AnalystKYC, ...). Do NOT recreate those — a composite child just
references a default role that already exists in the target install (resolved by
name); if a child is missing, the link is skipped with a warning.

Targets: roles, composite_roles, denied_roles.

CSV contracts (headers; DictReader, so column order is free):
  roles       name,type,technical,data_admin,home_page,priorite,application_type
              # type defaults 'Custom'; technical/data_admin default false; priorite 0
  composites  composite,child_role          # both resolved by role name
  denied      role,denied_role              # separation of duties (optional)

Usage:
  python scripts/inject-roles.py roles      roles.csv           [--dry-run]
  python scripts/inject-roles.py composites role-composites.csv [--dry-run]
  python scripts/inject-roles.py denied     role-denied.csv     [--dry-run]
  python scripts/inject-roles.py all modules/kyc/generated/<CLIENT>/csv [--dry-run]

Environment:
  DATABASE_URL  PostgreSQL connection string (see reis_inject_common).
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from reis_inject_common import (  # noqa: E402
    read_data, find_file, run_steps, parse_flags, classify, Changes,
)


def _b(v, default=False):
    s = str(v).strip().lower()
    if s in ("true", "1", "yes", "y"):
        return True
    if s in ("false", "0", "no", "n"):
        return False
    return default


def _role_id(cur, name):
    cur.execute("SELECT id FROM roles WHERE name = %s", (name,))
    r = cur.fetchone()
    return r[0] if r else None


# Custom roles this run is about to create. Lets the dry-run name resolution tell
# a genuine typo from a child that exists only later in the same run.
_PENDING_ROLES = set()


# ==================================================================
# Handlers  (cur, rows, dry_run) -> (done, skipped)
# ==================================================================

def _b_or_none(v):
    """True/False when stated, None when the CSV leaves it blank.

    A BLANK MEANS "DO NOT CHANGE", not "false". The Olfa SFD does not express
    `technical` / `data_admin`, so the generator emits them blank rather than
    inventing a value. Coercing blank to false would silently STRIP privileges
    from an existing role on every re-run — e.g. data_admin on the compliance
    roles, or technical on a system actor.
    """
    if v is None:
        return None
    s = str(v).strip()
    if s == "":
        return None
    return s.lower() in ("1", "true", "t", "yes", "y", "oui", "vrai")


def inject_roles(cur, rows, dry_run=False):
    """Upsert business roles by name.

    On UPDATE, a blank CSV field PRESERVES the current value (COALESCE) instead
    of overwriting it. On INSERT a blank falls back to the safe default (false /
    NULL / 0) because there is nothing to preserve.
    """
    ch = Changes("roles")
    for row in rows:
        name = row["name"]
        rtype = (row.get("type") or "Custom").strip() or "Custom"
        technical = _b_or_none(row.get("technical"))
        data_admin = _b_or_none(row.get("data_admin"))
        home_page = (row.get("home_page") or "").strip() or None
        priorite = int(row["priorite"]) if (row.get("priorite") or "").strip() else None
        app_type = (row.get("application_type") or "").strip() or None

        # Model COALESCE exactly: a blank CSV field PRESERVES the live value, so
        # it is not a change and must not appear in the diff. Comparing blanks
        # would report every role as "changing" on every run and train the
        # consultant to skim past the one that really is.
        candidate = {"type": rtype, "technical": technical, "data_admin": data_admin,
                     "home_page": home_page, "priorite": priorite,
                     "application_type": app_type}
        desired = {k: v for k, v in candidate.items() if v is not None}

        if _role_id(cur, name) is not None:
            action, changes = classify(cur, "roles", {"name": name}, desired)
            ch.add(name, action, changes)
        else:
            ch.add(name, "insert")
        if dry_run:
            continue
        if _role_id(cur, name) is not None:
            # COALESCE(%s, column) => blank in the CSV leaves the column alone
            cur.execute("""
                UPDATE roles SET
                    type             = COALESCE(%s, type),
                    technical        = COALESCE(%s, technical),
                    data_admin       = COALESCE(%s, data_admin),
                    home_page        = COALESCE(%s, home_page),
                    priorite         = COALESCE(%s, priorite),
                    application_type = COALESCE(%s, application_type),
                    is_enabled       = true
                WHERE name = %s
            """, (rtype, technical, data_admin, home_page, priorite, app_type, name))
        else:
            cur.execute("""
                INSERT INTO roles (name, type, technical, data_admin, home_page,
                    priorite, application_type, created_on, is_enabled)
                VALUES (%s, %s, %s, %s, %s, %s, %s, NOW(), true)
            """, (name, rtype, bool(technical), bool(data_admin), home_page,
                  priorite or 0, app_type))
    ch.render(dry_run=dry_run)
    return ch.touched, ch.unchanged


def inject_role_composites(cur, rows, dry_run=False):
    """Link composite (parent) role -> child role by name. Child roles must
    already exist (REIS defaults or previously-created custom roles). Missing
    parent/child links are skipped with a warning, not fabricated.

    THE DRY RUN RESOLVES THE NAMES. This is the most dangerous handler to leave
    unvalidated: an unresolvable child is SKIPPED, not an error — so a typo grants
    nothing and REIS never complains. If the dry run also just counted CSV rows,
    a mistake here would be invisible at every stage.
    """
    if dry_run:
        ch = Changes("composites")
        for row in rows:
            key = f"{row['composite']} -> {row['child_role']}"
            missing = [n for n in (row["composite"], row["child_role"])
                       if _role_id(cur, n) is None
                       and n not in _PENDING_ROLES]
            if missing:
                ch.skip(key, f"{', '.join(missing)} not found — this link WOULD BE "
                             f"SKIPPED silently on a real run")
                continue
            # An existing link is a no-op. Counting it as "to apply" overstates
            # the grant change, which is the number a compliance reviewer reads.
            pid, cid = _role_id(cur, row["composite"]), _role_id(cur, row["child_role"])
            if pid is not None and cid is not None:
                cur.execute("SELECT 1 FROM composite_roles WHERE composite=%s AND child_role=%s",
                            (pid, cid))
                ch.add(key, "unchanged" if cur.fetchone() else "insert")
            else:
                ch.add(key, "insert")   # parent/child arrives earlier in this same run
        ch.render(dry_run=True)
        return ch.touched, ch.unchanged

    linked = skipped = 0
    for row in rows:
        pid = _role_id(cur, row["composite"])
        cid = _role_id(cur, row["child_role"])
        if pid is None or cid is None:
            miss = row["composite"] if pid is None else row["child_role"]
            print(f"    ! skip link {row['composite']} -> {row['child_role']} (role not found: {miss})")
            skipped += 1
            continue
        cur.execute("SELECT 1 FROM composite_roles WHERE composite=%s AND child_role=%s", (pid, cid))
        if not cur.fetchone():
            cur.execute("INSERT INTO composite_roles (composite, child_role) VALUES (%s, %s)", (pid, cid))
        linked += 1
    return linked, skipped


def inject_role_denied(cur, rows, dry_run=False):
    """Separation-of-duties: role cannot be combined with denied_role (by name).

    COLUMN NAMES: denied_roles uses (composite, child_role) — the SAME shape as
    composite_roles, NOT (role_id, denied_role_id). Verified live 2026-07-28:
        denied_roles: composite bigint NOT NULL | child_role bigint NOT NULL
    An earlier version of this function used role_id/denied_role_id and would
    have raised "column role_id does not exist" on the first non-empty denied
    CSV. It went unnoticed because no delivery has shipped denied rows yet.
    """
    if dry_run:
        ch = Changes("denied")
        for row in rows:
            key = f"{row['role']} x {row['denied_role']}"
            rid, did = _role_id(cur, row["role"]), _role_id(cur, row["denied_role"])
            if rid is None or did is None:
                miss = row["role"] if rid is None else row["denied_role"]
                ch.skip(key, f"role '{miss}' not found — the SoD pair WOULD BE "
                             f"SKIPPED silently, leaving the separation unenforced")
                continue
            cur.execute("SELECT 1 FROM denied_roles WHERE composite=%s AND child_role=%s",
                        (rid, did))
            ch.add(key, "unchanged" if cur.fetchone() else "insert")
        ch.render(dry_run=True)
        return ch.touched, ch.unchanged
    done = skipped = 0
    for row in rows:
        rid = _role_id(cur, row["role"])
        did = _role_id(cur, row["denied_role"])
        if rid is None or did is None:
            skipped += 1
            continue
        cur.execute("SELECT 1 FROM denied_roles WHERE composite=%s AND child_role=%s", (rid, did))
        if not cur.fetchone():
            cur.execute("INSERT INTO denied_roles (composite, child_role) VALUES (%s, %s)", (rid, did))
        done += 1
    return done, skipped


# ==================================================================
# CLI
# ==================================================================

SUBTYPES = {
    "roles":      (inject_roles,           ["roles.csv", "05-roles.csv"]),
    "composites": (inject_role_composites, ["role-composites.csv", "06-role-composites.csv"]),
    "denied":     (inject_role_denied,     ["role-denied.csv", "07-role-denied.csv"]),
}
ORDER = ["roles", "composites", "denied"]   # roles before composites/denied (FK by name)


def main():
    argv, dry_run, _reset = parse_flags(sys.argv[1:])
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return
    if len(argv) < 2:
        print("Usage: inject-roles.py <roles|composites|denied|all> <file-or-dir> [--dry-run]")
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
                data = read_data(f)
                # Roles are injected before composites, so a child naming a role
                # from this same run resolves by the time it is written. Record
                # them here so the dry run does not report a false dangling link.
                if st == "roles":
                    _PENDING_ROLES.update(r["name"] for r in data if r.get("name"))
                steps.append((st, SUBTYPES[st][0], data))
            else:
                print(f"  {st:<12} (no file — skipped)")
        if not steps:
            print("ERROR: no role CSVs found in directory."); sys.exit(1)
        print(f"Injecting roles from {directory} ...")
        ins, skip = run_steps(steps, dry_run=dry_run)
        print(f"Done: {ins} applied, {skip} skipped.")
        return

    if subtype not in SUBTYPES:
        print(f"ERROR: unknown subtype '{subtype}'. Use: roles | composites | denied | all"); sys.exit(1)
    f = Path(target)
    if not f.exists():
        print(f"ERROR: file not found: {f}"); sys.exit(1)
    if f.is_dir():
        # Accept the csv/ directory here too, not just an exact file path.
        # Passing the directory is the natural thing to try (it is what `all`
        # takes), and without this the CSV reader fails with a bare
        # PermissionError on the directory — an error that tells a consultant
        # nothing about what they did wrong.
        found = find_file(f, SUBTYPES[subtype][1])
        if not found:
            print(f"ERROR: no {subtype} CSV in {f} "
                  f"(looked for: {', '.join(SUBTYPES[subtype][1])})")
            sys.exit(1)
        f = found
    print(f"Injecting role {subtype} from {f} ...")
    ins, skip = run_steps([(subtype, SUBTYPES[subtype][0], read_data(f))], dry_run=dry_run)
    print(f"Done: {ins} applied, {skip} skipped.")


if __name__ == "__main__":
    main()
