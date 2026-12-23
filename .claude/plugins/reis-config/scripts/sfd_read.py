#!/usr/bin/env python3
"""
sfd_read.py — Deterministic reader for the Vneuron declarative SFD template.

WHY THIS EXISTS
---------------
The Vneuron declarative SFD is a specific dialect: fixed numbered sheets
("1.1 ProjectInfo", "3.2 RiskEntities", "4.2 KYC_Forms", ...), accented French
headers ("Pondération", "Référence Valeurs"), consolidated value sheets
(RSK_Lists / LOV_Lists / LQT_Lists) and the "RSK:<code>" / "LOV:<code>"
reference shorthand. Generic/heuristic parsers drop most of it. This module
reads it by EXACT sheet + column names.

It is the single reader for the whole reis-config pipeline. The SFD is the
source of truth; nothing downstream re-parses the workbook.

WHAT CHANGED (2026-07-28)
-------------------------
This was `sfd-template-to-yaml.py`, whose job was to emit one monolithic
`extraction_result.yaml` that every agent then sliced. **The pipeline no longer
uses a YAML intermediate** — the SFD feeds the injector inputs directly
(CSV / FormIO JSON / JRXML). So this module now exposes its data PER PART:

  * `read_part(xlsx, part)` — just that part's slice, for `sfd_to_csv.py`
    (deterministic emit) and for an agent that needs to reason over its sheets.
  * The CLI prints a part as JSON or TSV so an agent sees ONLY its own slice
    in context instead of a 3,500-line dump.

All the extraction logic below is unchanged and proven — only the front door is
new. `convert()` is retained as the all-parts composite used by the audit stage.

USAGE
-----
    python3 sfd_read.py <sfd.xlsx> --list-parts
    python3 sfd_read.py <sfd.xlsx> --sheets              # diagnostic: sheets + row counts
    python3 sfd_read.py <sfd.xlsx> --part risk           # JSON (default)
    python3 sfd_read.py <sfd.xlsx> --part risk --format tsv
"""
import argparse
import json
import re
import sys
import unicodedata
from pathlib import Path

import openpyxl


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def norm(s):
    """Normalize a header/string for matching: strip accents, lower, collapse spaces."""
    if s is None:
        return ""
    s = str(s)
    s = "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))
    return " ".join(s.lower().split())


def to_bool(v):
    if isinstance(v, bool):
        return v
    if v is None:
        return None
    return str(v).strip().lower() in ("true", "yes", "oui", "y", "o", "1", "vrai")


def to_num(v):
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, float)):
        return int(v) if float(v).is_integer() else v
    if v is None or str(v).strip() == "":
        return None
    try:
        f = float(str(v).replace(",", "."))
        return int(f) if f.is_integer() else f
    except ValueError:
        return v


def clean(v):
    if v is None:
        return None
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    s = str(v).strip()
    return s or None


class Sheet:
    """Header-indexed reader for one worksheet."""

    def __init__(self, ws):
        self.ws = ws
        rows = list(ws.iter_rows(values_only=True))
        self.header = list(rows[0]) if rows else []
        self.header_norm = [norm(h) for h in self.header]
        self.rows = [r for r in rows[1:] if any(c is not None and str(c).strip() for c in r)]

    def idx(self, *cands):
        cset = [norm(c) for c in cands]
        for i, h in enumerate(self.header_norm):
            if h in cset:
                return i
        # substring fallback
        for i, h in enumerate(self.header_norm):
            if any(c and c in h for c in cset):
                return i
        return None

    def get(self, row, i):
        if i is None or i >= len(row):
            return None
        return row[i]


def get_sheet(wb, *name_candidates):
    """Return a Sheet by exact name, else by normalized/startswith match."""
    names = {norm(n): n for n in wb.sheetnames}
    for cand in name_candidates:
        nc = norm(cand)
        if nc in names:
            return Sheet(wb[names[nc]])
    # startswith (handles numbered prefixes / trailing spaces)
    for cand in name_candidates:
        nc = norm(cand)
        for real_norm, real in names.items():
            if real_norm.startswith(nc) or nc in real_norm:
                return Sheet(wb[real])
    return None


def parse_ref(ref):
    """Parse a Reference-LOV cell. Returns (lov_tag, is_risk, options)."""
    if ref is None:
        return None, False, None
    s = str(ref).strip()
    if not s:
        return None, False, None
    up = s.upper()
    if up.startswith("RSK:"):
        return s[4:].strip(), True, None
    if up.startswith("LOV:"):
        return s[4:].strip(), False, None
    if up.startswith("LIST:LOV[") and "=" in s:
        return s.split("=", 1)[1].rstrip("]").strip(), False, None
    if up.startswith("LIST:ENT[") and "=" in s:
        return s.split("=", 1)[1].rstrip("]").strip(), True, None
    if ";" in s:  # inline enumeration e.g. "Accept;Reject"
        return None, False, [x.strip() for x in s.split(";") if x.strip()]
    return s, False, None


def map_field_type(ftype_raw, data_type, multivaleur, has_options_or_ref):
    ft = norm(ftype_raw)
    dt = norm(data_type)
    if "liste de valeurs" in ft or ft == "liste" or "dropdown" in ft or "drop-down" in ft:
        return "selectboxes" if multivaleur else "select"
    if "case" in ft or "cocher" in ft or "checkbox" in ft:
        return "checkbox"
    if "auto" in ft:  # auto calcule
        return "textfield"
    # champ libre / free text — refine by data type
    if dt in ("date", "datetime"):
        return "datetime"
    if dt in ("integer", "int", "long", "number", "decimal", "double", "float"):
        return "number"
    if dt == "boolean":
        return "checkbox"
    if has_options_or_ref:
        return "select"
    return "textfield"


# ---------------------------------------------------------------------------
# Section extractors (declarative template -> extraction_result schema)
# ---------------------------------------------------------------------------
def extract_project_info(wb):
    sh = get_sheet(wb, "1.1 ProjectInfo", "ProjectInfo")
    info = {}
    if not sh:
        return info
    fi = sh.idx("Field")
    vi = sh.idx("Valeur", "Value")
    for row in sh.rows:
        f = clean(sh.get(row, fi))
        if not f:
            continue
        info[f] = sh.get(row, vi)
    return info


