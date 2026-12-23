#!/usr/bin/env python3
"""
config_check.py — cross-part status and validation for a REIS configuration.

The inject-*.py scripts each own ONE part. This owns what no single part can see:
whether the parts still agree with each other, and how far the configuration has
actually got.

    python config_check.py status                 # what is generated / injected, per part
    python config_check.py validate               # artifact shapes + cross-part invariants
    python config_check.py validate --check-db    # also the checks that need the live install
    python config_check.py drift                  # artifacts vs the live install, per part
    python config_check.py mapping --check-db      # the cached column truth vs the live schema

WHY A SEPARATE CHECKER
----------------------
Every binding that silently breaks a REIS configuration spans two parts:
a form field keyed on a risk entity that no longer exists, a LOV code that
disagrees with a risk value, a queue pointing at a queue nobody created. Each
part's own review stage cannot see the other side, and REIS raises no error for
any of them — the config simply does nothing. So the invariants are checked here,
after any part changes.

Everything is read from _index.yaml (the parts spine) and PROJECT.yaml. Nothing
about any client lives in this file.

EXIT CODES
  0  all good
  1  a check FAILED (a real inconsistency)
  2  could not run (missing spine, unreadable PROJECT.yaml, no DB when required)
"""

import argparse
import csv
import json
import os
import sys
from pathlib import Path

try:
    import yaml
except ImportError:
    print("ERROR: pyyaml not installed. Run: pip install pyyaml", file=sys.stderr)
    sys.exit(2)

PLUGIN = Path(__file__).resolve().parent.parent          # .../reis-config
INDEX = PLUGIN / "_index.yaml"


# ==================================================================
# Context
# ==================================================================

def repo_root():
    """Walk up until PROJECT.yaml is found; fall back to cwd."""
    here = Path.cwd().resolve()
    for base in [here, *here.parents]:
        if (base / "PROJECT.yaml").exists():
            return base
    return here


def resolve_client(project):
    """Which folder holds this client's generated artifacts.

    Order: project.short_code -> project.code -> slug(project.name).

    short_code is the intended source and exists precisely because neither of the
    fallbacks is right: `code` is an engagement reference (PRJ-YYYY-NNN), and a
    slugged name gives the bank's full legal name where the delivery actually
    used a short form of it. Guessing produces a SECOND artifact folder and the
    configuration silently splits across the two, so a fallback is always reported.
    """
    short = str(project.get("short_code") or "").strip()
    if short:
        return short, "project.short_code"
    code = str(project.get("code") or "").strip()
    if code:
        return code, "project.code (FALLBACK — add project.short_code)"
    name = str(project.get("name") or "").strip()
    if name:
        return name.replace(" ", "_").upper(), "slug(project.name) (FALLBACK — add project.short_code)"
    return "", "none"


def load_context(generated_override=None, module_override=None):
    if not INDEX.exists():
        print(f"ERROR: spine not found: {INDEX}", file=sys.stderr)
        sys.exit(2)
    index = yaml.safe_load(INDEX.read_text(encoding="utf-8"))

    root = repo_root()
    pj_path = root / "PROJECT.yaml"
    if not pj_path.exists():
        print("ERROR: PROJECT.yaml not found — run this from inside the project.", file=sys.stderr)
        sys.exit(2)
    pj = yaml.safe_load(pj_path.read_text(encoding="utf-8")) or {}

    client, client_src = resolve_client(pj.get("project") or {})
    if not client:
        print("ERROR: PROJECT.yaml declares no project.short_code / code / name — cannot "
              "locate generated artifacts.", file=sys.stderr)
        sys.exit(2)

    # module: --module wins, else the first enabled module that has a path.
    # The fallback is a guess on a multi-module delivery (KYC + AML is the normal
    # shape), so every command echoes the module it resolved and says when the
    # choice was arbitrary — the other modules were previously unreachable.
    module_src = "--module"
    module = module_override
    if not module:
        module, module_src = "kyc", "default"
        enabled = [Path(m["path"]).name for m in (pj.get("modules") or {}).values()
                   if isinstance(m, dict) and m.get("enabled") and m.get("path")]
        if enabled:
            module, module_src = enabled[0], (
                "first enabled" if len(enabled) == 1
                else f"first of {len(enabled)} enabled — use --module for the others")

    # --generated points the checks at any artifact folder. Used to validate a
    # regression run before it is promoted over the committed artifacts.
    generated = (Path(generated_override).resolve() if generated_override
                 else root / f"modules/{module}/generated/{client}")

    # --generated may point at ANOTHER module's folder, and the part list is
    # per-module. Taking the module from PROJECT.yaml while reading tm's
    # artifacts checked KYC's parts against an AML folder: ten skips and a clean
    # bill of health. Infer it from the path instead — `modules/<module>/generated/...`
    if generated_override and not module_override:
        parts_of = generated.parts
        if "modules" in parts_of:
            i = parts_of.index("modules")
            if i + 1 < len(parts_of):
                module, module_src = parts_of[i + 1], "inferred from --generated"

    # The plugin is module-PARAMETERISED but only KYC is module-IMPLEMENTED: every
    # part reads KYC sheets. Running a part against tm/ts generates nothing useful,
    # so say it out loud rather than let an empty result look like a clean one.
    scope = index.get("module_scope") or {}
    implemented = scope.get("implemented") or []
    # A module being built part by part is not "not implemented" — its listed
    # parts are real and must be checked like any other.
    partial = list((scope.get("partially_implemented") or {}).keys())
    module_ok = (not implemented) or (module in implemented) or (module in partial)

    return {
        "root": root, "index": index, "project": pj,
        "client": client, "client_src": client_src,
        "module": module, "module_src": module_src, "generated": generated,
        "reis": pj.get("reis") or {},
        "module_ok": module_ok, "module_implemented": implemented,
    }


