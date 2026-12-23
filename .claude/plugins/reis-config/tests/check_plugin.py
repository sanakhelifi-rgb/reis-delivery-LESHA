#!/usr/bin/env python3
"""
check_plugin.py — the plugin's own regression check.

    python .claude/plugins/reis-config/tests/check_plugin.py
    python .claude/plugins/reis-config/tests/check_plugin.py --sfd path/to/SFD.xlsx

Runs with NO database, NO client project and NO SFD. That is the point: it must be
runnable by whoever inherits this plugin, in a fresh repo, before anything is
configured. `--sfd` adds the reader smoke test when a real SFD is at hand.

WHY THIS EXISTS
---------------
The plugin's promises are all structural, and every one of them has been broken by
an ordinary edit at some point:

  - the README listed 7 commands when there were 8, so a consultant skipped a part
  - `sfd_read.KNOWN_GAPS` and the spine gave watchlists OPPOSITE verdicts
  - three files described the reports manifest with three different headers
  - client names accumulated in agents that told the reader not to hardcode values
  - db_mapping.yaml lacked entries for tables a part already wrote to

None of those is catchable by reading a diff, and all of them are catchable by
comparing the files to each other. So: whatever the docs claim about wiring, this
verifies against the wiring itself.

NOT A UNIT-TEST SUITE. There is nothing to unit-test here — the plugin is
declarative. These are cross-file invariants.

EXIT CODES
  0  every invariant holds
  1  at least one failed
  2  could not run
"""

import argparse
import csv
import io
import re
import sys
from pathlib import Path
import pathlib

try:
    import yaml
except ImportError:
    print("ERROR: pyyaml not installed. Run: pip install pyyaml", file=sys.stderr)
    sys.exit(2)

PLUGIN = Path(__file__).resolve().parent.parent
SCRIPTS = PLUGIN / "scripts"

FAILURES: list[tuple[str, list[str]]] = []
PASSES: list[str] = []
SKIPS: list[tuple[str, str]] = []


def ok(what):
    PASSES.append(what)


def fail(what, detail):
    FAILURES.append((what, detail if isinstance(detail, list) else [detail]))


def skip(what, why):
    SKIPS.append((what, why))


def load_spine():
    p = PLUGIN / "_index.yaml"
    if not p.exists():
        print(f"ERROR: spine not found at {p}", file=sys.stderr)
        sys.exit(2)
    return yaml.safe_load(p.read_text(encoding="utf-8"))


# ======================================================================
# 1. every YAML in the plugin parses
# ======================================================================

def t_yaml_parses():
    bad = []
    files = sorted(PLUGIN.rglob("*.yaml"))
    for f in files:
        try:
            yaml.safe_load(f.read_text(encoding="utf-8"))
        except Exception as e:
            bad.append(f"{f.relative_to(PLUGIN)}: {str(e)[:120]}")
    # A bare {{X}} in a value position parses as a flow mapping, not a string —
    # that is how the templates stopped parsing once before.
    if bad:
        fail(f"every YAML parses ({len(files)} files)", bad)
    else:
        ok(f"every YAML parses ({len(files)} files)")


# ======================================================================
# 2. every Python script compiles
# ======================================================================

def t_python_compiles():
    import py_compile
    bad = []
    files = sorted(SCRIPTS.glob("*.py")) + sorted((PLUGIN / "tests").glob("*.py"))
    for f in files:
        try:
            py_compile.compile(str(f), cfile=str(f) + ".pyc-test", doraise=True)
        except Exception as e:
            bad.append(f"{f.name}: {str(e)[:140]}")
        finally:
            Path(str(f) + ".pyc-test").unlink(missing_ok=True)
    if bad:
        fail(f"every script compiles ({len(files)} files)", bad)
    else:
        ok(f"every script compiles ({len(files)} files)")


# ======================================================================
# 3. the spine is internally consistent
# ======================================================================

def t_spine(spine):
    parts = spine.get("parts") or []
    ids = [p.get("id") for p in parts]
    problems = []

    if len(set(ids)) != len(ids):
        problems.append(f"duplicate part ids: {ids}")

    orders = [p.get("order") for p in parts]
    if sorted(orders) != list(range(1, len(parts) + 1)):
        problems.append(f"`order` must be 1..{len(parts)} with no gaps or repeats; got {sorted(orders)}")

    by_order = {p["id"]: p["order"] for p in parts}
    for p in parts:
        for dep in p.get("depends_on") or []:
            if dep not in ids:
                problems.append(f"{p['id']}: depends_on '{dep}' is not a part")
            elif by_order[dep] > p["order"]:
                problems.append(f"{p['id']} (order {p['order']}) depends on {dep} "
                                f"(order {by_order[dep]}) — a dependency cannot run later")
    if problems:
        fail("spine is internally consistent", problems)
    else:
        ok(f"spine is internally consistent ({len(parts)} parts, dependency order valid)")


def t_wired_files_exist(spine):
    missing = []
    for p in spine.get("parts") or []:
        for field in ("command", "agent"):
            rel = p.get(field)
            if rel and not (PLUGIN / rel).exists():
                missing.append(f"{p['id']}.{field} -> {rel}")
        for rel in p.get("templates") or []:
            if not (PLUGIN / rel).exists():
                missing.append(f"{p['id']}.templates -> {rel}")
        inj = (p.get("injector") or "").split()
        if inj and not (SCRIPTS / inj[0]).exists():
            missing.append(f"{p['id']}.injector -> scripts/{inj[0]}")
    cp = spine.get("cross_part") or {}
    for field in ("command", "agent", "script"):
        rel = cp.get(field)
        if rel and not (PLUGIN / rel).exists():
            missing.append(f"cross_part.{field} -> {rel}")
    if missing:
        fail("every file the spine wires exists", missing)
    else:
        ok("every file the spine wires exists")