def build_form_fields(sh):
    """Group a *_Forms sheet (18-col schema) by 'Code KYC FORM' into form entries."""
    ci = sh.idx("Code KYC FORM", "code kyc form", "form code", "Code REPORTING FORM", "code reporting form")
    pi = sh.idx("PANEL", "panel")
    fni = sh.idx("Field Name", "field name")
    api = sh.idx("API Field", "api field")
    fti = sh.idx("Field Type", "field type")
    dti = sh.idx("Data Type", "data type")
    fmi = sh.idx("Format")
    ordi = sh.idx("Order")
    mvi = sh.idx("Multivaleur", "multivalue")
    minl = sh.idx("Min_length", "min length")
    maxl = sh.idx("Max_length", "max length")
    reqi = sh.idx("Required", "obligatoire")
    hidi = sh.idx("Hidden")
    disi = sh.idx("Disabled")
    minv = sh.idx("Min_value", "min value")
    maxv = sh.idx("Max_value", "max value")
    defi = sh.idx("Default Value", "default")
    refi = sh.idx("Reference LOV", "reference lov", "reference")

    forms = {}  # code -> {sections: {panel_key: {...}}}
    order_seen = []
    # A field's KEY normally comes from `API Field`. Not every forms sheet has that
    # column — 9.3 Report_Forms does not — and requiring it silently dropped EVERY
    # row of such a sheet, so the form declared there was never generated at all.
    # No warning, no empty file: it simply did not exist downstream, and a hardcoded
    # form code elsewhere papered over the hole.
    # So fall back to `Field Name`, slugified, and mark the form so the caller can
    # report that its keys were DERIVED — they must be confirmed against whatever
    # consumes them (a JRXML parameter name, a process variable).
    derived_keys = api is None
    for row in sh.rows:
        code = clean(sh.get(row, ci))
        key = clean(sh.get(row, api)) if api is not None else None
        if not key and derived_keys:
            label = clean(sh.get(row, fni))
            if label:
                key = re.sub(r"[^a-z0-9]+", "_", str(label).strip().lower()).strip("_")
        if not code or not key:
            continue
        if code not in forms:
            forms[code] = {}
            order_seen.append(code)
        panel = clean(sh.get(row, pi)) or "default"
        pkey = norm(panel) or "default"
        sections = forms[code]
        if pkey not in sections:
            sections[pkey] = {"key": pkey, "label_fr": panel, "fields": []}

        multivaleur = to_bool(sh.get(row, mvi)) or False
        ref = sh.get(row, refi)
        lov_tag, is_risk, options = parse_ref(ref)
        ftype = map_field_type(sh.get(row, fti), sh.get(row, dti), multivaleur,
                               bool(lov_tag or options))
        fd = {
            "key": key,
            "label_fr": clean(sh.get(row, fni)) or key,
            "type": ftype,
            "required": bool(to_bool(sh.get(row, reqi))),
        }
        dt = clean(sh.get(row, dti))
        if dt:
            fd["data_type"] = dt
        fmt = clean(sh.get(row, fmi))
        if fmt:
            fd["format"] = fmt
        o = to_num(sh.get(row, ordi))
        if o is not None:
            fd["order"] = o
        if multivaleur:
            fd["multivalue"] = True
        if lov_tag:
            fd["lov_reference"] = lov_tag
        if is_risk:
            fd["is_risk_entity"] = True
            fd["risk_entity_link"] = lov_tag
        if options:
            fd["options"] = options
        if to_bool(sh.get(row, hidi)):
            fd["hidden"] = True
        if to_bool(sh.get(row, disi)):
            fd["readonly"] = True
        for col, fld in ((minl, "min_length"), (maxl, "max_length"),
                         (minv, "min_value"), (maxv, "max_value")):
            val = to_num(sh.get(row, col))
            if val is not None:
                fd[fld] = val
        dv = clean(sh.get(row, defi))
        if dv:
            fd["default_value"] = dv
        sections[pkey]["fields"].append(fd)
    return forms, order_seen, derived_keys


def extract_forms(wb):
    """Primary KYC customer forms (4.2) + workflow/report task forms, all as form entries."""
    out = []

    def entity_of(code):
        """PP / PM / None, inferred from the form CODE.

        Sheet 4.2 has no entity-type column: `Code KYC FORM` is the only signal, so
        the entity type has to be read out of the code itself.

        This used to be a two-entry lookup table of literal codes, which silently
        returned None — i.e. "not a customer form" — for any client whose codes were
        spelled differently. Matching the PP / PM TOKEN instead works whatever the
        rest of the code says, and an unmatched customer-sheet code is reported by
        the caller rather than quietly downgraded.
        """
        tokens = re.split(r"[^A-Za-z0-9]+", str(code or "").upper())
        if "PP" in tokens:
            return "PP"
        if "PM" in tokens:
            return "PM"
        return None
    sources = [
        ("4.2 KYC_Forms", "kyc"),
        ("5.2 WF_EER_Forms", "workflow_eer"),
        ("6.3 WF_Scan_Forms", "workflow_scan"),
        ("7.4 WF_Recertification_Forms", "workflow_recertification"),
        ("9.3 Report_Forms", "report"),
    ]
    for sheet_name, category in sources:
        sh = get_sheet(wb, sheet_name)
        if not sh or not sh.rows:
            continue
        forms, order, derived = build_form_fields(sh)
        for code in order:
            sections = [s for s in forms[code].values() if s["fields"]]
            if not sections:
                continue
            out.append({
                "name": code,
                "entity_type": entity_of(code) if category == "kyc" else None,
                "category": category,
                # True when the sheet had no `API Field` column and the field keys
                # were slugified from `Field Name` instead. The keys still have to
                # match whatever consumes them, so this is reported, not hidden.
                "field_keys_derived": derived,
                "sections": sections,
            })
    return out


def extract_risk_levels(wb):
    sh = get_sheet(wb, "3.1 RiskLevels", "RiskLevels")
    if not sh:
        return []
    ci = sh.idx("Code")
    li = sh.idx("Libelle", "Libellé", "label")
    mn = sh.idx("valeurMin", "valeur min", "min")
    mx = sh.idx("valeurMax", "valeur max", "max")
    vi = sh.idx("Valeur", "value")
    coli = sh.idx("Couleur", "color")
    levels = []
    for row in sh.rows:
        code = clean(sh.get(row, ci))
        if not code:
            continue
        levels.append({
            "code": code,
            "label_fr": clean(sh.get(row, li)),
            "level_value": to_num(sh.get(row, vi)),
            "range_start": to_num(sh.get(row, mn)),
            "range_end": to_num(sh.get(row, mx)),
            "color": clean(sh.get(row, coli)),
        })
    return levels


def extract_risk_entities(wb):
    sh = get_sheet(wb, "3.2 RiskEntities", "RiskEntities")
    if not sh:
        return []
    ni = sh.idx("Entité de Risque", "entite de risque", "name")
    ai = sh.idx("API Key", "api key")
    wi = sh.idx("Pondération", "ponderation", "weight")
    eti = sh.idx("Entity Type", "entity type")
    obi = sh.idx("Obligatoire", "mandatory")
    rvi = sh.idx("Référence Valeurs", "reference valeurs", "values sheet")
    ents = []
    for row in sh.rows:
        name = clean(sh.get(row, ni))
        if not name:
            continue
        ref = clean(sh.get(row, rvi))
        values_sheet = ref
        if ref and ref.upper().startswith("RSK:"):
            values_sheet = ref[4:].strip()
        et = clean(sh.get(row, eti))
        ents.append({
            "name": name,
            "label_fr": name,
            "weight": to_num(sh.get(row, wi)),
            "applied_to": [et] if et else [],
            "form_field_key": clean(sh.get(row, ai)),
            "values_sheet": values_sheet,
            "mandatory": bool(to_bool(sh.get(row, obi))),
        })
    return ents


def _parse_forced_level(action):
    """Extract the forced risk-level code from a free-text action string."""
    if not action:
        return None
    a = str(action).upper()
    for code in ("UR", "HR", "MR", "LR", "RE", "RM", "RF"):
        if re.search(r"\b" + code + r"\b", a):
            return code
    return None


def extract_forcing_rules(wb):
    sh = get_sheet(wb, "3.3 BusinessRules", "BusinessRules")
    if not sh:
        return []
    cdi = sh.idx("Condition")
    aci = sh.idx("Action")
    api = sh.idx("Appliqué à", "applique a", "applied_to")
    pri = sh.idx("Priorité", "priorite", "priority")
    rules = []
    for row in sh.rows:
        cond = clean(sh.get(row, cdi))
        if not cond:
            continue
        applied = clean(sh.get(row, api)) or ""
        action = clean(sh.get(row, aci))
        rules.append({
            "priority": to_num(sh.get(row, pri)),
            "condition": cond,
            "description": cond,
            "action": action,
            "forced_level": _parse_forced_level(action),
            "blocks": bool(action and "block" in action.lower()),
            "applied_to": [x.strip() for x in applied.split(";") if x.strip()],
        })
    return rules


def extract_risk_values(wb):
    sh = get_sheet(wb, "RSK_Lists")
    if not sh:
        return []
    ki = sh.idx("RSK_Code", "rsk code")
    ci = sh.idx("Code")
    li = sh.idx("Libellé", "libelle", "label")
    ri = sh.idx("Risque", "risk", "risk level")
    vals = []
    for row in sh.rows:
        ent = clean(sh.get(row, ki))
        code = clean(sh.get(row, ci))
        if not ent or code is None:
            continue
        rl = clean(sh.get(row, ri))
        vals.append({
            "entity_name": ent,
            "value_code": code,
            "label_fr": clean(sh.get(row, li)),
            "risk_level": rl.upper() if rl else None,
        })
    return vals