def warn_module_scope(ctx):
    if ctx.get("module_ok"):
        return
    print(f"  ! module '{ctx['module']}' is NOT implemented by this plugin "
          f"(implemented: {', '.join(ctx['module_implemented']) or 'none'}).")
    print("    Every part reads the implemented module's SFD sheets, so a part run here "
          "would generate nothing.")
    print("    See _index.yaml -> module_scope.what_adding_a_module_takes.")
    print()


def parts_in_order(index, module=None):
    """The part list FOR ONE MODULE, in dependency order.

    KYC's parts live under `parts`; every other module keeps its own list --
    `parts_tm` for AML -- because a part encodes that module's SFD sheets and
    tables, and pointing a KYC part at an AML sheet would inject perfectly and
    mean nothing.

    Reading `parts` regardless of module is how the AML module ended up with NO
    drift detection at all: every check ran, reported success, and had compared
    nothing, because none of the KYC artifacts exist in the AML folder and all
    ten were quietly skipped.
    """
    key = "parts" if module in (None, "", "kyc") else f"parts_{module}"
    return sorted(index.get(key) or [], key=lambda p: p.get("order", 99))


def read_rows(path):
    with open(path, "r", encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh))


def artifact_paths(generated, spec):
    """Resolve one artifacts[] entry to real files (handles * globs)."""
    pattern = spec.get("file", "")
    if "*" in pattern:
        return sorted(generated.glob(pattern))
    p = generated / pattern
    return [p] if p.exists() else []


# ==================================================================
# Database (optional)
# ==================================================================

def db_cursor():
    try:
        import psycopg2
    except ImportError:
        print("ERROR: psycopg2 not installed — needed for --check-db.", file=sys.stderr)
        sys.exit(2)
    url = os.environ.get("DATABASE_URL")
    if not url:
        print("ERROR: DATABASE_URL is not set — needed for --check-db.", file=sys.stderr)
        sys.exit(2)
    conn = psycopg2.connect(url)
    return conn, conn.cursor()


def count(cur, table):
    """Row count as 'enabled/total' when the table has is_enabled, else a plain count.

    The distinction matters: a retired risk factor stays as a disabled row, so a
    raw total reads higher than the CSV that produced it and looks like a
    discrepancy when nothing is wrong.
    """
    try:
        cur.execute("SELECT 1 FROM information_schema.columns WHERE table_schema='public' "
                    "AND table_name=%s AND column_name='is_enabled'", (table,))
        has_flag = cur.fetchone() is not None
        if has_flag:
            cur.execute(f"SELECT count(*) FILTER (WHERE is_enabled), count(*) FROM {table}")
            enabled, total = cur.fetchone()
            return f"{enabled}/{total}" if enabled != total else str(total)
        cur.execute(f"SELECT count(*) FROM {table}")
        return str(cur.fetchone()[0])
    except Exception:
        cur.connection.rollback()
        return None


# ==================================================================
# status
# ==================================================================

