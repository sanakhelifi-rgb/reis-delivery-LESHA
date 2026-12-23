#!/usr/bin/env python3
"""
REIS Reports Injector
====================
Injects Jasper reports into the REIS database. A REIS report row stores its JRXML
as a PostgreSQL LARGE OBJECT (report.binary_content = oid), NOT as text. This
injector reads a .jrxml file, writes it into a new large object, points the report
row at it, and UNLINKS the previous large object (so old JRXML doesn't orphan).

Split out of the monolithic config-loader.py and EXTENDED — config-loader's
`reports` handler only inserted name/type; it did NOT handle the JRXML large
object at all (so it never actually deployed a report body). CLIENT-AGNOSTIC:
report names, types and JRXML come from the manifest + files (produced from an
Olfa SFD); nothing client-specific is hardcoded here.

Target: report  (binary_content = oid -> pg_largeobject).

Inputs (a directory):
  *.jrxml files          the report bodies
  reports-manifest.csv   file,name,type,form_code,roles  (form_id accepted, legacy)
      roles = ';'-separated role names allowed to run the report, derived from
      10.2 SectionsAccess. WITHOUT grants a report is INVISIBLE to every user,
      however correctly its body was injected.
      file      = the .jrxml filename
      name      = report display name (the upsert key)
      type      = report type (e.g. "kyc")
      form_code = optional parameter form, resolved to an id ON THIS INSTALL;
                  blank -> NULL. A literal form_id is still honoured, but warns:
                  ids are not portable between installs.

Usage:
  python scripts/inject-reports.py modules/kyc/generated/<CLIENT>/reports          [--dry-run]

NOTE: this injector writes BOTH the body and report_in_roles. Role grants are not
a separate concern handled elsewhere — a report injected without them is invisible
to every user, so the dry run names each report that would land ungranted.

Environment:
  DATABASE_URL  PostgreSQL connection string (see reis_inject_common).
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from reis_inject_common import (  # noqa: E402
    read_csv, db_cursor, parse_flags, classify, Changes, sync_identity,
)


def _live_report(cur, name):
    """True when a report of this name already exists on the install."""
    cur.execute("SELECT 1 FROM report WHERE name = %s", (name,))
    return cur.fetchone() is not None


def inject_reports(cur, base_dir, dry_run=False):
    """Upsert reports by name; JRXML goes into a fresh large object; old LO unlinked."""
    base_dir = Path(base_dir)
    manifest = base_dir / "reports-manifest.csv"
    if not manifest.exists():
        print(f"    ! no reports-manifest.csv in {base_dir}")
        return 0, 0
    conn = cur.connection
    # A seeded install leaves report.id's identity sequence behind the rows that
    # shipped with it, so the first insert that lets the identity allocate
    # collides on a primary key which has existed since installation. Sync first;
    # it is idempotent and a no-op once the sequence is ahead.
    if not dry_run:
        sync_identity(cur, "report")
    _ch = Changes("reports")
    done = skipped = granted = 0
    for row in read_csv(manifest):
        f = base_dir / row["file"]
        if not f.exists():
            print(f"    ! missing JRXML {row['file']}; skipped")
            _ch.skip(row["file"], "JRXML file missing")
            skipped += 1
            continue
        name = row["name"]
        rtype = (row.get("type") or "").strip() or None

        # Input form: prefer form_code, resolved on THIS install.
        #
        # A raw form_id is install-specific — `<date-range input form code>` happens to be
        # id 13 on one database and could be anything on the next, so a manifest
        # carrying the number is not portable between environments. Every other
        # cross-reference in this plugin resolves by name (next_queue, exit_rule,
        # composite child_role), and reports now do the same.
        # form_id is still honoured for older manifests.
        form_code = (row.get("form_code") or "").strip()
        form_id = None
        if form_code:
            cur.execute("SELECT id FROM forms WHERE code = %s", (form_code,))
            hit = cur.fetchone()
            if hit:
                form_id = hit[0]
            else:
                print(f"    ! report '{name}': input form '{form_code}' not found on this "
                      f"install; form_id left NULL (the report will have no date filter)")
        elif (row.get("form_id") or "").strip():
            form_id = int(row["form_id"])
            print(f"    note: report '{name}' uses a literal form_id={form_id}; prefer "
                  f"form_code so the manifest stays portable across installs")
        if dry_run:
            # form_code was already resolved above; now check the access grants,
            # because a report with none is invisible however well its body loads
            want_roles = [r.strip() for r in (row.get("roles") or "").split(";") if r.strip()]
            # "INVISIBLE" is only true when the report ends up with NO grants at
            # all. Injection ADDS grants and never removes them, so an existing
            # report keeps the ones it has even when the manifest declares none.
            # Saying it would go invisible in that case is simply false, and a
            # warning that is sometimes false is one people learn to skip.
            cur.execute("""SELECT count(*) FROM report_in_roles x JOIN report r
                             ON r.id = x.report_id WHERE r.name = %s""", (name,))
            live_grant_count = cur.fetchone()[0]
            if not want_roles:
                if live_grant_count:
                    print(f"    ~ '{name}': the manifest declares no roles. The {live_grant_count} "
                          f"grant(s) already on the install are NOT removed, so visibility is "
                          f"unchanged — but this manifest could not recreate them elsewhere.")
                else:
                    print(f"    ! '{name}': no roles in the manifest and none on the install — "
                          f"the report would be INVISIBLE to every user")
            for role in want_roles:
                cur.execute("SELECT 1 FROM roles WHERE name = %s", (role,))
                if cur.fetchone() is None:
                    print(f"    ! '{name}': role '{role}' does not exist — that grant would be "
                          f"skipped")
            # WHO CAN SEE IT is the whole point of a report, so diff the grants —
            # not just the body. Injection ADDS grants and never removes them, so a
            # live grant the manifest does not declare SURVIVES silently. That is
            # over-granting on a report, which is a compliance finding REIS never
            # raises (a test role held every KYC report on this install).
            cur.execute("""SELECT ro.name FROM report_in_roles x
                             JOIN report r  ON r.id  = x.report_id
                             JOIN roles  ro ON ro.id = x.role_id
                            WHERE r.name = %s""", (name,))
            live_roles = {r[0] for r in cur.fetchall()}
            add = sorted(set(want_roles) - live_roles)
            keep = sorted(live_roles - set(want_roles))
            if add:
                print(f"      + '{name}': would GRANT to {', '.join(add)}")
            if keep:
                # SEVERITY DEPENDS ON WHETHER ANYONE HOLDS THE ROLE. A grant to a
                # role with no users is inert scaffolding; a grant to a staffed
                # role is live exposure to customer data. Reporting both the same
                # way trains people to skim past the one that matters, so the
                # user count is measured rather than assumed.
                for role in keep:
                    cur.execute("""SELECT count(*) FROM users_in_roles x
                                     JOIN roles r ON r.id = x.role_id
                                    WHERE r.name = %s""", (role,))
                    n = cur.fetchone()[0]
                    if n:
                        print(f"      ! '{name}': {role} can see it today ({n} user(s) hold that "
                              f"role) but the manifest does not declare the grant. Injection does "
                              f"NOT remove grants, so it STAYS — live exposure to report data.")
                    else:
                        print(f"      ~ '{name}': {role} can see it today but holds NO users, so "
                              f"the grant is inert. Not declared in the manifest and injection "
                              f"will not remove it.")
            # Compare the JRXML BODY, not just "does a row exist". The real path
            # always writes a fresh large object, so without this every report
            # reports as "would update" on every run — true but useless, and it
            # buries the one report whose body actually changed.
            cur.execute("SELECT id, binary_content, form_id FROM report WHERE name = %s",
                        (name,))
            live = cur.fetchone()
            if live is None:
                _ch.add(name, "insert")
            else:
                changes = []
                try:
                    current = conn.lobject(live[1], "rb").read() if live[1] else b""
                except Exception as e:
                    current = None
                    changes.append(("binary_content", f"<unreadable: {e}>", "<new JRXML>"))
                if current is not None and current != f.read_bytes():
                    changes.append(("binary_content",
                                    f"<{len(current)} bytes on the install>",
                                    f"<{f.stat().st_size} bytes from {f.name}>"))
                if (live[2] or None) != (form_id or None):
                    changes.append(("form_id", live[2], form_id))
                _ch.add(name, "update" if changes else "unchanged", changes)
            done += 1
            continue
        data = f.read_bytes()
        # write JRXML into a new large object
        lo = conn.lobject(0, "wb")
        new_oid = lo.oid
        lo.write(data)
        lo.close()
        cur.execute("SELECT id, binary_content FROM report WHERE name = %s", (name,))
        ex = cur.fetchone()
        if ex:
            old_oid = ex[1]
            cur.execute("""UPDATE report SET binary_content=%s, extension='jrxml',
                           type=%s, form_id=%s, is_enabled=true WHERE id=%s""",
                        (new_oid, rtype, form_id, ex[0]))
            if old_oid and old_oid != new_oid:
                try:
                    conn.lobject(old_oid, "n").unlink()
                except Exception as e:
                    print(f"    ~ could not unlink old LO {old_oid} for '{name}': {e}")
        else:
            cur.execute("""INSERT INTO report (name, type, extension, binary_content,
                           form_id, created_on, is_enabled)
                           VALUES (%s, %s, 'jrxml', %s, %s, NOW(), true)""",
                        (name, rtype, new_oid, form_id))

        # ---- access grants -------------------------------------------------
        # A report with no row in report_in_roles does not appear in the UI at
        # all. That is a silent failure: the body injects fine and verification
        # sees the report present with content.
        wanted = [r.strip() for r in (row.get("roles") or "").split(";") if r.strip()]
        if wanted:
            cur.execute("SELECT id FROM report WHERE name = %s", (name,))
            rep = cur.fetchone()
            for role in wanted if rep else []:
                cur.execute("SELECT id FROM roles WHERE name = %s", (role,))
                rr = cur.fetchone()
                if not rr:
                    print(f"    ! '{name}': role '{role}' not found — grant skipped")
                    continue
                cur.execute("SELECT 1 FROM report_in_roles WHERE report_id=%s AND role_id=%s",
                            (rep[0], rr[0]))
                if not cur.fetchone():
                    cur.execute("INSERT INTO report_in_roles (report_id, role_id) VALUES (%s,%s)",
                                (rep[0], rr[0]))
                    granted += 1
        else:
            # Same correction as the dry-run path: injection only ADDS grants, so
            # an existing report keeps whatever it already has. Claiming it goes
            # invisible when it does not is a false alarm, and false alarms are
            # how a real one gets skipped.
            cur.execute("""SELECT count(*) FROM report_in_roles x JOIN report r
                             ON r.id = x.report_id WHERE r.name = %s""", (name,))
            live_grants = cur.fetchone()[0]
            if live_grants:
                print(f"    ~ '{name}': no roles in the manifest; the {live_grants} grant(s) "
                      f"already on the install are kept, so visibility is unchanged")
            else:
                print(f"    ! '{name}': no roles in the manifest and none on the install — "
                      f"the report is INVISIBLE to every user until granted")
        done += 1

    if granted:
        print(f"    {granted} role grant(s) added")
    if dry_run:
        _ch.render(dry_run=True)
        return _ch.touched, _ch.unchanged
    return done, skipped


def main():
    argv, dry_run, _reset = parse_flags(sys.argv[1:])
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return
    target = Path(argv[0])
    if not target.is_dir():
        print(f"ERROR: expected a directory with *.jrxml + reports-manifest.csv, got {target}")
        sys.exit(1)
    if dry_run:
        print("  Mode: DRY RUN (no commit, no large objects created)")
    print(f"Injecting reports from {target} ...")
    with db_cursor(dry_run=dry_run) as cur:
        d, s = inject_reports(cur, target, dry_run)
    print(f"  reports     {d} injected, {s} skipped")


if __name__ == "__main__":
    main()