def extract_lov(wb):
    sh = get_sheet(wb, "LOV_Lists")
    if not sh:
        return []
    ki = sh.idx("LOV_Code", "lov code", "tag")
    ci = sh.idx("Code")
    li = sh.idx("Libellé", "libelle", "label")
    grouped = {}
    order = []
    for row in sh.rows:
        tag = clean(sh.get(row, ki))
        code = clean(sh.get(row, ci))
        if not tag or code is None:
            continue
        if tag not in grouped:
            grouped[tag] = []
            order.append(tag)
        grouped[tag].append({"code": code, "label_fr": clean(sh.get(row, li))})
    return [{"tag": t, "values": grouped[t]} for t in order]


def extract_roles(wb):
    # The KYC template numbers this 10.1, the AML template 8.1. Both are named
    # explicitly and in that order: get_sheet's last resort is a substring match,
    # and leaving "Roles" to find "8.1 Roles" by accident would just as happily
    # bind to any future sheet whose name contains "roles".
    sh = get_sheet(wb, "10.1 Roles", "8.1 Roles", "Roles")
    if not sh:
        return []
    ci = sh.idx("Code Rôle", "code role", "code")
    ni = sh.idx("Libellé Rôle", "libelle role", "name", "label")
    di = sh.idx("Description")
    ei = sh.idx("Actif", "enabled", "is enabled")
    roles = []
    for row in sh.rows:
        code = clean(sh.get(row, ci))
        if not code:
            continue
        roles.append({
            "code": code,
            "name": clean(sh.get(row, ni)) or code,
            "description": clean(sh.get(row, di)),
            # NO `Actif` COLUMN MEANS ACTIVE, NOT INACTIVE. The KYC template has
            # the column; the AML one does not, and to_bool(None) is False — so
            # reading an AML SFD reported every role as disabled. Nothing consumes
            # this today (the injector always sets is_enabled=true), which is
            # exactly why it would have gone unnoticed until something did.
            "is_enabled": True if ei is None else bool(to_bool(sh.get(row, ei))),
        })
    return roles


def extract_permission_matrix(wb):
    sh = get_sheet(wb, "10.2 SectionsAccess", "8.2 SectionsAccess", "SectionsAccess")
    if not sh:
        return []
    si = sh.idx("Section")
    ssi = sh.idx("Sous-Section", "sous section", "sub-section")
    di = sh.idx("Description")
    ri = sh.idx("Rôles", "roles")
    out = []
    for row in sh.rows:
        sec = clean(sh.get(row, si))
        if not sec:
            continue
        roles_raw = clean(sh.get(row, ri)) or ""
        out.append({
            "section": sec,
            "sub_section": clean(sh.get(row, ssi)),
            "description": clean(sh.get(row, di)),
            "roles": [x.strip() for x in roles_raw.split(";") if x.strip()],
        })
    return out


def extract_segments(wb):
    """AML sheet 2.1 Segments — the customer segments.

    A SEGMENT IS A RULE. REIS has no standalone segment entity to create: the
    segmentation rule's NAME *is* the segment name, and `customers_categories`
    rows appear only when a segmentation SCAN assigns customers. So this sheet
    and 2.2 SegmentCriteria describe two halves of one `rules` row, and the part
    injects them together.
    """
    sh = get_sheet(wb, "2.1 Segments", "Segments")
    if not sh:
        return []
    ci = sh.idx("Code", "code segment")
    li = sh.idx("Libellé", "libelle", "label", "name")
    di = sh.idx("Description")
    ei = sh.idx("Entity Type", "entity type", "type entite")
    out = []
    for row in sh.rows:
        code = clean(sh.get(row, ci))
        if not code:
            continue
        out.append({
            "code": code,
            "label": clean(sh.get(row, li)) or code,
            "description": clean(sh.get(row, di)),
            "entity_type": clean(sh.get(row, ei)),
        })
    return out


def extract_segment_criteria(wb):
    """AML sheet 2.2 SegmentCriteria — one boolean formula per segment.

    The formula lands in `rules.code` verbatim. It is SpEL evaluated against a
    customer, and it must return a boolean: whenever it returns true for a
    customer during a segmentation scan, that customer joins the segment.
    """
    sh = get_sheet(wb, "2.2 SegmentCriteria", "SegmentCriteria")
    if not sh:
        return []
    ci = sh.idx("Code Segment", "code segment", "code")
    fi = sh.idx("Formule", "formula", "rule")
    di = sh.idx("Description")
    out = []
    for row in sh.rows:
        code = clean(sh.get(row, ci))
        if not code:
            continue
        out.append({
            "code": code,
            "formula": clean(sh.get(row, fi)),
            "description": clean(sh.get(row, di)),
        })
    return out


def extract_aml_indicators(wb):
    """AML sheet 3.1 Indicators — the ML-TF indicator catalogue for this client.

    NOTE WHAT THIS SHEET DOES NOT CARRY: no DSL, no threshold PARAMETER names,
    no catalogue code. It is the business description only. The formulas and the
    parameter names are authored by aml-indicators-agent against the engine and
    confirmed with the consultant — see that agent, not this parser.
    """
    sh = get_sheet(wb, "3.1 Indicators", "Indicators")
    if not sh:
        return []
    ci = sh.idx("Code")
    li = sh.idx("Libellé", "libelle", "label", "rule name")
    di = sh.idx("Description")
    ti = sh.idx("Type Indicateur", "type indicateur", "indicator type")
    vi = sh.idx("Variables Contrôlées", "variables controlees")
    cu = sh.idx("Cumul")
    pc = sh.idx("Période de Cumul", "periode de cumul")
    tc = sh.idx("Type de Cumul", "type de cumul")
    fc = sh.idx("Fréquence Contrôle", "frequence controle")
    sc = sh.idx("Score")
    out = []
    for row in sh.rows:
        code = clean(sh.get(row, ci))
        if not code:
            continue
        out.append({
            "code": code,
            "rule_name": clean(sh.get(row, li)),
            "description": clean(sh.get(row, di)),
            "indicator_type": clean(sh.get(row, ti)),
            "variables": clean(sh.get(row, vi)),
            "cumul": bool(to_bool(sh.get(row, cu))),
            "cumul_period": clean(sh.get(row, pc)),
            "cumul_type": clean(sh.get(row, tc)),
            "frequency": clean(sh.get(row, fc)),
            "score": clean(sh.get(row, sc)),
        })
    return out


def extract_aml_thresholds(wb):
    """AML sheet 4.1 Thresholds — one row per (indicator, segment) with a value.

    These are the PER-SEGMENT values (threshold_entity_value). The sheet does NOT
    carry the threshold PARAMETER name that the DSL references (#MaxTotalAmount_X)
    — `Code Seuil` is a sheet-local code such as S_01_PP_LR, not the REIS name.
    Nor does it carry the DEFAULT value that threshold_entity needs. The agent
    proposes both and the consultant confirms.
    """
    sh = get_sheet(wb, "4.1 Thresholds", "Thresholds")
    if not sh:
        return []
    ii = sh.idx("Code Indicateur", "code indicateur")
    si = sh.idx("Code Segment", "code segment")
    ci = sh.idx("Code Seuil", "code seuil")
    pi = sh.idx("Priorité", "priorite", "priority")
    vi = sh.idx("Seuil", "seuil", "value")
    ti = sh.idx("Type")
    di = sh.idx("Seuil par Défaut", "seuil par defaut", "default")
    out = []
    for row in sh.rows:
        ind = clean(sh.get(row, ii))
        if not ind:
            continue
        out.append({
            "indicator_code": ind,
            "segment": clean(sh.get(row, si)),
            "threshold_code": clean(sh.get(row, ci)),
            "priority": clean(sh.get(row, pi)),
            "value": clean(sh.get(row, vi)),
            "type": clean(sh.get(row, ti)) or "LONG",
            "is_default": bool(to_bool(sh.get(row, di))),
        })
    return out


