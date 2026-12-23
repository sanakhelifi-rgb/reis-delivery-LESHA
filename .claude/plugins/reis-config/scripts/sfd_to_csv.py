#!/usr/bin/env python3
"""
sfd_to_csv.py — Olfa SFD .xlsx  ->  injector input files (deterministic parts)

WHERE THIS SITS
---------------
    SFD .xlsx  --sfd_read.py-->  part slice  --THIS SCRIPT-->  csv/*.csv
                                                                   |
                                                        inject-<part>.py --> DB

One subcommand per config part, mirroring inject-*.py so the two halves of a
part read the same way:

    python sfd_to_csv.py risk   <sfd.xlsx> -o modules/kyc/generated/<CLIENT>
    python sfd_to_csv.py lov    <sfd.xlsx> -o ...
    python sfd_to_csv.py roles  <sfd.xlsx> -o ...
    python sfd_to_csv.py queues <sfd.xlsx> -o ...
    python sfd_to_csv.py workflows <sfd.xlsx> -o ...      # recertification CSV only

WHY ONLY SOME PARTS
-------------------
Parts whose SFD sheets map mechanically onto CSV rows are emitted HERE, because
routing ~1,600 RSK_Lists rows through a model to be retyped is slow and invites
transcription errors. Parts that need judgement — FormIO JSON, report SQL, BPMN
— are authored by their agent instead. `_index.yaml` records which is which
(`generator.mode`: script | agent | mixed).

DETERMINISTIC IS NOT UNSUPERVISED
---------------------------------
Whatever this script emits still goes through the part's agent review stage: the
agent re-reads the SFD sheets independently and audits these files (row counts,
cross-part invariants, spot checks). A script pointed at the wrong sheet, or one
that silently drops rows, must be caught there. A discrepancy BLOCKS.

CLIENT-AGNOSTIC
---------------
No client code, label or value appears in this file. Everything comes from the
SFD in front of it. The output directory carries the client name; the logic does
not know it.
"""

import argparse
import csv
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sfd_read  # noqa: E402
import aml_vocab  # noqa: E402

PLUGIN_VERSION = "2.0.0"

# The module being generated, set by main() from --module before an emitter runs.
# WHY THIS EXISTS: emit_reports used to infer the module from the OUTPUT PATH, so
# generating anywhere other than modules/<module>/generated/... silently fell back
# to the default and stamped the wrong report.type — `--module tm` was accepted on
# the command line and then ignored. A live regression run into a scratch
# directory produced type 'kyc' for eight AML reports, which injects perfectly and
# leaves every one of them invisible in the AML module.
_MODULE = None


# ==================================================================
# Output helpers
# ==================================================================

def write_csv(out_dir, filename, header, rows, dry_run=False):
    """Write one injector input file. `header` is the exact column list the
    matching inject-*.py expects — see _index.yaml `artifacts[].header`.

    Rows are dicts; missing keys become empty strings rather than raising, so a
    partially-filled SFD produces a reviewable file instead of a stack trace.
    """
    path = Path(out_dir) / filename
    if dry_run:
        print(f"  [dry-run] would write {path}  ({len(rows)} rows)")
        return path, len(rows)

    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=header, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow({k: ("" if r.get(k) is None else r.get(k)) for k in header})
    print(f"  wrote {path}  ({len(rows)} rows)")
    return path, len(rows)


def write_provenance(out_dir, part, sfd_path, artifacts, notes=None, dry_run=False,
                     module=sfd_read.DEFAULT_MODULE):
    """Record WHAT this run was built from, so staleness is detectable later.

    Deliberately a sidecar file and NOT '#' comments inside the CSVs: the
    injectors' readers do not skip comment lines, so a commented CSV would break
    injection. See _index.yaml paths.provenance.

    The agent stage appends `confluence_pages` and `tables_verified` after its
    MCP grounding — this script only records what it can prove itself.
    """
    sfd = Path(sfd_path)
    prov = {
        "part": part,
        "module": module,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "generated_by": f"sfd_to_csv.py ({PLUGIN_VERSION})",
        "sfd": {
            "file": str(sfd),
            "sheets_read": sfd_read.parts_for(module)[part]["sheets"],
            "mtime": datetime.fromtimestamp(sfd.stat().st_mtime, timezone.utc)
                     .isoformat(timespec="seconds") if sfd.exists() else None,
        },
        "reis": _project_reis(),
        "artifacts": artifacts,
        "confluence_pages": None,   # filled in by the agent review stage
        "tables_verified": None,    # filled in by the agent review stage
        "notes": notes or [],
    }
    path = Path(out_dir) / f"_provenance.{part}.json"
    if dry_run:
        print(f"  [dry-run] would write {path}")
        return path
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(prov, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"  wrote {path}")
    return path


def _project_reis():
    """Read the reis block from PROJECT.yaml, walking up from cwd.

    Returns {} rather than raising when it cannot be found — the caller reports
    the gap; a missing version must not silently look like a resolved one.
    """
    try:
        import yaml
    except ImportError:
        return {}
    here = Path.cwd().resolve()
    for base in [here, *here.parents]:
        pj = base / "PROJECT.yaml"
        if pj.exists():
            try:
                doc = yaml.safe_load(pj.read_text(encoding="utf-8")) or {}
            except Exception:
                return {}
            r = doc.get("reis") or {}
            return {"version": r.get("version"),
                    "db_schema_version": r.get("db_schema_version")}
    return {}


# ==================================================================
# Per-part emitters
#
# Each returns the list of {file, rows} it produced. Implemented one part at a
# time; each is landed together with its /config:<part> command so the emitter
# is never shipped without the review stage that supervises it.
# ==================================================================