def t_manifest_matches_spine(spine):
    """plugin.yaml lists what ships; the spine decides what exists.

    THE GAP THIS CLOSES
    This read `spine["parts"]` only — the KYC list — so the manifest could omit
    an entire module and stay green. It did: five AML commands, five agents, five
    skills and three injectors existed, were wired in the spine, were invocable,
    and appeared nowhere in plugin.yaml, which still declared
    `modules_implemented: [kyc]`. The manifest is what a new team reads to learn
    what the plugin ships, so an omission there is not cosmetic.

    Every per-module list (`parts_tm`, ...) is now folded in, along with the
    `skill:` and injector each part names.
    """
    man_path = PLUGIN / "plugin.yaml"
    if not man_path.exists():
        skip("plugin.yaml agrees with the spine", "no plugin.yaml")
        return
    man = yaml.safe_load(man_path.read_text(encoding="utf-8")) or {}
    problems = []

    # every part list, not just KYC's
    all_parts = []
    for key in ["parts"] + [k for k in spine if k.startswith("parts_")]:
        all_parts += list(spine.get(key) or [])

    listed_cmds = {Path(c).name for c in (man.get("commands") or [])}
    spine_cmds = {Path(p["command"]).name for p in all_parts if p.get("command")}
    for c in sorted(spine_cmds - listed_cmds):
        problems.append(f"command {c} is a part in the spine but not listed in plugin.yaml")

    listed_agents = {Path(a).name for a in (man.get("agents") or [])}
    spine_agents = {Path(p["agent"]).name for p in all_parts if p.get("agent")}
    for a in sorted(spine_agents - listed_agents):
        problems.append(f"agent {a} is used by a part but not listed in plugin.yaml")

    listed_skills = {Path(s).name for s in (man.get("skills") or [])}
    spine_skills = {Path(p["skill"]).name for p in all_parts if p.get("skill")}
    for s in sorted(spine_skills - listed_skills):
        problems.append(f"skill {s} is used by a part but not listed in plugin.yaml")

    listed_inj = {Path(i).name for i in (man.get("scripts") or {}).get("inject") or []}
    spine_inj = {p["injector"].split()[0] for p in all_parts if p.get("injector")}
    for i in sorted(spine_inj - listed_inj):
        problems.append(f"injector {i} is named by a part but not listed in plugin.yaml")

    # the manifest must not under-declare the modules the spine implements
    scope = spine.get("module_scope") or {}
    spine_mods = set(scope.get("implemented") or []) | set(
        (scope.get("partially_implemented") or {}).keys())
    man_mods = set(man.get("modules_implemented") or [])
    for m in sorted(spine_mods - man_mods):
        problems.append(f"module_scope has {m!r} (fully or partially implemented) but "
                        f"plugin.yaml modules_implemented does not list it")

    for rel in (man.get("commands") or []) + (man.get("agents") or []) + (man.get("skills") or []):
        if not (PLUGIN / rel).exists():
            problems.append(f"plugin.yaml ships {rel}, which does not exist")
    for rel in (man.get("scripts") or {}).get("inject") or []:
        if not (PLUGIN / rel).exists():
            problems.append(f"plugin.yaml ships {rel}, which does not exist")

    if problems:
        fail("plugin.yaml agrees with the spine", problems)
    else:
        ok("plugin.yaml agrees with the spine")


# ======================================================================
# 4. the reader agrees with the spine
# ======================================================================

def _reader_source():
    return (SCRIPTS / "sfd_read.py").read_text(encoding="utf-8")


def t_reader_parts_match_spine(spine):
    src = _reader_source()
    m = re.search(r"^PARTS\s*[:=].*?\{(.*?)^\}", src, re.S | re.M)
    if not m:
        skip("reader PARTS match the spine", "could not locate PARTS in sfd_read.py")
        return
    reader = set(re.findall(r'^\s{4}"([a-z_]+)"\s*:', m.group(1), re.M))
    spine_ids = {p["id"] for p in spine["parts"]}
    problems = []
    for pid in sorted(spine_ids - reader):
        problems.append(f"part '{pid}' is in the spine but has no reader slice — "
                        f"the command exists and cannot read its sheets")
    for pid in sorted(reader - spine_ids):
        problems.append(f"reader slice '{pid}' has no part in the spine")
    if problems:
        fail("reader PARTS match the spine", problems)
    else:
        ok(f"reader PARTS match the spine ({len(reader)} parts)")


def t_agent_sfd_source_matches_spine(spine):
    """Each agent's declared sfd_source must cover the sheets the spine assigns it.

    Added after this drifted in three agents at once: workflows named "5.x/8.x"
    for five real sheets, forms named 1 of 6 (omitting 4.3, which is the entire
    binding layer it then spends forty lines describing), and queues named an
    "8.x Balayages" sheet that does not exist. An agent trusting its own
    sfd_source reads the wrong sheets and silently produces a partial artifact.
    """
    problems = []
    for p in spine.get("parts") or []:
        agent_path = PLUGIN / p["agent"]
        if not agent_path.exists():
            continue
        try:
            a = yaml.safe_load(agent_path.read_text(encoding="utf-8")) or {}
        except Exception:
            continue                      # the YAML-parse test already covers this
        src = a.get("sfd_source")
        if src is None:
            continue                      # not every agent declares one
        declared = " ".join(str(v) for v in src.values()) if isinstance(src, dict) else str(src)
        for sheet in p.get("sfd_sheets") or []:
            tag = sheet.split()[0]        # "4.3", "2.5", ...
            if tag not in declared:
                problems.append(f"{p['id']}-agent sfd_source omits sheet {sheet!r} "
                                f"which the spine assigns to that part")
    if problems:
        fail("agent sfd_source covers the spine's sheets", problems)
    else:
        ok("agent sfd_source covers the spine's sheets")