def extract_aml_queues(wb):
    """AML sheet 5.4 Queues — the alert-handling queue chain.

    A queue chain is a maker-checker control with no workflow: the analyst queue
    names the director queue in `File suivante`, and `Exclure l'utilisateur`
    stops the same person checking their own work.
    """
    sh = get_sheet(wb, "5.4 Queues", "Queues")
    if not sh:
        return []
    idx = {k: sh.idx(*v) for k, v in {
        "name": ("Nom",), "type": ("Type",), "roles": ("Role", "Rôle"),
        "description": ("Description",), "enabled": ("Activé", "Active"),
        "finish": ("Mode du bouton terminer",),
        "status": ("Statut de l'alerte sortante",),
        "sub_status": ("État d'alerte sortante", "Etat d'alerte sortante"),
        "next_queue": ("File suivante",),
        "exclude_user": ("Exclure l'utilisateur",),
        "exit_rule": ("Règles de sortie", "Regles de sortie"),
        # The access mode the case takes when it LEAVES this queue. Without it the
        # case hops correctly but keeps the previous queue's mode, so the director
        # opens it with the analyst's permissions -- inverted, and silent.
        "exit_access_mode": ("Mode d'accès de sortie", "Mode d'acces de sortie",
                             "Exit access mode"),
    }.items()}
    out = []
    for row in sh.rows:
        name = clean(sh.get(row, idx["name"]))
        if not name:
            continue
        out.append({
            "name": name,
            "case_type": clean(sh.get(row, idx["type"])),
            "roles": [x.strip() for x in (clean(sh.get(row, idx["roles"])) or "").split(";")
                      if x.strip()],
            "description": clean(sh.get(row, idx["description"])),
            "is_enabled": bool(to_bool(sh.get(row, idx["enabled"]))),
            "finish_button_mode": clean(sh.get(row, idx["finish"])),
            "exiting_alert_status": clean(sh.get(row, idx["status"])),
            "exiting_alert_sub_status": clean(sh.get(row, idx["sub_status"])),
            "next_queue": clean(sh.get(row, idx["next_queue"])),
            "exclude_user": bool(to_bool(sh.get(row, idx["exclude_user"]))),
            "exit_rule": clean(sh.get(row, idx["exit_rule"])),
            "exit_access_mode": clean(sh.get(row, idx["exit_access_mode"])),
        })
    return out


def extract_aml_queue_rules(wb):
    """AML sheet 5.5 QueueRules — exit / post-creation / expiration rules.

    NOTE THE GRAMMAR. These land in `rules` as type 13 and are written in the
    LEGACY FRENCH grammar (si ... alors action ...), the same one KYC business
    rules use — NOT the SpEL of segments and indicators. The sheet states them as
    prose, so the agent must translate, not transcribe.
    """
    sh = get_sheet(wb, "5.5 QueueRules", "QueueRules")
    if not sh:
        return []
    ni = sh.idx("Nom")
    pi = sh.idx("Priorité", "priorite", "priority")
    ti = sh.idx("Type")
    ci = sh.idx("Condition")
    ai = sh.idx("Action")
    out = []
    for row in sh.rows:
        name = clean(sh.get(row, ni))
        if not name:
            continue
        out.append({
            "name": name,
            "priority": clean(sh.get(row, pi)),
            "type": clean(sh.get(row, ti)),
            "condition": clean(sh.get(row, ci)),
            "action": clean(sh.get(row, ai)),
        })
    return out


def extract_aml_case_configs(wb):
    """AML sheet 5.6 CaseConfigurations — one row per case type VERSION.

    A `case_config` row IS a version; the product keeps several per case type but
    only ONE deployed at a time.
    """
    sh = get_sheet(wb, "5.6 CaseConfigurations", "CaseConfigurations")
    if not sh:
        return []
    ci = sh.idx("Code Case Type", "code case type")
    vi = sh.idx("Version")
    di = sh.idx("Description")
    qi = sh.idx("File initiale", "file initiale")
    ai = sh.idx("Actif", "active")
    out = []
    for row in sh.rows:
        code = clean(sh.get(row, ci))
        if not code:
            continue
        out.append({
            "case_type": code,
            "version": clean(sh.get(row, vi)),
            "description": clean(sh.get(row, di)),
            "initial_queue": clean(sh.get(row, qi)),
            "is_enabled": bool(to_bool(sh.get(row, ai))),
        })
    return out


def extract_aml_access_modes(wb):
    """AML sheet 5.7 CaseTaskAccessModes — per-task visibility, per mode.

    One mode per role. `Start Mode` marks the mode a new case instance opens in.
    """
    sh = get_sheet(wb, "5.7 CaseTaskAccessModes", "CaseTaskAccessModes")
    if not sh:
        return []
    ci = sh.idx("Code Case Type", "code case type")
    vi = sh.idx("Version")
    mi = sh.idx("Mode Name", "mode name")
    si = sh.idx("Start Mode", "start mode")
    oi = sh.idx("Ordre Task", "ordre task")
    ti = sh.idx("Task Name", "task name")
    ai = sh.idx("Access Mode", "access mode")
    # V1.2 addition. Required only when the task is a form-submission task, and
    # it must name a form code declared on 5.2. Absent on V1.1 sheets, which is
    # not an error — it just means no task on this chain opens a form.
    fi = sh.idx("Code Formulaire", "code formulaire", "Form Code", "form code")
    out = []
    for row in sh.rows:
        code = clean(sh.get(row, ci))
        if not code:
            continue
        out.append({
            "case_type": code,
            "version": clean(sh.get(row, vi)),
            "mode_name": clean(sh.get(row, mi)),
            "start_mode": bool(to_bool(sh.get(row, si))),
            "task_order": clean(sh.get(row, oi)),
            "task_name": clean(sh.get(row, ti)),
            "access_mode": clean(sh.get(row, ai)),
            "form_code": clean(sh.get(row, fi)),
        })
    return out


def extract_aml_task_forms(wb):
    """AML sheet 5.2 — the field list of each task form the queue chain uses.

    SHEET NAME: two template generations exist. V1.2 renamed `5.2 WF_AML_Forms`
    to `5.2 AML_Forms` (entity WFAMLFormField -> AMLFormField). Both are
    accepted here for the same reason `aml-spec-checker` accepts both: SFDs in
    the field carry whichever generation their template used, and refusing one
    would reject a perfectly valid SFD.

    KEY COLUMN: the form code is `Code AML FORM`. Some SFDs seeded from the KYC
    workbook carry `Code KYC FORM` on this sheet instead — accepted as an alias
    and reported by the caller, because the value is right even when the header
    is wrong.

    A form is bound to a task by CODE (`case_config_task.parameters.formCode`),
    so a code here that no 5.7 row names is an orphan, and a 5.7 `Code
    Formulaire` with no form here binds a task to nothing. Neither errors at
    injection; both are reported.

    Rows are field definitions, not forms: several rows share one form code. The
    agent turns them into FormIO JSON — this only transcribes what the SFD says.
    """
    sh = get_sheet(wb, "5.2 AML_Forms", "5.2 WF_AML_Forms", "AML_Forms", "WF_AML_Forms")
    if not sh:
        return []
    ci = sh.idx("Code AML FORM", "code aml form", "Code KYC FORM", "code kyc form")
    idx = {k: sh.idx(*v) for k, v in {
        "entity_type": ("Type de client", "type de client"),
        "role": ("Groupe d'utilisateurs", "groupe d'utilisateurs"),
        "panel": ("PANEL", "Panel"),
        "field_name": ("Field Name", "field name"),
        "api_field": ("API Field", "api field"),
        "field_type": ("Field Type", "field type"),
        "data_type": ("Data Type", "data type"),
        "format": ("Format",),
        "order": ("Order", "Ordre"),
        "multivalue": ("Multivaleur", "multivaleur"),
        "min_length": ("Min_length", "min_length"),
        "max_length": ("Max_length", "max_length"),
        "required": ("Required", "Obligatoire"),
        "hidden": ("Hidden", "Masqué", "Masque"),
        "disabled": ("Disabled", "Désactivé", "Desactive"),
        "min_value": ("Min_value", "min_value"),
        "max_value": ("Max_value", "max_value"),
        "default_value": ("Default Value", "default value"),
        "reference_lov": ("Reference LOV", "reference lov"),
    }.items()}
    out = []
    for row in sh.rows:
        code = clean(sh.get(row, ci))
        api = clean(sh.get(row, idx["api_field"]))
        # A row with neither a form code nor a field key is spacing, not data.
        if not code and not api:
            continue
        out.append({
            "form_code": code,
            "entity_type": clean(sh.get(row, idx["entity_type"])),
            "role": clean(sh.get(row, idx["role"])),
            "panel": clean(sh.get(row, idx["panel"])),
            "field_name": clean(sh.get(row, idx["field_name"])),
            "api_field": api,
            "field_type": clean(sh.get(row, idx["field_type"])),
            "data_type": clean(sh.get(row, idx["data_type"])),
            "format": clean(sh.get(row, idx["format"])),
            "order": clean(sh.get(row, idx["order"])),
            "multivalue": bool(to_bool(sh.get(row, idx["multivalue"]))),
            "min_length": clean(sh.get(row, idx["min_length"])),
            "max_length": clean(sh.get(row, idx["max_length"])),
            "required": bool(to_bool(sh.get(row, idx["required"]))),
            "hidden": bool(to_bool(sh.get(row, idx["hidden"]))),
            "disabled": bool(to_bool(sh.get(row, idx["disabled"]))),
            "min_value": clean(sh.get(row, idx["min_value"])),
            "max_value": clean(sh.get(row, idx["max_value"])),
            "default_value": clean(sh.get(row, idx["default_value"])),
            "reference_lov": clean(sh.get(row, idx["reference_lov"])),
        })
    return out


