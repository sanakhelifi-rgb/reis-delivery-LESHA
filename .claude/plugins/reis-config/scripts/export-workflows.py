#!/usr/bin/env python3
"""
export-workflows.py — pull the BPMN that is actually running out of an install.

    python export-workflows.py --list                  # what is there, write nothing
    python export-workflows.py                         # latest version per process
    python export-workflows.py --all-versions          # every stored version
    python export-workflows.py --tenant aml -o /tmp/x  # another module, another dir

READ-ONLY. It never writes to the database, and nothing it produces is a config
artifact: exports go OUTSIDE modules/{module}/generated/ so they can never be
picked up by an injector or by config_check.

WHY IT EXISTS — two reasons, and the second one is the urgent one.

1. GROUNDING. Every other part can read real examples of its own artifact type:
   24 JRXML for reports, 7 FormIO documents for forms. Workflows has 19 .docx
   pattern specs and NO BPMN, so the agent authoring a process has nothing
   current-format to read. `workflows_def` is the only place real, deployed,
   version-correct Activiti XML exists — this makes it readable.

2. PRE-DEPLOY BACKUP. The plugin warns, correctly, that deploying a generated
   version supersedes whatever is in service, and that the version in service was
   often hand-built in the REIS editor. Nothing captured that work first. Run this
   before a deploy and the editor work is on disk instead of only in a row nobody
   will think to look for again.

WHAT IT KNOWS ABOUT workflows_def
  * Each save is a NEW ROW named WF_<process>_<YYYY-MM-DD>_<HH:MM:SS>, and THE
    LATEST ROW IS THE WORKING DEFINITION. Older rows are history.
  * tenancy_id is the MODULE: kyc -> 'kyc', tm -> 'aml', ts -> 'tfs'.
  * The process identity is the `<process id="...">` INSIDE the XML, not the row
    name and not a file name. Row names can be renamed; the id is what Activiti
    keys on, so that is what names the exported file.
  * The table accumulates noise — pre-versioning rows under tenant 'public',
    editor artifacts with an empty name, hand-made test processes. Rows whose
    name does not follow the WF_ scheme are reported and skipped unless
    --include-noise, so nobody mistakes one for the working definition.

XML IS WRITTEN BYTE-FOR-BYTE. No reformatting, no pretty-printing: an export must
be able to serve as evidence of what was in the database, and reformatting would
make every later diff lie.

EXIT CODES
  0  exported (or listed) successfully
  1  nothing found for that tenant
  2  could not run (no psycopg2, no DATABASE_URL, unreadable PROJECT.yaml)
"""

import argparse
import hashlib
import json
import os
import re
import sys
from datetime import datetime
from pathlib import Path

PLUGIN = Path(__file__).resolve().parent.parent

# Same mapping the injector uses. The module being configured decides the tenant;
# 'public' is history only and never a write target.
MODULE_TENANT = {"kyc": "kyc", "tm": "aml", "ts": "tfs"}
DEFAULT_TENANT = "kyc"

_PROCESS_ID = re.compile(r"<process\b[^>]*\bid\s*=\s*[\"']([^\"']+)[\"']", re.I)
# WF_<pid>_<YYYY-MM-DD>_<HH:MM:SS> — REIS's own versioned naming.
_VERSIONED = re.compile(r"^WF_(?P<pid>.+)_\d{4}-\d{2}-\d{2}_\d{2}:\d{2}:\d{2}$")


def repo_root():
    here = Path.cwd().resolve()
    for base in [here, *here.parents]:
        if (base / "PROJECT.yaml").exists():
            return base
    return here


def resolve_context():
    """module + client from PROJECT.yaml, so neither is ever typed by hand."""
    root = repo_root()
    module, client = DEFAULT_TENANT, ""
    pj_path = root / "PROJECT.yaml"
    if pj_path.exists():
        try:
            import yaml
            pj = yaml.safe_load(pj_path.read_text(encoding="utf-8")) or {}
            for _key, mod in (pj.get("modules") or {}).items():
                if isinstance(mod, dict) and mod.get("enabled") and mod.get("path"):
                    module = Path(mod["path"]).name
                    break
            proj = pj.get("project") or {}
            client = str(proj.get("short_code") or proj.get("code") or "").strip()
        except Exception as e:
            print(f"  ! could not read PROJECT.yaml ({e}); assuming module "
                  f"'{DEFAULT_TENANT}'", file=sys.stderr)
    return root, module, client


