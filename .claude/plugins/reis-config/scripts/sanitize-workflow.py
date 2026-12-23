#!/usr/bin/env python3
"""
sanitize-workflow.py — turn an exported BPMN into a catalogue entry.

    python sanitize-workflow.py <exported.bpmn20.xml> --pattern WF_KYC_EER_2 \
        --replace "<reviewer role>={{ROLE_DECISION_LEVEL_1}}" \
        --replace "compliance@x.example={{MAIL_TO}}" \
        [-o <catalogue dir>] [--check-only]

An EXPORT is byte-for-byte evidence of one install (see export-workflows.py). A
CATALOGUE ENTRY is a reference example that ships to other consultants. Those are
different things, and the difference is client data: role names, mail recipients
and process names belong to the engagement they came from.

So this does two jobs, and the second is the important one:
  1. apply the substitutions you name, and
  2. REFUSE TO WRITE if anything client-shaped survives.

WHAT IS KEPT VERBATIM, ON PURPOSE
  activiti:delegateExpression   ${acceptCustomerV2}, ${scheduleRecertificationV2}...
  activiti:customType           acceptCustomer, blocCustomer, setAlertsToCompleted...
  activiti:taskListener         ${onboardingListener}, ${customerAuditListener}...
  activiti:formKey              when it is a CATALOGUE form code (<opinion form code>, <decision form code>,
                                <complement form codes>), which is product, not client
  timers, listeners, gateways, and the whole BPMNDiagram layout
These are REIS product vocabulary. They are the reason a catalogue is worth having
at all: the agent is told never to invent a delegateExpression, and this is where
it learns which ones exist. Stripping them would leave a shape with no substance.

WHAT A PLACEHOLDER MEANS
  {{LIKE_THIS}} marks a value the SFD supplies for the client at hand. If someone
  injects a catalogue entry unchanged, the placeholder does NOT resolve and the
  process fails loudly — which is the intended outcome. A catalogue entry is never
  the thing you deploy.

EXIT CODES
  0  written (or --check-only found nothing)
  1  client-shaped content survived — nothing written
  2  could not run
"""

import argparse
import re
import sys
from datetime import datetime
from pathlib import Path

REPO = Path(__file__).resolve().parents[4]
DEFAULT_OUT = REPO / ".claude/knowledge/kyc-reference/workflows/xml"