def cmd_status(ctx, args):
    index, generated = ctx["index"], ctx["generated"]
    print(f"client   : {ctx['client']}   (from {ctx['client_src']})")
    print(f"module   : {ctx['module']}   ({ctx.get('module_src', 'default')})")
    print(f"reis     : {ctx['reis'].get('version') or '(unset)'} "
          f"(db schema {ctx['reis'].get('db_schema_version') or '?'})")
    print(f"artifacts: {generated}")
    if not ctx["reis"].get("version"):
        print("  ! PROJECT.yaml has no reis.version — Confluence lookups cannot be "
              "version-scoped. Set it before configuring.")
    print()
    warn_module_scope(ctx)

    conn = cur = None
    if args.check_db:
        conn, cur = db_cursor()

    # Width from the longest id actually being listed — the AML ids ("aml-indicators")
    # are wider than every KYC one, and a fixed 11 ran the columns together.
    pw = max([len('part')] + [len(p["id"]) for p in parts_in_order(index, ctx.get("module"))])
    hdr = f"{'#':>2}  {'part':<{pw}} {'generated':<26} {'provenance':<11}"
    if cur:
        hdr += "  injected (live row counts)"
    print(hdr)
    print("-" * (len(hdr) + 8))

    # The module is load-bearing here, exactly as it is in validate/drift/mapping.
    # Omitting it read `parts` (KYC) while pointed at another module's folder: on an
    # AML delivery this printed the eight KYC part names, scored a few of them
    # against coincidentally-named AML artifacts ("forms partial (4 of 6)"), and
    # never mentioned the five real AML parts at all. Plausible, wrong, and silent.
    for p in parts_in_order(index, ctx.get("module")):
        pid = p["id"]
        files, missing = [], []
        for spec in p.get("artifacts") or []:
            found = artifact_paths(generated, spec)
            if found:
                files.extend(found)
            elif not spec.get("optional"):
                missing.append(spec.get("file"))

        if files and not missing:
            gen = f"yes ({len(files)} file{'s' if len(files) != 1 else ''})"
        elif files:
            gen = f"partial ({len(files)} of {len(files) + len(missing)})"
        else:
            gen = "-"

        prov = generated / f"_provenance.{pid}.json"
        pv = "-"
        if prov.exists():
            try:
                d = json.loads(prov.read_text(encoding="utf-8"))
                pv = "yes" if d.get("tables_verified") else "no-ground"
            except Exception:
                pv = "unreadable"

        line = f"{p.get('order', '?'):>2}  {pid:<{pw}} {gen:<26} {pv:<11}"
        if cur:
            counts = []
            for t in p.get("tables") or []:
                if t == "customers":         # grounding only; this part never writes it
                    continue
                n = count(cur, t)
                counts.append(f"{t}={n if n is not None else 'n/a'}")
            line += "  " + ", ".join(counts)
        # `enabled/total` appears only where they differ (disabled rows exist)
        print(line)

    print()
    print("'provenance: no-ground' means the file exists but records no tables_verified /")
    print("confluence_pages — the part was generated without the agent grounding step.")
    if conn:
        conn.close()
    return 0


# ==================================================================
# validate
# ==================================================================

class Report:
    def __init__(self):
        self.failures, self.warnings, self.passes, self.skipped = [], [], [], []

    def ok(self, what):
        self.passes.append(what)

    def fail(self, what, detail):
        self.failures.append((what, detail))

    def warn(self, what, detail):
        self.warnings.append((what, detail))

    def skip(self, what, why):
        self.skipped.append((what, why))

    def render(self):
        for what in self.passes:
            print(f"  PASS  {what}")
        for what, why in self.skipped:
            print(f"  skip  {what} — {why}")
        for what, detail in self.warnings:
            print(f"  WARN  {what}")
            for d in detail[:8]:
                print(f"          {d}")
            if len(detail) > 8:
                print(f"          ... and {len(detail) - 8} more")
        for what, detail in self.failures:
            print(f"  FAIL  {what}")
            for d in detail[:12]:
                print(f"          {d}")
            if len(detail) > 12:
                print(f"          ... and {len(detail) - 12} more")
        print()
        print(f"  {len(self.passes)} passed, {len(self.warnings)} warned, "
              f"{len(self.failures)} FAILED, {len(self.skipped)} skipped")
        return 1 if self.failures else 0


def check_headers(ctx, rep):
    """Every CSV must carry exactly the header the spine declares — that header IS
    the contract with the matching injector."""
    generated = ctx["generated"]
    problems = []
    checked = 0
    for p in parts_in_order(ctx["index"], ctx.get("module")):
        for spec in p.get("artifacts") or []:
            want = spec.get("header")
            if not want:
                continue                       # JSON / JRXML have no CSV header
            for f in artifact_paths(generated, spec):
                checked += 1
                try:
                    with open(f, "r", encoding="utf-8-sig", newline="") as fh:
                        got = (next(csv.reader(fh), []) or [])
                except Exception as e:
                    problems.append(f"{f.name}: unreadable ({e})")
                    continue
                if [c.strip() for c in got] != [c.strip() for c in want.split(",")]:
                    problems.append(f"{f.name}\n            expected: {want}\n"
                                    f"            found   : {','.join(got)}")
    if not checked:
        rep.skip("artifact headers", "nothing generated yet")
    elif problems:
        rep.fail(f"artifact headers ({checked} file(s) checked)", problems)
    else:
        rep.ok(f"artifact headers match the spine ({checked} file(s))")


def formio_keys(path):
    """Every input field key in a FormIO document."""
    keys = []

    def walk(node):
        if isinstance(node, dict):
            if node.get("input") and "key" in node:
                keys.append(node["key"])
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)

    walk(json.loads(path.read_text(encoding="utf-8")))
    return keys


