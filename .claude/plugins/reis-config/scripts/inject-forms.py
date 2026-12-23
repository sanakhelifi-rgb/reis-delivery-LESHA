#!/usr/bin/env python3
"""
REIS Forms Injector
==================
Injects KYC/onboarding forms into the REIS database: the FormIO form definitions
plus their `calculated_form_value` field mappings (the layer that aliases each
physical REIS customer field to the logical/business name used by risk scoring).

Split out of the monolithic config-loader.py and EXTENDED — config-loader's
`formio` handler inserted the form row but (a) guessed `entity_type` with the
WRONG enum and (b) did NOT write `calculated_form_value` at all. CLIENT-AGNOSTIC:
form content and mappings are read from files/CSV produced from an Olfa SFD.

Targets: forms, calculated_form_value.

entity_type enum (verified against the live schema):
  0 = non-customer form (workflow task / report / decision form)
  1 = INDIVIDUAL (PP)
  2 = ORGANIZATION (PM)
type enum: 0 = onboarding/customer form · 1 = workflow task form · 2 = report
           input form · 8 = analyst/opinion form

Inputs:
  *.formio.json files          the FormIO definitions (code derived from filename
                               unless a manifest overrides it)
  forms-manifest.csv (optional)  file,code,name,entity_type,type   # per-form metadata
  form-calculated-values.csv     form_code,name,calculated_value,priority
                               name           = physical REIS field key on the form
                               calculated_value = logical/business name (== risk_entity
                                                  name for scored fields)

Usage:
  python scripts/inject-forms.py forms      modules/kyc/generated/<CLIENT>/forms   [--dry-run]
  python scripts/inject-forms.py calculated form-calculated-values.csv             [--dry-run]
  python scripts/inject-forms.py all        modules/kyc/generated/<CLIENT>         [--dry-run]

NOTE: this injects into `forms` (the editable/admin copy). Publishing to `form_def`
(the deployed runtime copy) is a separate REIS "deploy form" action (UI/API).

Environment:
  DATABASE_URL  PostgreSQL connection string (see reis_inject_common).
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from reis_inject_common import (  # noqa: E402
    read_data, read_csv, exists, db_cursor, parse_flags, classify, Changes,
)


def _entity_type_from_name(code):
    """Correct enum fallback when no manifest: individual/pp->1, corporate/pm->2, else 0."""
    c = code.lower()
    if any(k in c for k in ("corporate", "company", "organization", "_pm", "-pm", "morale")):
        return 2
    if any(k in c for k in ("individual", "person", "_pp", "-pp", "physique", "onboarding")):
        return 1
    return 0


# ==================================================================
# FormIO forms
# ==================================================================

def _load_manifest(directory):
    """Return {file_basename: {code,name,entity_type,type}} from forms-manifest.csv."""
    m = {}
    mf = Path(directory) / "forms-manifest.csv"
    if mf.exists():
        for row in read_csv(mf):
            m[row["file"]] = row
    return m


def _norm_json(s):
    """Canonical form of a FormIO body, so cosmetic reformatting is not reported
    as a change but a real edit is. Falls back to the raw text if unparseable."""
    try:
        return json.dumps(json.loads(s), sort_keys=True, separators=(",", ":"))
    except Exception:
        return (s or "").strip()


def inject_forms_dir(cur, directory, dry_run=False):
    directory = Path(directory)
    files = sorted(directory.glob("*.formio.json"))
    if not files:
        print(f"    ! no *.formio.json in {directory}")
        return 0, 0
    manifest = _load_manifest(directory)
    ch = Changes("forms")
    done = skipped = 0
    for f in files:
        meta = manifest.get(f.name, {})
        code = (meta.get("code") or "").strip() or f.name.replace(".formio.json", "")
        name = (meta.get("name") or "").strip() or code.replace("-", " ").title()
        entity_type = int(meta["entity_type"]) if (meta.get("entity_type") or "").strip() else _entity_type_from_name(code)
        ftype = int(meta["type"]) if (meta.get("type") or "").strip() else 0
        content = f.read_text(encoding="utf-8")
        try:
            json.loads(content)  # validate
        except json.JSONDecodeError as e:
            print(f"    ! invalid JSON in {f.name}: {e}; skipped")
            ch.skip(f.name, f"invalid JSON: {e}")
            skipped += 1
            continue
        if dry_run:
            cur.execute("SELECT name, entity_type, type, content FROM forms WHERE code = %s",
                        (code,))
            live = cur.fetchone()
            if live is None:
                ch.add(code, "insert")
                print(f"    would INSERT (new form) '{code}'  entity_type={entity_type} type={ftype}")
            else:
                changes = []
                if str(live[0]) != str(name):
                    changes.append(("name", live[0], name))
                if str(live[1]) != str(entity_type):
                    changes.append(("entity_type", live[1], entity_type))
                if str(live[2]) != str(ftype):
                    changes.append(("type", live[2], ftype))
                # Compare the BODY too. Without this a re-generated form that
                # differs only inside its JSON reads as "unchanged", which is the
                # single most consequential change this injector can make.
                if _norm_json(live[3]) != _norm_json(content):
                    changes.append(("content", "<current form definition>",
                                    "<regenerated — the form body would change>"))
                ch.add(code, "update" if changes else "unchanged", changes)
            continue
        if exists(cur, "forms", "code = %s", (code,)):
            cur.execute("""
                UPDATE forms SET name=%s, content=%s, jsonbcontent=%s::jsonb,
                    entity_type=%s, type=%s, status=1, is_enabled=true WHERE code=%s
            """, (name, content, content, entity_type, ftype, code))
        else:
            cur.execute("""
                INSERT INTO forms (name, code, content, jsonbcontent, entity_type, type,
                    status, created_on, is_enabled)
                VALUES (%s, %s, %s, %s::jsonb, %s, %s, 1, NOW(), true)
            """, (name, code, content, content, entity_type, ftype))
        done += 1
    if dry_run:
        ch.render(dry_run=True)
        return ch.touched, ch.unchanged
    return done, skipped


# ==================================================================
# calculated_form_value
# ==================================================================

def inject_calculated(cur, rows, dry_run=False):
    """Upsert calculated_form_value by (form_id, name). form resolved by code.

    A DRY RUN MUST MEAN SOMETHING: it resolves the same references the real
    path does and reports any row that would fail or be silently skipped.
    Counting CSV rows and returning would report success for a run that
    cannot work.
    """
    if dry_run:
        ch = Changes("calculated")
        for row in rows:
            key = f"{row['form_code']}.{row['name']}"
            cur.execute("SELECT id FROM forms WHERE code = %s", (row["form_code"],))
            fr = cur.fetchone()
            if fr is None:
                ch.skip(key, f"form '{row['form_code']}' does not exist — this mapping "
                             f"WOULD BE SKIPPED and the field would silently score nothing")
                continue
            action, changes = classify(
                cur, "calculated_form_value",
                {"form_id": fr[0], "name": row["name"]},
                {"calculated_value": row.get("calculated_value")},
            )
            ch.add(key, action, changes)
        ch.render(dry_run=True)
        return ch.touched, ch.unchanged
    done = skipped = 0
    for row in rows:
        cur.execute("SELECT id FROM forms WHERE code = %s", (row["form_code"],))
        fr = cur.fetchone()
        if not fr:
            print(f"    ! skip mapping {row['form_code']}.{row['name']} (form not found)")
            skipped += 1
            continue
        form_id = fr[0]
        name = row["name"]
        calc = row["calculated_value"]
        priority = int(row["priority"]) if (row.get("priority") or "").strip() else 0
        cur.execute("SELECT id FROM calculated_form_value WHERE form_id=%s AND name=%s", (form_id, name))
        ex = cur.fetchone()
        if ex:
            cur.execute("""UPDATE calculated_form_value SET calculated_value=%s, priority=%s,
                           is_enabled=true WHERE id=%s""", (calc, priority, ex[0]))
        else:
            cur.execute("""INSERT INTO calculated_form_value (name, calculated_value, priority,
                           form_id, created_on, is_enabled) VALUES (%s,%s,%s,%s,NOW(),true)""",
                        (name, calc, priority, form_id))
        done += 1
    return done, skipped


# ==================================================================
# CLI
# ==================================================================

def _run_forms(target, dry_run):
    with db_cursor(dry_run=dry_run) as cur:
        d, s = inject_forms_dir(cur, target, dry_run)
    print(f"  forms       {d} injected, {s} skipped")
    return d, s


def _run_calculated(target, dry_run):
    rows = read_data(target)
    with db_cursor(dry_run=dry_run) as cur:
        d, s = inject_calculated(cur, rows, dry_run)
    print(f"  calculated  {d} applied, {s} skipped")
    return d, s


def main():
    argv, dry_run, _reset = parse_flags(sys.argv[1:])
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return
    if len(argv) < 2:
        print("Usage: inject-forms.py <forms|calculated|all> <path> [--dry-run]")
        sys.exit(1)
    subtype, target = argv[0], Path(argv[1])
    if dry_run:
        print("  Mode: DRY RUN (no commit)")

    if subtype == "forms":
        _run_forms(target, dry_run)
    elif subtype == "calculated":
        _run_calculated(target, dry_run)
    elif subtype == "all":
        # forms first (calculated FK resolves form by code)
        forms_dir = target / "forms" if (target / "forms").is_dir() else target
        _run_forms(forms_dir, dry_run)
        calc = None
        for cand in ("form-calculated-values.csv", "forms/form-calculated-values.csv"):
            if (target / cand).exists():
                calc = target / cand
                break
        if calc:
            _run_calculated(calc, dry_run)
        else:
            print("  calculated  (no form-calculated-values.csv — skipped)")
    else:
        print(f"ERROR: unknown subtype '{subtype}'. Use: forms | calculated | all")
        sys.exit(1)


if __name__ == "__main__":
    main()
