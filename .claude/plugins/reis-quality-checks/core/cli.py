"""qcheck — REIS quality-toolkit command-line interface.

Subcommands:
  qcheck list                              List tools by phase.
  qcheck init                              Wizard: scaffold quality-checks/ in your project.
  qcheck run      --tool <id> [args]       Execute a tool. Prompts for missing required inputs.
  qcheck report   [--tool <id>]            Render the latest run JSON as HTML.
  qcheck diagnose                          Probe the project's database connection.
  qcheck coverage [--modules CSV]          Show DPS-CQ catalogue automation coverage.
  qcheck doctor                            Detect + fix common installation issues (PATH, etc.).

All commands except `list`, `init`, and `doctor` discover the consumer's
`quality-checks/` folder by walking up from CWD. When the umbrella holds
multiple sub-projects, pick one with `--project <name>` (or `-p`). Override
discovery entirely with `--config-dir <path>` or `QCHECK_CONFIG_DIR`.
"""
from __future__ import annotations

import argparse
import getpass
import re
import shutil
import sys
from pathlib import Path
from typing import Any

import yaml

from . import db_connector, doctor, extractor, loader, reporter, runner
from .extractors import known_profiles


# Force UTF-8 on stdout / stderr so manifest descriptions and tool output
# containing non-ASCII characters (em-dashes, accented letters, arrows, …)
# print correctly on Windows terminals whose default encoding is cp1252.
# `reconfigure` is available on Python 3.7+ and is a no-op on non-text streams.
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
    except (AttributeError, ValueError):
        pass


_NAME_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]*$")


