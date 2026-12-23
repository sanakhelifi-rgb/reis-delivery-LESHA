#!/usr/bin/env python3
"""Generate the fillable AML SFD template from the bundled config template.

The config template (`tools/aml-spec-checker/data/Config_Template_AML_V1.2.xlsx`)
is a SCHEMA DECLARATION workbook (Entity / Field / Type / Required /
Reference rows). Projects, however, need a FILLABLE workbook: one sheet per
entity, one column per declared field, ready to receive delivery data.

Hand-maintaining that fillable template is what caused every drift we had to
repair (bilingual headers, `Code KYC FORM` vs `Code AML FORM`, missing
`Source Données`, the 5.2 rename…). This script removes the drift by
deriving the fillable template from the SAME schema object the checker
derives its rules from — so "conform to the template" and "passes the
checker" are the same statement by construction.

Usage
-----
    py scripts/generate_aml_sfd_template.py                    # → SFD-AML-TEMPLATE-V1.5.xlsx at repo root
    py scripts/generate_aml_sfd_template.py --out <path.xlsx>
    py scripts/generate_aml_sfd_template.py --version V1.5

Re-run it after ANY change to the bundled config template, and re-distribute
the produced workbook to the projects.
"""
from __future__ import annotations

import argparse
import importlib.util
import sys
from datetime import date
from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.comments import Comment
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

TOOLKIT_ROOT = Path(__file__).resolve().parent.parent
TOOL_DIR = TOOLKIT_ROOT / "tools" / "aml-spec-checker"
CONFIG_TEMPLATE = TOOL_DIR / "data" / "Config_Template_AML_V1.2.xlsx"

# Palette — required vs optional headers must be distinguishable without
# altering the header TEXT (the checker matches column names exactly).
FILL_REQUIRED = PatternFill("solid", fgColor="1F4E5F")
FILL_OPTIONAL = PatternFill("solid", fgColor="5A7D8C")
FILL_SECTION = PatternFill("solid", fgColor="EAF1F4")
FONT_HEADER = Font(color="FFFFFF", bold=True, size=10)
THIN = Side(style="thin", color="B7C4CC")
BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)


def _load_schema():
    """Build the Schema exactly as `aml-spec-checker` does at import time."""
    if not CONFIG_TEMPLATE.exists():
        sys.exit(f"[FATAL] config template not found: {CONFIG_TEMPLATE}")
    if str(TOOLKIT_ROOT) not in sys.path:
        sys.path.insert(0, str(TOOLKIT_ROOT))
    lib_dir = TOOL_DIR / "lib"
    if str(lib_dir) not in sys.path:
        sys.path.insert(0, str(lib_dir))

    from core.extractors import aml_config_template as profile  # noqa: E402

    # The module must be registered before exec: its `Schema` dataclass
    # resolves annotations through sys.modules[cls.__module__].
    spec = importlib.util.spec_from_file_location(
        "aml_template_schema", str(lib_dir / "template_schema.py"))
    ts = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = ts
    spec.loader.exec_module(ts)

    wb = load_workbook(str(CONFIG_TEMPLATE), read_only=True)
    schema = ts.build_schema(profile.parse(wb))
    wb.close()
    return schema


def _config_sheet_order() -> list[str]:
    """Entity sheet names in the order the config template declares them."""
    wb = load_workbook(str(CONFIG_TEMPLATE), read_only=True)
    order = [s for s in wb.sheetnames
             if not s.startswith("_") and s != "LQT_Lists"]
    wb.close()
    return order


def _lqt_buckets() -> dict[str, list[tuple[str, str]]]:
    """LQT_Lists bucket → [(code, label)], preserving declaration order."""
    wb = load_workbook(str(CONFIG_TEMPLATE), read_only=True)
    buckets: dict[str, list[tuple[str, str]]] = {}
    for row in wb["LQT_Lists"].iter_rows(min_row=2, values_only=True):
        if not row or row[0] is None:
            continue
        name = str(row[0])
        if name.startswith("──"):
            continue
        code = "" if len(row) < 2 or row[1] is None else str(row[1])
        label = "" if len(row) < 3 or row[2] is None else str(row[2])
        buckets.setdefault(name, []).append((code, label))
    wb.close()
    return buckets