def check_invariants(ctx, rep, cur=None):
    g = ctx["generated"]
    csvd = g / "csv"

    def load(rel):
        p = g / rel
        return read_rows(p) if p.exists() else None

    levels = load("csv/01-risk-levels.csv")
    entities = load("csv/02-risk-entities.csv")
    values = load("csv/03-risk-values.csv")
    lov = load("csv/04-lov.csv")
    composites = load("csv/06-role-composites.csv")
    calc = load("forms/form-calculated-values.csv")
    queues = load("csv/09-queues.csv")
    qroles = load("csv/10-queue-roles.csv")
    roles = load("csv/05-roles.csv")

    # --- 4. contiguous half-open risk bands ------------------------------
    if levels:
        ladder = sorted((r for r in levels if r["risk_level_start"] != r["risk_level_end"]),
                        key=lambda r: int(r["risk_level_start"] or 0))
        gaps = [f"{a['name']} ends {a['risk_level_end']} but {b['name']} starts "
                f"{b['risk_level_start']}"
                for a, b in zip(ladder, ladder[1:])
                if a["risk_level_end"] != b["risk_level_start"]]
        rep.fail("4: risk bands contiguous", gaps) if gaps else \
            rep.ok("4: risk bands contiguous half-open")
    else:
        rep.skip("4: risk bands", "risk not generated")

    # --- risk values resolve to declared entities and levels -------------
    if values and entities and levels:
        enames = {r["name"] for r in entities}
        lnames = {r["name"] for r in levels}
        bad = [f"value '{r['value']}' -> entity '{r['entity']}' not declared"
               for r in values if r["entity"] not in enames]
        bad += [f"value '{r['value']}' ({r['entity']}) -> level '{r['risk_level']}' not declared"
                for r in values if r["risk_level"] not in lnames]
        rep.fail("risk values resolve", bad) if bad else \
            rep.ok(f"risk values resolve ({len(values)} rows)")
        unused = sorted(enames - {r["entity"] for r in values})
        if unused:
            rep.warn("risk entities with no graded values",
                     [f"'{e}' — it can never contribute a score" for e in unused])

    # --- 2. LOV codes == risk_value codes for shared enumerations --------
    if lov and values:
        by_tag = {}
        for r in lov:
            by_tag.setdefault(r["tag"], set()).add(r["value"])
        by_entity = {}
        for r in values:
            by_entity.setdefault(r["entity"], set()).add(r["value"])
        shared = set(by_tag) & set(by_entity)
        if not shared:
            rep.skip("2: LOV/risk code space", "no enumeration is both a LOV tag and a risk entity")
        else:
            bad = []
            for name in sorted(shared):
                only_lov = by_tag[name] - by_entity[name]
                only_risk = by_entity[name] - by_tag[name]
                if only_lov or only_risk:
                    bad.append(f"'{name}': only in LOV {sorted(only_lov)[:4]}, "
                               f"only in risk {sorted(only_risk)[:4]}")
            rep.fail("2: LOV codes match risk value codes", bad) if bad else \
                rep.ok(f"2: LOV/risk codes agree ({len(shared)} shared enumeration(s))")

    # --- 3. every LOV tag a non-scored select fetches exists -------------
    forms_dir = g / "forms"
    manifest = forms_dir / "forms-manifest.csv"
    if lov and manifest.exists():
        tags = {r["tag"] for r in lov}
        entity_names = {r["name"] for r in (entities or [])}
        missing = []
        for row in read_rows(manifest):
            fj = forms_dir / row["file"]
            if not fj.exists():
                continue
            try:
                doc = json.loads(fj.read_text(encoding="utf-8"))
            except Exception:
                continue
            urls = []

            # A select draws its options from ONE OF TWO endpoints, and only one
            # of them was being checked. Scored fields fetch from
            # /risk-value-items/items-key-value/<entity>; unscored ones from
            # /lov/fetch/<tag>. Validating only the LOV half left the scored half
            # — the one that feeds risk scoring — completely unverified.
            risk_urls = []

            def find_urls(n):
                if isinstance(n, dict):
                    u = ((n.get("data") or {}) if isinstance(n.get("data"), dict) else {}).get("url")
                    if isinstance(u, str):
                        if "/lov/fetch/" in u:
                            urls.append((n.get("key"), u.rsplit("/", 1)[-1]))
                        elif "/risk-value-items/" in u:
                            risk_urls.append((n.get("key"), u.rsplit("/", 1)[-1]))
                    for v in n.values():
                        find_urls(v)
                elif isinstance(n, list):
                    for v in n:
                        find_urls(v)

            find_urls(doc)
            missing += [f"{row['code']}.{k}: fetches tag '{t}' which LOV_Lists does not define"
                        for k, t in urls if t not in tags]
            missing += [f"{row['code']}.{k}: fetches risk values for '{t}', which is not a "
                        f"declared risk entity — the dropdown would render EMPTY"
                        for k, t in risk_urls if t not in entity_names]
            # A scored field pointed at the LOV endpoint finds no such tag and
            # renders empty, silently. Catch the crossed wiring, not just a typo.
            missing += [f"{row['code']}.{k}: is a scored field but fetches from /lov/fetch/ — "
                        f"scored enumerations live in risk_value, so this dropdown would be "
                        f"EMPTY. Use /risk-value-items/items-key-value/{k}"
                        for k, t in urls if k in entity_names]
        rep.fail("3: form LOV tags exist", missing) if missing else \
            rep.ok("3: every LOV tag a form fetches exists")
    else:
        rep.skip("3: form LOV tags", "lov or forms not generated")

    # --- 1. scored-field reachability (needs the live customers columns) --
    if entities and calc is not None:
        mapped = {}
        for r in calc:
            mapped.setdefault(r["calculated_value"], set()).add(r["form_code"])
        if cur is None:
            rep.skip("1: scored-field reachability",
                     "needs --check-db (the real `customers` column list)")
        else:
            cur.execute("SELECT column_name FROM information_schema.columns "
                        "WHERE table_schema='public' AND table_name='customers'")
            cols = {r[0] for r in cur.fetchall()}
            unreachable = [
                f"risk entity '{r['name']}' is neither a `customers` column nor mapped by "
                f"calculated_form_value — it will silently score nothing"
                for r in entities if r["name"] not in cols and r["name"] not in mapped]
            rep.fail("1: scored-field reachability", unreachable) if unreachable else \
                rep.ok(f"1: all {len(entities)} risk entities reachable")
    else:
        rep.skip("1: scored-field reachability", "risk or forms not generated")

    # --- 5. queue chain + exit rules -------------------------------------
    if queues:
        names = {r["name"] for r in queues} | {"Default"}
        bad = [f"queue '{r['name']}' hands off to '{r['next_queue']}', which is not a queue here"
               for r in queues if r["next_queue"] and r["next_queue"] not in names]
        if cur is not None:
            for r in queues:
                if r.get("exit_rule"):
                    cur.execute("SELECT 1 FROM rules WHERE name = %s", (r["exit_rule"],))
                    if not cur.fetchone():
                        bad.append(f"queue '{r['name']}' exit_rule '{r['exit_rule']}' does not "
                                   f"exist in `rules` — the queue cannot decide a case")
        rep.fail("5: queue chain resolves", bad) if bad else \
            rep.ok("5: queue chain and exit rules resolve")
        if qroles and roles:
            rn = {r["name"] for r in roles}
            orphan = [f"queue '{r['queue']}' assigned to role '{r['role']}', which this SFD "
                      f"does not declare" for r in qroles if r["role"] not in rn]
            if orphan and cur is not None:
                still = []
                for o in orphan:
                    role = o.split("'")[3]
                    cur.execute("SELECT 1 FROM roles WHERE name = %s", (role,))
                    if not cur.fetchone():
                        still.append(o)
                orphan = still
            if orphan:
                rep.warn("queue roles not in this SFD", orphan)
    else:
        rep.skip("5: queue chain", "queues not generated")

    # --- 6. composite children resolve -----------------------------------
    if composites:
        own = {r["name"] for r in (roles or [])}
        if cur is None:
            rep.skip("6: composite children resolve", "needs --check-db (REIS Default roles)")
        else:
            cur.execute("SELECT name FROM roles")
            live = {r[0] for r in cur.fetchall()}
            bad = [f"composite '{r['composite']}' -> child '{r['child_role']}' exists neither on "
                   f"the install nor in this SFD; the injector will SKIP it silently"
                   for r in composites
                   if r["child_role"] not in live and r["child_role"] not in own]
            rep.fail("6: composite children resolve", bad) if bad else \
                rep.ok(f"6: all {len(composites)} composite links resolve")
    else:
        rep.skip("6: composite children resolve", "role composites not generated")


