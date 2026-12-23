#!/usr/bin/env python3
"""check-rule-vocab.py — cross-check every identifier the rules use against the install.

    python check-rule-vocab.py

THE DEFECT THIS EXISTS FOR
A rule testing `<name>_decision` where the process variable is
`<name>__decision` (TWO underscores) parses, compiles, deploys — and never
fires. Nothing in REIS reports it. It is the most expensive defect on this
delivery, and no other check can see it: the rule is syntactically perfect.

HOW IT IS DETECTED WITHOUT A VARIABLE REGISTRY
REIS keeps no table of legal process variables, so there is nothing to validate
against directly. What it does have is every OTHER rule. An identifier several
rules use is established vocabulary; one used exactly ONCE is either a genuinely
unique field or a typo — and those are indistinguishable except by asking.

So this does NOT claim to find typos. It narrows the whole install down to the
few names worth a human glance, and pairs each singleton with its nearest
neighbour so a doubled underscore or a dropped letter is obvious on sight.

Run it after drafting formulas and before injecting. Verify each flagged name
against the FORM or WORKFLOW that sets it — never against another rule, which
may carry the same mistake.

Environment:
  DATABASE_URL  PostgreSQL connection string.
"""
import difflib
import os
import re
import sys
from collections import defaultdict

try:
    import psycopg2
except ImportError:
    print("ERROR: psycopg2 not installed. Run: pip install psycopg2-binary")
    sys.exit(2)

# Keywords and operators of the French grammar (grammar_version 1.6).
KEYWORDS = {
    "si", "alors", "sinonsi", "sinon", "action", "et", "ou", "est", "egal",
    "égal", "à", "a", "de", "different", "différent", "superieur", "supérieur",
    "inferieur", "inférieur", "true", "false", "null", "id",
    "contient", "commence", "termine", "par", "dans", "pas",
}

# ACCENTS ARE PART OF THE WORD. Matching only [A-Za-z_] split `supérieur` into
# 'sup' + 'rieur' and reported both as unknown variables — noise that sends a
# consultant hunting a bug that is not there.
IDENT = re.compile(r"[^\W\d]\w*", re.UNICODE)
CALL = re.compile(r"([^\W\d]\w*)\s*\(", re.UNICODE)


def identifiers(code):
    """Bare identifiers and called names, ignoring string literals and keywords."""
    code = re.sub(r"'[^']*'|\"[^\"]*\"", " ", code or "")
    calls = set(CALL.findall(code))
    names = {m.group(0) for m in IDENT.finditer(code)
             if m.group(0) not in calls and m.group(0).lower() not in KEYWORDS}
    return names, calls


def report(title, users_by_name, cutoff):
    """Print names used by exactly one rule, each with its nearest neighbour."""
    singles = {n: u for n, u in users_by_name.items() if len(u) == 1}
    if not singles:
        return 0
    print(f"\n  {title}")
    flagged = 0
    for name, users in sorted(singles.items()):
        rid, rname = users[0]
        near = difflib.get_close_matches(
            name, [x for x in users_by_name if x != name], n=1, cutoff=cutoff)
        hint = ""
        if near:
            hint = f"   <-- LOOKS LIKE '{near[0]}'"
            flagged += 1
        print(f"    {name:26s} rule {rid} '{rname}'{hint}")
    return flagged


def main():
    url = os.environ.get("DATABASE_URL")
    if not url:
        print("ERROR: DATABASE_URL is not set.")
        return 2
    conn = psycopg2.connect(url)
    cur = conn.cursor()
    cur.execute("SELECT id, name, code FROM rules WHERE code IS NOT NULL ORDER BY id")
    rules = cur.fetchall()
    conn.close()

    var_users, act_users = defaultdict(list), defaultdict(list)
    for rid, name, code in rules:
        names, calls = identifiers(code)
        for v in names:
            var_users[v].append((rid, name))
        for c in calls:
            act_users[c].append((rid, name))

    print(f"  {len(rules)} rule(s); {len(var_users)} variable(s), {len(act_users)} action(s)")

    flagged = report("VARIABLES USED BY EXACTLY ONE RULE:", var_users, 0.75)
    # An action typo is equally fatal and equally silent: set_pending_statuss()
    # parses as a call REIS does not implement, so the rule quietly does nothing.
    flagged += report("ACTIONS / HELPERS CALLED BY EXACTLY ONE RULE:", act_users, 0.8)

    shared = sum(1 for v in var_users.values() if len(v) > 1)
    print(f"\n  {shared} variable(s) used by more than one rule (established vocabulary)")
    print(f"  {flagged} singleton(s) closely resemble an established name — ASK about these first")
    print("\n  This does NOT prove a typo. It narrows the install down to the few names")
    print("  worth a human glance. Verify each against the FORM or WORKFLOW that SETS")
    print("  it — never against another rule, which may carry the same mistake.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