def emit_risk(data, out_dir, dry_run=False):
    """Risk model: levels (3.1), entities (3.2), graded values (RSK_Lists).

    Two shape facts about the SFD that drive this:

    1. Sheet 3.2 carries ONE ROW PER (entity x form) binding, so the same entity
       appears repeatedly — e.g. `branch` once for PP and once for PM. Distinct
       risk entities are the distinct `form_field_key` values.

    2. RSK_Lists is a POOL of graded value lists, addressed by an entity's
       `values_sheet`. A list nobody references is simply not emitted. That is
       how a retired risk factor is expressed: drop its row from 3.2 and its
       values stop being configured — no special-casing here, no client names.

       The flip side is the dangerous case: a consultant who forgets an entity
       row in 3.2 silently loses that entity's entire value list. So every
       unreferenced list is REPORTED as a warning for the review stage.
    """
    import collections

    levels_in = data.get("risk_levels") or []
    entities_in = data.get("risk_entities") or []
    values_in = data.get("risk_values") or []
    warnings = []

    # ---- 01 levels -------------------------------------------------------
    level_rows = [{
        "name": lv.get("code"),
        "label": lv.get("label_fr") or lv.get("code"),
        "risk_level_start": lv.get("range_start"),
        "risk_level_end": lv.get("range_end"),
        "risk_level_value": lv.get("level_value"),
        "color": lv.get("color"),
    } for lv in levels_in]
    level_names = {r["name"] for r in level_rows}

    # bands must be contiguous half-open: end[N] == start[N+1].
    # A forcing-only level (start == end) sits outside the ladder — exclude it
    # before checking, or it reads as a false gap.
    ladder = sorted((r for r in level_rows
                     if r["risk_level_start"] != r["risk_level_end"]),
                    key=lambda r: (r["risk_level_start"] or 0))
    for a, b in zip(ladder, ladder[1:]):
        if a["risk_level_end"] != b["risk_level_start"]:
            warnings.append(
                f"risk bands not contiguous: {a['name']} ends {a['risk_level_end']} "
                f"but {b['name']} starts {b['risk_level_start']}")

    # ---- 02 entities -----------------------------------------------------
    entity_rows, spec = [], {}
    for e in entities_in:
        key = e.get("form_field_key") or e.get("name")
        if not key or key in spec:
            continue                       # dedupe the per-form repetitions
        spec[key] = e
        entity_rows.append({
            "name": key,                   # MUST equal the form field key (invariant 1)
            "label": e.get("name") or e.get("label_fr") or key,
            "coef": float(e.get("weight") if e.get("weight") is not None else 1.0),
            # enumerated = graded against a value list; interval = numeric bands
            "format": "enumerated" if e.get("values_sheet") else "interval",
        })

    # ---- 03 values -------------------------------------------------------
    pool = collections.defaultdict(list)
    for v in values_in:
        pool[v.get("entity_name")].append(v)

    value_rows, referenced = [], set()
    for row in entity_rows:
        if row["format"] != "enumerated":
            continue
        src = spec[row["name"]].get("values_sheet") or row["name"]
        referenced.add(src)
        graded = pool.get(src, [])
        if not graded:
            warnings.append(
                f"entity '{row['name']}' expects value list '{src}' but RSK_Lists has none")
        for v in graded:
            lvl = v.get("risk_level")
            if lvl not in level_names:
                warnings.append(
                    f"value '{v.get('value_code')}' of '{row['name']}' has risk level "
                    f"'{lvl}', which is not declared in 3.1")
            value_rows.append({
                "name": v.get("label_fr") or v.get("value_code"),
                "value": v.get("value_code"),
                "entity": row["name"],
                "risk_level": lvl,
                "risk_entity_type": "enumerated",
            })

    # `format` and `risk_entity_type` are ASSUMED to be 'enumerated' above, because
    # sheet 3.2 has no format column filled on any SFD seen so far. That assumption
    # is fine for a value-list factor and WRONG for a factor scored by range, and it
    # fails silently: the value resolves by level lookup instead of by its own score.
    # Report it rather than let it pass as a client decision.
    blank_format = [r["name"] for r in entity_rows if not (r.get("format") or "").strip()
                    or r.get("format") == "enumerated"]
    if blank_format:
        warnings.append(
            f"{len(blank_format)} factor(s) were written as format='enumerated' because 3.2 "
            f"states no format: {', '.join(blank_format[:6])}"
            + (f" (+{len(blank_format) - 6} more)" if len(blank_format) > 6 else "")
            + ". Confirm none of them is scored BY RANGE — an interval factor cannot be "
              "expressed by this part and must not be emitted as enumerated.")

    for unused in sorted(k for k in pool if k and k not in referenced):
        warnings.append(
            f"RSK_Lists list '{unused}' ({len(pool[unused])} values) is referenced by no "
            f"entity in 3.2 — intentional if the factor is retired, a MISSING ENTITY ROW if not")

    # ---- write -----------------------------------------------------------
    artifacts = []
    for fname, header, rows in (
        ("csv/01-risk-levels.csv",
         ["name", "label", "risk_level_start", "risk_level_end", "risk_level_value", "color"],
         level_rows),
        ("csv/02-risk-entities.csv", ["name", "label", "coef", "format"], entity_rows),
        ("csv/03-risk-values.csv",
         ["name", "value", "entity", "risk_level", "risk_entity_type"], value_rows),
    ):
        _, n = write_csv(out_dir, fname, header, rows, dry_run=dry_run)
        artifacts.append({"file": fname, "rows": n})

    if warnings:
        print(f"\n  {len(warnings)} thing(s) for the review stage to check:")
        for w in warnings:
            print(f"    - {w}")

    return artifacts, warnings


def _slug(text):
    """FORM_NAME -> form-name. Used for the form code when there is no
    REIS-conventional name for it."""
    out = []
    for ch in str(text or "").strip().lower():
        out.append(ch if ch.isalnum() else "-")
    slug = "".join(out)
    while "--" in slug:
        slug = slug.replace("--", "-")
    return slug.strip("-")


# Customer-form ENUMS by entity_type. Codes are NOT here on purpose.
#
# This used to be a _FORM_CONVENTION table that also supplied the CODE, forcing
# every client's individual onboarding form to `<individual onboarding code>` on the
# claim that it is "a REIS convention at every client". THAT WAS WRONG, and it was
# the one place the pipeline overrode the SFD with a built-in value.
# NO CODE IS A CONVENTION — the code comes from the SFD, for every form, always.
# Getting this wrong is expensive precisely because `code` is the upsert key: on a
# client whose form is called anything else, the emitted code matches nothing and
# injection CREATES A SECOND FORM instead of updating the real one.
#
# entity_type and type ARE product enums (REIS defines the numbers, the client
# does not), so they stay mapped here.
_CUSTOMER_FORM_ENUMS = {
    "PP": (1, 0),      # individual   -> entity_type 1, type 0 (onboarding)
    "PM": (2, 0),      # organization -> entity_type 2, type 0
}

# non-customer form categories -> forms.type  (entity_type is always 0)
# Verified against the live install 2026-07-29:
#   type 1 = workflow TASK form   (EER: <opinion form code>, <decision form code>, form_comp_*; recert)
#   type 2 = report input form    (<date-range input form code>)
#   type 8 = alert QUEUE form     (<a code containing a space>, <another code with a space>) — the opinion
#           forms shown on a post-scan alert queue, NOT ordinary task forms
_FORM_TYPE_BY_CATEGORY = {
    "workflow_eer": 1,
    "workflow_scan": 8,          # queue/alert opinion forms
    "workflow_recertification": 1,
    "report": 2,
}