def t_gap_lists_mirror(spine):
    """The watchlists incident: the two copies gave opposite verdicts."""
    src = _reader_source()
    m = re.search(r"KNOWN_GAPS = \{(.*?)^\}", src, re.S | re.M)
    if not m:
        skip("gap lists mirror each other", "could not locate KNOWN_GAPS")
        return
    rows = re.findall(r'"([^"]+)":\s*"(BY DESIGN|GAP)', m.group(1))
    if not rows:
        fail("gap lists mirror each other",
             ["no KNOWN_GAPS entry is prefixed BY DESIGN: or GAP: — the two kinds are "
              "indistinguishable again, which is how they drifted"])
        return

    entry = next((g for g in spine.get("known_gaps") or []
                  if g.get("id") == "sfd-sheets-no-part-reads"), None)
    if not entry:
        fail("gap lists mirror each other",
             ["the spine has no known_gaps entry `sfd-sheets-no-part-reads`"])
        return
    detail = entry.get("detail") or ""
    problems = []
    for sheet, kind in rows:
        if kind != "GAP":
            continue
        tag = sheet.split()[0]                      # "4.1", "8.2", ...
        if tag not in detail:
            problems.append(f"reader calls {sheet} a GAP; the spine's gap entry never "
                            f"mentions {tag}")
    # every sheet the reader labels must be unlabelled-free: no bare notes left
    unlabelled = re.findall(r'"([^"]+)":\s*"(?!BY DESIGN|GAP)', m.group(1))
    for sheet in unlabelled:
        problems.append(f"{sheet} has no BY DESIGN:/GAP: prefix")
    if problems:
        fail("gap lists mirror each other", problems)
    else:
        gaps = sum(1 for _, k in rows if k == "GAP")
        ok(f"gap lists mirror each other ({gaps} GAP, {len(rows) - gaps} BY DESIGN)")


# ======================================================================
# 5. the cache describes every table a part writes
# ======================================================================

def t_mapping_covers_parts(spine):
    path = PLUGIN / "schemas" / "db_mapping.yaml"
    if not path.exists():
        fail("db_mapping covers every table a part writes", [f"{path} missing"])
        return
    doc = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    cached = {k for k, v in doc.items()
              if isinstance(v, dict) and v.get("columns")}
    needed = set()
    for p in spine["parts"]:
        needed.update(p.get("tables") or [])
    # `customers` is listed for grounding only — no part writes it.
    gaps = sorted(needed - cached - {"customers"})
    # a verify block naming a table the cache does not describe is the same hole
    for p in spine["parts"]:
        for a in p.get("artifacts") or []:
            v = a.get("verify") or {}
            t = v.get("table")
            if t and t not in cached and t not in gaps:
                gaps.append(f"{t} (named by {p['id']} verify)")
    if gaps:
        fail("db_mapping covers every table a part writes",
             [f"{t} — that part grounds against nothing" for t in gaps])
    else:
        ok(f"db_mapping covers every table a part writes ({len(cached)} cached)")


# ======================================================================
# 6. client-agnostic by construction
# ======================================================================

# The plugin's central promise, and the one that decays silently: a calibration
# note naming last delivery's client reads as an instruction on the next one.
CLIENT_MARKERS = [                                          # noqa: client-pattern
    r"medit",           # this plugin's first delivery       # noqa: client-pattern
    r"\bbni\b",                                             # noqa: client-pattern
    r"\binterbank\b",                                       # noqa: client-pattern
    r"\bmediterranean\b",                                   # noqa: client-pattern
]
# Paths where a client-ish word is legitimate: the removal record, and pointers to
# reference material that lives outside the plugin under a client folder name.
ALLOWED = {"_index.yaml"}
# Lines that DEFINE the patterns above would otherwise match them. Marked rather
# than skipping this whole file, so a client name in the harness is still caught.
PATTERN_DEF = "noqa: client-pattern"


def t_no_client_names():
    hits = []
    pattern = re.compile("|".join(CLIENT_MARKERS), re.I)
    for f in sorted(PLUGIN.rglob("*")):
        if not f.is_file() or f.suffix.lower() not in (".yaml", ".yml", ".md", ".py",
                                                       ".jrxml", ".json", ".xml", ".csv"):
            continue
        rel = f.relative_to(PLUGIN).as_posix()
        if "__pycache__" in rel:
            continue
        try:
            text = f.read_text(encoding="utf-8", errors="replace")
        except Exception:
            continue
        for n, line in enumerate(text.splitlines(), 1):
            if not pattern.search(line) or PATTERN_DEF in line:
                continue
            if rel in ALLOWED:
                continue
            hits.append(f"{rel}:{n}: {line.strip()[:100]}")
    if hits:
        fail("no client name is hardcoded", hits)
    else:
        ok("no client name is hardcoded")


# Identifiers that belong to ONE install and must never be baked in. The client-NAME
# check above misses these entirely: they are ordinary-looking words and codes, which
# is exactly why they survived three cleanups. Anything genuinely product-level (REIS
# enums, RCS_*/SUBMENU_* prefixes, ${...} delegate expressions) is absent on purpose.
CLIENT_IDENTIFIERS = [
    "AVIS_ASF", "DDCONF", "form_comp_WF_KYC_EER",              # noqa: client-pattern
    "individual-onboarding", "corporate-onboarding",           # noqa: client-pattern
    "report-date-range", "decision_kyc", "recertification_kyc",  # noqa: client-pattern
    "director__decision", "Compliance Analyst", "Compliance Director",  # noqa: client-pattern
    "Account Manager", "ADMIN_L", "MARITAL_STATUS", "NATIONAL_ID",  # noqa: client-pattern
    "REC_HR", "Statut_Fatca", "accept_wf", "example ashref",    # noqa: client-pattern
    # AML. This list was KYC-only, so every AML identifier added later passed
    # this check VACUOUSLY: rule names, segment codes, queue names and form
    # codes could all be baked in and the run still reported "no identifier
    # baked in". A check that only knows one module's vocabulary is worse than
    # none, because it reads as coverage.
    # `_X` / `<RuleName>` placeholders and the RP_AML_n product catalogue are
    # deliberately NOT here: the catalogue is Vneuron's and every AML client
    # draws from it.
    "Esp_CM", "Esp_CJ", "Esp_CH", "Grd_CM", "Grd_U_", "Int_U_Pays",  # noqa: client-pattern
    "SuiviPPE", "SuiviDS", "SuiviRE", "Sum_Control_", "Count_Control_",  # noqa: client-pattern
    "SEG_PP_", "SEG_PM_", "AML_TM_", "AML_DS_", "REP_AML_",         # noqa: client-pattern
    "str-fill", "str-validate", "aml-analyst-decision",             # noqa: client-pattern
    "aml-director-decision", "MEDITBANK",                           # noqa: client-pattern
]


