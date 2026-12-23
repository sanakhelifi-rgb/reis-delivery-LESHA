#!/usr/bin/env python3
"""
REIS Workflows Injector
=======================
Injects the workflow part: BPMN process definitions into `workflows_def`, and
recertification frequencies into `recertification_frequency`.

Targets: workflows_def, recertification_frequency.

TWO-STEP DEPLOYMENT — THIS SCRIPT DOES STEP 1
---------------------------------------------
  1. INJECT (here)     the BPMN XML as a NEW VERSION in workflows_def, in the
                       module's tenant, named from the file's process id.
  2. DEPLOY (in REIS)  the consultant deploys it through the workflow engine so
                       Activiti picks it up and running instances use it.

The row is the definition; deploying is what makes the engine run it. Injecting
alone does NOT put a new process into service — say so rather than letting a
successful injection look like completion.

VERSIONS AND TENANTS (corrected 2026-07-29)
-------------------------------------------
  tenancy_id = the MODULE being configured — KYC config lives in tenant 'kyc'.
  Each save is a NEW ROW named WF_<process>_<YYYY-MM-DD>_<HH:MM:SS>, and
  THE LATEST ONE IS THE WORKING DEFINITION — always.

  So this script APPENDS a version; it never rewrites an existing row. Rewriting
  an old row would neither take effect nor preserve history. Older rows (and any
  pre-versioning row under another tenant) are history and are left alone.

CSV / file contract:
  workflows/*.bpmn20.xml         one process per file; `name` is the <process id="...">
  csv/08-recertification.csv     name,description,first_recertification,
                                 first_recertification_unit,periodic_recertification,
                                 periodic_recertification_unit,reconciliation_time,
                                 reconciliation_time_unit,client_type,is_constant,
                                 risk_level

Usage:
  python inject-workflows.py bpmn           <dir-with-bpmn>  [--dry-run] [--tenant kyc]
  python inject-workflows.py recertification <csv-dir>       [--dry-run]
  python inject-workflows.py all            <generated-dir>  [--dry-run]

Environment:
  DATABASE_URL  PostgreSQL connection string (see reis_inject_common).
"""

import importlib.util
import re
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from reis_inject_common import (  # noqa: E402
    read_data, find_file, db_cursor, parse_flags, classify, Changes,
)

# The tenant IS the module being configured: KYC config lives in tenant 'kyc'.
# Confirmed with the delivery team 2026-07-29. (Deploying also writes sibling
# rows for other tenants, e.g. 'aml' — this script only writes its own.)
MODULE_TENANT = {"kyc": "kyc", "tm": "aml", "ts": "tfs"}
DEFAULT_TENANT = "kyc"

# NO SIZE HEURISTIC. An earlier version of this script skipped a new version that
# was "much smaller" than the one in service, on the theory that a shrink meant
# lost process content. That only holds when both are exports of the SAME
# lineage. In practice the deployed workflow is often hand-built in the REIS
# editor while the file here is generated from the SFD — two different tools,
# two different structures, so the byte delta measures nothing. It blocked valid
# work with a frightening message. What matters is stated plainly instead: what
# is in service now, and that the new version will supersede it once deployed.
RECERT_CANDIDATES = ["08-recertification.csv", "recertification.csv"]

_PROCESS_ID = re.compile(r"<process\b[^>]*\bid\s*=\s*[\"']([^\"']+)[\"']", re.I)


def process_id(xml_text, fallback):
    """The BPMN process id is the workflow's name in REIS — not the file name.

    Falling back to the file stem would create a second definition under a
    different name the moment someone renames a file, so a missing id is
    reported rather than guessed around.
    """
    m = _PROCESS_ID.search(xml_text)
    return (m.group(1).strip() if m else None) or fallback


