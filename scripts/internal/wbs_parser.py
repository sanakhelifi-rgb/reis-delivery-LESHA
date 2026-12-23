#!/usr/bin/env python3
"""
Vneuron REIS -- Shared WBS parsing library
===========================================
Extracts tasks and gates from TODO.md and reads PROJECT.yaml.
Reused by check-quality-gates.py (CI) and generate-dashboard.py (HTML report).

Task codes follow [MODULE-CHANTIER-NN] format (e.g., KYC-CONFIG-03).
Supports suffix codes like KYC-CONFIG-09B for added tasks.
Gates are identified by the substring "GATE" in the task name.
"""

import re
from pathlib import Path


# Regex for task rows in the WBS format:
# | 53 | KYC-CONFIG-01 | Configure watchlists | FC | [ ] | KYC-SFD-12 | ...
# | 77 | KYC-CONFIG-09B | Case management config | FC | [x] HB — done | ... | ...
TASK_RE = re.compile(
    r'\|\s*\d+\s*\|\s*'              # sequential number
    r'([A-Z]+-[A-Z]+-\d+[BC]?)\s*\|' # task code with optional B/C suffix (group 1)
    r'([^|]+)\|'                      # task name (group 2)
    r'([^|]+)\|'                      # assignee (group 3)
    r'\s*\[([ x~!])\]([^|]*)\|'      # status char + trailing text (groups 4, 5)
    r'([^|]*)\|'                      # dependencies (group 6)
    r'([^|]*)\|?'                     # artifact (group 7, optional trailing pipe)
)


def parse_todo(path="TODO.md"):
    """Parse TODO.md and extract all tasks with their metadata."""
    todo_path = Path(path)
    if not todo_path.exists():
        raise FileNotFoundError(f"{path} not found")

    content = todo_path.read_text(encoding="utf-8")
    tasks = {}

    for match in TASK_RE.finditer(content):
        code = match.group(1).strip()
        name = match.group(2).strip()
        assignee = match.group(3).strip()
        status_char = match.group(4)
        status_text = match.group(5).strip()
        deps_str = match.group(6).strip()
        artifact = match.group(7).strip()

        is_gate = "GATE" in name

        deps = []
        if deps_str and deps_str != "--":
            for dep in re.split(r'[,;]', deps_str):
                dep = dep.strip()
                if dep:
                    deps.append(dep)

        parts = code.split("-")
        module = parts[0] if parts else ""
        chantier = parts[1] if len(parts) >= 2 else ""

        tasks[code] = {
            "code": code,
            "name": name,
            "assignee": assignee,
            "module": module,
            "chantier": chantier,
            "status_text": status_text,
            "done": status_char == "x",
            "blocked": status_char == "!",
            "in_progress": status_char == "~",
            "is_gate": is_gate,
            "dependencies": deps,
            "artifact": artifact,
        }

    return tasks


def find_gates(tasks):
    """Identify gate tasks and compute their prerequisite status."""
    gates = []

    for code, task in tasks.items():
        if not task["is_gate"]:
            continue

        mod_ch_prefix = f"{task['module']}-{task['chantier']}-"

        gate_num_str = re.sub(r'[BC]$', '', code.split("-")[-1])
        gate_num = int(gate_num_str) if gate_num_str.isdigit() else 999

        prerequisites = []
        for other_code, other_task in tasks.items():
            if other_code == code:
                continue
            if other_code.startswith(mod_ch_prefix):
                other_num_str = re.sub(r'[BC]$', '', other_code.split("-")[-1])
                other_num = int(other_num_str) if other_num_str.isdigit() else 999
                if other_num < gate_num:
                    prerequisites.append(other_task)
                elif other_num == gate_num and other_code < code:
                    prerequisites.append(other_task)

        for dep in task["dependencies"]:
            if dep in tasks and not dep.startswith(mod_ch_prefix):
                prerequisites.append(tasks[dep])

        gates.append({
            "code": code,
            "name": task["name"],
            "module": task["module"],
            "chantier": task["chantier"],
            "done": task["done"],
            "prerequisites": prerequisites,
        })

    return gates


def parse_project_yaml(path="PROJECT.yaml"):
    """Load PROJECT.yaml as a dict."""
    import yaml
    yaml_path = Path(path)
    if not yaml_path.exists():
        raise FileNotFoundError(f"{path} not found")
    return yaml.safe_load(yaml_path.read_text(encoding="utf-8"))


