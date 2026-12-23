#!/usr/bin/env python3
"""
build-skills.py — assemble one skill per part: authored doctrine + generated traps.

A SKILL HAS TWO REGIONS, AND THAT IS THE WHOLE DESIGN
  above the BEGIN marker : AUTHORED. The doctrine for this part — what the thing
                           IS on this platform, what depends on what, and how it
                           betrays you. Written by hand, preserved VERBATIM by
                           every run of this script.
  below the BEGIN marker : GENERATED. The traps for this part, from
                           schemas/platform-traps.yaml, ordered by how far they
                           can be trusted, and checksummed.

Why split them rather than pick one: a doctrine written BESIDE a register drifts
from it — this plugin has already paid for that once, when a duplicated command
drifted and taught a wrong database tenant for months. But a register with no
doctrine is a reference card: complete, and unread. So the prose stays human and
the facts stay machine-guaranteed, and neither can quietly become the other.

WHAT A SKILL IS NOT
It is not the agent. The agent holds the METHOD — which probes to run, what to
ask the consultant, what blocks. A skill holds what REIS does, and would still be
true if you configured the product by hand in the UI.

ORDERING IS DELIBERATE: decompile-proven, then verified-here, then
observed-elsewhere. A reader who stops early has read the most trustworthy
material, not the alphabetically first.

Usage:
  python scripts/build-skills.py [--check]

  --check  exit 1 if a skill is missing, or its GENERATED section is stale
           (for CI and the plugin self-check). Never writes.
"""
import hashlib
import sys
from pathlib import Path

import yaml

PLUGIN = Path(__file__).resolve().parent.parent
REGISTER = PLUGIN / "schemas" / "platform-traps.yaml"
INDEX = PLUGIN / "_index.yaml"
SKILLS = PLUGIN / "skills"

BEGIN = ("<!-- BEGIN GENERATED — traps from schemas/platform-traps.yaml. "
         "Everything ABOVE is authored: edit it freely. -->")
SUM = "<!-- register-checksum: %s -->"

ORDER = {"decompile-proven": 0, "verified-here": 1, "observed-elsewhere": 2}

PROV_NOTE = {
    "decompile-proven":
        "read out of the build's bytecode — the strongest claim in this file",
    "verified-here":
        "re-run against THIS install, with the date and what was measured",
    "observed-elsewhere":
        "measured on ANOTHER 5.3.0 install and NOT verified here — a thing to "
        "CHECK, never a thing to assert to a client",
}

SEED = """---
name: {pid}
description: Platform behaviour governing {label} on REIS 5.3.0 — what the product does, independent of how this plugin builds it
part: {pid}
---

# {label}

> TO BE AUTHORED. This region is the doctrine for this part: what the thing IS on
> this platform, what depends on what, and how it fails silently. It is preserved
> verbatim across regeneration — write it once, and freely.

"""


def register():
    return yaml.safe_load(REGISTER.read_text(encoding="utf-8"))


def checksum():
    # Hash LINE-ENDING-NORMALISED bytes, never the raw file. .gitattributes pins
    # *.yaml to eol=lf, so a worktree holding CRLF stamps a checksum that can
    # NEVER match a normalised checkout: the suite then passes for whoever
    # stamped it and fails for everyone else, on identical content. A check that
    # fails permanently is worse than no check — the next real staleness reads as
    # the same known noise and gets waved through.
    return hashlib.sha256(
        REGISTER.read_bytes().replace(b"\r\n", b"\n")
    ).hexdigest()[:16]


def parts_with_traps():
    idx = yaml.safe_load(INDEX.read_text(encoding="utf-8"))
    out = []
    for key in ["parts"] + [k for k in idx if k.startswith("parts_")]:
        for p in idx.get(key) or []:
            if p.get("traps"):
                out.append(p)
    return out


def authored_region(path, part):
    """Whatever sits above the BEGIN marker, or a seed to fill in.

    Preserved VERBATIM. This is the half a human writes and rewrites; if the
    generator ever rewrote it, nobody would trust it enough to put real work
    there.
    """
    if path.exists():
        text = path.read_text(encoding="utf-8")
        if BEGIN in text:
            return text.split(BEGIN)[0].rstrip() + "\n\n"
    return SEED.format(pid=part["id"], label=part.get("label", part["id"]))


def generated_region(part, traps, csum):
    mine = [t for t in traps if t["id"] in set(part["traps"])]
    mine.sort(key=lambda t: (ORDER.get(t["provenance"], 9), t["id"]))

    by_prov = {}
    for t in mine:
        by_prov.setdefault(t["provenance"], []).append(t["id"])

    L = [BEGIN, SUM % csum, "", "## The traps, and how far to trust each one", ""]
    L += ["| tier | count | means |", "|---|---|---|"]
    for prov in sorted(by_prov, key=lambda p: ORDER.get(p, 9)):
        L.append(f"| `{prov}` | {len(by_prov[prov])} | {PROV_NOTE.get(prov, '')} |")
    L += ["",
          "A 5.3.0 build is not automatically the same install. Where a trap carries a "
          "`check`, run it before repeating the claim to a client.",
          "",
          f"### The {len(mine)} traps governing this part"]

    for t in mine:
        L += ["", f"#### {t['id']} — `{t['provenance']}`", "",
              f"**Rule.** {t['rule']}"]
        if t.get("verified"):
            L += ["", f"**Verified here.** {t['verified']}"]
        if t.get("finding_here"):
            L += ["", f"**On this install.** {t['finding_here']}"]
        L += ["", f"**Why.** {t['why']}", "", f"**Check.** {t['check']}"]

    L += ["", "---", "",
          "Every platform surprise this delivery pays for belongs in "
          "`schemas/platform-traps.yaml`, in the same shape, so the next delivery "
          "inherits the debugging instead of repeating it. Then re-run "
          "`scripts/build-skills.py` — the doctrine above is untouched by it.",
          ""]
    return "\n".join(L)


def main():
    check_only = "--check" in sys.argv
    csum = checksum()
    traps = register()["aml"]
    SKILLS.mkdir(exist_ok=True)

    stale = []
    for part in parts_with_traps():
        path = SKILLS / (part["id"] + ".md")
        authored = authored_region(path, part)
        body = authored + generated_region(part, traps, csum)
        if check_only:
            if not path.exists():
                stale.append(f"{path.name}: missing")
            elif path.read_text(encoding="utf-8") != body:
                # Only the GENERATED half can be stale: authored_region() carries
                # the authored half through unchanged, so a difference here is
                # always the register having moved or that section being edited.
                stale.append(f"{path.name}: generated section is stale — the register "
                             f"changed, or that section was hand-edited")
            continue
        path.write_text(body, encoding="utf-8")
        print(f"  {path.name:<24} {len(set(part['traps'])):>2} trap(s)   "
              f"authored {len(authored):>5}B + generated {len(body) - len(authored):>6}B")

    if check_only:
        if stale:
            print("generated skills are out of date:")
            for s in stale:
                print(f"  - {s}")
            print("run: python scripts/build-skills.py")
            sys.exit(1)
        print("generated skills are in sync with the register")
    else:
        print(f"\n  register checksum {csum}")


if __name__ == "__main__":
    main()
