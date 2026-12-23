#!/usr/bin/env python3
"""
Generate PROJECT.yaml v2 from project-manifest.json or CLI arguments.

Usage:
  # From manifest (used by init-project.sh when setup page was used):
  python3 scripts/internal/generate-project-yaml.py --from-manifest project-manifest.json

  # From CLI args (used by init-project.sh interactive fallback):
  python3 scripts/internal/generate-project-yaml.py \
    --name "Banque XYZ" --code "PRJ-2026-042" \
    --country "TN" --industry "banking" --jurisdiction "MENA" \
    --target-go-live "2026-09-30" \
    --modules "KYC,AML" \
    --pm "Ahmed Ben Ali" --sa "Sarah Kouki" --fc "Mohamed Trabelsi" --ie "Youssef Hamdi"

  # Output: writes PROJECT.yaml to --output (default: PROJECT.yaml)
"""

import argparse
import json
import sys
from collections import OrderedDict
from datetime import date
from pathlib import Path

try:
    import yaml

    # Preserve key ordering in YAML output
    def _dict_representer(dumper, data):
        return dumper.represent_mapping('tag:yaml.org,2002:map', data.items())
    yaml.add_representer(OrderedDict, _dict_representer)
except ImportError:
    yaml = None


# -- Module definitions (chantier lists per module) --

KYC_CHANTIERS = ["SFD", "STD", "STOCK", "CONFIG", "RECETTE", "FORMATIONS", "DEPLPROD", "GOLIVE", "HANDOVER"]
AML_CHANTIERS = ["SFD", "STD", "STOCK", "CONFIG", "RECETTE", "FORMATIONS", "DEPLPROD", "GOLIVE", "HANDOVER"]
TFS_CHANTIERS = ["SFD", "STD", "CONFIG", "RECETTE", "FORMATIONS", "DEPLPROD", "GOLIVE", "HANDOVER"]

MODULE_DEFS = OrderedDict([
    ("KYC", {
        "description": "KYC forms, onboarding workflows, risk scoring, case management",
        "path": "modules/kyc",
        "components": ["individual_onboarding", "corporate_onboarding", "risk_scoring", "case_management", "document_management"],
        "chantiers": KYC_CHANTIERS,
    }),
    ("AML", {
        "description": "AML scenario monitoring, alert workflows, case management",
        "path": "modules/tm",
        "components": ["scenarios", "alert_workflows", "alert_forms", "case_management"],
        "chantiers": AML_CHANTIERS,
    }),
    ("TFS", {
        "description": "Sanctions & PEP screening, list management, alert workflows",
        "path": "modules/ts",
        "components": ["real_time_screening", "batch_screening", "list_management", "alert_workflows"],
        "chantiers": TFS_CHANTIERS,
    }),
])


def build_module(mod_key, enabled, components=None, catalogue_selections=None):
    """Build a single module's YAML block."""
    defn = MODULE_DEFS[mod_key]
    comp_flags = OrderedDict()
    for c in defn["components"]:
        comp_flags[c] = (components or {}).get(c, False)

    chantiers = OrderedDict()
    for ch in defn["chantiers"]:
        chantiers[ch] = OrderedDict([("status", "not_started")])

    return OrderedDict([
        ("enabled", enabled),
        ("description", defn["description"]),
        ("path", defn["path"]),
        ("components", comp_flags),
        ("catalogue_selections", catalogue_selections or []),
        ("chantiers", chantiers),
    ])


def build_team(team_list):
    """Build team section from list of {name, role, modules}."""
    result = []
    for member in team_list:
        entry = OrderedDict([
            ("name", member.get("name", "")),
            ("role", member.get("role", "")),
            ("modules", member.get("modules", [])),
        ])
        result.append(entry)
    return result


REIS_VERSION_MAP = Path(".claude/plugins/reis-config/config/reis-versions.yaml")