def _header_note(entity: str, col: str, schema) -> str:
    """Consultant-facing description of one column, from the schema."""
    bits: list[str] = []
    req_u = schema.required_unconditional.get(entity) or []
    req_c = (schema.required_conditional.get(entity) or {}).get(col)
    if col in req_u:
        bits.append("OBLIGATOIRE")
    elif req_c:
        dep_field, _op, dep_value = req_c
        bits.append(f"Obligatoire si {dep_field} = {dep_value}")
    else:
        bits.append("Optionnel")

    ftype = (schema.field_types.get(entity) or {}).get(col)
    if ftype:
        bits.append(f"Type : {ftype}")
    fmt = (schema.format_codes.get(entity) or {}).get(col)
    if fmt:
        bits.append(f"Format : {fmt}")
    rng = (schema.ranges.get(entity) or {}).get(col)
    if rng and any(v is not None for v in rng):
        lo, hi = rng
        bits.append(f"Bornes : {lo} … {hi}")
    if col in (schema.multi_value_fields.get(entity) or set()):
        bits.append("Multi-valeurs — séparateur « ; »")
    ref = (schema.list_refs.get(entity) or {}).get(col)
    if ref:
        bits.append(f"Référence : valeur existante de « {ref} »")
    enum = (schema.enums.get(entity) or {}).get(col)
    if enum:
        vals = sorted(enum)
        shown = ", ".join(vals[:12]) + (" …" if len(vals) > 12 else "")
        bits.append(f"Valeurs autorisées : {shown}")
    return "\n".join(bits)


def _add_validation(ws, col_idx: int, values: list[str]) -> None:
    """Attach a dropdown to a data column (rows 2..500)."""
    joined = ",".join(v for v in values if v)
    if not joined or len(joined) > 250:      # Excel inline-list limit
        return
    dv = DataValidation(type="list", formula1=f'"{joined}"', allow_blank=True,
                        showDropDown=False)
    dv.error = "Valeur hors liste — voir la note de l'en-tête."
    dv.errorTitle = "Valeur non autorisée"
    ws.add_data_validation(dv)
    letter = get_column_letter(col_idx)
    dv.add(f"{letter}2:{letter}500")