PHASE_HEADER_RE = re.compile(r'^##\s+(Phase\s+\d+:[^\n]+|Ongoing:[^\n]+)', re.MULTILINE)
CHANTIER_BLOCK_RE = re.compile(r'^\*\*Chantier:\s*([A-Z]+-[A-Z]+)\*\*', re.MULTILINE)


def parse_phase_headers(path="TODO.md"):
    """
    Walk TODO.md and return a list of (phase_title, [chantier_codes]).
    Derived from the file — order reflects TODO.md structure.
    """
    content = Path(path).read_text(encoding="utf-8")

    markers = []
    for m in PHASE_HEADER_RE.finditer(content):
        markers.append(("phase", m.start(), m.group(1).strip()))
    for m in CHANTIER_BLOCK_RE.finditer(content):
        markers.append(("chantier", m.start(), m.group(1).strip()))
    markers.sort(key=lambda x: x[1])

    result = []
    current_phase = None
    current_chantiers = []
    for kind, _, value in markers:
        if kind == "phase":
            if current_phase is not None:
                result.append((current_phase, current_chantiers))
            current_phase = value
            current_chantiers = []
        elif kind == "chantier" and current_phase is not None:
            if value not in current_chantiers:
                current_chantiers.append(value)
    if current_phase is not None:
        result.append((current_phase, current_chantiers))
    return result


def compute_module_stats(tasks, project_yaml):
    """
    Group tasks per module and per chantier. Returns a dict shaped like:
      {
        MODULE: {
          "enabled": bool,
          "is_transverse": bool,
          "description": str,
          "chantiers": {
            CHANTIER: {
              "status": str,  # from PROJECT.yaml if declared, else derived
              "total": int, "done": int, "in_progress": int,
              "blocked": int, "pending": int,
              "tasks": [task, ...]
            },
            ...
          },
          "total": int, "done": int, "in_progress": int,
          "blocked": int, "pending": int,
        },
        ...
      }
    Module set = keys of project_yaml['modules'] ∪ module prefixes observed in task codes.
    Chantier list per declared module comes from project_yaml when available, else observed.
    """
    declared_modules = (project_yaml or {}).get("modules", {}) or {}

    modules = {}

    for mod_key, mod_cfg in declared_modules.items():
        chantiers = {}
        declared_chantiers = (mod_cfg or {}).get("chantiers", {}) or {}
        for ch_key, ch_cfg in declared_chantiers.items():
            chantiers[ch_key] = {
                "status": (ch_cfg or {}).get("status", "not_started"),
                "total": 0, "done": 0, "in_progress": 0,
                "blocked": 0, "pending": 0, "tasks": [],
            }
        modules[mod_key] = {
            "enabled": bool((mod_cfg or {}).get("enabled", False)),
            "is_transverse": False,
            "description": (mod_cfg or {}).get("description", ""),
            "chantiers": chantiers,
            "total": 0, "done": 0, "in_progress": 0,
            "blocked": 0, "pending": 0,
        }

    for task in tasks.values():
        mod_key = task["module"]
        ch_key = task["chantier"]
        if mod_key not in modules:
            modules[mod_key] = {
                "enabled": True,
                "is_transverse": True,
                "description": "",
                "chantiers": {},
                "total": 0, "done": 0, "in_progress": 0,
                "blocked": 0, "pending": 0,
            }
        mod = modules[mod_key]
        if ch_key not in mod["chantiers"]:
            mod["chantiers"][ch_key] = {
                "status": "not_started",
                "total": 0, "done": 0, "in_progress": 0,
                "blocked": 0, "pending": 0, "tasks": [],
            }
        ch = mod["chantiers"][ch_key]
        ch["tasks"].append(task)
        ch["total"] += 1
        mod["total"] += 1
        if task["done"]:
            ch["done"] += 1
            mod["done"] += 1
        elif task["blocked"]:
            ch["blocked"] += 1
            mod["blocked"] += 1
        elif task["in_progress"]:
            ch["in_progress"] += 1
            mod["in_progress"] += 1
        else:
            ch["pending"] += 1
            mod["pending"] += 1

    return modules