def build_reis(environment, modules_config):
    """Build the `reis` block: which REIS build this client runs, and where its
    documentation lives.

    This is load-bearing, not cosmetic. Confluence keeps ONE SPACE PER MODULE PER
    VERSION, so the reis-config plugin resolves its documentation lookups through
    this version. A wrong or missing version means agents read the wrong space
    and get confidently wrong answers.

    Coordinates are resolved from the plugin's version map when it is available,
    so this stays correct as Vneuron publishes new versions — the map is the one
    place that needs updating.
    """
    env = environment or {}
    version = str(env.get("reis_version") or env.get("platform_version") or "").strip()

    reis = OrderedDict([
        ("version", version),
        ("db_schema_version", str(env.get("db_schema_version", "")).strip()),
    ])

    confluence = OrderedDict()
    try:
        if version and REIS_VERSION_MAP.exists():
            import yaml as _yaml
            vmap = _yaml.safe_load(REIS_VERSION_MAP.read_text(encoding="utf-8")) or {}

            def _first(entry):
                # a version/module entry may be a single mapping or a list of
                # language variants — prefer English, else take the first
                if isinstance(entry, list):
                    for e in entry:
                        if e.get("lang") == "en":
                            return e
                    return entry[0] if entry else None
                return entry

            for mod_key, doc_key in (("KYC", "kyc"), ("AML", "aml"), ("TFS", "tfs")):
                if not modules_config.get(mod_key, {}).get("enabled"):
                    continue
                hit = _first((vmap.get("versions", {}).get(version, {}) or {}).get(doc_key))
                if hit:
                    confluence[f"{doc_key}_user_guide"] = OrderedDict(
                        [("space", hit["space"]), ("page_id", hit["page"])])

            for name, key in (("config_guide", "config_guide"),
                              ("rcs_config_guide", "rcs_config_guide"),
                              ("install_guide", "install")):
                block = (vmap.get("common", {}) or {}).get(key)
                if block:
                    pages = block.get("pages") or {}
                    confluence[name] = OrderedDict(
                        [("space", block["space"]),
                         ("page_id", next(iter(pages.values()), None))])
    except Exception:
        # Never let documentation resolution break project generation — an empty
        # block makes agents fall back to search_all and say so.
        confluence = OrderedDict()

    reis["confluence"] = confluence
    return reis


def build_project_yaml(project_info, modules_config, team_list, environment=None):
    """Build the complete PROJECT.yaml structure."""
    today = date.today().isoformat()

    # short_code names the generated-artifact folder
    # (modules/{module}/generated/{short_code}/) and must stay stable once
    # artifacts exist. Falls back to a slug of the client name, which is only a
    # starting point — a delivery usually wants something shorter.
    short_code = (project_info.get("short_code")
                  or "".join(ch for ch in project_info.get("name", "")
                             if ch.isalnum() or ch == " ").replace(" ", "_").upper()
                  or "${CLIENT_SHORT_CODE}")

    project = OrderedDict([
        ("name", project_info.get("name", "${CLIENT_NAME}")),
        ("code", project_info.get("code", "${PROJECT_CODE}")),
        ("short_code", short_code),
        ("client", OrderedDict([
            ("name", project_info.get("name", "${CLIENT_NAME}")),
            ("country", project_info.get("client", {}).get("country", "")),
            ("industry", project_info.get("client", {}).get("industry", "banking")),
            ("jurisdiction", project_info.get("client", {}).get("jurisdiction", "")),
        ])),
        ("start_date", project_info.get("start_date", today)),
        ("target_go_live", project_info.get("target_go_live", "")),
    ])

    modules = OrderedDict()
    for mod_key in MODULE_DEFS:
        mod_cfg = modules_config.get(mod_key, {})
        enabled = mod_cfg.get("enabled", False)
        components = mod_cfg.get("components", {})
        catalogue = mod_cfg.get("catalogue_selections", [])
        modules[mod_key] = build_module(mod_key, enabled, components, catalogue)

    env = OrderedDict([
        ("platform_version", (environment or {}).get("platform_version", "")),
        ("kyc_app_url", (environment or {}).get("kyc_app_url", "")),
        ("aml_app_url", (environment or {}).get("aml_app_url", "")),
        ("backend_url", (environment or {}).get("backend_url", "")),
        ("database", "postgresql"),
        ("search_engine", "elasticsearch"),
        ("workflow_engine", "activiti"),
        ("form_builder", "formio"),
        ("report_engine", "jasper"),
    ])

    doc = OrderedDict([
        ("template_version", "2.0.0"),
        ("project", project),
        ("modules", modules),
        ("team", build_team(team_list)),
        ("reis", build_reis(environment, modules_config)),
        ("environment", env),
    ])

    return doc


def from_manifest(manifest_path):
    """Generate PROJECT.yaml from project-manifest.json."""
    with open(manifest_path) as f:
        manifest = json.load(f)

    project_info = manifest.get("project", {})
    modules_config = manifest.get("modules", {})
    team_list = manifest.get("team", [])
    environment = manifest.get("environment", {})

    return build_project_yaml(project_info, modules_config, team_list, environment)