def latest_version(cur, pid, tenant):
    """The newest stored version of a process, which is the one in service.

    REIS stores each save as a NEW row named WF_<process>_<date>_<time>, so a
    process has many rows and the LAST one is the working definition. Matching
    only an exact `name = pid` would find an old pre-versioning row and compare
    against something nobody runs.
    """
    cur.execute("""
        SELECT id, name, length(workflow), workflow
          FROM workflows_def
         WHERE tenancy_id = %s AND (name = %s OR name LIKE %s)
         ORDER BY id DESC
         LIMIT 1
    """, (tenant, pid, f"WF_{pid}_%"))
    return cur.fetchone()


def version_name(pid, when=None):
    """REIS's own naming for a saved version: WF_<process>_<YYYY-MM-DD>_<HH:MM:SS>."""
    when = when or datetime.now()
    return f"WF_{pid}_{when.strftime('%Y-%m-%d_%H:%M:%S')}"


def inject_bpmn(cur, bpmn_dir, tenant, dry_run=False, force=False):
    """Add each BPMN file as a NEW version in workflows_def for this tenant.

    Never updates an existing row: REIS's model is append-a-version, and the
    newest is what runs. Rewriting an old row would neither take effect nor
    preserve history.
    """
    bpmn_dir = Path(bpmn_dir)
    files = sorted(bpmn_dir.glob("*.bpmn20.xml")) or sorted(bpmn_dir.glob("*.bpmn"))
    if not files:
        print(f"    ! no BPMN files in {bpmn_dir}")
        # Point at where they actually are rather than reporting a bare zero.
        # Generated BPMN is supposed to live under generated/{CLIENT}/workflows/
        # like every other artifact, but on existing deliveries it sits in
        # modules/{module}/config/workflows/. A consultant running `all` would
        # otherwise see "0 applied" and reasonably assume there was nothing to do.
        for cand in (Path("modules") / "kyc" / "config" / "workflows",
                     bpmn_dir.parent / "workflows",
                     bpmn_dir.parent.parent / "config" / "workflows"):
            try:
                found = sorted(cand.glob("*.bpmn20.xml"))
            except OSError:
                continue
            if found and cand.resolve() != bpmn_dir.resolve():
                print(f"      but {len(found)} BPMN file(s) ARE in {cand}:")
                for x in found:
                    print(f"        {x.name}")
                print(f"      NOTHING WAS INJECTED for the workflow track. Re-run with that "
                      f"directory:  inject-workflows.py bpmn {cand}")
                break
        return 0, 0

    ch = Changes("bpmn")
    applied = skipped = 0
    for f in files:
        xml = f.read_text(encoding="utf-8")
        pid = process_id(xml, None)
        if not pid:
            print(f"    ! skipped {f.name}: no <process id=...> found — the process id is the "
                  f"workflow's name in REIS and must not be guessed from the file name")
            ch.skip(f.name, "no <process id=...> found")
            skipped += 1
            continue

        cur_row = latest_version(cur, pid, tenant)
        new_name = version_name(pid)

        # IDENTICAL to the version already in service -> appending is provably a
        # no-op that only pollutes the version history, making it harder to find
        # the save that actually changed something.
        # This is EXACT BYTE EQUALITY, not the size heuristic that used to live
        # here. That one guessed from a byte delta and blocked valid work, because
        # a hand-built process and a generated one differ for reasons unrelated to
        # correctness. Equality proves nothing would change; similarity proves
        # nothing at all.
        if cur_row and cur_row[3] == xml:
            print(f"    = '{pid}' is byte-identical to the version in service "
                  f"(id {cur_row[0]} '{cur_row[1]}') — nothing to add")
            ch.add(pid, "unchanged")
            skipped += 1
            continue

        if cur_row:
            ctx = (f"current version is id {cur_row[0]} '{cur_row[1]}' "
                   f"({cur_row[2]} bytes) -> new {len(xml)} bytes")
        else:
            ctx = f"first version for this process ({len(xml)} bytes)"

        if dry_run:
            print(f"    would add version '{new_name}' [tenant {tenant}]  {ctx}")
            if cur_row:
                print(f"      note: a version is already in service. Yours supersedes it once "
                      f"DEPLOYED — until then nothing changes. If that one was built by hand in "
                      f"the editor, deploying this replaces that work.")
            ch.add(pid, "update" if cur_row else "insert",
                   [("version", cur_row[1] if cur_row else "(none)", new_name)])
            applied += 1
            continue

        cur.execute("INSERT INTO workflows_def (name, tenancy_id, workflow) "
                    "VALUES (%s, %s, %s)", (new_name, tenant, xml))
        print(f"    added version '{new_name}' [tenant {tenant}]  {ctx}")
        applied += 1

    if dry_run:
        ch.render(dry_run=True)
    return applied, skipped