def build(out_path: Path, version: str) -> None:
    schema = _load_schema()
    order = _config_sheet_order()
    buckets = _lqt_buckets()

    wb = Workbook()
    wb.remove(wb.active)

    # ── _Instructions ───────────────────────────────────────────────────────
    ws = wb.create_sheet("_Instructions")
    ws.column_dimensions["A"].width = 118
    lines = [
        (f"SFD AML — Template de saisie {version}", True),
        ("", False),
        (f"Généré le {date.today().isoformat()} à partir de "
         f"{CONFIG_TEMPLATE.name} (schéma de référence du contrôle qualité).", False),
        ("Ce fichier est produit automatiquement par "
         "scripts/generate_aml_sfd_template.py : ses feuilles et ses colonnes", False),
        ("sont exactement celles que le schéma déclare. Un SFD rempli sur ce "
         "template est donc conforme par construction", False),
        ("aux contrôles de l'outil « aml-spec-checker ».", False),
        ("", False),
        ("COMMENT REMPLIR", True),
        ("1. Une feuille par entité. Ne renommez ni les feuilles ni les "
         "en-têtes de colonnes : l'outil les identifie par leur nom.", False),
        ("2. Une ligne = un enregistrement. Commencez en ligne 2. "
         "N'insérez pas de ligne de titre ni de ligne vide intercalaire.", False),
        ("3. Survolez un en-tête de colonne : la note indique le caractère "
         "obligatoire, le type, les bornes, les valeurs autorisées", False),
        ("   et les références vers d'autres feuilles.", False),
        ("4. En-tête bleu foncé = colonne obligatoire. En-tête bleu clair = "
         "colonne optionnelle.", False),
        ("5. Champs multi-valeurs : séparez les valeurs par « ; » sans espace "
         "superflu (la note de l'en-tête le précise).", False),
        ("6. Colonnes à liste fermée : une liste déroulante est proposée. "
         "Les listes de référence sont sur la feuille LQT_Lists.", False),
        ("7. Colonnes « Référence » : la valeur doit exister dans la feuille "
         "citée (ex. Code Segment doit exister dans 2.1 Segments).", False),
        ("8. Ne supprimez aucune feuille, même si le module est hors "
         "périmètre : laissez-la vide, l'outil la traitera en conséquence.", False),
        ("", False),
        ("CONTRÔLE AVANT LIVRAISON", True),
        ("   qcheck run --tool aml-spec-checker --sfd <ce-fichier-rempli>.xlsx", False),
        ("", False),
        ("PÉRIMÈTRE", True),
    ]
    for text, is_title in lines:
        c = ws.cell(row=ws.max_row + 1 if ws.max_row > 1 or ws["A1"].value else 1, column=1, value=text)
        c.alignment = Alignment(wrap_text=False, vertical="center")
        if is_title:
            c.font = Font(bold=True, size=11, color="1F4E5F")

    for sheet_name in order:
        entity = schema.sheet_to_entity.get(sheet_name)
        cols = schema.expected_columns.get(entity) or []
        req = len(schema.required_unconditional.get(entity) or [])
        c = ws.cell(row=ws.max_row + 1, column=1,
                    value=f"   {sheet_name}  —  {len(cols)} colonne(s), "
                          f"dont {req} obligatoire(s)")
        c.alignment = Alignment(vertical="center")

    # ── one sheet per entity ────────────────────────────────────────────────
    for sheet_name in order:
        entity = schema.sheet_to_entity.get(sheet_name)
        cols = schema.expected_columns.get(entity) or []
        if not cols:
            print(f"[WARN] no columns derived for {sheet_name!r} — sheet skipped")
            continue
        ws = wb.create_sheet(sheet_name)
        req_u = schema.required_unconditional.get(entity) or []
        multi = schema.multi_value_fields.get(entity) or set()
        enums = schema.enums.get(entity) or {}

        for i, col in enumerate(cols, start=1):
            cell = ws.cell(row=1, column=i, value=col)
            cell.font = FONT_HEADER
            cell.fill = FILL_REQUIRED if col in req_u else FILL_OPTIONAL
            cell.alignment = Alignment(horizontal="center", vertical="center",
                                       wrap_text=True)
            cell.border = BORDER
            note = _header_note(entity, col, schema)
            if note:
                cm = Comment(note, "aml-spec-checker")
                cm.width, cm.height = 320, 150
                cell.comment = cm
            ws.column_dimensions[get_column_letter(i)].width = \
                max(14, min(38, len(col) + 6))
            # Dropdown only for single-value closed lists: a multi-value cell
            # legitimately holds "A;B", which a list validation would reject.
            if col in enums and col not in multi:
                _add_validation(ws, i, sorted(enums[col]))

        ws.row_dimensions[1].height = 34
        ws.freeze_panes = "A2"
        ws.auto_filter.ref = f"A1:{get_column_letter(len(cols))}1"

    # ── LQT_Lists (reference lists, self-contained) ──────────────────────────
    ws = wb.create_sheet("LQT_Lists")
    for i, h in enumerate(["Liste", "Code", "Libellé"], start=1):
        c = ws.cell(row=1, column=i, value=h)
        c.font, c.fill, c.border = FONT_HEADER, FILL_REQUIRED, BORDER
        c.alignment = Alignment(horizontal="center", vertical="center")
    ws.column_dimensions["A"].width = 26
    ws.column_dimensions["B"].width = 26
    ws.column_dimensions["C"].width = 62
    r = 2
    for name, entries in buckets.items():
        sc = ws.cell(row=r, column=1, value=f"── {name} ──")
        sc.font = Font(bold=True, color="1F4E5F", size=10)
        for cc in range(1, 4):
            ws.cell(row=r, column=cc).fill = FILL_SECTION
        r += 1
        for code, label in entries:
            ws.cell(row=r, column=1, value=name)
            ws.cell(row=r, column=2, value=code)
            ws.cell(row=r, column=3, value=label)
            r += 1
    ws.freeze_panes = "A2"

    out_path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(out_path)

    n_cols = sum(len(schema.expected_columns.get(schema.sheet_to_entity.get(s)) or [])
                 for s in order)
    print(f"[OK] {out_path}")
    print(f"     {len(order)} entity sheet(s), {n_cols} column(s), "
          f"{len(buckets)} reference list(s), derived from {CONFIG_TEMPLATE.name}")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--out", default=None,
                   help="Output xlsx (default: <repo>/SFD-AML-TEMPLATE-<version>.xlsx)")
    p.add_argument("--version", default="V1.5",
                   help="Version label shown in _Instructions and the default filename.")
    a = p.parse_args()
    out = Path(a.out) if a.out else \
        TOOLKIT_ROOT.parent / f"SFD-AML-TEMPLATE-{a.version}.xlsx"
    build(out, a.version)


if __name__ == "__main__":
    main()