def emit_forms(data, out_dir, dry_run=False):
    """Forms: the two MANIFESTS only. The FormIO JSON itself is authored by
    forms-agent — laying out panels, conditionals and select endpoints is
    judgement, not transcription.

    forms-manifest.csv          which JSON file is which form, and its enums
    form-calculated-values.csv  sheet 4.3 -> the calculated_form_value rows

    entity_type is 0=non-customer, 1=individual, 2=organization. NOT the old
    0=PP/1=PM — verified live: 12 forms sit at 0 (workflow task and report
    input forms), 1 at 1, 1 at 2.

    ON FORM CODES: `code` is the DB upsert key, so changing it does not rename a
    form — it CREATES A SECOND ONE. EVERY form's code therefore comes from the
    SFD, verbatim, with no exception: customer forms used to be overridden with a
    built-in "convention" code, which is exactly how a duplicate gets created on a
    client that names its forms differently. Only the FILE name is slugified,
    since that is ours to choose.

    Because a wrong code duplicates rather than fails, the review stage must
    compare every emitted code against the live `forms` table and align the SFD
    before injecting.
    """
    forms_in = data.get("forms") or []
    cfm_in = data.get("customer_field_mapping") or []
    warnings = []

    # ---- forms-manifest --------------------------------------------------
    manifest, code_by_sfd_name = [], {}
    for f in forms_in:
        sfd_name = f.get("name")
        category = (f.get("category") or "").strip()
        etype_raw = f.get("entity_type")

        enums = _CUSTOMER_FORM_ENUMS.get(etype_raw) if category == "kyc" else None
        if enums:
            # CUSTOMER FORM. The code is the SFD's name, exactly like every other
            # form — verbatim, not slugified, because REIS codes are whatever was
            # typed in the UI. Only the enums are supplied here.
            entity_type, ftype = enums
            # THE CODE IS DECLARED BY THE SFD. Sheet 4.2's first column is
            # `Code KYC FORM` and this is its value — sfd_read stores it under the
            # key `name`, which reads misleadingly but is the declared CODE, not a
            # sheet name. So it is authoritative and taken verbatim.
            code = str(sfd_name or "").strip()
            # There is no FORM display-name column though (`Field Name` is per
            # field), so the human-readable name can only be derived from the code.
            display = str(sfd_name or code).replace("_", " ").title()
            warnings.append(
                f"customer form '{code}': code taken from 4.2 `Code KYC FORM` (authoritative); "
                f"display name '{display}' DERIVED, as 4.2 has no form-name column. `code` is "
                f"the UPSERT KEY — if the install calls this form something else, injecting "
                f"CREATES A SECOND FORM instead of updating it. Check "
                f"`SELECT code, name FROM forms WHERE type = 0`: align the SFD if the codes "
                f"differ, and keep the live name if it is the better one")
        else:
            # Non-customer forms take the SFD's code VERBATIM — not slugified.
            # `code` is the upsert key, and REIS codes are whatever was typed in
            # the UI, spaces included ("<a code containing a space>", "<another code with a space>"). Slugging
            # them produced `form-analyste`, which matches nothing and would have
            # created a duplicate form. The SFD therefore carries the real code.
            # Only the FILE name is slugified, since that is ours to choose.
            code = str(sfd_name or "").strip()
            # Sheet 4.2 has no display-name column, so the human-readable name can
            # only be DERIVED from the code. That is a downgrade whenever someone
            # set a better name in the REIS UI: regenerating turns
            # "KYC Recertification Review" back into "Recert", and injection would
            # apply that rename silently. Flag it so the review stage checks the
            # live name before injecting rather than discovering it in the UI.
            display = str(sfd_name or code).replace("_", " ").title()
            warnings.append(
                f"form '{code}': the display name '{display}' was DERIVED from the code "
                f"(4.2 has no name column). If the install already shows a better name, "
                f"injecting this would RENAME it — check `SELECT code, name FROM forms` "
                f"and keep the live name if it is the good one")
            entity_type = 0
            ftype = _FORM_TYPE_BY_CATEGORY.get(category)
            if ftype is None:
                ftype = 1
                warnings.append(
                    f"form '{sfd_name}' has category '{category}', which maps to no known "
                    f"forms.type — defaulted to 1 (workflow task); confirm this is right")
            if category == "kyc":
                warnings.append(
                    f"form '{sfd_name}' is a customer (kyc) form but its entity_type is "
                    f"'{etype_raw}' — expected PP or PM, so it was emitted as non-customer (0)")

        if code in code_by_sfd_name.values():
            warnings.append(f"two SFD forms resolve to the same code '{code}' — "
                            f"they would overwrite each other on injection")
        code_by_sfd_name[sfd_name] = code

        n_fields = sum(len(s.get("fields") or []) for s in (f.get("sections") or []))
        if n_fields == 0:
            warnings.append(f"form '{sfd_name}' declares no fields — nothing to render")

        manifest.append({
            "file": f"{_slug(code)}.formio.json",
            "code": code,
            "name": display,
            "entity_type": entity_type,
            "type": ftype,
        })

    # ---- form-calculated-values -----------------------------------------
    calc = []
    for m in cfm_in:
        code = code_by_sfd_name.get(m["form"])
        if not code:
            warnings.append(
                f"4.3 maps fields for form '{m['form']}', which is not declared in 4.2 — "
                f"the mapping cannot be attached to any form and was skipped")
            continue
        calc.append({
            "form_code": code,
            "name": m["customer_column"],       # physical `customers` column
            "calculated_value": m["logical_name"],  # logical name the engine scores
            "priority": 0,
        })

    dupes = {}
    for r in calc:
        dupes.setdefault((r["form_code"], r["name"]), 0)
        dupes[(r["form_code"], r["name"])] += 1
    for (fc, nm), n in dupes.items():
        if n > 1:
            warnings.append(f"'{nm}' is mapped {n} times on form '{fc}' — one column cannot "
                            f"carry two logical meanings on the same form")

    # ---- write -----------------------------------------------------------
    artifacts = []
    for fname, header, rows in (
        ("forms/forms-manifest.csv", ["file", "code", "name", "entity_type", "type"], manifest),
        ("forms/form-calculated-values.csv",
         ["form_code", "name", "calculated_value", "priority"], calc),
    ):
        _, n = write_csv(out_dir, fname, header, rows, dry_run=dry_run)
        artifacts.append({"file": fname, "rows": n})

    print("\n  The FormIO JSON files are NOT generated here — forms-agent authors them,")
    print("  one per `file` in the manifest above.")

    if warnings:
        print(f"\n  {len(warnings)} thing(s) for the review stage to check:")
        for w in warnings:
            print(f"    - {w}")

    return artifacts, warnings


def emit_lov(data, out_dir, dry_run=False):
    """LOV: flatten LOV_Lists into one row per (tag, value).

    A verified structural rule of REIS forms decides which selects need a LOV
    tag at all:
      * a NON-scored select fetches /lov/fetch/<tag>      -> needs a LOV tag
      * a SCORED select fetches /risk-value-items/...     -> needs a risk entity
    So a form field carrying `is_risk_entity` must NOT be expected in LOV_Lists,
    and a plain select MUST be. Both directions are checked here.
    """
    lov_in = data.get("lov") or []
    forms_in = data.get("forms") or []
    warnings = []

    rows, seen = [], set()
    for entry in lov_in:
        tag = entry.get("tag")
        values = entry.get("values") or []
        if not tag:
            continue
        if not values:
            warnings.append(f"LOV tag '{tag}' has no values — the dropdown would render empty")
        for v in values:
            code, label = v.get("code"), v.get("label_fr")
            if code is None or str(code).strip() == "":
                warnings.append(f"LOV tag '{tag}' has a value with no code — skipped")
                continue
            if (tag, code) in seen:
                warnings.append(f"LOV tag '{tag}' repeats value code '{code}'")
                continue
            seen.add((tag, code))
            rows.append({"tag": tag, "name": label or code, "value": code,
                         "translate": v.get("translate") or ""})

    # cross-check against what the forms actually fetch
    tags = {e.get("tag") for e in lov_in}
    for f in forms_in:
        for sec in f.get("sections") or []:
            for fld in sec.get("fields") or []:
                ref = fld.get("lov_reference")
                if not ref:
                    continue
                if fld.get("is_risk_entity"):
                    # scored -> risk-value endpoint, so a LOV tag is not required
                    continue
                if ref not in tags:
                    warnings.append(
                        f"form '{f.get('name')}' field '{fld.get('key')}' fetches LOV tag "
                        f"'{ref}', which LOV_Lists does not define — the dropdown will be empty")

    _, n = write_csv(out_dir, "csv/04-lov.csv",
                     ["tag", "name", "value", "translate"], rows, dry_run=dry_run)
    if warnings:
        print(f"\n  {len(warnings)} thing(s) for the review stage to check:")
        for w in warnings:
            print(f"    - {w}")
    return [{"file": "csv/04-lov.csv", "rows": n}], warnings


def emit_roles(data, out_dir, dry_run=False):
    """Roles: the CUSTOM roles only (05).

    REIS ships hundreds of type='Default' roles (RCS_*, SUBMENU_*, TECHNICAL_*,
    AgentKYC, ...). Those are product, not client config — never re-emit them.

    NOT EMITTED HERE: 06-role-composites.csv. Deciding which Default roles a
    custom role should aggregate is a mapping from sheet 10.2 SectionsAccess onto
    REIS's privilege catalogue — that is judgement and needs the live role list,
    so roles-agent authors it. See _index.yaml generator.agent_does.

    `technical`, `data_admin` and `home_page` are NOT expressed in the SFD. They
    are emitted at their safe defaults (false/false/blank) and flagged, so the
    review stage sets them deliberately instead of inheriting an accident.
    """
    roles_in = data.get("roles") or []
    warnings = []

    rows = []
    for i, r in enumerate(roles_in, start=1):
        name = r.get("code") or r.get("name")
        if not name:
            continue
        rows.append({
            "name": name,
            "type": "Custom",
            # BLANK, not false: the SFD does not express these, and blank means
            # "preserve whatever the install already has". Emitting false here
            # would strip data_admin/technical from existing roles on every run.
            "technical": "",
            "data_admin": "",
            "home_page": "",
            "priorite": i * 10,
            "application_type": "",
        })

    if rows:
        warnings.append(
            "technical / data_admin / home_page are not expressed in the SFD, so they are left "
            "BLANK — the injector preserves the installed value rather than defaulting to false. "
            "For a NEW role that means false/NULL, so set them deliberately: a system actor is "
            "normally technical=true, and a role administering reference data needs "
            "data_admin=true. Check the SectionsAccess sheet and the live install.")
        warnings.append(
            "priorite was assigned from SFD row order (10, 20, 30, ...). Confirm the intended "
            "ordering — it drives which role wins when a user holds several.")
    warnings.append(
        "06-role-composites.csv is NOT generated here: mapping SectionsAccess onto REIS "
        "Default roles needs the live role catalogue. The roles agent must author it.")

    _, n = write_csv(out_dir, "csv/05-roles.csv",
                     ["name", "type", "technical", "data_admin", "home_page",
                      "priorite", "application_type"], rows, dry_run=dry_run)
    print(f"\n  {len(rows)} custom role(s). REIS Default roles are never emitted.")
    if warnings:
        print(f"\n  {len(warnings)} thing(s) for the review stage to check:")
        for w in warnings:
            print(f"    - {w}")
    return [{"file": "csv/05-roles.csv", "rows": n}], warnings