def connect():
    try:
        import psycopg2
    except ImportError:
        print("ERROR: psycopg2 not installed. Run: pip install psycopg2-binary",
              file=sys.stderr)
        sys.exit(2)
    url = os.environ.get("DATABASE_URL")
    if not url:
        print("ERROR: DATABASE_URL is not set — this reads a live install.",
              file=sys.stderr)
        sys.exit(2)
    return psycopg2.connect(url)


def derive_pid(row_name):
    """Process id guessed from the row name, for grouping before we read the XML.

    Authoritative only until the XML is in hand — `<process id>` wins, and a
    disagreement between the two is reported rather than smoothed over: it means
    someone renamed the process in the editor and the row name did not follow.
    """
    if not row_name:
        return None, False
    m = _VERSIONED.match(row_name.strip())
    if m:
        return m.group("pid"), True
    return row_name.strip(), False


def fetch_rows(cur, tenant):
    cur.execute("""
        SELECT id, name, length(workflow) AS bytes
          FROM workflows_def
         WHERE tenancy_id = %s
         ORDER BY id DESC
    """, (tenant,))
    return cur.fetchall()


def group_processes(rows):
    """{pid: [rows newest-first]}, plus the rows that are not versioned config."""
    processes, noise = {}, []
    for rid, name, nbytes in rows:
        pid, versioned = derive_pid(name)
        if not pid:
            noise.append((rid, name or "(empty name)", nbytes,
                           "empty name — a REIS editor artifact"))
            continue
        if not versioned:
            noise.append((rid, name, nbytes,
                          "name does not follow WF_<process>_<date>_<time> — "
                          "pre-versioning history or a hand-made process"))
            continue
        processes.setdefault(pid, []).append((rid, name, nbytes))
    return processes, noise


def fetch_xml(cur, row_id):
    cur.execute("SELECT workflow FROM workflows_def WHERE id = %s", (row_id,))
    hit = cur.fetchone()
    return hit[0] if hit else None


def write_export(out_dir, filename, xml, entries, row, pid_from_name):
    """Write one export. Returns the filename actually used.

    The file is named from the process id IN THE XML whenever it is present,
    because that is what Activiti keys on. Naming from the row name instead would
    file a process under a name that does not identify it — the very confusion
    this script exists to remove.
    """
    rid, name, nbytes = row
    real_pid = _PROCESS_ID.search(xml or "")
    real_pid = real_pid.group(1).strip() if real_pid else None

    if real_pid and real_pid != pid_from_name and pid_from_name in filename:
        safe = re.sub(r"[^A-Za-z0-9._-]", "_", real_pid)
        filename = filename.replace(pid_from_name, safe, 1)

    path = out_dir / filename
    path.parent.mkdir(parents=True, exist_ok=True)
    # newline="" and no re-encoding: byte-for-byte what the database holds.
    with open(path, "w", encoding="utf-8", newline="") as fh:
        fh.write(xml)

    entry = {
        "file": filename,
        "workflows_def_id": rid,
        "row_name": name,
        "process_id": real_pid or pid_from_name,
        "bytes": nbytes,
        "sha256": hashlib.sha256((xml or "").encode("utf-8")).hexdigest(),
    }
    if real_pid and real_pid != pid_from_name:
        # Not cosmetic: the id is what Activiti keys on, so the row name and the
        # deployed process have drifted apart and a reader trusting the name is
        # looking at the wrong process. The FILE follows the XML id.
        entry["warning"] = (f"row name implies process '{pid_from_name}' but the XML "
                            f"declares '{real_pid}' — the id in the XML is authoritative, "
                            f"and names this file")
        print(f"    ! id mismatch: row name says '{pid_from_name}', XML declares "
              f"'{real_pid}' — filed under the XML id")
    if not real_pid:
        entry["warning"] = "no <process id=...> found in the stored XML"
        print(f"    ! {filename}: no <process id=...> in the stored XML")
    entries.append(entry)
    return filename