def extract_recertification(wb):
    sh = get_sheet(wb, "7.1 Recertification", "Recertification")
    if not sh:
        return []
    codei = sh.idx("Code Recertif", "code recertif")
    rli = sh.idx("Niveau Risque", "niveau risque", "risk level")
    ti = sh.idx("Type Recertif", "type recertif")
    fi = sh.idx("Fréquence", "frequence", "period", "period months")
    ei = sh.idx("Evenement", "evénement", "event")
    out = []
    for row in sh.rows:
        rl = clean(sh.get(row, rli))
        if not rl:
            continue
        out.append({
            "code": clean(sh.get(row, codei)),
            "risk_level": rl,
            "type": clean(sh.get(row, ti)),
            "customer_type": None,
            "period_months": to_num(sh.get(row, fi)),
            "event": clean(sh.get(row, ei)),
        })
    return out


def _rows_as_dicts(sh):
    """Generic: list of {header: value} for a tabular sheet."""
    out = []
    for row in sh.rows:
        d = {}
        for i, h in enumerate(sh.header):
            if h is None:
                continue
            d[str(h).strip()] = row[i] if i < len(row) else None
        if any(v is not None and str(v).strip() for v in d.values()):
            out.append(d)
    return out


def extract_customer_field_mapping(wb):
    """Sheet 4.3 CustomerFieldMapping -> the calculated_form_value rows.

    Columns: Form | Source Field (API) | Customer Column | Description

      "Customer Column"    = a PHYSICAL column on `customers` (nation, fields0,
                             fax1, eai_id, ...)  -> calculated_form_value.name
      "Source Field (API)" = the LOGICAL name the risk engine scores
                             (country_of_residence, party_subtype, ...)
                             -> calculated_form_value.calculated_value

    A row exists only where the two names DIFFER. `nationality` is both a real
    customers column and the logical name, so it needs no row — which is why it
    is absent from the sheet even though it is a scored risk entity.

    Note the same column can carry different meanings per form: `nation` is
    country_of_residence on <PP form code> but country_of_registration on <PM form code>. That
    is why the mapping is keyed by form.
    """
    sh = get_sheet(wb, "4.3 CustomerFieldMapping", "CustomerFieldMapping")
    if not sh:
        return []
    out = []
    for row in _rows_as_dicts(sh):
        form = clean(row.get("Form"))
        logical = clean(row.get("Source Field (API)"))
        physical = clean(row.get("Customer Column"))
        if not (form and logical and physical):
            continue
        out.append({
            "form": form,                      # matches a form `name` in 4.2
            "customer_column": physical,       # -> calculated_form_value.name
            "logical_name": logical,           # -> calculated_form_value.calculated_value
            "description": clean(row.get("Description")),
        })
    return out


def extract_screening(wb):
    out = {}
    mapping = {
        "configurations": "2.1 ConfigurationLists",
        "lists": "2.2 ScreeningLists",
        "actions": "2.3 ScreeningActions",
        "data": "2.4 ScreeningData",
        "queues": "2.5 Queues",
        "queue_rules": "2.6 QueueRules",
        "tags": "2.7 Tags",
    }
    for key, sheet_name in mapping.items():
        sh = get_sheet(wb, sheet_name)
        out[key] = _rows_as_dicts(sh) if sh else []
    return out


def extract_workflows_and_transitions(wb):
    """Read the 3 WF sheets into workflows[] + transitions[]."""
    wf_sheets = [
        ("WF_EER", "5.1 WF_EER"),
        ("WF_Scan", "6.2 WF_Scan"),
        ("WF_Recertification", "7.3 WF_Recertification"),
    ]
    workflows, transitions = [], []
    for wkey, sheet_name in wf_sheets:
        sh = get_sheet(wb, sheet_name)
        if not sh or not sh.rows:
            continue
        ci = sh.idx("Code Etape", "code etape", "state code")
        li = sh.idx("Libellé", "libelle", "label")
        ri = sh.idx("Rôle", "role")
        tti = sh.idx("Type Tâche", "type tache", "task type")
        cdi = sh.idx("Condition Déclenchement", "condition declenchement", "condition")
        tai = sh.idx("Transition Accepter", "transition accepter")
        tri = sh.idx("Transition Rejeter", "transition rejeter")
        di = sh.idx("Délai (jours)", "delai (jours)", "delai", "sla")
        ni = sh.idx("Notification")
        oi = sh.idx("Ordre", "order")
        states = []
        for row in sh.rows:
            code = clean(sh.get(row, ci))
            if not code:
                continue
            states.append({
                "code": code,
                "name_fr": clean(sh.get(row, li)),
                "type": clean(sh.get(row, tti)),
                "assigned_role": clean(sh.get(row, ri)),
                "sla_hours": to_num(sh.get(row, di)),
                "order": to_num(sh.get(row, oi)),
                "notification": clean(sh.get(row, ni)),
                "condition": clean(sh.get(row, cdi)),
            })
            acc = clean(sh.get(row, tai))
            rej = clean(sh.get(row, tri))
            if acc:
                transitions.append({"workflow_key": wkey, "from": code, "to": acc,
                                    "action": "accept", "condition": clean(sh.get(row, cdi))})
            if rej:
                transitions.append({"workflow_key": wkey, "from": code, "to": rej,
                                    "action": "reject", "condition": clean(sh.get(row, cdi))})
        if states:
            workflows.append({"key": wkey, "name": wkey.replace("_", " "), "states": states})
    return workflows, transitions


def extract_mail_templates(wb):
    sh = get_sheet(wb, "5.3 Mail_Templates", "Mail_Templates")
    if not sh:
        return []
    ci = sh.idx("Code WF TASK", "code wf task", "code")
    ni = sh.idx("Mail Name", "mail name", "name")
    oi = sh.idx("Objet", "subject")
    cti = sh.idx("Contenu", "content", "body")
    di = sh.idx("Destinataire", "recipient")
    cci = sh.idx("CC")
    out = []
    for row in sh.rows:
        code = clean(sh.get(row, ci))
        if not code:
            continue
        out.append({
            "code": code,
            "name": clean(sh.get(row, ni)),
            "subject": clean(sh.get(row, oi)),
            "body": clean(sh.get(row, cti)),
            "recipient": clean(sh.get(row, di)),
            "cc": clean(sh.get(row, cci)),
        })
    return out