def emit_segments(data, out_dir, dry_run=False):
    """AML segments: one `rules` row per segment (20).

    A SEGMENT IS A RULE. There is no standalone segment entity in REIS — the
    rule's NAME is the segment name, and `customers_categories` rows only appear
    once a segmentation SCAN has run. So 2.1 and 2.2 are joined here into one
    row per segment, and a segment missing either half is REPORTED, never
    emitted half-formed.

    Product constants (type=2, aml_entity_type, is_expression_language,
    builder_type) are NOT emitted: they are the same on every install and belong
    to the injector, not to a client's SFD. Only client values travel in the CSV.
    """
    segs = data.get("segments") or []
    crit = {c["code"]: c for c in (data.get("segment_criteria") or [])}
    warnings = []

    rows, missing_formula = [], []
    for s in segs:
        c = crit.get(s["code"])
        formula = (c or {}).get("formula") or ""
        if not formula.strip():
            missing_formula.append(s["code"])
            continue
        rows.append({
            "name": s["code"],
            "description": s.get("description") or s.get("label") or "",
            "code": formula,
            # DEPLOYED so the segment is operational as soon as it is injected.
            # In the UI only a TECHNICAL_CONFIG_VALIDATOR can reach this status,
            # and validated_by / validation_date stay NULL here because no human
            # reviewed the rule. Change to PENDING for any segment the client
            # wants formally validated before it takes effect.
            "status": "DEPLOYED",
            "validation_start_date": "",
            "validation_end_date": "",
        })

    orphan_criteria = sorted(set(crit) - {s["code"] for s in segs})
    if missing_formula:
        warnings.append(
            f"{len(missing_formula)} segment(s) in 2.1 have NO formula in 2.2 and were NOT "
            f"emitted ({', '.join(missing_formula)}). A segment without a criterion matches "
            f"nobody, and REIS reports no error for it.")
    if orphan_criteria:
        warnings.append(
            f"2.2 defines criteria for segment(s) absent from 2.1: {', '.join(orphan_criteria)}. "
            f"Either add them to 2.1 or remove the criteria.")
    if rows:
        warnings.append(
            "status is emitted as DEPLOYED, so the segments are operational the moment they "
            "are injected. In the UI only a TECHNICAL_CONFIG_VALIDATOR can set that status, "
            "and validated_by / validation_date stay NULL here — the audit trail shows no "
            "named approver. Set PENDING for any segment the client wants formally validated.")
        warnings.append(
            "validation_start_date / validation_end_date are BLANK; the injector defaults the "
            "end date to 2040-12-31 (the furthest year REIS accepts). The REIS UI prefills BOTH "
            "to today, which expires a rule the day it is created and makes every scan skip it "
            "silently.")
        warnings.append(
            "Injecting segments assigns NO customer. Segment membership is written only by a "
            "'Dynamic segmentation' scan (AML profiling > On-request profiling).")

    _, n = write_csv(out_dir, "csv/20-segments.csv",
                     ["name", "description", "code", "status",
                      "validation_start_date", "validation_end_date"], rows, dry_run=dry_run)
    print(f"\n  {len(rows)} segment(s) emitted as CLIENT_CATEGORY rules.")
    if warnings:
        print(f"\n  {len(warnings)} thing(s) for the review stage to check:")
        for w in warnings:
            print(f"    - {w}")
    return [{"file": "csv/20-segments.csv", "rows": n}], warnings


def emit_aml_queues(data, out_dir, dry_run=False):
    """AML queues (40) — the queue chain and its role grants.

    NOT EMITTED HERE: the queue RULES (5.5). They land in `rules` as type 13 in
    the LEGACY FRENCH grammar (si ... alors action ...), and the sheet states
    them as PROSE — "Affecter le statut Completed au case". Turning prose into
    that grammar is translation, not transcription, and a mistranslated rule
    injects cleanly and then never fires. The agent authors them.

    Case configs and access modes are also agent-authored: a case_config row is
    a VERSION, only one may be deployed per case type, so injecting one has to
    retire the previous one deliberately.
    """
    queues = data.get("queues") or []
    rules = data.get("queue_rules") or []
    configs = data.get("case_configs") or []
    modes = data.get("access_modes") or []
    task_forms = data.get("task_forms") or []
    warnings = []

    # VOCABULARY CHECK, at generation time and against the TEMPLATE's own LOV.
    # The CSV deliberately keeps the SFD's LABELS rather than integers: the CSV
    # is what the consultant reviews in the dry run, and "Active" is reviewable
    # where "0" is not. The injector resolves them through the same table, so a
    # value that passes here cannot surprise it later. Reporting every offending
    # cell in one pass beats aborting on the first, which is why nothing here
    # raises — injection is where refusing to write belongs.
    for q in queues:
        for field, key in (("case_type", "case_type"),
                           ("exiting_alert_status", "exiting_alert_status"),
                           ("exiting_alert_sub_status", "exiting_alert_sub_status"),
                           ("finish_button_mode", "finish_button_mode")):
            r = aml_vocab.resolve(field, q.get(key))
            if r.message:
                warnings.append(f"queue '{q.get('name')}': {r.message}")
    for m in modes:
        r = aml_vocab.resolve("access_mode", m.get("access_mode"))
        if r.message:
            warnings.append(
                f"access mode '{m.get('mode_name')}' / task '{m.get('task_name')}': {r.message}")

    rows = []
    for q in queues:
        rows.append({
            "name": q["name"],
            "case_type": q.get("case_type") or "",
            "roles": ";".join(q.get("roles") or []),
            "description": q.get("description") or "",
            "finish_button_mode": q.get("finish_button_mode") or "",
            "exiting_alert_status": q.get("exiting_alert_status") or "",
            "exiting_alert_sub_status": q.get("exiting_alert_sub_status") or "",
            "exclude_user": "true" if q.get("exclude_user") else "false",
            "validity": "",
            "next_queue": q.get("next_queue") or "",
            "exit_rule": q.get("exit_rule") or "",
            "exit_access_mode": q.get("exit_access_mode") or "",
            "is_enabled": "true" if q.get("is_enabled") else "false",
        })

    names = {q["name"] for q in queues}
    for q in queues:
        if q.get("next_queue") and q["next_queue"] not in names:
            warnings.append(
                f"queue '{q['name']}' points at next queue '{q['next_queue']}', which is not "
                f"in 5.4. If it does not exist on the install either, the chain dead-ends "
                f"there and REIS reports nothing.")
        if not (q.get("roles") or []):
            warnings.append(
                f"queue '{q['name']}' has no role. A queue with no role is invisible to "
                f"every user.")
    rule_names = {r["name"] for r in rules}
    for q in queues:
        if q.get("exit_rule") and q["exit_rule"] not in rule_names:
            warnings.append(
                f"queue '{q['name']}' names exit rule '{q['exit_rule']}', absent from 5.5.")

    # The four-eyes check. A chain where nobody is excluded is a chain where one
    # person can do both steps, which is the control silently not existing.
    chained = [q for q in queues if q.get("next_queue")]
    for q in chained:
        if not q.get("exit_access_mode"):
            warnings.append(
                f"queue '{q['name']}' hands off to '{q['next_queue']}' but names no exit "
                f"access mode. The case still moves, so the chain LOOKS right — but it "
                f"arrives carrying this queue's mode, so the next role opens it with the "
                f"previous role's permissions. Inverted, and nothing reports it.")
        if not q.get("exclude_user"):
            warnings.append(
                f"queue '{q['name']}' hands off to '{q['next_queue']}' but does NOT exclude "
                f"the user. The same person can then act as both maker and checker — the "
                f"four-eyes control would not exist. Confirm this is intended.")

    if configs:
        warnings.append(
            f"{len(configs)} case type version(s) in 5.6. A case_config row IS a version and "
            f"only ONE may be deployed per case type, so injecting these must retire whatever "
            f"is deployed now. The agent checks that and reports it.")
    if modes:
        starts = {}
        for m in modes:
            if m.get("start_mode"):
                starts.setdefault((m["case_type"], m.get("version")), set()).add(m["mode_name"])
        for key, s in starts.items():
            if len(s) > 1:
                warnings.append(
                    f"case type {key[0]} v{key[1]} declares {len(s)} start modes ({', '.join(sorted(s))}). "
                    f"Exactly one mode may be the start mode.")
    # 5.2 <-> 5.7 must agree. A task binds its form by CODE, and neither half of
    # a mismatch errors at injection: a task naming a missing form opens an
    # empty tab, and a form nothing names is simply never reachable.
    declared = {f["form_code"] for f in task_forms if f.get("form_code")}
    referenced = {m["form_code"] for m in modes if m.get("form_code")}
    for code in sorted(referenced - declared):
        warnings.append(
            f"task form code '{code}' is named on 5.7 but declared nowhere on 5.2. The task "
            f"would open a form that does not exist, and nothing reports it at run time.")
    for code in sorted(declared - referenced):
        warnings.append(
            f"task form '{code}' is declared on 5.2 but no 5.7 row names it. Either a task is "
            f"missing its form code, or the form is not used by this chain.")
    if referenced and not declared:
        warnings.append(
            "5.7 binds task forms but 5.2 is empty. On a queue-based client the forms ARE the "
            "task content, so this is an incomplete SFD, not the no-workflow model — ask the "
            "consultant for the field lists before generating anything.")

    warnings.append(
        "QUEUE RULES, CASE CONFIGS AND ACCESS MODES ARE NOT EMITTED AS INJECTABLE CSV HERE. 5.5 "
        "states its rules as prose and they must be translated into the legacy French rule "
        "grammar; 5.6/5.7 need the live task catalogue to resolve task names. The agent authors "
        "42/43/44/45 from the slices emitted here.")

    _, n = write_csv(out_dir, "csv/40-queues.csv",
                     ["name", "case_type", "roles", "description", "finish_button_mode",
                      "exiting_alert_status", "exiting_alert_sub_status", "exclude_user",
                      "validity", "next_queue", "exit_rule", "exit_access_mode",
                      "is_enabled"],
                     rows, dry_run=dry_run)
    artifacts = [{"file": "csv/40-queues.csv", "rows": n}]

    # The 5.2 slice, as the agent's worksheet — the same pattern indicators use.
    # NOT injectable: turning a field list into FormIO JSON is authoring, and the
    # agent does it with the live install in view.
    if task_forms:
        _, nf = write_csv(out_dir, "csv/46-task-forms-sfd.csv",
                          ["form_code", "entity_type", "role", "panel", "field_name",
                           "api_field", "field_type", "data_type", "format", "order",
                           "multivalue", "min_length", "max_length", "required", "hidden",
                           "disabled", "min_value", "max_value", "default_value",
                           "reference_lov"],
                          task_forms, dry_run=dry_run)
        artifacts.append({"file": "csv/46-task-forms-sfd.csv", "rows": nf})

    print(f"\n  {len(rows)} queue(s), {len(rules)} queue rule(s), {len(configs)} case "
          f"config(s), {len(modes)} access mode row(s), {len(task_forms)} task-form field(s) "
          f"across {len(declared)} form(s) read from the SFD.")
    if warnings:
        print(f"\n  {len(warnings)} thing(s) for the review stage to check:")
        for w in warnings:
            print(f"    - {w}")
    return artifacts, warnings