# ==================================================================
# drift — artifacts vs the live install, per part
# ==================================================================
#
# WHY THIS IS GENERIC AND NOT ONE SCRIPT PER PART
# Only forms had drift detection (verify-forms.py), reports had SQL execution and
# rules had vocabulary checking. The other five parts had nothing: you injected,
# read the printed counts, and hoped. So the comparison is DECLARED in the spine
# (artifacts[].verify) and executed here — a new part gets drift detection by
# declaring it, not by someone remembering to write another script.
#
# WHAT IT CATCHES that a header check cannot:
#   - generated but never injected            (row absent)
#   - injected, then edited in the REIS UI    (values differ)
#   - injected but never PUBLISHED / DEPLOYED / COMPILED — the second half of
#     every two-step part, which nothing previously verified

def _norm(value):
    """CSV strings and DB natives to a comparable form.

    Blank CSV field -> None, which is never a difference: settings.yaml declares
    blank_means_preserve, so a blank was never asking to change anything. Reporting
    it would train the consultant to ignore this output.
    """
    if value is None:
        return None
    s = str(value).strip()
    if s == "":
        return None
    low = s.lower()
    if low in ("true", "t", "yes"):
        return True
    if low in ("false", "f", "no"):
        return False
    try:
        f = float(s)
        return int(f) if f == int(f) else f
    except ValueError:
        return low