def extract_reports(wb):
    # ONE EXTRACTOR, BOTH TEMPLATES. The KYC SFD numbers these sheets 9.1/9.2 and
    # the AML one 6.1/6.2, and the two use different column vocabularies for the
    # same things. Aliasing is the whole difference — there is no second reader.
    sh = get_sheet(wb, "9.1 Reports", "6.1 Reports", "Reports")
    if not sh:
        return []
    ci = sh.idx("Code Rapport", "code rapport", "report code", "code")
    li = sh.idx("Libellé", "libelle", "name fr", "name")
    ti = sh.idx("Type Rapport", "type rapport", "type")
    fgi = sh.idx("Formulaire de Génération", "formulaire de generation", "generation form")
    # AML-only. NOT an access grant: it is the address a scheduled export is sent
    # to. Report ACCESS still comes from the SectionsAccess matrix, and reading
    # this as a role would hand every report to whoever is named here.
    ri = sh.idx("Destinataire Export", "destinataire export", "export recipient")
    pgi = sh.idx("Paramètres Génération", "parametres generation", "parameters")
    fri = sh.idx("Fréquence Génération", "frequence generation", "frequency")
    fmi = sh.idx("Format Export", "format export", "output format", "format")
    ai = sh.idx("Actif", "enabled")
    di = sh.idx("Description")
    reports = []
    for row in sh.rows:
        code = clean(sh.get(row, ci))
        if not code:
            continue
        reports.append({
            "code": code,
            "name_fr": clean(sh.get(row, li)),
            "type": clean(sh.get(row, ti)),
            "generation_form": clean(sh.get(row, fgi)),
            "parameters": clean(sh.get(row, pgi)),
            "frequency": clean(sh.get(row, fri)),
            "output_format": clean(sh.get(row, fmi)),
            "is_enabled": bool(to_bool(sh.get(row, ai))),
            "description": clean(sh.get(row, di)),
            "export_recipient": clean(sh.get(row, ri)),
            "fields": [],
        })
    # attach 9.2 fields grouped by report code
    fsh = get_sheet(wb, "9.2 Report_Fields", "6.2 Report_Fields", "Report_Fields")
    if fsh:
        rci = fsh.idx("Code Rapport", "code rapport", "code")
        fni = fsh.idx("Field Name", "field name", "Code Champ", "code champ")
        fti = fsh.idx("Field Type", "field type", "Source Données", "source donnees")
        dti = fsh.idx("Data Type", "data type", "Type")
        oi = fsh.idx("Order", "Ordre")
        # AML-only: the label the column carries in the rendered report, and the
        # engine key it reads. Both are needed to author JRXML from the sheet
        # rather than from the catalogue.
        lei = fsh.idx("Libellé EN", "libelle en", "label en")
        lfi = fsh.idx("Libellé FR", "libelle fr", "label fr")
        aki = fsh.idx("Clé API Reis", "cle api reis", "api key")
        by_code = {r["code"]: r for r in reports}
        for row in fsh.rows:
            rc = clean(fsh.get(row, rci))
            fn = clean(fsh.get(row, fni))
            if not rc or not fn or rc not in by_code:
                continue
            by_code[rc]["fields"].append({
                "name": fn,
                "field_type": clean(fsh.get(row, fti)),
                "data_type": clean(fsh.get(row, dti)),
                "order": to_num(fsh.get(row, oi)),
                "label_en": clean(fsh.get(row, lei)),
                "label_fr": clean(fsh.get(row, lfi)),
                "api_key": clean(fsh.get(row, aki)),
            })
    return reports


# ---------------------------------------------------------------------------
# Assembly
# ---------------------------------------------------------------------------
def convert(xlsx_path, project_name=None):
    wb = openpyxl.load_workbook(xlsx_path, data_only=True)

    project_info = extract_project_info(wb)
    forms = extract_forms(wb)
    risk_levels = extract_risk_levels(wb)
    risk_entities = extract_risk_entities(wb)
    forcing_rules = extract_forcing_rules(wb)
    risk_values = extract_risk_values(wb)
    lov = extract_lov(wb)
    roles = extract_roles(wb)
    permission_matrix = extract_permission_matrix(wb)
    recertification = extract_recertification(wb)
    screening = extract_screening(wb)
    workflows, transitions = extract_workflows_and_transitions(wb)
    mail_templates = extract_mail_templates(wb)
    reports = extract_reports(wb)

    client = project_info.get("Client")
    project = project_name or (norm(client).replace(" ", "_").upper() if client else Path(xlsx_path).stem)

    result = {
        "forms": forms,
        "risk_levels": risk_levels,
        "risk_entities": risk_entities,
        "risk_values": risk_values,
        "lov": lov,
        "roles": roles,
        "permission_matrix": permission_matrix,
        "users": [],
        "recertification": recertification,
        "screening": screening,
        "workflows": workflows,
        "transitions": transitions,
        "mail_templates": mail_templates,
        "reports": reports,
        "form_conditions": [],
        "stock": {},
        "aml_scenarios": [],
        "transaction_codes": [],
        "watchlists": {},
        "forcing_rules": forcing_rules,
    }

    counts = {k: (len(v) if isinstance(v, (list, dict)) else v) for k, v in result.items()}
    wb.close()
    return {
        "extraction_result": {
            "source": "xlsx-declarative-template",
            "source_file": str(xlsx_path),
            "project": project,
            **result,
            "metadata": {
                "parser": "sfd_read.py",
                "template": "Vneuron declarative SFD KYC template",
                "client": client,
                "project_info": {k: (v if not hasattr(v, "isoformat") else v.isoformat())
                                 for k, v in project_info.items()},
                "counts": counts,
                "warnings": [],
                "confidence": "high",
            },
        }
    }


# ---------------------------------------------------------------------------
# Part registry
#
# One entry per config part, in dependency order. `sheets` is what the part
# reads (used by the diagnostic inventory and to tell the consultant which SFD
# tabs matter); `fn` returns only that part's slice of the workbook.
#
# Keep this in sync with `_index.yaml` — it is the same part list.

def _part_risk(wb):
    # Sheet 3.3 BusinessRules is NOT read here: forcing rules are rules, and the
    # `rules` part owns them (it emits them with the right family and type). The
    # risk emitter never consumed them, so claiming the sheet here would make
    # `--sheets` report it as covered when nothing acted on it.
    return {
        "risk_levels": extract_risk_levels(wb),
        "risk_entities": extract_risk_entities(wb),
        "risk_values": extract_risk_values(wb),
    }


def _part_lov(wb):
    # forms come along so the caller can confirm every tag a form fetches
    # (/lov/fetch/<tag>) actually exists in LOV_Lists.
    return {"lov": extract_lov(wb), "forms": extract_forms(wb)}


def _part_roles(wb):
    return {"roles": extract_roles(wb), "permission_matrix": extract_permission_matrix(wb)}


def _part_forms(wb):
    return {"forms": extract_forms(wb),
            "customer_field_mapping": extract_customer_field_mapping(wb)}


def _part_workflows(wb):
    workflows, transitions = extract_workflows_and_transitions(wb)
    return {
        "workflows": workflows,
        "transitions": transitions,
        "mail_templates": extract_mail_templates(wb),
        "recertification": extract_recertification(wb),
    }


def _part_queues(wb):
    scr = extract_screening(wb)
    return {"queues": scr.get("queues", []), "queue_rules": scr.get("queue_rules", [])}


def _part_rules(wb):
    """The three rule families, from the two sheets that hold them.

    REIS keeps them apart — separate List pages in the UI, separate `rules.type`
    in the database — so they are read as separate keys and never merged:

      3.3 BusinessRules  -> business rules   (type 0)   onboarding / KYC card update
      2.6 QueueRules     -> scan + queue rules (11/12/13)

    2.6 holds two families because the SFD template has no scan-rule sheet; the
    emitter separates them by what the rule does.
    """
    scr = extract_screening(wb)
    return {
        "business_rules": extract_forcing_rules(wb),      # sheet 3.3
        "queue_rules": scr.get("queue_rules", []),        # sheet 2.6
    }


def _part_reports(wb):
    # 10.2 comes along because report ACCESS is derived from it: the SFD has no
    # per-report role column (ENTITY 17 defines none, and `Destinataire Export`
    # is the email recipient for scheduled sends, not an access grant). So the
    # roles holding the Reports section get every report.
    return {"reports": extract_reports(wb),
            "section_access": extract_permission_matrix(wb)}