def emit_indicators(data, out_dir, dry_run=False):
    """AML indicators: emit the SFD slice ONLY (34), as the agent's worksheet.

    NONE OF THE FOUR INJECTOR CSVs ARE GENERATED HERE, deliberately. An indicator
    needs a threshold PARAMETER NAME (#MaxTotalAmount_X), a DEFAULT value, and
    DSL — and sheet 3.1/4.1 carry none of the three. `Code Seuil` (S_01_PP_LR) is
    a sheet-local code, not the REIS name the DSL resolves.

    Deriving those silently would put formulas into a client's install that the
    client never saw and nobody executed. So the agent proposes each parameter
    name for the consultant to confirm, authors the DSL against the reis-aml
    engine, and writes 30..33 itself. See _index.yaml generator.agent_does.
    """
    inds = data.get("indicators") or []
    ths = data.get("thresholds") or []
    warnings = []

    by_ind = {}
    for t in ths:
        by_ind.setdefault(t["indicator_code"], []).append(t)

    rows = []
    for i in inds:
        rows.append({
            "indicator_code": i["code"],
            "rule_name": i.get("rule_name") or "",
            "description": i.get("description") or "",
            "indicator_type": i.get("indicator_type") or "",
            "score": i.get("score") or "",
            "cumul": "true" if i.get("cumul") else "false",
            "cumul_period": i.get("cumul_period") or "",
            "frequency": i.get("frequency") or "",
            "threshold_rows": len(by_ind.get(i["code"], [])),
        })

    orphan = sorted(set(by_ind) - {i["code"] for i in inds})
    if orphan:
        warnings.append(
            f"4.1 has threshold rows for indicator(s) absent from 3.1: {', '.join(orphan)}.")
    no_th = [i["code"] for i in inds if not by_ind.get(i["code"])]
    if no_th:
        warnings.append(
            f"{len(no_th)} indicator(s) have NO threshold rows in 4.1 ({', '.join(no_th)}). "
            f"An indicator whose threshold never resolves cannot fire.")

    segs = sorted({t["segment"] for t in ths if t.get("segment")})
    warnings.append(
        f"4.1 covers {len(segs)} segment(s): {', '.join(segs)}. Reconcile against the "
        f"segments actually configured — a segment with no threshold row falls back to the "
        f"default, and a threshold row naming an unknown segment applies to nobody.")
    if ths and all(t.get("is_default") for t in ths):
        warnings.append(
            "EVERY row in 4.1 is flagged 'Seuil par Défaut = true'. REIS splits these in two: "
            "threshold_entity holds ONE default per parameter, threshold_entity_value holds the "
            "per-segment overrides. As written the sheet cannot express which value is the "
            "default, so the agent must propose one per parameter and have it confirmed.")
    warnings.append(
        "THE FOUR INJECTOR CSVs (30-thresholds, 31-threshold-values, 32-assignment-rules, "
        "33-indicators) ARE NOT GENERATED HERE. The parameter names, default values and DSL "
        "are not in the SFD; aml-indicators-agent proposes them, confirms the names with the "
        "consultant, and validates every formula against the engine before writing them.")

    _, n = write_csv(out_dir, "csv/34-indicators-sfd.csv",
                     ["indicator_code", "rule_name", "description", "indicator_type",
                      "score", "cumul", "cumul_period", "frequency", "threshold_rows"],
                     rows, dry_run=dry_run)
    print(f"\n  {len(rows)} indicator(s) and {len(ths)} threshold row(s) read from the SFD.")
    if warnings:
        print(f"\n  {len(warnings)} thing(s) for the review stage to check:")
        for w in warnings:
            print(f"    - {w}")
    return [{"file": "csv/34-indicators-sfd.csv", "rows": n}], warnings


# ---- queue enum maps -------------------------------------------------------
# Grounded on the live batch_queues rows (verified 2026-07-28, reference install):
# the 4 REIS-seeded Default queues carry type 0/1/2/4 per case_type, and the two
# custom KYC queues gave the status/confirmation pairings below.
# An unmapped label is WARNED, never guessed.
_QUEUE_CASE_TYPE = {
    "post-scan (screening alert)": ("KYC_SCREENING_ALERT", 0),
    "screening alert":             ("KYC_SCREENING_ALERT", 0),
    "transaction monitoring alert": ("TRANSACTION_MONITORING_ALERT", 1),
    "tfs alert":                   ("TFS_ALERT", 2),
    "ds alert":                    ("DS_ALERT", 4),
}
_QUEUE_ALERT_STATUS = {"active": 0, "completed": 1}
_QUEUE_SUB_STATUS = {"for verification": 2, "completed": 4}
_QUEUE_CONFIRMATION = {
    "aucune": None,
    "non": None,
    "oui avec commentaire facultatif": 0,
    "oui avec commentaire obligatoire": 1,
}


def _norm_label(v):
    return str(v or "").strip().lower()


def _as_bool(v):
    return str(v).strip().lower() in ("true", "vrai", "oui", "yes", "1")


