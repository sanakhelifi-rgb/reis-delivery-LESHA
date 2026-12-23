#!/usr/bin/env python3
"""
Vneuron REIS -- Quality Gate Checker for CI/CD
================================================
Parses TODO.md to verify that review gate prerequisites are met.
Used in GitHub Actions / GitLab CI merge request pipelines.

Task codes follow [MODULE-CHANTIER-NN] format (e.g., KYC-CONFIG-03).
Supports suffix codes like KYC-CONFIG-09B for added tasks.
Gates are marked with the GATE emoji in the task description.

Exit codes:
  0 - All gates for active chantiers are satisfied
  1 - Gates have unmet prerequisites (blocking)
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from wbs_parser import parse_todo, find_gates


def check_gates(filter_module=None):
    """Check all gates and report status."""
    try:
        tasks = parse_todo()
    except FileNotFoundError as err:
        print(f"ERROR: {err}")
        return 1

    gates = find_gates(tasks)

    if filter_module:
        gates = [g for g in gates if g["module"] == filter_module.upper()]

    if not gates:
        print("No gates found in TODO.md" + (f" for module {filter_module}" if filter_module else ""))
        return 0

    print("Quality Gate Status")
    print("=" * 60)

    has_issues = False

    for gate in gates:
        total = len(gate["prerequisites"])
        done = sum(1 for p in gate["prerequisites"] if p["done"])
        blocked = sum(1 for p in gate["prerequisites"] if p["blocked"])

        if gate["done"]:
            status = "APPROVED"
        elif done == total:
            status = "READY"
        else:
            status = f"NOT READY ({done}/{total} tasks done"
            if blocked > 0:
                status += f", {blocked} blocked"
            status += ")"

        print(f"  {gate['code']}: {status}")
        print(f"    {gate['name']}")

        if not gate["done"] and done < total:
            has_issues = True
            for prereq in gate["prerequisites"]:
                if not prereq["done"]:
                    marker = "BLOCKED" if prereq["blocked"] else "pending"
                    print(f"      - {prereq['code']}: {marker}")

    print("=" * 60)

    if has_issues:
        print("RESULT: Some gates have unmet prerequisites")
        return 1
    else:
        print("RESULT: All gates are satisfied")
        return 0


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] in ("--help", "-h"):
        print(__doc__)
        print("Usage: check-quality-gates.py [MODULE]")
        print()
        print("Arguments:")
        print("  MODULE    Optional module filter (e.g., KYC, AML, TFS)")
        print("            If omitted, checks all modules.")
        print()
        print("Exit codes:")
        print("  0  All gates satisfied")
        print("  1  Gates have unmet prerequisites")
        sys.exit(0)
    module_filter = sys.argv[1] if len(sys.argv) > 1 else None
    sys.exit(check_gates(module_filter))