def _recert_module():
    """Reuse inject-recertification.py rather than duplicating its logic.
    Its filename has a hyphen, so it cannot be imported normally."""
    path = Path(__file__).resolve().parent / "inject-recertification.py"
    spec = importlib.util.spec_from_file_location("inject_recertification", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def inject_recertification(cur, csv_dir, dry_run=False):
    csv_dir = Path(csv_dir)
    f = find_file(csv_dir, RECERT_CANDIDATES) if csv_dir.is_dir() else csv_dir
    if not f:
        print(f"    ! no recertification CSV in {csv_dir} "
              f"(looked for: {', '.join(RECERT_CANDIDATES)})")
        return 0, 0
    mod = _recert_module()
    fn = getattr(mod, "inject_recertification", None)
    if fn is None:
        print("    ! inject-recertification.py has no inject_recertification()")
        return 0, 0
    return fn(cur, read_data(f), dry_run=dry_run)


def main():
    argv, dry_run, _reset = parse_flags(sys.argv[1:])
    force = "--force" in argv
    tenant = DEFAULT_TENANT
    if "--tenant" in argv:
        i = argv.index("--tenant")
        if i + 1 < len(argv):
            tenant = argv[i + 1]
            del argv[i:i + 2]
    argv = [a for a in argv if a != "--force"]
    if len(argv) < 2:
        print(__doc__)
        sys.exit(1)
    sub, target = argv[0], Path(argv[1])
    if sub not in ("bpmn", "recertification", "all"):
        print(f"ERROR: unknown subcommand '{sub}'. Use: bpmn | recertification | all")
        sys.exit(1)
    if not target.exists():
        print(f"ERROR: not found: {target}")
        sys.exit(1)
    if dry_run:
        print("  Mode: DRY RUN (no commit)")

    total_a = total_s = 0
    with db_cursor(dry_run=dry_run) as cur:
        if sub in ("bpmn", "all"):
            # `all` is given the generated/ dir; BPMN lives in its workflows/ subdir
            d = target / "workflows" if (sub == "all" and (target / "workflows").is_dir()) else target
            print(f"Injecting BPMN from {d} ...")
            a, s = inject_bpmn(cur, d, tenant, dry_run=dry_run, force=force)
            print(f"  bpmn             {a} applied, {s} skipped")
            total_a += a
            total_s += s
        if sub in ("recertification", "all"):
            d = target / "csv" if (sub == "all" and (target / "csv").is_dir()) else target
            print(f"Injecting recertification from {d} ...")
            a, s = inject_recertification(cur, d, dry_run=dry_run)
            print(f"  recertification  {a} applied, {s} skipped")
            total_a += a
            total_s += s

    print(f"Done: {total_a} applied, {total_s} skipped.")
    if total_a and sub in ("bpmn", "all"):
        print(f"\n  Added as NEW VERSIONS in tenant '{tenant}'. The newest version is the one")
        print("  REIS treats as current, but it is not in service until the consultant DEPLOYS")
        print("  it through the workflow engine. Running instances keep the deployed version.")


if __name__ == "__main__":
    main()