# `sheets` must list EXACTLY the sheets the part's `fn` actually opens — no
# aspirational entries. The whole value of `--sheets` is that an unclaimed sheet
# means "nothing reads this", so a wrong entry here hides a real gap.
PARTS = {
    "risk": {
        "order": 1,
        "sheets": ["3.1 RiskLevels", "3.2 RiskEntities", "RSK_Lists"],
        "fn": _part_risk,
    },
    "lov": {
        "order": 2,
        "sheets": ["LOV_Lists", "4.2 KYC_Forms"],
        "fn": _part_lov,
    },
    "roles": {
        "order": 3,
        "sheets": ["10.1 Roles", "10.2 SectionsAccess"],
        "fn": _part_roles,
    },
    "forms": {
        # extract_forms() reads every *_Forms sheet, not just the customer ones:
        # workflow task forms and report input forms come from here too.
        "order": 4,
        "sheets": ["4.2 KYC_Forms", "4.3 CustomerFieldMapping", "5.2 WF_EER_Forms",
                   "6.3 WF_Scan_Forms", "7.4 WF_Recertification_Forms", "9.3 Report_Forms"],
        "fn": _part_forms,
    },
    "workflows": {
        "order": 5,
        "sheets": ["5.1 WF_EER", "6.2 WF_Scan", "7.3 WF_Recertification",
                   "5.3 Mail_Templates", "7.1 Recertification"],
        "fn": _part_workflows,
    },
    "rules": {
        # Before queues: batch_queues.exit_rule is a hard FK into rules.
        # (The reverse link — a rule's move_to("<queue>") — is by NAME and
        # resolved at run time, so it does not force the opposite order.)
        "order": 6,
        "sheets": ["3.3 BusinessRules", "2.6 QueueRules"],
        "fn": _part_rules,
    },
    "queues": {
        "order": 7,
        "sheets": ["2.5 Queues", "2.6 QueueRules"],
        "fn": _part_queues,
    },
    "reports": {
        "order": 8,
        "sheets": ["9.1 Reports", "9.2 Report_Fields", "10.2 SectionsAccess"],
        "fn": _part_reports,
    },
}

PART_IDS = sorted(PARTS, key=lambda p: PARTS[p]["order"])

# ---------------------------------------------------------------------------
# AML / TM parts.
#
# A part belongs to a MODULE, because the sheet it reads is named by that
# module's SFD template: roles are 10.1/10.2 in the KYC template and 8.1/8.2 in
# the AML one. The PARSER is shared wherever the sheet SHAPE is the same — for
# roles it is identical bar an `Actif` column — so a module reuses `fn` rather
# than getting a copy of it.
#
# This is NOT a licence to point a KYC part at an AML sheet. It applies only
# where the two templates describe the same entity with the same columns.
# Anything AML-specific (indicators, thresholds, segments) needs its own parser
# and its own agent; see _index.yaml -> module_scope.
# ---------------------------------------------------------------------------
def _part_aml_queues(wb):
    """5.2 + 5.4-5.7 read together: a queue, the rule it exits by, the case type
    version it serves, that version's access modes and the forms its tasks open
    are one deliverable. Reading them apart lets a queue name an exit rule that
    was never created, or a task bind a form code that does not exist.

    5.2 belongs here even though it is numbered with the workflow sheets: on a
    queue-based client there is no workflow, and 5.2's only consumers are the
    FORM_SUBMISSION tasks 5.7 names. The agent used to declare 5.2 as a source
    while this reader never loaded it, so it read the workbook itself and the
    run's provenance under-reported which sheets were consulted."""
    return {"queues": extract_aml_queues(wb),
            "queue_rules": extract_aml_queue_rules(wb),
            "case_configs": extract_aml_case_configs(wb),
            "access_modes": extract_aml_access_modes(wb),
            "task_forms": extract_aml_task_forms(wb)}


def _part_indicators(wb):
    """3.1 + 4.1 read together: an indicator and its per-segment thresholds are
    one deliverable, and a threshold row whose indicator is absent from 3.1
    would otherwise pass unnoticed."""
    return {"indicators": extract_aml_indicators(wb),
            "thresholds": extract_aml_thresholds(wb)}


def _part_segments(wb):
    """2.1 + 2.2 are ONE part: each segment is a single `rules` row whose name
    comes from 2.1 and whose `code` comes from 2.2. Reading them separately
    would let a segment be created with no criterion, which injects cleanly and
    then never matches a customer."""
    return {"segments": extract_segments(wb),
            "segment_criteria": extract_segment_criteria(wb)}


PARTS_TM = {
    "roles": {
        "order": 1,
        "sheets": ["8.1 Roles", "8.2 SectionsAccess"],
        "fn": _part_roles,
    },
    "segments": {
        # Before thresholds: threshold_entity_value.category is a plain varchar
        # holding the SEGMENT NAME with no foreign key, so a threshold row that
        # names a segment which does not exist injects happily and silently
        # applies to nobody.
        "order": 2,
        "sheets": ["2.1 Segments", "2.2 SegmentCriteria"],
        "fn": _part_segments,
    },
    "indicators": {
        # After segments: the per-segment threshold values name segments.
        "order": 3,
        "sheets": ["3.1 Indicators", "4.1 Thresholds"],
        "fn": _part_indicators,
    },
    "reports": {
        # After roles: report access is granted to the roles holding the Reports
        # section, and a report nobody can see is a report nobody asked for.
        # Same reader and same emitter as KYC — only the sheet numbers and the
        # column vocabulary differ, and both are handled by aliases. The `type`
        # column is derived from the output path, so the manifest comes out as
        # `tm` here and `kyc` there without the emitter knowing either.
        "order": 5,
        "sheets": ["6.1 Reports", "6.2 Report_Fields", "8.2 SectionsAccess"],
        "fn": _part_reports,
    },
    # NOT "queues": the KYC registry already uses that name, and both modules
    # share one EMITTERS dict in sfd_to_csv.py. A duplicate key overwrites
    # silently and the wrong emitter runs against the other module's data.
    "aml-queues": {
        # After roles: batch_queue_in_roles resolves role NAMES, and a queue with
        # no resolvable role is invisible to every user.
        # The queue RULES (5.5) land in `rules` and batch_queues.exit_rule is a
        # hard FK into it, so the rules must exist before the queue that names
        # them — the same ordering the KYC parts already document.
        "order": 4,
        # 5.2 carries the task forms the chain opens; it is read by the same
        # part because a form code only means anything next to the 5.7 row that
        # names it. Either template generation of the sheet name is accepted.
        "sheets": ["5.2 AML_Forms", "5.4 Queues", "5.5 QueueRules",
                   "5.6 CaseConfigurations", "5.7 CaseTaskAccessModes"],
        "fn": _part_aml_queues,
    },
}

MODULE_PARTS = {"kyc": PARTS, "tm": PARTS_TM}
DEFAULT_MODULE = "kyc"


def parts_for(module=DEFAULT_MODULE):
    """Return the part registry for a module. Unknown module -> KeyError with
    the known list, rather than a silent fallback to KYC."""
    if module not in MODULE_PARTS:
        raise KeyError(f"Unknown module '{module}'. Known: {', '.join(sorted(MODULE_PARTS))}")
    return MODULE_PARTS[module]


def part_ids_for(module=DEFAULT_MODULE):
    p = parts_for(module)
    return sorted(p, key=lambda x: p[x]["order"])


ALL_PART_IDS = sorted({p for m in MODULE_PARTS.values() for p in m})