def _pair(spec):
    """`verify` column spec -> (csv_column, db_column).

    A CSV column and its database column often carry different names — the
    threshold values artifact says `threshold_name`/`segment` where the table
    says `threshold_entity_name`/`category`. Written as "csv:db" the two are
    stated together; a bare name means they match, which is the common case and
    stays exactly as it was.
    """
    if ":" in spec:
        a, b = spec.split(":", 1)
        return a.strip(), b.strip()
    return spec.strip(), spec.strip()


def _keys(v):
    """verify.key may be one column or several. Returns [(csv, db), ...].

    A COMPOSITE KEY IS NOT A LUXURY HERE: a per-segment threshold value is
    identified by (threshold, segment) and by nothing else. Keyed on either half
    alone, six rows collapse to one and the check silently compares a fraction of
    the artifact while reporting success.
    """
    k = v.get("key")
    if k is None:
        return []
    return [_pair(x) for x in (k if isinstance(k, list) else [k])]


def _fetch_live(cur, table, keys, cols):
    """Index the live table by the (possibly composite) key.

    `keys` is [(csv, db), ...]; `cols` is [(csv, db), ...] to compare.
    """
    key_db = [db for _csv, db in keys]
    cmp_db = [db for _csv, db in cols if db not in key_db]
    want = key_db + cmp_db
    cur.execute(f"SELECT {', '.join(want)} FROM {table}")
    out = {}
    for row in cur.fetchall():
        k = tuple(_norm(x) for x in row[:len(key_db)])
        out[k] = dict(zip(cmp_db, row[len(key_db):]))
    return out


def _table_exists(cur, table):
    cur.execute("SELECT 1 FROM information_schema.tables WHERE table_schema='public' "
                "AND lower(table_name)=lower(%s)", (table,))
    return cur.fetchone() is not None