# REIS rule families. `type` is the discriminator in the `rules` table, and each
# family is a SEPARATE List page in the REIS UI — they are not interchangeable.
# Verified live 2026-07-28 (reference install) and against Confluence RK6UG.
RULE_FAMILIES = {
    "business": {
        "type": 0,
        "sheet": "3.3 BusinessRules",
        "when": "customer onboarding and KYC card update",
        "ui": "List of business rules",
        "doc": "RK6UG/1466994521",
    },
    "scan_during": {
        "type": 11,
        "sheet": "2.6 QueueRules",
        "when": "during the scan, as matches are produced",
        "ui": "List of scan rules",
        "doc": "RK6UG/1465942518",
    },
    "scan_post": {
        "type": 12,
        "sheet": "2.6 QueueRules",
        "when": "after the scan completes, before alerts reach a queue",
        "ui": "List of scan rules",
        "doc": "RK6UG/1465942518",
    },
    "queue": {
        "type": 13,
        "sheet": "2.6 QueueRules",
        "when": "on exit from a queue (referenced by batch_queues.exit_rule)",
        "ui": "List of queue rules",
        "doc": "RK6UG/1466995354",
    },
}

# A 2.6 row is a SCAN rule when it acts at scan time rather than on queue exit.
# The SFD says so in words, so the wording is what we classify on.
_SCAN_MARKERS = ("at scan time", "scan match", "the scan produced", "during the scan",
                 "post-scan", "before the alert reaches a queue")
_DURING_SCAN_MARKERS = ("the scan produced", "as matches are produced", "during the scan")


def _classify_queue_sheet_row(condition, action):
    """Split a 2.6 row into queue vs scan family.

    2.6 carries both because the template has no scan-rule sheet. A queue rule
    fires on queue exit; a scan rule fires earlier, before an alert is queued.

    Returns None when the wording does not settle it. THE CALLER MUST THEN ASK
    THE CONSULTANT — it must not pick a default. A rule filed under the wrong
    family never fires and nothing in REIS reports it, so a wrong guess is worse
    than an unanswered question.
    """
    text = f"{condition} {action}".lower()
    if any(m in text for m in _SCAN_MARKERS):
        return "scan_during" if any(m in text for m in _DURING_SCAN_MARKERS) else "scan_post"
    if "queue" in text or "director decision" in text or "exit rule" in text:
        return "queue"
    return None


def emit_rules(data, out_dir, dry_run=False):
    """Rule SPECIFICATIONS, one row per rule, family-tagged.

    WHAT THIS DOES NOT DO: it does not write the DSL formula. `rules.code` is
    authored in the REIS rule editor, which also produces `parsed_rule` (the
    compiled form) and a baseline row in `branch_version`. Verified: all 18 rules
    on the live install carry both, DRAFT ones included. A row inserted by SQL
    without them is not a rule the engine can run — see inject-rules.py.

    So this emits the specification the consultant carries INTO the editor, and
    rules-agent drafts the formula alongside it.
    """
    business = data.get("business_rules") or []
    from_queue_sheet = data.get("queue_rules") or []
    warnings = []
    rows = []

    # --- 3.3 -> business rules (type 0) ---------------------------------
    for r in business:
        cond = (r.get("condition") or "").strip()
        act = (r.get("action") or "").strip()
        if not cond:
            continue
        rows.append({
            "name": "",                      # 3.3 has no Nom column — agent proposes one
            "family": "business",
            "type": RULE_FAMILIES["business"]["type"],
            "priority": r.get("priority") or "",
            "score": 0,
            "condition": cond,
            "action": act,
            "code": "",                      # authored in the REIS editor
        })
    if business:
        warnings.append(
            f"ASK THE CONSULTANT — name the {len(business)} business rule(s). Sheet 3.3 has no "
            f"'Nom' column (qcheck forbids adding one), REIS requires a name, and other config "
            f"resolves rules BY NAME. Show each rule's Condition and Action, propose a name from "
            f"the live `rules` table where one plainly matches, and have the consultant confirm. "
            f"Do NOT invent names silently.")

    # --- 2.6 -> scan + queue rules (types 11/12/13) ----------------------
    for r in from_queue_sheet:
        name = (r.get("Nom") or "").strip()
        if not name:
            continue
        cond = str(r.get("Condition") or "").strip()
        act = str(r.get("Action") or "").strip()
        fam = _classify_queue_sheet_row(cond, act)
        if fam is None:
            # Deliberately left BLANK rather than defaulted. A rule in the wrong
            # family never fires and REIS reports nothing, so an unanswered
            # question is safer than a plausible guess.
            warnings.append(
                f"ASK THE CONSULTANT — which family is rule '{name}'? Its wording does not say "
                f"whether it fires during the scan (type 11), after the scan before alerts are "
                f"queued (type 12), or on queue exit (type 13). "
                f"Condition: {cond[:90]!r}  Action: {act[:90]!r}. "
                f"Left BLANK on purpose — a rule in the wrong family never fires and nothing "
                f"reports it.")
        rows.append({
            "name": name,
            "family": fam or "",
            "type": RULE_FAMILIES[fam]["type"] if fam else "",
            "priority": r.get("Priorité") or "",
            "score": r.get("Score") if r.get("Score") is not None else 0,
            "condition": cond,
            "action": act,
            "code": "",
        })

    # --- integrity -------------------------------------------------------
    seen = {}
    for r in rows:
        if r["name"]:
            seen.setdefault(r["name"], 0)
            seen[r["name"]] += 1
    for n, c in seen.items():
        if c > 1:
            warnings.append(f"rule name '{n}' appears {c} times — names must be unique, "
                            f"and other config resolves rules by name")
    for fam in ("business", "scan_during", "scan_post", "queue"):
        prios = [r["priority"] for r in rows if r["family"] == fam and r["priority"] != ""]
        if len(prios) != len(set(prios)):
            warnings.append(f"family '{fam}' has duplicate priorities {sorted(prios)} — "
                            f"evaluation order would be undefined")

    by_fam = {}
    for r in rows:
        by_fam.setdefault(r["family"], 0)
        by_fam[r["family"]] += 1
    print("\n  rule families found:")
    for fam, spec in RULE_FAMILIES.items():
        print(f"    {fam:<12} type {spec['type']:<3} {by_fam.get(fam, 0)} rule(s)   "
              f"fires {spec['when']}")
    if by_fam.get(""):
        print(f"    {'UNRESOLVED':<12} {'—':<8} {by_fam['']} rule(s)   "
              f"ASK THE CONSULTANT which family — left blank, not guessed")
    unnamed = sum(1 for r in rows if not r["name"])
    if unnamed:
        print(f"    {'UNNAMED':<12} {'—':<8} {unnamed} rule(s)   "
              f"ASK THE CONSULTANT for names (sheet 3.3 has no Nom column)")

    _, n = write_csv(out_dir, "csv/11-rules.csv",
                     ["name", "family", "type", "priority", "score",
                      "condition", "action", "code"], rows, dry_run=dry_run)

    print("\n  The DSL formula (`code`) is NOT generated here — rules-agent drafts it and a")
    print("  human enters it in the REIS rule editor, which compiles it and creates the")
    print("  baseline. Rules cannot be deployed by SQL.")

    if warnings:
        print(f"\n  {len(warnings)} thing(s) for the review stage to check:")
        for w in warnings:
            print(f"    - {w}")
    return [{"file": "csv/11-rules.csv", "rows": n}], warnings