# Sheets no part reads, and why. Anything with data that is NOT listed here and
# NOT claimed by a part is an unknown gap — `--sheets` flags it as TODO so it
# cannot pass unnoticed.
#
# TWO KINDS, and the distinction matters to whoever reads `--sheets`:
#   "BY DESIGN: ..."  no part will ever read it. Configured elsewhere, or the
#                     data lives on another sheet. Nothing to build.
#   "GAP: ..."        a config part could read it and none does. Real missing
#                     feature; the data is silently unused today.
#
# THESE LABELS ARE MIRRORED in _index.yaml -> known_gaps[sfd-sheets-no-part-reads].
# They drifted apart once (the two files gave watchlists opposite verdicts).
# Change both together, or a consultant gets a different answer depending on
# which one they happen to read.
KNOWN_GAPS = {
    "1.1 ProjectInfo":              "BY DESIGN: metadata — read by extract_project_info(), not a config part",
    "3.4 LOVs":                     "BY DESIGN: catalogue sheet; the values live in LOV_Lists",
    # Screening / watchlists: configured MANUALLY in the REIS UI right after
    # installation, and dependent on the install's list files. Install-time work,
    # not configuration — there is no part to build here.
    "2.1 ConfigurationLists":       "BY DESIGN: screening/watchlists are configured manually in the UI at install time",
    "2.2 ScreeningLists":           "BY DESIGN: screening/watchlists are configured manually in the UI at install time",
    "2.3 ScreeningActions":         "BY DESIGN: screening/watchlists are configured manually in the UI at install time",
    "2.4 ScreeningData":            "BY DESIGN: screening/watchlists are configured manually in the UI at install time",
    "2.7 Tags":                     "BY DESIGN: screening/watchlists are configured manually in the UI at install time",
    "4.1 RelationTypes":            "GAP: customer relations not covered",
    "6.1 KYC_Scan":                 "BY DESIGN: scan jobs are configured manually in the UI — quick to do, and the queues part still covers 2.5/2.6",
    "7.2 RecertificationRules":     "GAP: recertification rules not covered",
    "7.5 RecertificationTriggers":  "GAP: recertification triggers not covered",
    # Initiation: REIS may fold it into the EER decision process (one BPMN, which
    # is how it was delivered) OR run it as a separate WF_KYC_INIT_* process from
    # the product catalogue. Which one applies is the SFD's call — and the
    # workflows part reads 5.1/6.2/7.3 only, so a SEPARATELY specified initiation
    # process goes unread. Ask at discovery which shape this client wants.
    "8.1 Initiation":               "GAP: workflows part does not read 8.x — unread if initiation is a separate process",
    "8.2 WF_Initiation":            "GAP: workflows part does not read 8.x — unread if initiation is a separate process",
    "8.3 WF_Initiation_Forms":      "GAP: workflows part does not read 8.x — unread if initiation is a separate process",
    "LQT_Lists":                    "BY DESIGN: AML lookup values — out of scope for KYC config",
    "_Config":                      "BY DESIGN: template machinery",
    "_Instructions":                "BY DESIGN: template machinery",
}


def read_part(xlsx_path, part, module=DEFAULT_MODULE):
    """Return {key: rows} for ONE config part of ONE module.

    Raises KeyError on an unknown module or an unknown part FOR THAT MODULE —
    asking for a KYC-only part with --module tm is an error, not a fallback.
    """
    registry = parts_for(module)
    if part not in registry:
        raise KeyError(
            f"Unknown part '{part}' for module '{module}'. "
            f"Known parts: {', '.join(part_ids_for(module))}")
    wb = openpyxl.load_workbook(xlsx_path, data_only=True)
    try:
        return registry[part]["fn"](wb)
    finally:
        wb.close()


def sheet_inventory(xlsx_path):
    """Diagnostic: every sheet, its row count, which part reads it, and — when
    nothing reads it — why.

    Lets a consultant see at a glance whether a tab they filled is actually
    consumed. A populated sheet that no part reads and that is not a documented
    gap comes back as UNKNOWN, so silent coverage holes cannot hide.
    """
    claimed = {}
    for pid in PART_IDS:
        for s in PARTS[pid]["sheets"]:
            claimed.setdefault(norm(s).lower(), []).append(pid)
    gaps = {norm(k).lower(): v for k, v in KNOWN_GAPS.items()}

    wb = openpyxl.load_workbook(xlsx_path, data_only=True)
    try:
        out = []
        for name in wb.sheetnames:
            ws = wb[name]
            key = norm(name).lower()
            parts = claimed.get(key, [])
            rows = max(0, (ws.max_row or 1) - 1)   # minus the header row
            if parts:
                note = ""
            elif key in gaps:
                note = gaps[key]
            elif rows > 0:
                note = "UNKNOWN — has data but no part reads it"
            else:
                note = "empty"
            out.append({"sheet": name, "rows": rows,
                        "parts": ",".join(parts) or "-", "note": note})
        return out
    finally:
        wb.close()


# ---------------------------------------------------------------------------
# Rendering

def _cell(v):
    """Flatten one value for TSV. Nested structures are summarised, not dumped —
    use --format json when the detail matters."""
    if v is None:
        return ""
    if isinstance(v, (list, tuple)):
        return f"[{len(v)} items]"
    if isinstance(v, dict):
        return f"{{{len(v)} keys}}"
    return str(v).replace("\t", " ").replace("\r", " ").replace("\n", " ")


def _to_tsv(data):
    """Render {key: rows} as one TSV block per key, headers unioned across rows."""
    out = []
    for key, rows in data.items():
        out.append(f"## {key}")
        if not rows:
            out.extend(["(empty)", ""])
            continue
        if isinstance(rows, dict):
            out.extend(f"{k}\t{_cell(v)}" for k, v in rows.items())
            out.append("")
            continue

        headers = []
        for r in rows:
            if isinstance(r, dict):
                headers.extend(h for h in r if h not in headers)
        if not headers:                      # list of scalars
            out.extend(_cell(r) for r in rows)
            out.append("")
            continue

        out.append("\t".join(str(h) for h in headers))
        for r in rows:
            out.append("\t".join(_cell(r.get(h)) if isinstance(r, dict) else "" for h in headers))
        out.append("")
    return "\n".join(out)


def main():
    ap = argparse.ArgumentParser(
        description="Read one config part out of a declarative SFD template.")
    ap.add_argument("xlsx_path", nargs="?", help="Path to the declarative SFD .xlsx")
    ap.add_argument("--part", choices=ALL_PART_IDS, help="Config part to read")
    ap.add_argument("--module", choices=sorted(MODULE_PARTS), default=DEFAULT_MODULE,
                    help=f"Module whose SFD template is being read (default: {DEFAULT_MODULE})")
    ap.add_argument("--format", choices=("json", "tsv"), default="json",
                    help="Output format (default: json)")
    ap.add_argument("--list-parts", action="store_true",
                    help="List known parts and the SFD sheets each reads")
    ap.add_argument("--sheets", action="store_true",
                    help="Diagnostic: every sheet, its row count, and which part reads it")
    args = ap.parse_args()

    if args.list_parts:
        for mod in sorted(MODULE_PARTS):
            reg = MODULE_PARTS[mod]
            print(f"[{mod}]")
            for pid in part_ids_for(mod):
                print(f"  {reg[pid]['order']}. {pid:<10} {', '.join(reg[pid]['sheets'])}")
        return

    if not args.xlsx_path:
        ap.error("xlsx_path is required (omit it only with --list-parts)")
    p = Path(args.xlsx_path)
    if not p.exists():
        print(f"ERROR: File not found: {p}", file=sys.stderr)
        sys.exit(1)
    if p.suffix.lower() not in (".xlsx", ".xlsm"):
        print(f"ERROR: Expected .xlsx, got: {p.suffix}", file=sys.stderr)
        sys.exit(1)

    if args.sheets:
        rows = sheet_inventory(p)
        print(f"{'sheet':<32} {'rows':>6}  {'parts':<10} note")
        for r in rows:
            print(f"{r['sheet']:<32} {r['rows']:>6}  {r['parts']:<10} {r['note']}")
        unknown = [r for r in rows if r["note"].startswith("UNKNOWN")]
        if unknown:
            print(f"\n{len(unknown)} sheet(s) hold data that no config part reads:",
                  file=sys.stderr)
            for r in unknown:
                print(f"  - {r['sheet']} ({r['rows']} rows)", file=sys.stderr)
        return

    if not args.part:
        ap.error("--part is required (see --list-parts), or use --sheets")

    data = read_part(p, args.part, args.module)
    if args.format == "tsv":
        print(_to_tsv(data))
    else:
        print(json.dumps(data, indent=2, ensure_ascii=False, default=str))


if __name__ == "__main__":
    main()