def main():
    ap = argparse.ArgumentParser(
        description="Export BPMN from workflows_def. Read-only.")
    ap.add_argument("-o", "--out", metavar="DIR",
                    help="output directory (default: modules/{module}/exported-workflows)")
    ap.add_argument("--tenant", help="tenancy_id to read (default: from PROJECT.yaml module)")
    ap.add_argument("--all-versions", action="store_true",
                    help="export every stored version, not just the working one")
    ap.add_argument("--include-noise", action="store_true",
                    help="also export unversioned / empty-name rows (history, test processes)")
    ap.add_argument("--list", action="store_true",
                    help="show what is there and write nothing")
    args = ap.parse_args()

    root, module, client = resolve_context()
    tenant = args.tenant or MODULE_TENANT.get(module, module)

    # Deliberately NOT under generated/{CLIENT}/: an export is evidence, not an
    # artifact, and must never be reachable by an injector or by config_check.
    out_dir = Path(args.out).resolve() if args.out else \
        root / f"modules/{module}/exported-workflows"

    conn = connect()
    try:
        cur = conn.cursor()
        cur.execute("SELECT current_database()")
        db = cur.fetchone()[0]

        print(f"database : {db}")
        print(f"module   : {module}   tenant: {tenant}"
              + (f"   client: {client}" if client else ""))

        rows = fetch_rows(cur, tenant)
        if not rows:
            print(f"\nNo rows in workflows_def for tenant '{tenant}'.")
            print("Check the tenant: KYC config lives in 'kyc', not 'public' — "
                  "'public' holds pre-versioning history on some installs.")
            return 1

        processes, noise = group_processes(rows)
        print(f"\n{len(rows)} row(s), {len(processes)} process(es)"
              + (f", {len(noise)} unversioned/other" if noise else ""))
        print()
        print(f"  {'process':<34} {'versions':>8}  {'working row':>11}  {'bytes':>7}")
        print("  " + "-" * 66)
        for pid in sorted(processes):
            vs = processes[pid]                      # newest first
            rid, _name, nbytes = vs[0]
            print(f"  {pid:<34} {len(vs):>8}  {rid:>11}  {nbytes:>7}")

        if noise:
            print()
            print("  not versioned config — reported so none is mistaken for the "
                  "working definition:")
            for rid, name, nbytes, why in noise[:12]:
                print(f"    id {rid:<6} {name[:30]:<32} {nbytes:>7}  {why}")
            if len(noise) > 12:
                print(f"    ... and {len(noise) - 12} more")

        if args.list:
            print("\n--list: nothing written.")
            return 0

        # ---- write ------------------------------------------------------
        print(f"\nwriting to {out_dir}")
        entries = []
        for pid in sorted(processes):
            versions = processes[pid] if args.all_versions else processes[pid][:1]
            for row in versions:
                rid = row[0]
                xml = fetch_xml(cur, rid)
                if not xml:
                    print(f"    ! id {rid}: workflow column is empty — skipped")
                    continue
                fname = (f"{pid}.v{rid}.bpmn20.xml" if args.all_versions
                         else f"{pid}.bpmn20.xml")
                used = write_export(out_dir, fname, xml, entries, row, pid)
                print(f"    {used}  ({row[2]} bytes, workflows_def id {rid})")

        if args.include_noise:
            for rid, name, nbytes, _why in noise:
                xml = fetch_xml(cur, rid)
                if not xml:
                    continue
                safe = re.sub(r"[^A-Za-z0-9._-]", "_", name) or "unnamed"
                fname = f"_unversioned/{safe}.v{rid}.bpmn20.xml"
                used = write_export(out_dir, fname, xml, entries, (rid, name, nbytes), safe)
                print(f"    {used}  ({nbytes} bytes)")

        manifest = {
            "exported_on": datetime.now().isoformat(timespec="seconds"),
            "database": db,
            "tenant": tenant,
            "module": module,
            "client": client or None,
            "selection": "all versions" if args.all_versions else "working version per process",
            "note": ("Read-only export of what this install holds. NOT a config "
                     "artifact: never inject these, and never copy their values into "
                     "another client's configuration. XML is byte-for-byte as stored."),
            "files": entries,
        }
        (out_dir / "_manifest.json").write_text(
            json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"    _manifest.json  ({len(entries)} file(s), with provenance)")

        if not args.all_versions and any(len(v) > 1 for v in processes.values()):
            print("\nOnly the WORKING version of each process was exported. Older rows "
                  "are history;\nuse --all-versions if you need them.")
        print("\nThese are reference and evidence, not configuration. The process that "
              "gets\nauthored and injected comes from the SFD.")
        return 0
    finally:
        conn.rollback()          # read-only by construction
        conn.close()


if __name__ == "__main__":
    sys.exit(main())