def t_no_client_identifiers():
    """No install-specific identifier baked into the plugin, comments included.

    A form code, role name, rule variable or LOV code belongs to ONE client. Bake one
    in and it is silently wrong everywhere else: `code` is an upsert key, so a wrong
    form code CREATES A DUPLICATE rather than failing. Two such tables existed in
    executable code (_FORM_CONVENTION, _REPORT_INPUT_FORM) plus ~80 mentions in
    comments and templates that read as defaults.
    """
    hits = []
    for f in sorted(PLUGIN.rglob("*")):
        if not f.is_file() or f.suffix.lower() not in (".yaml", ".yml", ".md", ".py"):
            continue
        rel = f.relative_to(PLUGIN).as_posix()
        if "__pycache__" in rel or rel == "tests/check_plugin.py":
            continue
        for n, line in enumerate(f.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            if "Code KYC FORM" in line:
                continue                       # a real SFD column header
            for ident in CLIENT_IDENTIFIERS:
                if ident in line:
                    hits.append(f"{rel}:{n}: {ident} — {line.strip()[:70]}")
    if hits:
        fail("no install-specific identifier is baked in", hits)
    else:
        ok(f"no install-specific identifier is baked in ({len(CLIENT_IDENTIFIERS)} checked)")


def t_no_yaml_data_artifacts(spine):
    """settings.yaml forbids YAML data artifacts; the spine must not declare one."""
    bad = []
    for p in spine["parts"]:
        for a in p.get("artifacts") or []:
            f = a.get("file") or ""
            if f.endswith((".yaml", ".yml")):
                bad.append(f"{p['id']} declares artifact {f} — output formats are "
                           f"csv/json/jrxml/bpmn20.xml only")
    if bad:
        fail("no part emits a YAML data artifact", bad)
    else:
        ok("no part emits a YAML data artifact")


# ======================================================================
# 7. docs agree with the spine
# ======================================================================

def t_readme_lists_every_command(spine):
    readme = PLUGIN / "README.md"
    if not readme.exists():
        skip("README lists every command", "no README.md")
        return
    text = readme.read_text(encoding="utf-8")
    problems = []

    # Look at the ORDERED LIST BLOCK, not the whole page. A mention in passing is
    # not the same as being in the run order: the README once omitted /config:rules
    # from the list while discussing it two paragraphs later, and a consultant
    # working down the list skipped the part entirely.
    blocks = [b for b in re.findall(r"```(.*?)```", text, re.S) if "/config:" in b]
    if not blocks:
        problems.append("the README has no fenced block listing the commands in run order")
    # Every module's parts, by the name a consultant TYPES — the directory is a
    # namespace, so it is `/config:<part-id>`, not the command file's stem.
    for key in ["parts"] + [k for k in spine if k.startswith("parts_")]:
        for p in sorted(spine.get(key) or [], key=lambda x: x.get("order", 99)):
            name = f"/config:{p['id']}"
            if not any(name in b for b in blocks):
                problems.append(f"{name} ({key} part {p.get('order')}) is missing from the "
                                f"README's run-order list")
    total = len(spine["parts"])
    # "Part N of M" claims across the command files must all use the real M
    for cmd in sorted((PLUGIN / "commands").glob("config-*.md")):
        for m in re.finditer(r"\*\*(\d+) of (\d+)\*\*", cmd.read_text(encoding="utf-8")):
            n, of = int(m.group(1)), int(m.group(2))
            if of != total:
                problems.append(f"{cmd.name} says 'of {of}' but there are {total} parts")
            spine_order = next((p["order"] for p in spine["parts"]
                                if Path(p["command"]).name == cmd.name), None)
            if spine_order and n != spine_order:
                problems.append(f"{cmd.name} calls itself part {n}; the spine says {spine_order}")
    if problems:
        fail("docs agree with the spine on the parts", problems)
    else:
        ok(f"docs agree with the spine on the parts ({total} commands)")


def t_order_chains_are_complete(spine):
    """Any `a → b → c` chain in the docs must list every part, in spine order.

    Added after _lifecycle.md was found still drawing the 7-part chain: `rules`
    had been inserted into the spine and the shared contract's own diagram never
    caught up, so the file defining the process disagreed with the process.

    The glob then scanned only the root and commands/, and the SAME bug was
    sitting in skills/config-generation.md — the doctrine file — for as long.
    A check that looks in some of the places the fact is stated is a check that
    reports clean while the fact is wrong, so this now walks every prose
    directory in the plugin.
    """
    # One ordered id list PER MODULE. `aml-segments` has a hyphen, so the pattern
    # must allow one — without it the entire AML chain was invisible to this check,
    # which is the same blind spot that let skills/config-generation.md keep a
    # 7-part KYC chain while this test reported clean.
    chains = {}
    for key in ["parts"] + [k for k in spine if k.startswith("parts_")]:
        got = [q["id"] for q in sorted(spine.get(key) or [], key=lambda x: x.get("order", 99))]
        if got:
            chains[key] = got
    problems = []
    docs = sorted(PLUGIN.glob("*.md"))
    for sub in ("commands", "skills", "agents"):
        docs += sorted((PLUGIN / sub).glob("*.md"))
    ARROW = r"(?:→|->)"
    for doc in docs:
        text = doc.read_text(encoding="utf-8")
        pat = r"^[ 	]*([a-z][a-z-]*(?:[ 	]*" + ARROW + r"[ 	]*[a-z][a-z-]*){3,})[ 	]*$"
        for chain in re.findall(pat, text, re.M):
            listed = [c.strip() for c in re.split(ARROW, chain)]
            # attribute the chain to whichever module's ids it overlaps most
            key = max(chains, key=lambda k: len(set(listed) & set(chains[k])))
            ids = chains[key]
            if not set(listed) & set(ids):
                continue                      # some other arrow diagram
            if listed != ids:
                missing = [i for i in ids if i not in listed]
                problems.append(f"{doc.relative_to(PLUGIN).as_posix()}: {key} chain is "
                                + " -> ".join(listed)
                                + (f" — missing {', '.join(missing)}" if missing
                                   else " — not in spine order"))
    if problems:
        fail("documented order chains list every part", problems)
    else:
        ok("documented order chains list every part")


def t_lifecycle_has_discovery():
    """Step 1b is a hard stop; two commands inlined the steps and omitted it."""
    lc = PLUGIN / "commands" / "_lifecycle.md"
    problems = []
    if not lc.exists():
        fail("the discovery hard stop is documented", ["commands/_lifecycle.md missing"])
        return
    if "1b" not in lc.read_text(encoding="utf-8"):
        problems.append("_lifecycle.md has no Step 1b — the discovery hard stop is gone")
    for cmd in sorted((PLUGIN / "commands").glob("config-*.md")):
        text = cmd.read_text(encoding="utf-8")
        if cmd.name == "config-status.md":
            continue
        # Two legitimate shapes: DELEGATE to _lifecycle.md (the abbreviated commands
        # document only what differs), or SPELL OUT the full sequence — and then it
        # must include 1b, because a consultant following it sees nothing else.
        # The original defect was config-risk / config-forms: they spelled out
        # steps 0-8, referenced no lifecycle, and so silently dropped the hard stop.
        inlines_steps = "## Step 0" in text or "## Step 2" in text
        refs_lifecycle = "_lifecycle" in text
        if refs_lifecycle:
            continue
        if inlines_steps and "1b" not in text:
            problems.append(f"{cmd.name} spells out the steps, references no lifecycle, "
                            f"and omits Step 1b (DISCOVER) — the hard stop is unreachable")
        elif not inlines_steps:
            problems.append(f"{cmd.name} neither spells out the steps nor references "
                            f"_lifecycle.md — it documents no process at all")
    if problems:
        fail("the discovery hard stop is documented", problems)
    else:
        ok("the discovery hard stop is documented in the lifecycle and every command")


def t_headers_are_wellformed(spine):
    """A declared header is the contract with an injector — it must be parseable."""
    problems = []
    for p in spine["parts"]:
        for a in p.get("artifacts") or []:
            h = a.get("header")
            if not h:
                continue
            cols = [c.strip() for c in h.split(",")]
            if any(not c for c in cols):
                problems.append(f"{p['id']} {a['file']}: empty column name in header")
            if len(set(cols)) != len(cols):
                problems.append(f"{p['id']} {a['file']}: duplicate column in header")
            v = a.get("verify") or {}
            if v:
                if v.get("key") and v["key"] not in cols and a["file"].endswith(".csv"):
                    problems.append(f"{p['id']} {a['file']}: verify.key '{v['key']}' "
                                    f"is not one of its columns")
                for c in v.get("compare") or []:
                    if c not in cols:
                        problems.append(f"{p['id']} {a['file']}: verify.compare '{c}' "
                                        f"is not one of its columns")
    if problems:
        fail("declared artifact headers are well-formed", problems)
    else:
        ok("declared artifact headers are well-formed")


# ======================================================================
# 8. optional: the reader against a real SFD
# ======================================================================

def t_sfd_smoke(spine, sfd_path):
    """Does the reader still serve every part from a real SFD, and do the emitted
    CSVs carry exactly the headers the spine declares?

    Deliberately optional and never committed with a fixture: a real SFD is client
    data, and a synthetic one would encode MY guess at Olfa's template rather than
    the template itself.
    """
    import subprocess
    import tempfile
    sfd = Path(sfd_path)
    if not sfd.exists():
        fail("SFD smoke test", [f"{sfd} not found"])
        return
    problems = []
    with tempfile.TemporaryDirectory() as tmp:
        for p in sorted(spine["parts"], key=lambda x: x["order"]):
            gen = (p.get("generator") or {})
            entry = (gen.get("entry") or "")
            if not entry.startswith("sfd_to_csv.py"):
                continue
            part_arg = entry.split()[1]
            r = subprocess.run(
                [sys.executable, str(SCRIPTS / "sfd_to_csv.py"), part_arg, str(sfd),
                 "-o", tmp],
                capture_output=True, text=True)
            if r.returncode not in (0, 3):        # 3 = written, needs review
                problems.append(f"{p['id']}: sfd_to_csv exited {r.returncode}: "
                                f"{(r.stderr or r.stdout).strip()[:200]}")
                continue
            for a in p.get("artifacts") or []:
                want = a.get("header")
                # authored_by: agent artifacts are judgement calls the emitter
                # deliberately leaves alone — absence is correct, not a failure.
                if not want or "*" in a["file"] or a.get("authored_by") == "agent":
                    continue
                f = Path(tmp) / a["file"]
                if not f.exists():
                    if not a.get("optional"):
                        problems.append(f"{p['id']}: {a['file']} was not emitted")
                    continue
                got = next(csv.reader(io.StringIO(
                    f.read_text(encoding="utf-8-sig"))), [])
                if [c.strip() for c in got] != [c.strip() for c in want.split(",")]:
                    problems.append(f"{p['id']}: {a['file']} header drifted from the spine\n"
                                    f"        spine: {want}\n"
                                    f"        emitted: {','.join(got)}")
    if problems:
        fail("SFD smoke: reader and emitters match the spine", problems)
    else:
        ok("SFD smoke: reader and emitters match the spine")


# ======================================================================

def t_module_parts(spine):
    """Every per-module part list (parts_tm, ...) is wired and well-formed.

    THE GAP THIS CLOSES
    Every other check in this file reads `spine["parts"]`, which is the KYC list.
    A module built part by part keeps its own list — `parts_tm` — so the AML
    parts had NO regression coverage at all: a command could be deleted, an agent
    could stop parsing, a header could drift from its injector, and this script
    would still print a clean 16/16. The reusability promise is exactly what goes
    stale unnoticed.

    Deliberately only the checks that are module-agnostic. Order chains and the
    reader's PARTS map are validated against KYC elsewhere and mean something
    different per module.
    """
    keys = [k for k in spine if k.startswith("parts_")]
    if not keys:
        skip("module parts", "no per-module part list in the spine")
        return

    problems = []
    counted = 0
    for key in sorted(keys):
        module = key.split("_", 1)[1]
        parts = spine.get(key) or []
        ids = [p.get("id") for p in parts]
        if len(set(ids)) != len(ids):
            problems.append(f"{key}: duplicate part ids {ids}")
        orders = [p.get("order") for p in parts]
        if len(set(orders)) != len(orders):
            problems.append(f"{key}: duplicate order values {orders}")

        for prt in parts:
            counted += 1
            pid = prt.get("id", "?")
            if prt.get("module") != module:
                problems.append(f"{key}/{pid}: module is {prt.get('module')!r}, expected {module!r}")
            for field in ("command", "agent"):
                rel = prt.get(field)
                if not rel:
                    problems.append(f"{key}/{pid}: no {field}")
                    continue
                if not (PLUGIN / rel).exists():
                    problems.append(f"{key}/{pid}: {field} not found: {rel}")
            # a header must be a non-empty comma list with no blank or repeated column
            for spec in prt.get("artifacts") or []:
                hdr = spec.get("header")
                if hdr is None:
                    continue
                cols = [c.strip() for c in hdr.split(",")]
                if not all(cols):
                    problems.append(f"{key}/{pid}: {spec.get('file')} has an empty column")
                if len(set(cols)) != len(cols):
                    problems.append(f"{key}/{pid}: {spec.get('file')} repeats a column")
                vk = (spec.get("verify") or {}).get("key")
                for k in ([vk] if isinstance(vk, str) else (vk or [])):
                    csv_col = k.split(":", 1)[0].strip()
                    if csv_col not in cols:
                        problems.append(
                            f"{key}/{pid}: {spec.get('file')} verify.key names "
                            f"{csv_col!r}, which is not one of its columns — drift "
                            f"would silently compare nothing")

    if problems:
        fail(f"per-module parts are wired ({counted} part(s))", problems)
    else:
        ok(f"per-module parts are wired ({counted} part(s) across {len(keys)} module(s))")


def t_documented_command_names_resolve(spine):
    """Docs must spell commands the way a consultant can actually type them.

    THE GAP THIS CLOSES
    The pointers live in `.claude/commands/config/`, so the directory is a
    namespace and the commands resolve as `/config:risk`, `/config:aml-segments`.
    Every document said `/config-risk`. That is not a typo with a cosmetic cost —
    it is the first thing a new consultant types, and it silently matches nothing.
    196 occurrences across 47 files had accumulated, against 4 correct ones, and
    no check looked at the invocation surface at all.

    A `commands/config-<part>.md` FILE PATH is correct and stays — only the
    slash-command form is wrong, so the file-path spelling is excluded.
    """
    ids = []
    for key in ["parts"] + [k for k in spine if k.startswith("parts_")]:
        ids += [p["id"] for p in (spine.get(key) or []) if p.get("id")]
    ids.append("status")
    alt = "|".join(re.escape(i) for i in sorted(set(ids), key=len, reverse=True))
    # /config-<part>, unless it is a path ending .md
    # `commands/config-<part>.md` and `commands/config-risk.md` are FILE PATHS and
    # correct; `<part>` is not in [a-z-], so exclude it explicitly too.
    bad = re.compile(r"/config-(?!(?:[a-z-]*|<part>)\.md)(" + alt + r"|<part>)")

    problems = []
    roots = [PLUGIN] + [PLUGIN / s for s in ("commands", "skills", "agents", "schemas", "config")]
    # Also the repo's own command tree and root docs: the pointers, the superseded
    # /deploy-config, CLAUDE.md and the rules/ files all name these commands, and
    # they are what a consultant reads BEFORE ever opening the plugin.
    repo = PLUGIN.parents[2]
    roots += [repo, repo / ".claude" / "commands", repo / ".claude" / "commands" / "config",
              repo / ".claude" / "rules"]
    seen = set()
    for r in roots:
        if not r.is_dir():
            continue
        for doc in sorted(list(r.glob("*.md")) + list(r.glob("*.yaml"))):
            if doc in seen:
                continue
            seen.add(doc)
            for n, line in enumerate(doc.read_text(encoding="utf-8").splitlines(), 1):
                for m in bad.finditer(line):
                    # roots span the plugin AND the repo, so relativise against
                    # whichever actually contains the file
                    try:
                        shown = doc.relative_to(PLUGIN).as_posix()
                    except ValueError:
                        shown = doc.relative_to(repo).as_posix()
                    problems.append(
                        f"{shown}:{n}: says {m.group(0)} — "
                        f"the command resolves as /config:{m.group(1)}")

    if problems:
        fail(f"documented command names resolve ({len(set(ids))} part(s))",
             problems[:15] + ([f"... and {len(problems) - 15} more"] if len(problems) > 15 else []))
    else:
        ok(f"documented command names resolve ({len(set(ids))} part(s))")


def t_agents_share_a_shape(spine):
    """Every PART agent carries the same top-level keys.

    THE GAP THIS CLOSES
    Nothing compared the agents to each other, and they drifted: the five AML
    agents had no `responsibilities` while all eight KYC ones did, and
    rules-agent had no `system_prompt` — its doctrine sat under
    `discovery.authoring_rules` instead. Neither breaks a run; both make the
    layer harder to read, which is the layer a new team has to trust most.

    validator-agent is exempt: it is cross-part, so it has no sfd_source,
    db_mappings or discovery of its own.
    """
    required = ("id", "name", "version", "role", "description", "responsibilities",
                "system_prompt", "sfd_source", "actions", "allowed_tools",
                "db_mappings", "discovery")
    part_agents = set()
    for key in ["parts"] + [k for k in spine if k.startswith("parts_")]:
        for prt in spine.get(key) or []:
            if prt.get("agent"):
                part_agents.add(Path(prt["agent"]).name)

    problems = []
    for name in sorted(part_agents):
        f = PLUGIN / "agents" / name
        if not f.exists():
            problems.append(f"{name}: referenced by a part but missing")
            continue
        doc = yaml.safe_load(f.read_text(encoding="utf-8")) or {}
        for k in required:
            if not doc.get(k):
                problems.append(f"{name}: no `{k}` — every part agent carries one")
        # a discovery block with no probes cannot support the 1b hard stop
        disc = doc.get("discovery") or {}
        if isinstance(disc, dict) and not disc.get("probes"):
            problems.append(f"{name}: discovery has no `probes`, so step 1b has "
                            f"nothing to run against the install")

    if problems:
        fail(f"part agents share a shape ({len(part_agents)} agents)", problems)
    else:
        ok(f"part agents share a shape ({len(part_agents)} agents)")


def t_slash_commands_exist(spine):
    """Every part has a slash-command pointer under .claude/commands/config/.

    THE GAP THIS CLOSES
    A part's command file lives in the PLUGIN, which is documentation. What makes
    it invocable is a thin pointer at `.claude/commands/config/<part-id>.md`.
    Those are two different places, and nothing connected them: four AML command
    files were written, reviewed, committed and shipped, and not one of them
    could be typed as a slash command. Every other check passed the whole time,
    because every other check only ever looked inside the plugin.

    The pointers are deliberately thin — they name the plugin file and stop. An
    earlier duplicate of the full instructions drifted out of step and taught a
    wrong database tenant for months, so a pointer that has grown its own
    procedure is also reported.
    """
    cmd_dir = PLUGIN.parents[1] / "commands" / "config"
    if not cmd_dir.is_dir():
        skip("slash commands exist", f"{cmd_dir} not found")
        return

    keys = ["parts"] + [k for k in spine if k.startswith("parts_")]
    problems = []
    checked = 0
    for key in keys:
        for prt in spine.get(key) or []:
            pid = prt.get("id")
            if not pid:
                continue
            checked += 1
            f = cmd_dir / f"{pid}.md"
            if not f.exists():
                problems.append(f"{pid}: no slash command at {f.relative_to(PLUGIN.parents[2])} "
                                f"— the part cannot be invoked")
                continue
            body = f.read_text(encoding="utf-8")
            target = pathlib.Path(prt.get("command") or "").name
            if target and target not in body:
                problems.append(f"{pid}: {f.name} does not point at {target}")
            # a pointer is ~1 KB; a grown one is a duplicate waiting to drift
            if len(body) > 4000:
                problems.append(f"{pid}: {f.name} is {len(body)} bytes — a pointer that has "
                                f"grown its own copy of the procedure will drift")

    if problems:
        fail(f"every part is invocable as a slash command ({checked} part(s))", problems)
    else:
        ok(f"every part is invocable as a slash command ({checked} part(s))")


def t_traps_register(spine):
    """Every cited trap exists, carries provenance, and names no client.

    A register nothing points at rots, and a part citing a trap id that does not
    exist reads as coverage while providing none — the same failure this file
    already had when its identifier list knew only one module's vocabulary.

    The client-leak check matters because these entries were INHERITED from
    another engagement's delivery. Reference material in this plugin never
    carries another client's identity; the mechanism and the evidence STRENGTH
    are what cross over.
    """
    reg = PLUGIN / "schemas" / "platform-traps.yaml"
    if not reg.exists():
        skip("traps register", "schemas/platform-traps.yaml not present")
        return
    doc = yaml.safe_load(reg.read_text(encoding="utf-8")) or {}
    traps = {t["id"]: t for t in (doc.get("aml") or [])}
    problems = []

    VALID_PROV = {"decompile-proven", "observed-elsewhere", "verified-here"}
    for tid, t in sorted(traps.items()):
        for field in ("rule", "why", "check", "provenance", "parts"):
            if not t.get(field):
                problems.append(f"{tid}: no {field}")
        prov = t.get("provenance")
        if prov and prov not in VALID_PROV:
            problems.append(f"{tid}: provenance {prov!r} is not one of {sorted(VALID_PROV)}")

    # inherited material must not carry the originating engagement's identity
    import re as _re
    # Word boundaries are load-bearing: without them these three-letter tokens
    # match inside ordinary words ("investig|abi|lity"), and a check that cries
    # wolf gets ignored — which is worse than not having it.
    leak = _re.compile(r"\b(ABI|SGI|SGO|CENTIF|FCFA)\b", _re.I)
    for n, line in enumerate(reg.read_text(encoding="utf-8").splitlines(), 1):
        if leak.search(line):
            problems.append(f"platform-traps.yaml:{n}: originating client/jurisdiction term survived")

    # A trap's `check` must be RUNNABLE HERE. The register was inherited from a
    # delivery that staged YAML and deployed over REST; its header says that
    # pipeline is deliberately NOT inherited, and yet ~16 checks still told the
    # consultant to grep thresholds.yaml / case-config.yaml / ENGINE-VALIDATION.md.
    # This plugin emits CSV and injects with scripts/inject-*.py, and
    # config/settings.yaml sets forbid_yaml_data_artifacts: true — so those checks
    # named files that can never exist. A check nobody can run is not a check.
    # Mentioning one to say "the originating pipeline used X, here it is Y" is fine,
    # which is why only an IMPERATIVE mention counts.
    FOREIGN = ("thresholds.yaml", "extraction.yaml", "balayage.yaml",
               "case-config.yaml", "ENGINE-VALIDATION")
    EXCUSED = ("was:", "originating pipeline", "does not produce")
    for tid, t_ in sorted(traps.items()):
        chk = str(t_.get("check") or "")
        low = chk.lower()
        if any(x in low for x in EXCUSED):
            continue
        for f in FOREIGN:
            if f in chk:
                problems.append(
                    f"{tid}: check names {f!r}, which this pipeline never produces — "
                    f"re-point it at the CSV / provenance artifact that carries the same "
                    f"fact, or mark it as the originating pipeline's")

    # every trap a part cites must exist
    cited = 0
    for key in ["parts"] + [k for k in spine if k.startswith("parts_")]:
        for prt in spine.get(key) or []:
            for tid in prt.get("traps") or []:
                cited += 1
                if tid not in traps:
                    problems.append(f"{prt['id']} cites {tid}, which is not in the register")

    if problems:
        fail(f"traps register is sound ({len(traps)} traps, {cited} citations)", problems)
    else:
        ok(f"traps register is sound ({len(traps)} traps, {cited} citations)")


def t_generated_skills(spine):
    """Every part with traps has a skill, it is in sync, and its command loads it.

    The skills are DERIVED from the traps register, not written beside it. A
    hand-edit or a register change without a rebuild puts two versions of the
    platform's behaviour in the repo — which is the failure this plugin already
    paid for once, when a duplicated command drifted and taught a wrong database
    tenant for months. So staleness is a FAILURE, not a warning.

    A skill nothing loads is also a failure: it is the state the plugin was in
    before this check existed, where `skills/config-generation.md` was referenced
    only by documentation and read by nothing.
    """
    import subprocess
    problems = []

    parts = []
    for key in ["parts"] + [k for k in spine if k.startswith("parts_")]:
        parts += [p for p in (spine.get(key) or []) if p.get("traps")]

    for p in parts:
        pid = p["id"]
        declared = p.get("skill")
        if not declared:
            problems.append(f"{pid} has traps but declares no skill:")
            continue
        f = PLUGIN / declared
        if not f.exists():
            problems.append(f"{pid}: {declared} does not exist")
            continue
        body = f.read_text(encoding="utf-8")
        # it must cite exactly the traps the spine binds to this part
        # Traps are h4 inside the generated region; the authored doctrine above
        # owns h2/h3. If the generator's heading level moves, this must move with
        # it — a mismatch silently reports "cites 0 traps", which is what it did.
        cited = set(re.findall(r"^#### (AML-\d+) ", body, re.M))
        bound = set(p["traps"])
        if cited != bound:
            miss, extra = sorted(bound - cited), sorted(cited - bound)
            problems.append(f"{pid}: skill cites {len(cited)} trap(s), spine binds {len(bound)}"
                            + (f"; missing {miss}" if miss else "")
                            + (f"; extra {extra}" if extra else ""))
        # and something must LOAD it
        cmd = PLUGIN / (p.get("command") or "")
        if cmd.exists() and declared.split("/")[-1] not in cmd.read_text(encoding="utf-8"):
            problems.append(f"{pid}: {cmd.name} never loads {declared} — a skill nothing "
                            f"reads is documentation, not behaviour")

    # An agent may DEFER a fact to a trap rather than restate it. That pointer
    # must resolve inside the skill its own command loads, or the reader is sent
    # somewhere they were never given.
    for p in parts:
        pid = p["id"]
        agent = PLUGIN / (p.get("agent") or "")
        if not agent.exists():
            continue
        cited = set(re.findall(r"AML-\d+", agent.read_text(encoding="utf-8")))
        bound = set(p.get("traps") or [])
        dangling = sorted(cited - bound)
        if dangling:
            problems.append(f"{pid}: agent cites {dangling}, not bound to this part — "
                            f"the pointer resolves to no trap in {p.get('skill')}")

    # staleness, via the generator's own --check
    gen = PLUGIN / "scripts" / "build-skills.py"
    if gen.exists():
        r = subprocess.run([sys.executable, str(gen), "--check"],
                           capture_output=True, text=True, cwd=str(PLUGIN))
        if r.returncode != 0:
            problems.append("generated skills are stale — run scripts/build-skills.py: "
                            + " ".join(r.stdout.split())[:160])

    if problems:
        fail(f"generated skills are wired and in sync ({len(parts)} part(s))", problems)
    else:
        ok(f"generated skills are wired and in sync ({len(parts)} part(s))")


def main():
    ap = argparse.ArgumentParser(description="Regression check for the reis-config plugin.")
    ap.add_argument("--sfd", metavar="XLSX",
                    help="also run the reader/emitter smoke test against this SFD")
    args = ap.parse_args()

    spine = load_spine()
    print(f"checking {PLUGIN}")
    print()

    t_yaml_parses()
    t_python_compiles()
    t_spine(spine)
    t_wired_files_exist(spine)
    t_manifest_matches_spine(spine)
    t_reader_parts_match_spine(spine)
    t_gap_lists_mirror(spine)
    t_agent_sfd_source_matches_spine(spine)
    t_mapping_covers_parts(spine)
    t_no_client_names()
    t_no_client_identifiers()
    t_no_yaml_data_artifacts(spine)
    t_readme_lists_every_command(spine)
    t_order_chains_are_complete(spine)
    t_lifecycle_has_discovery()
    t_headers_are_wellformed(spine)
    t_module_parts(spine)
    t_agents_share_a_shape(spine)
    t_documented_command_names_resolve(spine)
    t_slash_commands_exist(spine)
    t_traps_register(spine)
    t_generated_skills(spine)
    if args.sfd:
        t_sfd_smoke(spine, args.sfd)
    else:
        skip("SFD smoke: reader and emitters match the spine",
             "no --sfd given (optional; needs a real SFD)")

    for what in PASSES:
        print(f"  PASS  {what}")
    for what, why in SKIPS:
        print(f"  skip  {what} — {why}")
    for what, detail in FAILURES:
        print(f"  FAIL  {what}")
        for d in detail[:12]:
            print(f"          {d}")
        if len(detail) > 12:
            print(f"          ... and {len(detail) - 12} more")
    print()
    print(f"  {len(PASSES)} passed, {len(FAILURES)} FAILED, {len(SKIPS)} skipped")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