# Anything matching these in the OUTPUT blocks the write. Deliberately broad: a
# false positive costs one --replace, a miss ships a client's data onward.
LEAK_PATTERNS = [
    (r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", "an email address"),
    (r"\b(?:\d{1,3}\.){3}\d{1,3}\b", "an IP address"),
    (r"https?://(?!(?:www\.)?(?:omg\.org|activiti\.org|w3\.org))[^\s\"<]+", "a non-standard URL"),
]

# Product namespaces and expressions are never leaks, whatever else matches.
ALLOW_SUBSTRINGS = ["omg.org", "activiti.org", "w3.org"]


def check_leaks(xml, extra_terms):
    found = []
    for pat, what in LEAK_PATTERNS:
        for hit in sorted(set(re.findall(pat, xml))):
            if any(a in hit for a in ALLOW_SUBSTRINGS):
                continue
            found.append(f"{what}: {hit}")
    for term in extra_terms:
        if term and re.search(re.escape(term), xml, re.I):
            found.append(f"blocked term: {term}")
    return found


def attr_values(xml, attr):
    return sorted(set(re.findall(rf'{attr}="([^"]*)"', xml)))


def main():
    ap = argparse.ArgumentParser(description="Sanitize an exported BPMN into a catalogue entry.")
    ap.add_argument("source", help="an exported *.bpmn20.xml (from export-workflows.py)")
    ap.add_argument("--pattern", required=True,
                    help="catalogue pattern name, e.g. WF_KYC_EER_2 — also names the file "
                         "and replaces the <process id>")
    ap.add_argument("--replace", action="append", default=[], metavar="FROM=TO",
                    help="literal substitution; repeatable. Use {{PLACEHOLDER}} as TO")
    ap.add_argument("--block", action="append", default=[], metavar="TERM",
                    help="fail if TERM survives (e.g. the client short code); repeatable")
    ap.add_argument("--describe", default="", help="one line for the provenance header")
    ap.add_argument("--note", action="append", default=[], metavar="TEXT",
                    help="extra line in the header — use for findings about the source "
                         "process (e.g. why it fails a validator). Repeatable.")
    ap.add_argument("-o", "--out", metavar="DIR", help=f"default: {DEFAULT_OUT}")
    ap.add_argument("--check-only", action="store_true",
                    help="report what would leak or change; write nothing")
    args = ap.parse_args()

    src = Path(args.source)
    if not src.exists():
        print(f"ERROR: {src} not found", file=sys.stderr)
        return 2
    xml = src.read_text(encoding="utf-8")
    original_pid = (re.search(r'<process\b[^>]*\bid="([^"]+)"', xml) or [None, "?"])[1]

    # ---- substitutions -------------------------------------------------
    applied, missed = [], []
    for spec in args.replace:
        if "=" not in spec:
            print(f"ERROR: --replace needs FROM=TO, got {spec!r}", file=sys.stderr)
            return 2
        frm, to = spec.split("=", 1)
        n = xml.count(frm)
        if n == 0:
            missed.append(frm)
            continue
        xml = xml.replace(frm, to)
        applied.append((frm, to, n))

    # The process id identifies the pattern in a catalogue, not the engagement.
    if original_pid and original_pid != args.pattern:
        xml = re.sub(rf'(<process\b[^>]*\bid=")({re.escape(original_pid)})(")',
                     rf'\1{args.pattern}\3', xml, count=1)
        applied.append((f"<process id> {original_pid}", args.pattern, 1))

    print(f"source : {src}")
    print(f"pattern: {args.pattern}   (was process id '{original_pid}')")
    print()
    if applied:
        print("substitutions applied:")
        for frm, to, n in applied:
            print(f"  {n:>3}x  {frm[:44]:<46} -> {to}")
    if missed:
        print("\n  ! not found in the source (check the spelling, or it is already clean):")
        for m in missed:
            print(f"      {m}")

    # ---- what is being KEPT, stated so it is a decision, not an oversight ----
    print("\nkept verbatim (REIS product vocabulary — the point of the catalogue):")
    for label, attr in (("delegateExpression", "activiti:delegateExpression"),
                        ("customType", "activiti:customType"),
                        ("formKey", "activiti:formKey"),
                        ("candidateGroups", "activiti:candidateGroups")):
        vals = attr_values(xml, attr)
        if vals:
            print(f"  {label:20} {', '.join(vals)[:110]}")

    # ---- leak gate -----------------------------------------------------
    leaks = check_leaks(xml, args.block)
    if leaks:
        print("\nBLOCKED — client-shaped content survived, nothing written:")
        for l in leaks:
            print(f"  {l}")
        print("\nAdd a --replace for each, then run again.")
        return 1
    print("\nleak check: clean")

    if args.check_only:
        print("--check-only: nothing written.")
        return 0

    # ---- provenance header ---------------------------------------------
    header = (
        f"<!--\n"
        f"  CATALOGUE ENTRY — {args.pattern}\n"
        f"  {args.describe or 'Reference example of this standard KYC workflow pattern.'}\n"
        f"\n"
        f"  REFERENCE ONLY. Never inject this. The process that gets injected is\n"
        f"  authored from the client's SFD (sheets 5.1 / 6.2 / 7.3).\n"
        f"\n"
        f"  Read it for: Activiti element syntax, the real delegateExpression and\n"
        f"  taskListener vocabulary, gateway/timer structure, and how a pattern of\n"
        f"  this grade is actually shaped.\n"
        f"\n"
        # No literal double-brace token here: it would show up in every scan for
        # placeholders and read as one more value someone forgot to fill in.
        f"  Double-brace tokens mark values the SFD supplies. They do not resolve —\n"
        f"  deploying this unchanged fails loudly, which is intended.\n"
        f"\n"
        + "".join(f"  NOTE: {n}\n" for n in args.note)
        + ("\n" if args.note else "")
        + f"  Derived from a deployed process, sanitized by scripts/sanitize-workflow.py\n"
        f"  on {datetime.now().strftime('%Y-%m-%d')}. Client values removed; product\n"
        f"  vocabulary kept verbatim.\n"
        f"-->\n"
    )
    decl = re.match(r"^\s*<\?xml[^>]*\?>\s*", xml)
    xml = (decl.group(0).rstrip() + "\n" + header + xml[decl.end():]) if decl else header + xml

    out_dir = Path(args.out).resolve() if args.out else DEFAULT_OUT
    out_dir.mkdir(parents=True, exist_ok=True)
    dest = out_dir / f"{args.pattern}.bpmn20.xml"
    dest.write_text(xml, encoding="utf-8", newline="")
    print(f"\nwrote {dest}  ({len(xml)} bytes)")
    print("Validate it like any BPMN:  bash .claude/validators/validate-bpmn.sh "
          f"{dest}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