def check_drift_artifact(cur, rep, generated, part_id, spec):
    """One artifact against its declared table."""
    v = spec.get("verify") or {}
    table = v.get("table")
    keys = _keys(v)                           # [(csv_col, db_col), ...]
    key_col = keys[0][1] if keys else None    # first DB key col, for the stage checks below
    label = f"{part_id}: {spec.get('file')} vs {table}"

    files = artifact_paths(generated, spec)
    if not files:
        rep.skip(label, "not generated")
        return
    if not _table_exists(cur, table):
        rep.warn(label, [f"table `{table}` does not exist on this install — "
                         f"grounding is out of date, or this is the wrong database"])
        return

    # BPMN and other non-CSV artifacts declare verify for their deploy check only.
    csv_files = [f for f in files if f.suffix.lower() == ".csv"]
    compare = [_pair(c) for c in (v.get("compare") or [])]

    if csv_files:
        rows = []
        for f in csv_files:
            rows.extend(read_rows(f))
        live = _fetch_live(cur, table, keys, compare)
        missing, differing = [], []
        keyed = 0
        key_names = ", ".join(csv_c for csv_c, _db in keys)
        key_db_cols = [db for _c, db in keys]
        for r in rows:
            k = tuple(_norm(r.get(csv_c)) for csv_c, _db in keys)
            # A composite key needs EVERY part present. One missing half would
            # index a different row than the artifact describes.
            if not k or any(x is None for x in k):
                continue
            keyed += 1
            if k not in live:
                shown = ", ".join(f"{c}={r.get(c)!r}" for c, _db in keys)
                missing.append(f"{shown} is in the artifact but NOT on the install")
                continue
            for csv_c, db_c in compare:
                if db_c in key_db_cols:
                    continue
                got, want = _norm(live[k].get(db_c)), _norm(r.get(csv_c))
                if want is None:            # blank_means_preserve
                    continue
                if got != want:
                    shown = ", ".join(f"{c}={r.get(c)!r}" for c, _db in keys)
                    differing.append(f"{shown}  {csv_c}: "
                                     f"artifact={r.get(csv_c)!r} install={live[k].get(db_c)!r}")
        if rows and not keyed:
            # Every row skipped for want of a key. Without this the check would
            # report "N row(s) match" having compared nothing at all — a green
            # result that means the opposite of what it says.
            rep.fail(label, [f"not one of the {len(rows)} row(s) has a value in "
                             f"'{key_names}' — the spine's verify.key does not match "
                             f"this artifact's actual columns"])
        elif missing:
            rep.fail(f"{label} — not injected", missing)
        elif differing:
            # Divergence is not automatically an error: the UI is a legitimate place
            # to change config. But it must never pass unnoticed.
            rep.warn(f"{label} — {len(differing)} value(s) differ from the install", differing)
        else:
            rep.ok(f"{label} ({keyed} row(s) match)")

    # ---- second half of a two-step part -----------------------------------
    for stage, cfg in (("published", v.get("published_via")),
                       ("compiled", v.get("compiled_via"))):
        if not cfg:
            continue
        child, fk = cfg.get("table"), cfg.get("fk")
        if not _table_exists(cur, child):
            rep.skip(f"{part_id}: {stage} check", f"`{child}` not on this install")
            continue
        # An empty parent table makes "everything published" vacuously true. Saying
        # so would be the most misleading line in the output: it reads as the
        # two-step part being complete when nothing was ever injected.
        cur.execute(f"SELECT count(*) FROM {table}")
        if cur.fetchone()[0] == 0:
            rep.skip(f"{part_id}: {stage} check",
                     f"`{table}` is empty on this install — nothing to {stage}")
            continue
        cur.execute(f"SELECT p.{key_col} FROM {table} p "
                    f"LEFT JOIN {child} c ON c.{fk} = p.id WHERE c.id IS NULL")
        pending = [r[0] for r in cur.fetchall()]
        if pending:
            rep.warn(f"{part_id}: {len(pending)} row(s) awaiting {stage} in REIS",
                     [f"{p} — {cfg.get('note', '')}" for p in pending])
        else:
            rep.ok(f"{part_id}: everything {stage} in REIS")

    dep = v.get("deployed_via")
    if dep:
        child = dep.get("table")
        if not _table_exists(cur, child):
            rep.skip(f"{part_id}: deploy check", f"`{child}` not on this install")
            return
        tenant = {"kyc": "kyc", "tm": "aml", "ts": "tfs"}.get(MODULE_HINT[0], MODULE_HINT[0])
        want_ids = []
        for f in files:                       # the BPMN files themselves
            if f.suffix.lower() == ".csv":
                continue
            try:
                import re as _re
                m = _re.search(r"<(?:\w+:)?process\b[^>]*\bid=\"([^\"]+)\"",
                               f.read_text(encoding="utf-8", errors="replace"))
                if m:
                    want_ids.append((f.name, m.group(1)))
            except Exception as e:
                rep.warn(f"{part_id}: {f.name}", [f"unreadable ({e})"])
        if not want_ids:
            return
        cur.execute(f"SELECT {dep['key_column']}, max(version_) FROM {child} "
                    f"WHERE {dep['tenant_column']} = %s GROUP BY 1", (tenant,))
        deployed = {r[0]: r[1] for r in cur.fetchall()}
        undeployed = [f"{name}: process '{pid}' is not deployed for tenant '{tenant}' — "
                      f"{dep.get('note', '')}"
                      for name, pid in want_ids if pid not in deployed]
        if undeployed:
            rep.warn(f"{part_id}: {len(undeployed)} process(es) not deployed", undeployed)
        else:
            rep.ok(f"{part_id}: all {len(want_ids)} process(es) deployed "
                   f"(tenant '{tenant}')")


MODULE_HINT = ["kyc"]        # set from ctx before the drift run


def cmd_drift(ctx, args):
    print(f"drift {ctx['client']} / {ctx['module']}   ({ctx['generated']})")
    print("comparing every artifact that declares `verify` in the spine against the install")
    print()
    warn_module_scope(ctx)
    MODULE_HINT[0] = ctx["module"]
    rep = Report()
    conn, cur = db_cursor()
    try:
        cur.execute("SELECT current_database()")
        print(f"database : {cur.fetchone()[0]}")
        print()
        declared = 0
        for p in parts_in_order(ctx["index"], ctx.get("module")):
            for spec in p.get("artifacts") or []:
                if spec.get("verify"):
                    declared += 1
                    check_drift_artifact(cur, rep, ctx["generated"], p["id"], spec)
        if not declared:
            print("no artifact declares `verify` — nothing to compare.")
            return 2
        rc = rep.render()
        print()
        print("A WARN here is not automatically wrong: the REIS UI is a legitimate place to")
        print("change configuration. It means the artifact and the install disagree, and")
        print("someone has to decide which one is right. A FAIL means a row never landed.")
        return rc
    finally:
        conn.close()


# ==================================================================
# mapping — the cached column truth vs the live schema
# ==================================================================
#
# schemas/db_mapping.yaml is a CACHE. Every part's grounding step is supposed to
# diff it by hand and stop on divergence; nothing automated that, so a stale entry
# survived until a part generated against it. It has been wrong and it shipped.

SKIP_KEYS = {"meta", "enums", "report_sql_conventions"}