_INIT_EXPECTED_YAML = """\
# expected-values.yaml — expected values per check, populated from the client's specs.
# Schema: each top-level key is a tool id; under it, check-id -> expected value.
#
# Example (replace with your project's real values):
#
# checks_by_tool:
#   aml-spec-checker:
#     C1: present                # mandatory sheets present
#     CQ3: ACTIVE                # workflow approval status
#   stock-check:
#     S-104: 0                   # 0 customers missing in eai_outbound_id

checks_by_tool: {}
"""


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="qcheck",
        description=(
            "REIS quality-toolkit CLI — runs delivery-quality checks against your project.\n"
            "Discovers your config in the nearest `quality-checks/` folder above CWD."
        ),
        epilog=(
            "Typical workflow:\n"
            "  qcheck doctor                              one-time, Windows: fix PATH if `qcheck` not found\n"
            "  cd <your-project-root>\n"
            "  qcheck init                                scaffold quality-checks/ in this folder\n"
            "  qcheck list                                see the 12 tools\n"
            "  qcheck run --tool aml-spec-checker   run one tool (prompts for missing inputs)\n"
            "  qcheck run --all                           run every tool with auto-discoverable inputs\n"
            "  qcheck run --all --modules KYC,AML         same, filtered to one or more modules\n"
            "  qcheck report --tool aml-spec-checker  render the latest run as HTML\n"
            "  qcheck coverage                            DPS-CQ catalogue automation coverage\n"
            "\n"
            "Discovery: walks up from CWD looking for `quality-checks/`. Override with\n"
            "--config-dir <path> or set the QCHECK_CONFIG_DIR environment variable.\n"
            "\n"
            "Per-tool flags: `qcheck run --tool <id> --<key> <value>` passes through to the\n"
            "tool. For required inputs you don't pass on the CLI, the engine reads the tool's\n"
            "manifest.yaml and prompts interactively (single-tool mode only — `--all` skips\n"
            "tools whose required inputs aren't auto-discoverable from inputs/<tool-id>/)."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    sub = parser.add_subparsers(dest="cmd", metavar="<command>")

    sub.add_parser("list", help="List available tools grouped by phase.")
    p_help = sub.add_parser(
        "help",
        help="Show the catalogue + usage tips, or rich per-tool help with --tool <id>.",
    )
    p_help.add_argument(
        "--tool",
        required=False,
        help="Print a structured summary (inputs / outputs / coverage / examples) for one tool.",
    )
    p_init = sub.add_parser("init", help="Wizard: scaffold a project under reis-quality-toolkit/.")
    p_init.add_argument(
        "project_name", nargs="?",
        help="Client/project identifier (kebab-case). If omitted, the wizard prompts for it. "
             "The wizard scaffolds <project_root>/reis-quality-toolkit/quality-checks/<project_name>/ "
             "and the sibling <project_root>/reis-quality-toolkit/inputs/<project_name>/.",
    )
    sub.add_parser("doctor", help="Detect + fix common installation issues (PATH, etc.).")

    # `run` accepts arbitrary tool-specific extra args (--sfd, --db-url, …).
    p_run = sub.add_parser(
        "run",
        help="Run one tool (--tool) or every tool with discoverable inputs (--all).",
        add_help=False,  # let -h/--help fall through to the tool
    )
    run_target = p_run.add_mutually_exclusive_group(required=True)
    run_target.add_argument("--tool", help="Run a single tool by id (see `qcheck list`).")
    run_target.add_argument("--all", action="store_true",
                            help="Run every tool whose required inputs are auto-discoverable in inputs/<tool-id>/.")
    p_run.add_argument("--modules", required=False,
                       help="(With --all) comma-separated module filter, e.g. KYC,AML.")
    p_run.add_argument("--config-dir", required=False,
                       help="Override quality-checks/ discovery.")
    p_run.add_argument("--project", "-p", required=False,
                       help="Sub-project under quality-checks/ to target. Required when "
                            "more than one sub-project exists in the umbrella.")
    p_run.add_argument("--re-extract", action="store_true",
                       help="Force re-extraction of any xlsx inputs declared with extract: in the tool's manifest "
                            "(ignores the sha256 freshness cache).")

    p_report = sub.add_parser("report", help="Render the latest run JSON as HTML.")
    p_report.add_argument("--tool", required=False,
                          help="Render the latest run for this specific tool.")
    p_report.add_argument("--config-dir", required=False)
    p_report.add_argument("--project", "-p", required=False,
                          help="Sub-project under quality-checks/ to target.")

    p_diag = sub.add_parser("diagnose", help="Probe the project's database connection.")
    p_diag.add_argument("--config-dir", required=False)
    p_diag.add_argument("--project", "-p", required=False,
                        help="Sub-project under quality-checks/ to target.")

    p_cov = sub.add_parser(
        "coverage",
        help="Show automation coverage of the DPS-CQ catalogue.",
    )
    p_cov.add_argument("--modules", required=False,
                       help="Comma-separated modules (e.g. KYC,AML). Defaults to project's modules.")
    p_cov.add_argument("--config-dir", required=False)
    p_cov.add_argument("--project", "-p", required=False,
                       help="Sub-project under quality-checks/ to target.")

    p_ext = sub.add_parser(
        "extract",
        help="Extract an xlsx (SFD / config template) to YAML for inspection.",
        description=(
            "Run an extractor profile against a workbook and write a normalized YAML.\n"
            f"Registered profiles: {', '.join(known_profiles())}"
        ),
    )
    p_ext.add_argument("--profile", required=True, choices=known_profiles(),
                       help="Extractor profile (the workbook's logical shape).")
    p_ext.add_argument("--in", dest="in_path", required=True,
                       help="Source xlsx path.")
    p_ext.add_argument("--out", dest="out_path", required=False,
                       help="Output yaml path. Default: <config_dir>/extracted/<profile>/<stem>.yaml.")
    p_ext.add_argument("--template", required=False,
                       help="Optional template xlsx (used by some profiles for schema lookup).")
    p_ext.add_argument("--re-extract", action="store_true",
                       help="Ignore the sha256 freshness cache and re-parse.")
    p_ext.add_argument("--config-dir", required=False,
                       help="Override quality-checks/ discovery for the default --out location.")
    p_ext.add_argument("--project", "-p", required=False,
                       help="Sub-project under quality-checks/ to target.")

    # Special-case `run`: parse known args, forward the rest as tool-specific.
    raw = sys.argv[1:] if argv is None else argv
    if raw and raw[0] == "run":
        ns, rest = p_run.parse_known_args(raw[1:])
        if ns.all:
            if rest:
                print(f"warning: ignoring tool-specific args with --all: {' '.join(rest)}",
                      file=sys.stderr)
            return _cmd_run_all(ns.config_dir, ns.modules, ns.project)
        if ns.modules:
            print("warning: --modules has no effect without --all", file=sys.stderr)
        if ns.re_extract:
            rest = rest + ["--re-extract"]
        return _cmd_run(ns.tool, rest, ns.config_dir, ns.project)

    args = parser.parse_args(argv)

    if args.cmd == "list":
        return _cmd_list()
    if args.cmd == "help":
        return _cmd_help(args.tool)
    if args.cmd == "init":
        return _cmd_init_interactive(args.project_name)
    if args.cmd == "doctor":
        return doctor.run()
    if args.cmd == "report":
        return _cmd_report(args.tool, args.config_dir, args.project)
    if args.cmd == "diagnose":
        return _cmd_diagnose(args.config_dir, args.project)
    if args.cmd == "coverage":
        return _cmd_coverage(args.modules, args.config_dir, args.project)
    if args.cmd == "extract":
        return _cmd_extract(
            profile=args.profile,
            in_path=args.in_path,
            out_path=args.out_path,
            template=args.template,
            re_extract=args.re_extract,
            config_dir=args.config_dir,
            project=args.project,
        )

    parser.print_help()
    return 2


# ── subcommands ────────────────────────────────────────────────────────────

def _cmd_list() -> int:
    root = loader.package_root()
    tools_dir = root / "tools"
    by_phase: dict[str, list[dict]] = {}
    for tool_dir in sorted(tools_dir.iterdir()):
        if not tool_dir.is_dir() or tool_dir.name.startswith("_"):
            continue
        manifest_path = tool_dir / "manifest.yaml"
        if not manifest_path.exists():
            continue
        try:
            m = yaml.safe_load(manifest_path.read_text(encoding="utf-8")) or {}
        except yaml.YAMLError as e:
            print(f"  WARN: bad manifest {manifest_path}: {e}", file=sys.stderr)
            continue
        m["_id"] = m.get("id") or tool_dir.name
        phase = m.get("phase", "?")
        by_phase.setdefault(phase, []).append(m)

    phase_order = ["INST", "DEF", "BUILD", "VAL", "FORM", "PREGL", "GL", "POST"]
    print()
    print("  REIS Quality Toolkit")
    print("  ====================\n")
    seen = set()
    for phase in phase_order + sorted(p for p in by_phase if p not in phase_order):
        if phase not in by_phase or phase in seen:
            continue
        seen.add(phase)
        print(f"  Phase {phase}")
        for m in by_phase[phase]:
            modules = ",".join(m.get("modules", []) or [])
            print(f"    {m.get('_id', '?'):38s}  [{modules}]  {m.get('description', '')}")
        print()
    return 0


# ── help command ──────────────────────────────────────────────────────────

def _cmd_help(tool_id: str | None) -> int:
    """Print the catalogue + usage tips (no arg), or rich per-tool help (with --tool)."""
    if tool_id is None:
        _cmd_list()
        print("  Usage")
        print("  -----")
        print("    qcheck help --tool <id>      Detailed help for one tool")
        print("    qcheck init <client>         Scaffold a project under quality-checks/")
        print("    qcheck run --tool <id>       Run one tool (prompts for missing required inputs)")
        print("    qcheck run --all             Run every tool with auto-discoverable inputs")
        print("    qcheck report --tool <id>    Render the latest run as HTML")
        print("    qcheck coverage              Automation coverage of the DPS-CQ catalogue")
        print("    qcheck diagnose              Probe the project's DB connection")
        print("    qcheck doctor                Fix common installation issues (PATH, etc.)")
        print("    qcheck extract --profile <p> --in <xlsx>")
        print("                                 Extract an xlsx to YAML for inspection")
        print()
        print("    All commands except `list` / `init` / `doctor` / `help` accept")
        print("    `--project <client>` (`-p`) to pick a sub-project under quality-checks/.")
        print()
        return 0

    # Per-tool rich help.
    root = loader.package_root()
    manifest_path = root / "tools" / tool_id / "manifest.yaml"
    if not manifest_path.exists():
        print(f"error: tool {tool_id!r} not found. "
              f"Run `qcheck list` to see available tools.", file=sys.stderr)
        return 2
    try:
        m = yaml.safe_load(manifest_path.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as e:
        print(f"error: malformed manifest for {tool_id}: {e}", file=sys.stderr)
        return 2
    _render_tool_help(tool_id, m)
    return 0


def _render_tool_help(tool_id: str, m: dict) -> None:
    """Render a structured per-tool summary derived from the manifest."""
    import textwrap

    name        = m.get("name") or tool_id
    version     = m.get("version", "?")
    phase       = m.get("phase", "?")
    modules     = ", ".join(m.get("modules") or [])
    description = (m.get("description") or "").strip()
    inputs      = m.get("inputs") or {}
    out_kinds   = m.get("output_kinds") or []
    covers      = m.get("covers") or []

    print()
    print(f"  {name}")
    print(f"  {'=' * max(len(name), 4)}")
    print(f"    id      : {tool_id}")
    print(f"    version : {version}")
    print(f"    phase   : {phase}    modules: {modules or '—'}")
    print()

    if description:
        print("  Description")
        print("  -----------")
        # Manifest descriptions are folded YAML — collapse internal newlines into
        # spaces, then word-wrap to 78 cols.
        flat = " ".join(line.strip() for line in description.splitlines() if line.strip())
        for line in textwrap.wrap(flat, width=78, initial_indent="    ",
                                  subsequent_indent="    "):
            print(line)
        print()

    if inputs:
        print("  Inputs")
        print("  ------")
        for key, spec in inputs.items():
            if not isinstance(spec, dict):
                continue
            tp = spec.get("type", "string")
            if spec.get("required"):
                req = "required"
            elif "required_if" in spec:
                cond = spec["required_if"]
                if isinstance(cond, dict) and cond:
                    cond_str = ", ".join(f"{k}={v}" for k, v in cond.items())
                    req = f"required if {cond_str}"
                else:
                    req = "conditional"
            else:
                req = "optional"
            default = spec.get("default")
            mi = spec.get("module_input")

            head = f"    --{key:25s}  {tp:8s}  {req}"
            if default is not None:
                head += f"  (default: {default})"
            print(head)
            extras = []
            if spec.get("extensions"):
                extras.append("extensions: " + ", ".join(spec["extensions"]))
            if spec.get("choices"):
                extras.append("choices: " + ", ".join(map(str, spec["choices"])))
            if mi:
                extras.append(f"auto-fills from project.yaml:inputs.{mi}")
            for extra in extras:
                print(f"        {extra}")
            desc = (spec.get("description") or "").strip()
            if desc:
                flat_desc = " ".join(d.strip() for d in desc.splitlines() if d.strip())
                for line in textwrap.wrap(flat_desc, width=72,
                                          initial_indent="        ",
                                          subsequent_indent="        "):
                    print(line)
        print()

    if out_kinds:
        print("  Outputs")
        print("  -------")
        for ok in out_kinds:
            print(f"    {ok}")
        print()

    if covers:
        print("  DPS-CQ checklists covered")
        print("  -------------------------")
        for c in covers:
            print(f"    {c}")
        print()

    # Build a minimal usage example from the required inputs.
    required_inputs = [
        k for k, v in inputs.items()
        if isinstance(v, dict) and (v.get("required") or "required_if" in v)
    ]
    print("  Examples")
    print("  --------")
    if required_inputs:
        args_str = " ".join(f"--{k} <{k.replace('-', '_')}>" for k in required_inputs[:4])
        print(f"    qcheck run --tool {tool_id} -p <client> \\")
        print(f"      {args_str}")
    else:
        print(f"    qcheck run --tool {tool_id} -p <client>")
    print(f"    qcheck report --tool {tool_id} -p <client>     # render the latest run as HTML")
    print()

    # Pointers to per-tool docs.
    tool_dir = loader.package_root() / "tools" / tool_id
    readme = tool_dir / "README.md"
    claude = tool_dir / "CLAUDE.md"
    checks = tool_dir / "checks.yaml"
    if readme.exists() or claude.exists() or checks.exists():
        print("  See also")
        print("  --------")
        if readme.exists():
            print(f"    {readme.relative_to(loader.package_root())}    — full documentation")
        if checks.exists():
            print(f"    {checks.relative_to(loader.package_root())}    — per-check criticality & expected defaults")
        if claude.exists():
            print(f"    {claude.relative_to(loader.package_root())}    — diagnostics guide (Claude Code)")
        print()


# ── interactive init wizard ────────────────────────────────────────────────

def _ask(prompt: str, default: str | None = None, required: bool = False) -> str:
    suffix = f" [{default}]" if default is not None and default != "" else ""
    while True:
        v = input(f"  {prompt}{suffix}: ").strip()
        if v:
            return v
        if default is not None:
            return default
        if not required:
            return ""
        print("    Required.")


def _ask_int(prompt: str, default: int) -> int:
    while True:
        s = _ask(prompt, default=str(default))
        try:
            return int(s)
        except ValueError:
            print(f"    Expected an integer; got '{s}'.")


def _ask_yn(prompt: str, default: bool = True) -> bool:
    suffix = "[Y/n]" if default else "[y/N]"
    while True:
        v = input(f"  {prompt} {suffix}: ").strip().lower()
        if not v:
            return default
        if v in ("y", "yes", "o", "oui"):
            return True
        if v in ("n", "no", "non"):
            return False
        print("    Please answer y or n.")


def _ask_password(prompt: str) -> str:
    """Prompt without echo when running on a TTY; fall back to input() otherwise."""
    try:
        return getpass.getpass(f"  {prompt}: ")
    except (EOFError, OSError):
        return input(f"  {prompt}: ")


def _test_db_connection(host: str, port: int, dbname: str, user: str, password: str) -> tuple[bool, str]:
    try:
        import psycopg2  # type: ignore[import-not-found]
    except ImportError:
        return False, "psycopg2 not installed"
    try:
        conn = psycopg2.connect(
            host=host, port=port, dbname=dbname, user=user, password=password,
            connect_timeout=5,
        )
        with conn.cursor() as cur:
            cur.execute("SELECT version()")
            version = cur.fetchone()[0]
        conn.close()
        return True, version
    except Exception as e:
        return False, f"{type(e).__name__}: {e}"


def _cmd_init_interactive(name_cli: str | None = None) -> int:
    """Wizard: prompts for project root + metadata, scaffolds quality-checks/<name>/.

    If `name_cli` is provided (positional `qcheck init <name>`), the wizard
    skips the name prompt and uses it directly (after validation).
    """
    print()
    print("  REIS Quality Toolkit — project setup")
    print("  " + "─" * 38)
    print()
    print("  This wizard creates a project under `quality-checks/<name>/` in")
    print("  your project root, plus a sibling `inputs/<name>/` folder for the")
    print("  shared KYC SFD + AML SFD + CSV exports. Press Ctrl-C to abort.")
    print()

    try:
        # 1. Project root
        cwd = Path.cwd()
        project_root_str = _ask(
            "Path to your project root (where quality-checks/ will be created)",
            default=str(cwd),
        )
        project_root = Path(project_root_str).expanduser().resolve()
        if not project_root.exists():
            if _ask_yn(f"  {project_root} does not exist — create it?", default=True):
                project_root.mkdir(parents=True, exist_ok=True)
            else:
                print("  Aborted.")
                return 2
        if not project_root.is_dir():
            print(f"  ✗ Not a directory: {project_root}", file=sys.stderr)
            return 2

        # Wrap quality-checks/ AND inputs/ under a single `reis-quality-toolkit/`
        # folder so the consultant's project root doesn't get polluted with two
        # top-level toolkit folders. If the user CDs into an existing
        # `reis-quality-toolkit/` already, we reuse it to avoid double-wrapping.
        # The walk-up resolver in loader.find_config_dir knows about both
        # layouts, so `qcheck run` from the project root (one level above the
        # wrapper) still finds the project.
        toolkit_root = project_root if project_root.name == loader.TOOLKIT_WRAPPER_NAME \
                       else project_root / loader.TOOLKIT_WRAPPER_NAME
        umbrella = toolkit_root / loader.CONFIG_DIR_NAME

        # 2. Project name (CLI arg wins; otherwise prompt with validation)
        print()
        if name_cli is not None:
            if not _NAME_PATTERN.match(name_cli):
                print(f"  ✗ Invalid project name {name_cli!r}: "
                      f"use letters, digits, dashes, underscores only.", file=sys.stderr)
                return 2
            name = name_cli
            print(f"Project name: {name}")
        else:
            while True:
                name = _ask("Project name (client identifier, no spaces)", required=True)
                if _NAME_PATTERN.match(name):
                    break
                print("    Use letters, digits, dashes, underscores only.")

        config_dir = umbrella / name
        if (config_dir / "project.yaml").exists():
            print()
            print(f"  ⚠  Project '{name}' already exists at {config_dir}")
            if not _ask_yn("    Overwrite project.yaml / expected-values.yaml / .env?", default=False):
                print("  Aborted.")
                return 2

        # 3. Project documentation path
        print()
        project_path = _ask(
            "Path to client documentation root (relative to quality-checks/, or absolute)",
            default="./docs/",
        )

        # 4. Modules in scope
        print()
        print("  Modules in scope for this delivery:")
        all_modules = [("KYC", True), ("AML", True), ("TFS", False)]
        modules: list[str] = []
        for mod, default_on in all_modules:
            if _ask_yn(f"    Enable {mod}?", default=default_on):
                modules.append(mod)
        if not modules:
            print("    ⚠  No module enabled — using all 3 (KYC, AML, TFS) as fallback.")
            modules = ["KYC", "AML", "TFS"]

        # 5. Database
        print()
        use_db = _ask_yn(
            "Use a PostgreSQL database? (almost every checker needs one — only "
            "Excel-only tools like aml-spec-checker / kyc-sfd-xlsx-checker do not)",
            default=True,
        )

        db_block: dict | None = None
        password = ""
        if use_db:
            print()
            host = _ask("  DB host", default="localhost")
            port = _ask_int("  DB port", default=5432)
            dbname = _ask("  DB name", default="reis_db", required=True)
            user = _ask("  DB user", default="readonly_user", required=True)
            password = _ask_password("  DB password (saved to .env, never to project.yaml)")
            schema = _ask(
                "  DB schema (Postgres search_path; tool runs inherit this as --db-schema)",
                default="public",
            )
            db_block = {"host": host, "port": port, "name": dbname,
                        "user": user, "schema": schema}

            if password and _ask_yn("  Test connection now?", default=True):
                ok, msg = _test_db_connection(host, port, dbname, user, password)
                if ok:
                    print(f"     ✓ Connected — {msg[:80]}")
                else:
                    print(f"     ✗ {msg}")
                    if not _ask_yn("  Continue anyway?", default=True):
                        print("  Aborted.")
                        return 2

        # 6. LLM
        print()
        use_llm = _ask_yn(
            "Enable Anthropic LLM for tools that opt in (today: check-reports)?",
            default=False,
        )
        api_key = ""
        if use_llm:
            api_key = _ask_password("  ANTHROPIC_API_KEY (saved to .env)")
            if not api_key:
                print("    No key provided — LLM mode will fall back to heuristics.")

        # 7. Scaffold directories
        # Inputs no longer live under quality-checks/<client>/ — they're in
        # the sibling `inputs/<client>/` root (created below). The engine
        # still falls back to <config_dir>/inputs/<tool>/ at *read* time
        # for projects on the legacy layout, but `qcheck init` doesn't
        # create those placeholders anymore.
        umbrella.mkdir(parents=True, exist_ok=True)
        config_dir.mkdir(parents=True, exist_ok=True)
        (config_dir / "outputs").mkdir(exist_ok=True)
        (config_dir / "extracted").mkdir(exist_ok=True)
        (config_dir / "docs").mkdir(exist_ok=True)

        # NEW (per-client shared) inputs root — sibling of `quality-checks/`.
        # Honours INPUTS_DIR env var; falls back to `<umbrella>/../inputs/`.
        project_inputs_dir = loader.resolve_inputs_dir(config_dir)
        project_inputs_dir.mkdir(parents=True, exist_ok=True)
        (project_inputs_dir / "csv-exports").mkdir(exist_ok=True)

        # .gitignore lives at the umbrella so patterns match every sub-project.
        # Written only once; existing files (including ones from the old flat
        # layout) are left alone.
        gitignore = umbrella / ".gitignore"
        if not gitignore.exists():
            gitignore.write_text(
                "# qcheck-generated. Edit if you know what you're doing.\n"
                "**/.env\n"
                "**/outputs/\n"
                "**/extracted/\n",
                encoding="utf-8",
            )

        # Per-tool outputs/<id>/ scaffolding so the engine doesn't have to
        # mkdir on every run. Inputs are NOT scaffolded — they live in
        # <inputs-root>/<client>/ now (see project_inputs_dir above).
        try:
            from . import catalogue
            for tc in catalogue.discover_tools():
                (config_dir / "outputs" / tc.tool_id).mkdir(exist_ok=True)
        except Exception as e:
            print(f"    ⚠  Could not scaffold per-tool subdirs: {e}")

        # 8. Write yaml + .env. The `inputs:` block tells the engine which
        # files to share across tools. Discovered slots get an absolute path
        # (pointing at the user's deliverable folder); undiscovered slots
        # fall back to the conventional filename inside `project_inputs_dir`.
        _inputs_defaults = {
            "kyc_sfd": "kyc-sfd.xlsx",     # shared by every KYC tool
            "aml_sfd": "aml-sfd.xlsx",     # shared by every AML tool
            "csv_dir": "csv-exports/",     # shared by the 3 CSV-mode tools
        }
        project_yaml: dict = {
            "project": name,
            "modules": modules,
            "project_path": project_path,
            "llm": use_llm,
            "inputs": dict(_inputs_defaults),
        }
        if db_block:
            project_yaml["db"] = db_block

        (config_dir / "project.yaml").write_text(
            "# project.yaml — generated by `qcheck init`. Edit freely.\n"
            "# Secrets (DB password, ANTHROPIC_API_KEY) live in .env, never here.\n"
            "# `inputs:` paths are relative to the per-client inputs folder\n"
            f"# (here: {project_inputs_dir}). Drop your real SFDs/CSVs there.\n\n"
            + yaml.safe_dump(project_yaml, sort_keys=False, allow_unicode=True),
            encoding="utf-8",
        )
        (config_dir / "expected-values.yaml").write_text(_INIT_EXPECTED_YAML, encoding="utf-8")

        env_lines = []
        if password:
            env_lines.append(f"DATABASE_PASSWORD={password}")
        if api_key:
            env_lines.append(f"ANTHROPIC_API_KEY={api_key}")
        if env_lines:
            (config_dir / ".env").write_text(
                "# Project-scoped secrets, gitignored. Auto-loaded by core.loader.\n"
                + "\n".join(env_lines)
                + "\n",
                encoding="utf-8",
            )

        # 9. Summary
        print()
        print(f"  ✓ Created {config_dir}")
        print("  ✓   project.yaml")
        print("  ✓   expected-values.yaml")
        if env_lines:
            print("  ✓   .env (secrets, gitignored)")
        print("  ✓   outputs/<tool_id>/  extracted/<profile>/  docs/")
        print("  ✓   .gitignore  (.env / outputs/ / extracted/ ignored)")
        print()
        print(f"  ✓ Created {project_inputs_dir}")
        print( "  ✓   csv-exports/")
        print()
        print( "  📂 Drop your shared SFDs there:")
        print(f"       {project_inputs_dir / 'kyc-sfd.xlsx'}")
        print(f"       {project_inputs_dir / 'aml-sfd.xlsx'}")
        print( "     Tool runs will pick them up automatically (manifest module_input).")
        print()
        cmd = "qcheck" if shutil.which("qcheck") else f"{sys.executable} -m core"
        print("  Next:")
        print(f"    {cmd} list")
        print(f"    {cmd} run --tool <tool-id>")
        print(f"    {cmd} report")
        if use_db:
            print(f"    {cmd} diagnose     # to verify DB connectivity")
        print()
        return 0

    except KeyboardInterrupt:
        print()
        print("  Aborted.")
        return 130


# ── run ────────────────────────────────────────────────────────────────────

def _cmd_run(tool_id: str, tool_argv: list[str], config_dir: str | None,
             project: str | None = None) -> int:
    try:
        cdir = loader.find_config_dir(
            explicit=Path(config_dir) if config_dir else None,
            project=project,
        )
    except FileNotFoundError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2

    args_dict = _parse_pass_through(tool_argv)
    args_dict = _prompt_for_missing_inputs(tool_id, args_dict, cdir)

    ctx = loader.load_project(cdir, args=args_dict)
    ctx = _apply_db_overrides(ctx, args_dict)
    result = runner.run(tool_id, ctx)
    print()
    print(f"  {tool_id}")

    catalogue = _summarize_against_catalogue(tool_id, result.verdict)
    if catalogue is None:
        # No checks.yaml — fall back to emitted-row summary.
        print(f"  Score:  {result.score}")
        for status, n in result.counts.items():
            if n:
                print(f"  {status:6s}: {n}")
    else:
        rows, ok, ko, na, unknown = catalogue
        denom = len(rows) - na
        suffix = ""
        if na:
            suffix += f"  (NA={na})"
        if unknown:
            suffix += f"  (?={unknown})"
        print(f"  Score:  {ok}/{denom} (catalogue: {len(rows)} declared){suffix}")
        print()
        flags = {"OK": "✓", "KO": "✘", "NA": "-", "ERROR": "!", "?": "?"}
        id_width = max((len(cid) for cid, _, _ in rows), default=4)
        for cid, status, detail in rows:
            flag = flags.get(status, "?")
            line = f"    {flag} {cid:{id_width}s}  {status}"
            if detail:
                line += f"  — {detail}"
            print(line)

    print()
    # R16 — point the consultant at the deliverables (the Excel to annotate).
    # The JSON verdict is written silently on every run (dashboard +
    # `qcheck report` depend on it) and its path is shown ONLY when the run
    # has a problem (KO or ERROR) — it carries the origin of the failure
    # (ecart, stack trace). On a clean run, only the xlsx is shown.
    failed = result.counts.get("KO", 0) > 0 or result.counts.get("ERROR", 0) > 0
    for p in result.artifacts:
        print(f"  Rapport: {p}")
    if failed or not result.artifacts:
        print(f"  Verdict JSON: {result.json_path}")
    print()
    cmd = "qcheck" if shutil.which("qcheck") else f"{sys.executable} -m core"
    print(f"Next: {cmd} report --tool {tool_id}")
    return 0 if result.counts.get("KO", 0) == 0 and result.counts.get("ERROR", 0) == 0 else 1


def _summarize_against_catalogue(tool_id: str, verdict: dict):
    """Reconcile the verdict's emitted check rows against the declared catalogue
    in `tools/<tool_id>/checks.yaml`. Display-only; the JSON verdict is unchanged.

    Returns (rows, ok, ko, na, unknown) where rows is a list of
    (declared_id, final_status, detail_str), or None if the tool has no
    `checks.yaml`.

    Reconciliation rules:
      - exact match on `id` → direct mapping
      - emitted id `"<head>:<tail>"` → matches declared `<head>` first, then `<tail>`
        (covers per-anomaly `C5c:legal_form` AND per-item `report-stem:MATCH`)
      - VERDICT / INPUT rows are excluded (global signals, not per-check)
      - A declared id with no matching emitted row is inferred `OK` unless the
        run contains a global ERROR (then `?`). This is a display assumption —
        partial-mode runs may surface as `OK` for checks the tool actually skipped.
    """
    cy_path = loader.package_root() / "tools" / tool_id / "checks.yaml"
    if not cy_path.exists():
        return None
    try:
        cy = yaml.safe_load(cy_path.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError:
        return None

    declared: list[str] = []
    for c in cy.get("checks") or []:
        if isinstance(c, dict) and c.get("id") is not None:
            declared.append(str(c["id"]))
    if not declared:
        return None

    buckets: dict[str, list[dict]] = {d: [] for d in declared}
    has_global_error = False
    for c in verdict.get("checks") or []:
        cid = str(c.get("id", ""))
        status = c.get("status", "")
        if cid in ("VERDICT", "INPUT"):
            continue
        if cid in buckets:
            buckets[cid].append(c)
            continue
        if ":" in cid:
            head, _, tail = cid.partition(":")
            if head in buckets:
                buckets[head].append(c)
                continue
            if tail in buckets:
                buckets[tail].append(c)
                continue
        if status == "ERROR":
            has_global_error = True

    rows: list[tuple[str, str, str]] = []
    ok = ko = na = unknown = 0
    for d in declared:
        bucket = buckets[d]
        if not bucket:
            if has_global_error:
                rows.append((d, "?", "tool error — status unknown"))
                unknown += 1
            else:
                rows.append((d, "OK", ""))
                ok += 1
            continue
        if any(b.get("status") == "ERROR" for b in bucket):
            detail = next((str(b.get("actual", "")) for b in bucket if b.get("status") == "ERROR"), "")
            rows.append((d, "ERROR", detail))
            unknown += 1
        elif any(b.get("status") == "KO" for b in bucket):
            kos = [b for b in bucket if b.get("status") == "KO"]
            if len(kos) == 1:
                detail = str(kos[0].get("actual", ""))
            else:
                detail = f"{len(kos)} findings"
            rows.append((d, "KO", detail))
            ko += 1
        elif all(b.get("status") == "NA" for b in bucket):
            rows.append((d, "NA", "skipped"))
            na += 1
        else:
            rows.append((d, "OK", ""))
            ok += 1
    return rows, ok, ko, na, unknown


def _input_is_required(spec: dict, args_dict: dict[str, Any]) -> bool:
    """Decide whether an input should be prompted-for based on the manifest.

    Supports two forms:
      - `required: true`               → always prompt
      - `required_if: {<key>: <val>}`  → prompt iff every key in the mapping
        is currently set to the matching value in args_dict. The other-key
        is looked up in both its kebab (`db-mode`) and snake (`db_mode`) form
        so manifest authors can use either convention.

    Both forms can coexist; `required` wins if true.
    """
    if spec.get("required", False):
        return True
    cond = spec.get("required_if")
    if not isinstance(cond, dict) or not cond:
        return False
    for other_key, expected in cond.items():
        py_other = other_key.replace("-", "_")
        actual = args_dict.get(other_key)
        if actual is None:
            actual = args_dict.get(py_other)
        if actual is None:
            return False
        if isinstance(expected, (list, tuple, set)):
            if str(actual) not in {str(x) for x in expected}:
                return False
        else:
            if str(actual) != str(expected):
                return False
    return True


def _prompt_for_missing_inputs(
    tool_id: str,
    args_dict: dict[str, Any],
    config_dir: Path,
) -> dict[str, Any]:
    """Read tool's manifest.yaml `inputs:` schema, prompt for any required
    input not already supplied via CLI flags, inject answers into args_dict.

    Files (`type: file` / `path`) default the prompt hint to the tool's
    `inputs/<tool_id>/` folder. The user's answer overwrites args_dict[<key>].

    Supports conditional inputs via `required_if: {<other-key>: <value>}` in
    the manifest. The pass iterates inputs twice: first the unconditional
    `required: true` ones (whose answers may flip a `required_if` for a
    second-pass input), then a second pass picks up the dependent inputs.
    """
    manifest_path = loader.package_root() / "tools" / tool_id / "manifest.yaml"
    if not manifest_path.exists():
        # Engine will raise a clearer error in runner.run() — let it through.
        return args_dict

    try:
        manifest = yaml.safe_load(manifest_path.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as e:
        print(f"  ⚠  Could not read {manifest_path}: {e}", file=sys.stderr)
        return args_dict

    inputs_schema = manifest.get("inputs") or {}
    if not inputs_schema:
        return args_dict

    # Project-wide inputs folder: <root>/inputs/<client>/ (sibling of
    # quality-checks/, populated by `qcheck init`). The legacy per-tool
    # subfolder under config_dir is no longer the convention — both the
    # hint shown to the user and the relative-path resolution below
    # anchor against this single shared folder.
    inputs_root = loader.resolve_inputs_dir(config_dir)
    project_inputs = loader.read_project_inputs(config_dir)
    asked_anything = False

    # PASS 0 — project-level shared inputs. For each manifest input whose
    # `module_input:` key resolves to a real file in project.yaml:inputs,
    # pre-fill it BEFORE the prompt pass runs. Explicit CLI args still win
    # (the `py_key in args_dict` guard inside the loop respects them).
    for key, spec in inputs_schema.items():
        if not isinstance(spec, dict):
            continue
        mi = spec.get("module_input")
        if not mi:
            continue
        py_key = key.replace("-", "_")
        if py_key in args_dict or key in args_dict:
            continue
        resolved = project_inputs.get(str(mi))
        if resolved is None or not resolved.exists():
            continue
        args_dict[py_key] = str(resolved)

    # `db-url`'s `required_if: {db-mode: db}` is ALSO satisfied by either of
    # two paths the user/manifest expect to work:
    #   1. Broken-down flags `--db-host/--db-port/--db-name/--db-user/--db-password/--db-schema`
    #      — `_apply_db_overrides()` downstream assembles them into a URL.
    #   2. A `db:` block in project.yaml — `loader.load_project` populates
    #      `ctx.db`, and tools read either `ctx.db.url()` or `args.db_url`
    #      auto-injected by the runner.
    # Without this short-circuit the prompt loop fires for `db-url` even
    # though the user already provided sufficient connection info another way.
    _db_broken_keys = ("db_host", "db_port", "db_name",
                       "db_user", "db_password", "db_schema")
    _has_broken_db_flags = any(k in args_dict for k in _db_broken_keys)
    _has_db_snapshot = bool(args_dict.get("db_snapshot"))
    _has_project_db_block = False
    try:
        _pyaml = (config_dir / "project.yaml")
        if _pyaml.exists():
            _raw = yaml.safe_load(_pyaml.read_text(encoding="utf-8")) or {}
            _has_project_db_block = bool(_raw.get("db"))
    except (yaml.YAMLError, OSError):
        _has_project_db_block = False

    # Two-pass: unconditional `required: true` first (their answers can flip
    # a `required_if` further down the manifest), then conditional inputs.
    pass_order = sorted(
        inputs_schema.items(),
        key=lambda kv: 0 if isinstance(kv[1], dict) and kv[1].get("required") else 1,
    )
    for key, spec in pass_order:
        if not isinstance(spec, dict):
            continue
        py_key = key.replace("-", "_")
        if py_key in args_dict or key in args_dict:
            continue
        if not _input_is_required(spec, args_dict):
            continue

        # `db-url` is satisfied by broken-down flags, a snapshot, or project.yaml's db: block.
        if key in ("db-url", "db_url") and (
            _has_broken_db_flags or _has_db_snapshot or _has_project_db_block
        ):
            continue
        # `db-schema` always has an effective fallback chain:
        #   --db-schema CLI > project.yaml:db:schema > the manifest `default`
        #   (typically "public") > the tool's own `or "public"` fallback.
        # A manifest `default` makes the prompt unnecessary; skip when set.
        if key in ("db-schema", "db_schema") and spec.get("default") is not None:
            continue

        if not asked_anything:
            print()
            print(f"  Inputs for `{tool_id}`")
            print(f"  Drop files in: {inputs_root}")
            asked_anything = True

        itype = spec.get("type", "string")
        desc = spec.get("description", "").strip()
        # Trim multiline descriptions to the first sentence/line for the prompt.
        first_line = desc.splitlines()[0].strip() if desc else key

        if itype == "boolean":
            value: Any = _ask_yn(f"{first_line}", default=bool(spec.get("default", False)))
        elif itype == "choice":
            choices = spec.get("choices", []) or []
            default = spec.get("default")
            opts_str = "/".join(choices)
            while True:
                ans = _ask(f"{first_line} ({opts_str})",
                           default=str(default) if default is not None else None,
                           required=True)
                if ans in choices:
                    value = ans
                    break
                print(f"    Pick one of: {opts_str}")
        elif itype in ("file", "path"):
            exts = spec.get("extensions") or []
            ext_hint = f" [{', '.join(exts)}]" if exts else ""
            print(f"    Hint: drop the file under {inputs_root} and pass its name.")
            while True:
                ans = _ask(f"{first_line}{ext_hint}", required=True).strip()
                # Windows "Copy as path" and PowerShell tab-completion wrap
                # paths in matching quotes — strip them so absolute paths
                # like "C:\Users\…" aren't mistaken for relative names.
                if len(ans) >= 2 and ans[0] in ('"', "'") and ans[-1] == ans[0]:
                    ans = ans[1:-1]
                p = Path(ans).expanduser()
                # Resolve relative paths against (in order): cwd, then inputs_root.
                if not p.is_absolute() and not p.exists():
                    candidate = (inputs_root / p).resolve()
                    if candidate.exists():
                        p = candidate
                    else:
                        p = (Path.cwd() / p).resolve()
                else:
                    p = p.resolve()

                if itype == "file" and not p.exists():
                    print(f"    ✗ Not found: {p}")
                    if not _ask_yn("    Try again?", default=True):
                        return args_dict
                    continue
                value = str(p)
                break
        else:
            value = _ask(f"{first_line}", required=True)

        args_dict[py_key] = value

    if asked_anything:
        print()

    return args_dict


# ── run --all ──────────────────────────────────────────────────────────────

def _cmd_run_all(config_dir: str | None, modules_csv: str | None,
                 project: str | None = None) -> int:
    """Run every tool whose required inputs are auto-discoverable from
    `<config-dir>/inputs/<tool-id>/`. Skips (never prompts) tools whose
    inputs aren't unambiguously discoverable. Continues on error.

    Discovery rules per input:
      - type: file → glob inputs/<tool-id>/*<ext> for each declared extension.
        Unique match → use; 0 or >1 → SKIP this tool.
      - type: path → use inputs/<tool-id>/ itself (drop directory contents directly).
      - type: choice / boolean / string → use the manifest's `default` if any,
        else SKIP if required.
      - Optional inputs are never an obstacle — tools fall back to their defaults.
    """
    from . import catalogue

    try:
        cdir = loader.find_config_dir(
            explicit=Path(config_dir) if config_dir else None,
            project=project,
        )
    except FileNotFoundError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2

    tools = catalogue.discover_tools()
    if modules_csv:
        wanted = {m.strip().upper() for m in modules_csv.split(",") if m.strip()}
        tools = [t for t in tools
                 if any(m.upper() in wanted for m in (t.tool_modules or []))]
        if not tools:
            print(f"No tools match modules: {','.join(sorted(wanted))}", file=sys.stderr)
            return 2

    print()
    print(f"Running {len(tools)} tool(s)…")
    print()

    results: list[dict[str, Any]] = []
    width = max(len(t.tool_id) for t in tools) + 2

    for i, tc in enumerate(tools, 1):
        prefix = f"  [{i:>2}/{len(tools)}] {tc.tool_id:{width}s}"

        args_dict, skip_reason = _autodiscover_inputs(tc.tool_id, cdir)
        if skip_reason:
            print(f"{prefix} SKIP   {skip_reason}")
            results.append({"tool": tc.tool_id, "status": "SKIP", "reason": skip_reason})
            continue

        try:
            ctx = loader.load_project(cdir, args=args_dict)
            result = runner.run(tc.tool_id, ctx)
        except Exception as e:
            print(f"{prefix} ERROR  {type(e).__name__}: {e}")
            results.append({"tool": tc.tool_id, "status": "ERROR", "reason": str(e)})
            continue

        counts = result.counts
        if counts.get("ERROR", 0):
            status = "ERROR"
        elif counts.get("KO", 0):
            status = "KO"
        else:
            status = "OK"
        print(f"{prefix} {status:6s} {result.score:>6s}  {result.json_path.name}")
        results.append({
            "tool": tc.tool_id,
            "status": status,
            "score": result.score,
            "json_path": str(result.json_path),
        })

    # Summary
    ok = sum(1 for r in results if r["status"] == "OK")
    ko = sum(1 for r in results if r["status"] == "KO")
    err = sum(1 for r in results if r["status"] == "ERROR")
    skip = sum(1 for r in results if r["status"] == "SKIP")
    print()
    print(f"  Summary: {ok} OK, {ko} KO, {err} ERROR, {skip} SKIP  ({len(tools)} total)")
    print()
    cmd = "qcheck" if shutil.which("qcheck") else f"{sys.executable} -m core"
    print(f"  Open per-tool reports:  {cmd} report --tool <tool-id>")
    print()
    return 0 if (ko + err) == 0 else 1


def _autodiscover_inputs(tool_id: str, config_dir: Path) -> tuple[dict[str, Any], str | None]:
    """Build args_dict for a tool by auto-discovering inputs from
    `<config_dir>/inputs/<tool_id>/`. Returns (args, skip_reason). If
    skip_reason is non-None the tool can't be run unambiguously.
    """
    manifest_path = loader.package_root() / "tools" / tool_id / "manifest.yaml"
    if not manifest_path.exists():
        return {}, "no manifest.yaml"

    try:
        manifest = yaml.safe_load(manifest_path.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as e:
        return {}, f"bad manifest: {e}"

    inputs_schema = manifest.get("inputs") or {}
    inputs_dir = config_dir / "inputs" / tool_id
    project_inputs = loader.read_project_inputs(config_dir)
    args: dict[str, Any] = {}

    for key, spec in inputs_schema.items():
        if not isinstance(spec, dict):
            continue
        if not spec.get("required", False):
            continue

        py_key = key.replace("-", "_")
        itype = spec.get("type", "string")

        # PASS 0 — if the manifest declares module_input for this field and
        # the project has the corresponding shared input, use it directly.
        mi = spec.get("module_input")
        if mi and itype in ("file", "path"):
            resolved = project_inputs.get(str(mi))
            if resolved is not None and resolved.exists():
                args[py_key] = str(resolved)
                continue

        if itype == "file":
            exts = spec.get("extensions") or [""]
            matches: list[Path] = []
            if inputs_dir.is_dir():
                for ext in exts:
                    pattern = f"*{ext}" if ext.startswith(".") else (f"*.{ext}" if ext else "*")
                    matches.extend(p for p in inputs_dir.glob(pattern) if p.is_file())
            # Dedupe (different ext globs can overlap)
            matches = sorted(set(matches))
            if len(matches) == 1:
                args[py_key] = str(matches[0])
            elif not matches:
                return {}, f"no required file in inputs/{tool_id}/"
            else:
                names = ", ".join(p.name for p in matches[:3])
                more = "" if len(matches) <= 3 else f" (+{len(matches) - 3} more)"
                return {}, f"multiple files in inputs/{tool_id}/: {names}{more}"
        elif itype == "path":
            if inputs_dir.is_dir() and any(inputs_dir.iterdir()):
                args[py_key] = str(inputs_dir)
            else:
                return {}, f"inputs/{tool_id}/ is empty"
        elif itype in ("choice", "string"):
            default = spec.get("default")
            if default is None:
                return {}, f"required input '{key}' has no default"
            args[py_key] = default
        elif itype == "boolean":
            args[py_key] = bool(spec.get("default", False))
        else:
            default = spec.get("default")
            if default is None:
                return {}, f"required input '{key}' (type {itype}) has no default"
            args[py_key] = default

    return args, None


# ── report ─────────────────────────────────────────────────────────────────

def _cmd_report(tool_id: str | None, config_dir: str | None,
                project: str | None = None) -> int:
    try:
        cdir = loader.find_config_dir(
            explicit=Path(config_dir) if config_dir else None,
            project=project,
        )
    except FileNotFoundError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2

    outputs_root = cdir / "outputs"
    # The toolkit currently writes `qcheck-report-<tool>-<ts>.json` and
    # historically wrote `run_<ts>.json` (pre-2026-06-01). Collect both
    # patterns so `qcheck report` still finds the latest verdict for
    # projects that mix old and new files.
    def _collect_runs(parent: Path) -> list[Path]:
        return list(parent.glob("run_*.json")) + list(parent.glob("qcheck-report-*-*.json"))

    if tool_id:
        runs = sorted(_collect_runs(outputs_root / tool_id),
                      key=lambda p: p.stat().st_mtime)
        if not runs:
            print(f"No runs in {outputs_root / tool_id}. Run `qcheck run --tool {tool_id}` first.",
                  file=sys.stderr)
            return 2
        latest = runs[-1]
    else:
        runs: list[Path] = []
        if outputs_root.is_dir():
            for tool_dir in outputs_root.iterdir():
                if tool_dir.is_dir():
                    runs.extend(_collect_runs(tool_dir))
        runs.sort(key=lambda p: p.stat().st_mtime)
        if not runs:
            print(f"No runs in {outputs_root}. Run `qcheck run --tool <id>` first.",
                  file=sys.stderr)
            return 2
        latest = runs[-1]

    html = reporter.render(latest)
    print(f"Rendered: {html}")
    return 0


# ── diagnose ───────────────────────────────────────────────────────────────

def _cmd_diagnose(config_dir: str | None, project: str | None = None) -> int:
    try:
        cdir = loader.find_config_dir(
            explicit=Path(config_dir) if config_dir else None,
            project=project,
        )
    except FileNotFoundError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2

    ctx = loader.load_project(cdir)
    info = db_connector.diagnose(ctx)
    print(f"Server:   {info['version']}")
    print(f"Database: {info['database']}")
    print("Schemas:")
    for s in info["schemas"]:
        print(f"  - {s}")
    return 0


# ── coverage ───────────────────────────────────────────────────────────────

def _cmd_coverage(modules_csv: str | None, config_dir: str | None,
                  project: str | None = None) -> int:
    """Print catalogue coverage: which DPS-CQ checklists apply to a project,
    which are automated by our 12 tools, and which remain manual."""
    from . import catalogue

    project_name = ""
    if modules_csv:
        modules = [m.strip().upper() for m in modules_csv.split(",") if m.strip()]
        title = f"Modules: {','.join(modules)}"
    else:
        try:
            cdir = loader.find_config_dir(
                explicit=Path(config_dir) if config_dir else None,
                project=project,
            )
            ctx = loader.load_project(cdir)
            modules = ctx.modules
            project_name = ctx.project
            title = f"Project: {project_name}  Modules: {','.join(modules)}"
        except FileNotFoundError:
            modules = ["KYC", "AML", "TFS"]
            title = f"Modules (all): {','.join(modules)}"

    cov = catalogue.coverage_for_project(modules, project_name=project_name)

    print()
    print("  DPS-CQ Catalogue — automation coverage")
    print("  " + "─" * 40)
    print(f"  {title}")
    print()

    phase_order = ["INST", "DEF", "BUILD", "VAL", "FORM", "PREGL", "GL", "POST"]
    by_phase: dict[str, list] = {}
    for cl in cov.checklists:
        by_phase.setdefault(cl.phase, []).append(cl)

    for phase in phase_order:
        if phase not in by_phase:
            continue
        print(f"  Phase {phase}")
        for cl in sorted(by_phase[phase], key=lambda c: (c.module, c.ref)):
            mark = "✓" if cl.is_automated else " "
            tools_str = ", ".join(cl.automating_tools) if cl.automating_tools else "(manual)"
            print(f"    [{mark}] {cl.ref:30s}  {cl.module:5s}  {cl.total_criteria:>3d} crit"
                  f"  {tools_str}")
        print()

    auto = cov.automated_checklists
    total = len(cov.checklists)
    auto_crit = cov.automated_criteria_estimate
    total_crit = cov.total_criteria
    print("  " + "─" * 60)
    print(f"  Checklists: {auto}/{total} have at least one automating tool")
    print(f"  Criteria  : ~{auto_crit}/{total_crit} land in an automated checklist  "
          f"(upper bound — tools cover *parts* of each)")
    print(f"  Bloquant  : {cov.bloquant_criteria} mandatory criteria across the project's checklists")
    print()
    return 0


# ── pass-through arg parsing ───────────────────────────────────────────────

# ── extract ────────────────────────────────────────────────────────────────

def _cmd_extract(
    profile: str,
    in_path: str,
    out_path: str | None,
    template: str | None,
    re_extract: bool,
    config_dir: str | None,
    project: str | None = None,
) -> int:
    """Run the named extractor profile on a single xlsx file.

    By default, the YAML is written under <config_dir>/extracted/<profile>/.
    With --out <path>, it's written to <path> exactly (parent dirs created).
    """
    src = Path(in_path).expanduser().resolve()
    if not src.is_file():
        print(f"error: --in not found: {src}", file=sys.stderr)
        return 2

    if out_path:
        out_yaml = Path(out_path).expanduser().resolve()
        out_dir = out_yaml.parent / "_tmp_extract"  # extractor.extract writes to <out_dir>/<profile>/<stem>.yaml
        out_dir.mkdir(parents=True, exist_ok=True)
        # We'll move the file after extraction.
        custom_target = out_yaml
    else:
        try:
            cdir = loader.find_config_dir(
                explicit=Path(config_dir) if config_dir else None,
                project=project,
            )
        except FileNotFoundError as e:
            print(f"error: {e}", file=sys.stderr)
            print("       (or pass --out <path> to write somewhere explicit)", file=sys.stderr)
            return 2
        out_dir = cdir / "extracted"
        custom_target = None

    try:
        parsed, yaml_path = extractor.extract(
            profile=profile,
            xlsx_path=src,
            out_dir=out_dir,
            template_path=Path(template).expanduser().resolve() if template else None,
            force=re_extract,
        )
    except Exception as e:  # noqa: BLE001
        print(f"error: extraction failed: {type(e).__name__}: {e}", file=sys.stderr)
        return 1

    if custom_target is not None and yaml_path != custom_target:
        custom_target.parent.mkdir(parents=True, exist_ok=True)
        custom_target.write_text(yaml_path.read_text(encoding="utf-8"), encoding="utf-8")
        # Clean up the temporary location so we don't leave _tmp_extract behind.
        try:
            yaml_path.unlink()
            yaml_path.parent.rmdir()
            yaml_path.parent.parent.rmdir()
        except OSError:
            pass
        yaml_path = custom_target

    n_entities = len(parsed.get("entities") or {})
    n_lookups = len(parsed.get("lookups") or {})
    n_unknown = len(parsed.get("unknown_sheets") or [])
    n_warn = len((parsed.get("meta") or {}).get("warnings") or [])
    print(f"  profile        : {profile}")
    print(f"  source         : {src}")
    print(f"  yaml           : {yaml_path}")
    print(f"  entities       : {n_entities}")
    print(f"  lookups        : {n_lookups}")
    print(f"  unknown_sheets : {n_unknown}")
    print(f"  warnings       : {n_warn}")
    return 0


def _apply_db_overrides(
    ctx: loader.ProjectContext,
    args_dict: dict[str, Any],
) -> loader.ProjectContext:
    """Layer CLI `--db-*` flags over project.yaml `db:` block.

    Priority (highest first): broken-down CLI flag → fields parsed from
    `--db-url` → project.yaml. Recognised pass-through flags:

        --db-url <url>
        --db-host <h>     --db-port <p>     --db-name <n>
        --db-user <u>     --db-password <pw>     --db-schema <s>

    When any of these is present, the engine builds an effective DBConfig,
    replaces `ctx.db`, and pushes the assembled URL into
    `args_dict['db_url']` so tools that prefer CLI args over `ctx.db` also
    see the override.

    Special case: `--db-url` alone (no broken-down flags, no `--db-schema`)
    is treated as opaque — ctx.db is left untouched and the URL passes
    through verbatim so sslmode / application_name / etc. survive.
    """
    import dataclasses
    from urllib.parse import urlparse, parse_qs

    broken_keys = ("db_host", "db_port", "db_name",
                   "db_user", "db_password", "db_schema")
    has_broken = any(k in args_dict for k in broken_keys)
    raw_url = args_dict.get("db_url")
    if not has_broken and not raw_url:
        return ctx
    if raw_url and not has_broken:
        return ctx  # opaque URL passthrough

    base = ctx.db
    host: str | None = None
    port: int | None = None
    name = user = password = schema = ""

    if raw_url:
        parsed = urlparse(raw_url)
        host = parsed.hostname
        port = parsed.port
        name = parsed.path.lstrip("/") if parsed.path else ""
        user = parsed.username or ""
        password = parsed.password or ""
        if parsed.query:
            opts = parse_qs(parsed.query).get("options", [""])[0]
            for tok in opts.replace("-c", " ").split():
                if tok.startswith("search_path="):
                    schema = tok.split("=", 1)[1]
                    break

    if base is not None:
        host = host or base.host
        port = port or base.port
        name = name or base.name
        user = user or base.user
        password = password or base.password
        schema = schema or getattr(base, "schema", "")

    if "db_host" in args_dict:     host = str(args_dict["db_host"])
    if "db_port" in args_dict:     port = int(args_dict["db_port"])
    if "db_name" in args_dict:     name = str(args_dict["db_name"])
    if "db_user" in args_dict:     user = str(args_dict["db_user"])
    if "db_password" in args_dict: password = str(args_dict["db_password"])
    if "db_schema" in args_dict:   schema = str(args_dict["db_schema"])

    host = host or "localhost"
    port = port or 5432
    if not name or not user:
        return ctx  # not enough info — let tools surface their own error

    effective_db = loader.DBConfig(
        host=host, port=int(port), name=name,
        user=user, password=password or "", schema=schema or "",
    )
    args_dict["db_url"] = effective_db.url()
    return dataclasses.replace(ctx, db=effective_db)


def _parse_pass_through(rest: list[str]) -> dict[str, Any]:
    """Parse tool-specific arguments after `qcheck run --tool <id>`.

    Supports: --key value, --key=value, --flag (no value), and positional args
    (collected under the special key `_positional`).
    """
    out: dict[str, Any] = {}
    pos: list[str] = []
    i = 0
    while i < len(rest):
        tok = rest[i]
        if tok.startswith("--"):
            body = tok[2:]
            if "=" in body:
                k, _, v = body.partition("=")
                out[k.replace("-", "_")] = v
                i += 1
            elif i + 1 < len(rest) and not rest[i + 1].startswith("--"):
                out[body.replace("-", "_")] = rest[i + 1]
                i += 2
            else:
                out[body.replace("-", "_")] = True
                i += 1
        else:
            pos.append(tok)
            i += 1
    if pos:
        out["_positional"] = pos
    return out


if __name__ == "__main__":
    sys.exit(main())