def from_cli_args(args):
    """Generate PROJECT.yaml from CLI arguments."""
    project_info = {
        "name": args.name,
        "code": args.code,
        "client": {
            "country": args.country or "",
            "industry": args.industry or "banking",
            "jurisdiction": args.jurisdiction or "",
        },
        "start_date": date.today().isoformat(),
        "target_go_live": args.target_go_live or "",
    }

    enabled_modules = [m.strip().upper() for m in (args.modules or "").split(",") if m.strip()]
    modules_config = {}
    for mod_key in MODULE_DEFS:
        modules_config[mod_key] = {"enabled": mod_key in enabled_modules}

    team_list = []
    if args.pm:
        team_list.append({"name": args.pm, "role": "PM", "modules": ["all"]})
    if args.sa:
        team_list.append({"name": args.sa, "role": "SA", "modules": enabled_modules})
    if args.fc:
        team_list.append({"name": args.fc, "role": "FC", "modules": enabled_modules})
    if args.ie:
        team_list.append({"name": args.ie, "role": "IE", "modules": enabled_modules})

    # Fill remaining empty slots to match template
    roles_present = {m["role"] for m in team_list}
    for role in ["PM", "SA", "FC", "IE"]:
        if role not in roles_present:
            team_list.append({"name": "", "role": role, "modules": []})

    return build_project_yaml(project_info, modules_config, team_list)


def problems(doc):
    """What a project cannot start without: (errors, warnings). Both modes go through here."""
    errors, warnings = [], []
    project = doc["project"]

    def blank(v):
        return not str(v or "").strip() or str(v).strip().startswith("${")

    for label, value in (("project name", project.get("name")), ("project code", project.get("code")),
                         ("client country", project["client"].get("country"))):
        if blank(value):
            errors.append(f"{label} is empty")
    for key, m in doc["modules"].items():
        if not isinstance(m.get("enabled"), bool):
            errors.append(f"modules.{key}.enabled is {m.get('enabled')!r}: give true or false")
    if not any(m.get("enabled") is True for m in doc["modules"].values()):
        errors.append("no module is enabled (KYC, AML or TFS)")
    go_live = project.get("target_go_live")
    if go_live is None or (isinstance(go_live, str) and not go_live.strip()):
        warnings.append("no target go-live date yet: it is due by the kickoff")
    elif not isinstance(go_live, str):
        errors.append(f"target go-live {go_live!r} is not a date (YYYY-MM-DD)")
    else:
        try:
            date.fromisoformat(go_live.strip())
        except ValueError:
            errors.append(f"target go-live {go_live!r} is not a date (YYYY-MM-DD)")
    if not any(m.get("role") == "PM" and str(m.get("name") or "").strip() for m in doc["team"]):
        warnings.append("no project manager named")
    return errors, warnings


def render_yaml(doc):
    """Render the document as YAML string with header comments."""
    if yaml is None:
        # Fallback: write without pyyaml (basic but functional)
        print("Warning: pyyaml not installed, using json fallback", file=sys.stderr)
        return json.dumps(doc, indent=2, ensure_ascii=False)

    header = """\
# ============================================================
# PROJECT CONFIGURATION — v2.0
# ============================================================
# Generated by scripts/internal/generate-project-yaml.py
# Do not edit the structure manually — use the setup page or CLI.
# Claude Code reads this to understand project scope and progress.
# ============================================================

"""
    body = yaml.dump(
        doc,
        default_flow_style=False,
        allow_unicode=True,
        sort_keys=False,
        width=120,
    )
    return header + body


def main():
    parser = argparse.ArgumentParser(description="Generate PROJECT.yaml v2")
    parser.add_argument("--from-manifest", metavar="PATH", help="Path to project-manifest.json")
    parser.add_argument("--output", "-o", default="PROJECT.yaml", help="Output path (default: PROJECT.yaml)")

    # CLI args (used when no manifest)
    parser.add_argument("--name", help="Client/project name")
    parser.add_argument("--code", help="Project code")
    parser.add_argument("--country", help="Client country code")
    parser.add_argument("--industry", help="Industry: banking|insurance|fintech|microfinance")
    parser.add_argument("--jurisdiction", help="Regulatory jurisdiction")
    parser.add_argument("--target-go-live", help="Target go-live date (YYYY-MM-DD)")
    parser.add_argument("--modules", help="Comma-separated enabled modules: KYC,AML,TFS")
    parser.add_argument("--pm", help="Project Manager name")
    parser.add_argument("--sa", help="Solution Architect name")
    parser.add_argument("--fc", help="Functional Consultant name")
    parser.add_argument("--ie", help="Integration Engineer name")

    args = parser.parse_args()

    if args.from_manifest:
        doc = from_manifest(args.from_manifest)
    elif args.name and args.code:
        doc = from_cli_args(args)
    else:
        parser.error("Either --from-manifest or --name + --code are required")

    errors, warnings = problems(doc)
    for w in warnings:
        print(f"WARNING: {w}", file=sys.stderr)
    if errors:
        for e in errors:
            print(f"ERROR: {e}", file=sys.stderr)
        print(f"{args.output} not written: give the missing values and run the setup again.", file=sys.stderr)
        sys.exit(2)

    output = render_yaml(doc)

    with open(args.output, "w") as f:
        f.write(output)

    print(f"Generated {args.output} (template_version: 2.0.0)")


if __name__ == "__main__":
    main()