def emit_queues(data, out_dir, dry_run=False):
    """Queues: the custom post-scan routing chain (09) and its role links (10).

    Sheet 2.5/2.6 arrive with raw accented French headers and human-readable
    labels; REIS stores small integers. Every mapping below is grounded on the
    live batch_queues table, and an unrecognised label warns rather than guesses.

    The REIS-seeded "Default" queue (one per case_type) is SKIPPED — it is
    product, not config, and recreating it would duplicate it.

    finish_button_mode is DERIVED, not read: a queue that hands off to another
    (next_queue set) is 2 = move-to-next; a terminal queue is 1 = finish. That
    matches every row in the live table.
    """
    queues_in = data.get("queues") or []
    qroles_in = data.get("queue_rules") or []
    warnings = []

    rows, links = [], []
    for q in queues_in:
        name = (q.get("Nom") or q.get("name") or "").strip()
        if not name:
            continue
        if name.lower() == "default":
            continue                       # REIS-seeded; never recreate

        raw_type = _norm_label(q.get("Type"))
        case_type, qtype = _QUEUE_CASE_TYPE.get(raw_type, (None, None))
        if case_type is None:
            warnings.append(f"queue '{name}': type '{q.get('Type')}' is not a known REIS "
                            f"case_type — left blank for the review stage to set")

        status_raw = _norm_label(q.get("Statut de l'alerte sortante"))
        status = _QUEUE_ALERT_STATUS.get(status_raw)
        if status_raw and status is None:
            warnings.append(f"queue '{name}': exiting alert status '{status_raw}' is unmapped")

        sub_raw = _norm_label(q.get("État d'alerte sortante"))
        sub = _QUEUE_SUB_STATUS.get(sub_raw)
        if sub_raw and sub is None:
            warnings.append(f"queue '{name}': exiting sub-status '{sub_raw}' is unmapped")

        conf_raw = _norm_label(q.get("Confirmation de l'action TERMINER"))
        conf = _QUEUE_CONFIRMATION.get(conf_raw, "?")
        if conf == "?":
            conf = None
            if conf_raw:
                warnings.append(f"queue '{name}': finish confirmation '{conf_raw}' is unmapped")

        next_queue = (q.get("File suivante") or "").strip()
        rows.append({
            "name": name,
            "description": (q.get("Description") or "").strip(),
            "case_type": case_type or "",
            "type": qtype if qtype is not None else "",
            "next_queue": next_queue,
            "exit_rule": (q.get("Règles de sortie") or "").strip(),
            "expiration_rule": "",
            "exiting_alert_status": status if status is not None else "",
            "exiting_alert_sub_status": sub if sub is not None else "",
            # derived: hand-off => move-to-next, terminal => finish
            "finish_button_mode": 2 if next_queue else 1,
            "finish_action_confirmation": conf if conf is not None else "",
            "exclude_user": _as_bool(q.get("Exclure l'utilisateur")),
            "user_can_move_to_any_queue": "",
            "user_can_choose_any_sub_status": "",
            "validity": (q.get("Validité") or q.get("validity") or ""),
        })

        role = (q.get("Role") or q.get("Rôle") or "").strip()
        if role:
            links.append({"queue": name, "role": role})
        else:
            warnings.append(f"queue '{name}' names no role — nobody could work it")

    # chain integrity: next_queue must name a real queue
    names = {r["name"] for r in rows} | {"Default"}
    for r in rows:
        if r["next_queue"] and r["next_queue"] not in names:
            warnings.append(f"queue '{r['name']}' hands off to '{r['next_queue']}', which is not "
                            f"a queue in this SFD — the chain would dead-end")
    if not any(r["validity"] for r in rows):
        warnings.append("no queue declares a validity (days) — REIS leaves it NULL; confirm "
                        "that is intended")
    if qroles_in:
        print(f"  note: 2.6 QueueRules has {len(qroles_in)} row(s); exit_rule is referenced by "
              f"NAME and resolved to rules.id at injection — the rule itself is not created here.")

    artifacts = []
    for fname, header, data_rows in (
        ("csv/09-queues.csv",
         ["name", "description", "case_type", "type", "next_queue", "exit_rule",
          "expiration_rule", "exiting_alert_status", "exiting_alert_sub_status",
          "finish_button_mode", "finish_action_confirmation", "exclude_user",
          "user_can_move_to_any_queue", "user_can_choose_any_sub_status", "validity"], rows),
        ("csv/10-queue-roles.csv", ["queue", "role"], links),
    ):
        _, n = write_csv(out_dir, fname, header, data_rows, dry_run=dry_run)
        artifacts.append({"file": fname, "rows": n})

    if warnings:
        print(f"\n  {len(warnings)} thing(s) for the review stage to check:")
        for w in warnings:
            print(f"    - {w}")
    return artifacts, warnings


# REIS time_unit enum on recertification_frequency.*_unit (smallint).
# 3 = months, confirmed against the live table.
_UNIT_MONTHS = 3
# client_type: 1 = individual, 2 = organization (same sense as forms.entity_type)
_CLIENT_TYPES = {"PP": 1, "PM": 2}


def emit_workflows(data, out_dir, dry_run=False):
    """Recertification frequencies (08) only.

    The BPMN process definitions are authored by workflows-agent and deployed
    through the REIS engine — they are never emitted or injected as SQL.

    ONE SFD ROW BECOMES TWO DB ROWS when it names no customer type: REIS keys a
    frequency by (risk level, client_type), so a rule that applies to everyone
    must be materialised once for individuals and once for organizations.

    Units: the SFD expresses the period in MONTHS (its column is a month count),
    so the unit is months (3). This is read from the sheet's semantics, not
    assumed — if a future template adds an explicit unit column, use it.
    """
    recert_in = data.get("recertification") or []
    warnings = []

    rows = []
    for r in recert_in:
        code = r.get("code")
        level = r.get("risk_level")
        months = r.get("period_months")
        if not code:
            continue
        if months in (None, ""):
            warnings.append(f"recertification '{code}' declares no period — skipped")
            continue

        if not level:
            warnings.append(f"recertification '{code}' names no risk level — the frequency would "
                            f"apply to NO customer. Complete sheet 7.1.")

        declared = (r.get("customer_type") or "").strip().upper()
        targets = ([(declared, _CLIENT_TYPES[declared])] if declared in _CLIENT_TYPES
                   else list(_CLIENT_TYPES.items()))
        if declared and declared not in _CLIENT_TYPES:
            warnings.append(f"recertification '{code}': customer type '{declared}' is not "
                            f"PP or PM — expanded to both")

        for suffix, client_type in targets:
            rows.append({
                "name": f"{code}_{suffix}",
                "description": f"{level or 'No risk level:'} periodic recertification every {months} months ({suffix})",
                "first_recertification": 0,
                "first_recertification_unit": _UNIT_MONTHS,
                "periodic_recertification": months,
                "periodic_recertification_unit": _UNIT_MONTHS,
                "reconciliation_time": 1,
                "reconciliation_time_unit": _UNIT_MONTHS,
                "client_type": client_type,
                "is_constant": True,
                # who the frequency applies to: linked by inject-recertification.py
                "risk_level": level or "",
            })

    if rows:
        warnings.append(
            "first_recertification=0 and reconciliation_time=1 month are REIS defaults, not SFD "
            "values — confirm them against sheet 7.1 and the client's intent.")
    print(f"\n  {len(recert_in)} SFD rule(s) -> {len(rows)} frequency row(s) "
          f"(one per client type where the rule names none).")
    print("  The BPMN itself is authored by workflows-agent and deployed via the REIS engine.")

    _, n = write_csv(out_dir, "csv/08-recertification.csv",
                     ["name", "description", "first_recertification",
                      "first_recertification_unit", "periodic_recertification",
                      "periodic_recertification_unit", "reconciliation_time",
                      "reconciliation_time_unit", "client_type", "is_constant", "risk_level"],
                     rows, dry_run=dry_run)
    if warnings:
        print(f"\n  {len(warnings)} thing(s) for the review stage to check:")
        for w in warnings:
            print(f"    - {w}")
    return [{"file": "csv/08-recertification.csv", "rows": n}], warnings


# 9.1 `Formulaire de Génération` IS the input form's CODE, not a label: it holds
# the same string as 9.3 `Code REPORTING FORM`, so the SFD already links report ->
# input form internally, by code. It is therefore taken VERBATIM.
#
# Two earlier attempts got this wrong and both hid the same hole:
#   * a hardcoded table mapped the value to one install's form code, so every
#     client got that client's code;
#   * then a settings.yaml map made it configurable, which was still a client value
#     living outside the SFD.
# Neither was needed. What WAS broken is that the form declared in 9.3 never
# reached the pipeline at all (that sheet has no `API Field` column, so every row
# was skipped) — the hardcoded code was papering over the missing form.