def cmd_mapping(ctx, args):
    path = PLUGIN / "schemas" / "db_mapping.yaml"
    if not path.exists():
        print(f"ERROR: {path} not found", file=sys.stderr)
        return 2
    doc = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    meta = doc.get("meta") or {}
    print(f"cache    : {path.relative_to(PLUGIN.parent.parent.parent) if True else path}")
    print(f"verified : {meta.get('verified_on', '?')} against {meta.get('verified_against', '?')}")
    print(f"reis     : PROJECT.yaml says {ctx['reis'].get('version') or '(unset)'} "
          f"(db schema {ctx['reis'].get('db_schema_version') or '?'})")
    print()

    entries = {k: v for k, v in doc.items()
               if k not in SKIP_KEYS and isinstance(v, dict) and v.get("columns")}
    print(f"{len(entries)} table(s) cached: {', '.join(sorted(entries))}")

    # Which tables the spine says the parts touch, but the cache does not describe.
    needed = set()
    for p in parts_in_order(ctx["index"], ctx.get("module")):
        needed.update(p.get("tables") or [])
    uncached = sorted(needed - set(entries) - {"customers"})
    if uncached:
        print()
        print(f"  ! {len(uncached)} table(s) a part writes are NOT in the cache: "
              f"{', '.join(uncached)}")
        print("    Those parts ground against nothing. Add them.")

    if not args.check_db:
        print()
        print("run with --check-db to diff every cached column against the live schema")
        return 1 if uncached else 0

    rep = Report()
    conn, cur = db_cursor()
    try:
        cur.execute("SELECT current_database()")
        print(f"database : {cur.fetchone()[0]}")
        print()
        for name, spec in sorted(entries.items()):
            table = spec.get("table") or name
            cur.execute("SELECT column_name, data_type FROM information_schema.columns "
                        "WHERE table_schema='public' AND table_name=%s", (table,))
            live = {r[0]: r[1] for r in cur.fetchall()}
            if not live:
                rep.fail(f"{table}", ["table does not exist on this install"])
                continue
            cached = {str(c).strip() for c in (spec.get("columns") or {})}
            gone = sorted(cached - set(live))
            new = sorted(set(live) - cached)
            detail = []
            detail += [f"cached but NOT on the install: {c}" for c in gone]
            detail += [f"on the install but not cached: {c} ({live[c]})" for c in new]
            if gone:
                rep.fail(f"{table}", detail)      # generating against a phantom column
            elif new:
                rep.warn(f"{table}", detail)      # cache merely incomplete
            else:
                rep.ok(f"{table} ({len(cached)} columns match)")
        rc = rep.render()
        print()
        print("A FAIL means the cache describes a column the install does not have — a part")
        print("grounding on it would generate against a phantom. Fix db_mapping.yaml before")
        print("running that part. A WARN is only an incomplete cache.")
        return 1 if (rc or uncached) else 0
    finally:
        conn.close()


def cmd_validate(ctx, args):
    print(f"validating {ctx['client']} / {ctx['module']}   ({ctx['generated']})")
    if args.check_db:
        print("mode: artifacts + live database")
    else:
        print("mode: artifacts only (use --check-db for the reachability / rules / roles checks)")
    print()
    warn_module_scope(ctx)
    rep = Report()
    conn = cur = None
    if args.check_db:
        conn, cur = db_cursor()
    check_headers(ctx, rep)
    check_invariants(ctx, rep, cur)
    rc = rep.render()
    if conn:
        conn.close()
    return rc


# ==================================================================
# CLI
# ==================================================================

def main():
    ap = argparse.ArgumentParser(description="Cross-part status and validation for a REIS config.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name, help_ in (("status",   "what is generated and injected, per part"),
                        ("validate", "artifact shapes + cross-part invariants"),
                        ("drift",    "artifacts vs the live install, per part (needs DATABASE_URL)"),
                        ("mapping",  "the cached column truth vs the live schema")):
        s = sub.add_parser(name, help=help_)
        s.add_argument("--check-db", action="store_true",
                       help="also run the checks that need the live install (DATABASE_URL)")
        s.add_argument("--generated", metavar="DIR",
                       help="check this artifact folder instead of the one PROJECT.yaml "
                            "implies (for validating a regression run before promoting it)")
        s.add_argument("--module", metavar="MOD", choices=("kyc", "tm", "ts"),
                       help="which module to report on. Needed on a multi-module "
                            "delivery: PROJECT.yaml enables several, and without this "
                            "the first enabled one wins and the others are unreachable")
    args = ap.parse_args()
    ctx = load_context(args.generated, args.module)
    handler = {"status": cmd_status, "validate": cmd_validate,
               "drift": cmd_drift, "mapping": cmd_mapping}[args.cmd]
    sys.exit(handler(ctx, args))


if __name__ == "__main__":
    main()