def emit_reports(data, out_dir, dry_run=False):
    """Reports: the MANIFEST only (9.1). The JRXML is authored by reports-agent —
    writing report SQL against the REIS schema is judgement, not transcription.

    `type` is the module key, taken from the output path, so the same emitter
    serves kyc / tm / ts without knowing which client it is.
    """
    reports_in = data.get("reports") or []
    warnings = []

    # ACCESS: derived from 10.2 SectionsAccess. The SFD cannot express per-report
    # grants — ENTITY 17 has no role field — so every report is granted to the
    # roles that hold the Reports section. Fine while all reports share one
    # audience (true on every delivery so far); the day a client wants one report
    # restricted, 9.1 needs a real Rôles column and that is a template change.
    report_roles = []
    for row in (data.get("section_access") or []):
        if "report" in _norm_label(row.get("section")):
            report_roles = [r.strip() for r in (row.get("roles") or []) if str(r).strip()]
            break
    if report_roles:
        print(f"  access: every report granted to {', '.join(report_roles)} "
              f"(from 10.2 SectionsAccess)")
    else:
        warnings.append(
            "10.2 SectionsAccess has no 'Reports' section, so no report role grants could be "
            "derived. Injected reports would be INVISIBLE to every user — add the section, or "
            "grant the reports by hand.")

    # The DECLARED module wins. The output path is only a cross-check, because it
    # is not always a canonical modules/<module>/generated/... location — a
    # regression run, a scratch directory, a promotion staging area.
    module = _MODULE or "kyc"
    parts = Path(out_dir).as_posix().split("/")
    if "modules" in parts:
        i = parts.index("modules")
        if i + 1 < len(parts) and parts[i + 1] != module:
            warnings.append(
                f"--module says '{module}' but the output path is under "
                f"modules/{parts[i + 1]}/. The declared module wins; confirm the "
                f"output directory is the one you meant.")

    # THE FOLDER NAME IS NOT THE REIS REPORT TYPE. `modules/tm` is this repo's
    # word for the module; REIS calls it AML and stores `report.type = 'aml'`.
    # Emitting the folder name put 'tm' in the manifest — which injects
    # perfectly and leaves the report invisible in the module, because nothing
    # in REIS answers to 'tm'. Map explicitly; an unmapped module is reported
    # rather than passed through, since passing it through is exactly the bug.
    REIS_REPORT_TYPE = {"kyc": "kyc", "tm": "aml", "ts": "tfs"}
    report_type = REIS_REPORT_TYPE.get(module)
    if report_type is None:
        report_type = module
        warnings.append(
            f"module '{module}' has no known REIS report type, so the manifest carries the "
            f"folder name. Confirm what `report.type` must be for this module before "
            f"injecting — a wrong value injects cleanly and the report never appears.")
    elif report_type != module:
        print(f"  report.type: '{report_type}' (REIS name for module '{module}')")

    # What the SFD itself declares as report input forms (9.3), for the cross-check.
    declared_form_codes = {str(f.get("name") or "").strip()
                           for f in (data.get("forms") or [])
                           if (f.get("category") or "") == "report"}
    rows, seen = [], set()
    for r in reports_in:
        code = (r.get("code") or "").strip()
        if not code:
            continue
        slug = code.lower()
        if slug in seen:
            warnings.append(f"report code '{code}' appears twice — the second would overwrite "
                            f"the first (report is upserted by name)")
        seen.add(slug)

        # VERBATIM from 9.1. `code` is the upsert/lookup key everywhere in REIS, so
        # it is never normalised, slugified or translated.
        form_code = str(r.get("generation_form") or "").strip()
        if form_code and form_code not in declared_form_codes:
            warnings.append(
                f"report '{code}' names input form '{form_code}', which sheet 9.3 "
                f"Report_Forms does not declare (it declares: "
                f"{', '.join(sorted(declared_form_codes)) or 'nothing'}). Either 9.3 is "
                f"missing that form or the name in 9.1 is wrong — the report would inject "
                f"with no parameter form and lose its date filter")

        rows.append({
            "file": f"{slug}.jrxml",
            "name": r.get("name_fr") or code,
            "type": report_type,
            "form_code": form_code,
            "roles": ";".join(report_roles),
        })

    _, n = write_csv(out_dir, "reports/reports-manifest.csv",
                     ["file", "name", "type", "form_code", "roles"], rows, dry_run=dry_run)
    print(f"\n  {n} report(s) declared. The JRXML files are NOT generated here —")
    print("  reports-agent authors one per `file`, and JRXML is stored as a Postgres")
    print("  large object (report.binary_content = oid), not as text.")
    if warnings:
        print(f"\n  {len(warnings)} thing(s) for the review stage to check:")
        for w in warnings:
            print(f"    - {w}")
    return [{"file": "reports/reports-manifest.csv", "rows": n}], warnings


EMITTERS = {
    "risk": emit_risk,
    "lov": emit_lov,
    "roles": emit_roles,
    "segments": emit_segments,
    "indicators": emit_indicators,
    # NOT "queues": that key already belongs to the KYC part, and EMITTERS is a
    # single dict keyed by part name. A duplicate key silently overwrites, and
    # the KYC emitter then runs against AML data and writes plausible-looking
    # nonsense. Part names must be unique ACROSS modules.
    "aml-queues": emit_aml_queues,
    "forms": emit_forms,      # manifests only; the FormIO JSON is agent-authored
    "rules": emit_rules,
    "queues": emit_queues,
    "workflows": emit_workflows,
    "reports": emit_reports,  # manifest only; the JRXML is agent-authored
}


# ==================================================================
# CLI
# ==================================================================

def main():
    ap = argparse.ArgumentParser(
        description="Emit injector input files from an Olfa SFD (deterministic parts).")
    ap.add_argument("part", choices=sorted(EMITTERS), help="Config part to emit")
    ap.add_argument("sfd", help="Path to the Olfa SFD .xlsx")
    ap.add_argument("-o", "--out", required=True,
                    help="Client output dir, e.g. modules/kyc/generated/<CLIENT>")
    ap.add_argument("--dry-run", action="store_true",
                    help="Show what would be written without writing")
    ap.add_argument("--module", choices=sorted(sfd_read.MODULE_PARTS),
                    default=sfd_read.DEFAULT_MODULE,
                    help="Module whose SFD template is being read "
                         f"(default: {sfd_read.DEFAULT_MODULE})")
    args = ap.parse_args()

    # Fail here rather than at the sheet lookup: a KYC-only part pointed at an
    # AML SFD would otherwise read an absent sheet and emit an EMPTY csv, which
    # injects cleanly and configures nothing.
    try:
        sfd_read.parts_for(args.module)[args.part]
    except KeyError:
        print(f"ERROR: part '{args.part}' is not defined for module '{args.module}'. "
              f"Available: {', '.join(sfd_read.part_ids_for(args.module))}", file=sys.stderr)
        sys.exit(1)

    sfd = Path(args.sfd)
    if not sfd.exists():
        print(f"ERROR: SFD not found: {sfd}", file=sys.stderr)
        sys.exit(1)
    if sfd.suffix.lower() not in (".xlsx", ".xlsm"):
        print(f"ERROR: Expected .xlsx, got {sfd.suffix}", file=sys.stderr)
        sys.exit(1)

    print(f"part      : {args.part}")
    print(f"sfd       : {sfd}")
    print(f"module    : {args.module}")
    print(f"sheets    : {', '.join(sfd_read.parts_for(args.module)[args.part]['sheets'])}")
    print(f"out       : {args.out}")

    data = sfd_read.read_part(sfd, args.part, args.module)
    print(f"read      : {', '.join(f'{k}={len(v)}' for k, v in data.items())}")

    try:
        globals()["_MODULE"] = args.module
        artifacts, warnings = EMITTERS[args.part](data, args.out, dry_run=args.dry_run)
    except NotImplementedError as e:
        print(f"\nNOT IMPLEMENTED YET\n{e}", file=sys.stderr)
        sys.exit(2)

    write_provenance(args.out, args.part, sfd, artifacts,
                     notes=warnings, dry_run=args.dry_run, module=args.module)
    print("\nGenerated files still require the agent review stage before injection.")
    if warnings:
        # Exit 3 = written, but something needs a human decision. The command
        # treats this as "do not proceed to dry-run until the review stage has
        # explained every item" — a consultant must not be able to miss it.
        print(f"REVIEW REQUIRED: {len(warnings)} item(s) — see the list above and "
              f"_provenance.{args.part}.json", file=sys.stderr)
        sys.exit(3)


if __name__ == "__main__":
    main()
