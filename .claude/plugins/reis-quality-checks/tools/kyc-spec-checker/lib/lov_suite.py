# -*- coding: utf-8 -*-
"""
lov_suite.py — LOV / risk-entity suite (A0–A7 + B1/C/D) of kyc-spec-checker
============================================================================
Lineage: physical merge of `kyc-lov-risk-checker/runner_hook.py` (v0.3.0).
The check logic (`AnnexChecker` here + sibling `sfd_crosscheck.py`) is
unchanged; only the plumbing differs:

  - the qcheck entry point is `run_suite(ctx, mode)`, called by the
    `runner_hook.py` orchestrator (never directly by the engine);
  - the standalone CLI lives in `runner_hook.py`, not here;
  - this suite does NO Excel I/O of its own — it returns the findings and
    the orchestrator writes them as a sheet of the single output workbook
    (`append_findings_sheet` / `write_findings_workbook` below);
  - `sfd_crosscheck` is loaded by file path under a uniquely-prefixed
    module name so it can never collide with the legacy tool's copy when
    both tools run in the same process.

Step 1 — A0–A7 on the synthesised annex view of the SFD (LOV catalogue +
         R<n>-<Label> risk-entity-values).
Step 2 — B1, C1a/b, C2, C3, D1–D3 cross-check between the synthesised view
         and the rest of the SFD (NiveauRisque, EntiteRisque, KYC/WF
         FormFields, lookups).

An adapter (`_build_legacy_inputs`) reshapes the SFD's extractor output
(`kyc_sfd` profile + in-process `kyc_referentiels.parse`) into the
`annex_data` / `sfd_data` dicts the checkers already consume.
"""

from __future__ import annotations

import importlib.util
import re
import sys
import traceback
from datetime import datetime
from pathlib import Path
from typing import Any

# "R2-Onboarding Channel" → "Onboarding Channel" (V1.1 values-sheet labels)
_R_SHEET_PREFIX_RX = re.compile(r"^[Rr]\d+\s*-\s*")

THIS = Path(__file__).resolve().parent          # .../kyc-spec-checker/lib

# Allow `from core.extractors...` in standalone/dev runs (the toolkit root is
# three levels up: lib/ → tool/ → tools/ → reis-quality-toolkit).
_TOOLKIT_ROOT = THIS.parent.parent.parent
if str(_TOOLKIT_ROOT) not in sys.path:
    sys.path.insert(0, str(_TOOLKIT_ROOT))

TOOL_ID = "kyc-spec-checker"


def _sibling(name: str):
    """Load a sibling module from this lib/ folder by file path under a
    unique module name (see template_suite._sibling for the rationale —
    avoids sys.modules collisions with the legacy v1 tools)."""
    unique = f"_kyc_spec_checker_{name}"
    mod = sys.modules.get(unique)
    if mod is None:
        path = THIS / f"{name}.py"
        spec = importlib.util.spec_from_file_location(unique, path)
        mod = importlib.util.module_from_spec(spec)
        sys.modules[unique] = mod
        spec.loader.exec_module(mod)
    return mod

try:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter
except ImportError:
    print("ERROR: openpyxl is required.  pip install openpyxl")
    sys.exit(1)


# ── Criticality table ────────────────────────────────────────────────────────
CRIT = {
    # Step 1
    "A0": ("Bloquant", "B", 100),
    "A1": ("Bloquant", "B", 100),
    "A2": ("Bloquant", "B", 100),
    "A3": ("Majeur",   "M",  50),
    "A4": ("Bloquant", "B", 100),
    "A5": ("Bloquant", "B", 100),
    "A6": ("Mineur",   "m",  20),
    "A7": ("Majeur",   "M",  50),
    # Step 2
    "B1":  ("Bloquant", "B", 100),
    "C1a": ("Bloquant", "B", 100),
    "C1b": ("Bloquant", "B", 100),
    "C2":  ("Majeur",   "M",  50),
    "C3":  ("Mineur",   "m",  20),
    "D1":  ("Bloquant", "B", 100),
    "D2":  ("Majeur",   "M",  50),
    "D3":  ("Mineur",   "m",  20),
}

_STEP1_IDS = ["A0", "A1", "A2", "A3", "A4", "A5", "A6", "A7"]
_STEP2_IDS = ["B1", "C1a", "C1b", "C2", "C3", "D1", "D2", "D3"]

# ── Excel styling ────────────────────────────────────────────────────────────
_THIN   = Side(style="thin", color="CCCCCC")
_BORDER = Border(left=_THIN, right=_THIN, top=_THIN, bottom=_THIN)

_FILL = {
    "header":   PatternFill("solid", fgColor="1565C0"),
    "pass":     PatternFill("solid", fgColor="D5F5E3"),
    "Bloquant": PatternFill("solid", fgColor="FADBD8"),
    "Majeur":   PatternFill("solid", fgColor="FDEBD0"),
    "Mineur":   PatternFill("solid", fgColor="FEF9E7"),
    "Conforme": PatternFill("solid", fgColor="D5F5E3"),
    "section":  PatternFill("solid", fgColor="E3F2FD"),
}
_FONT = {
    "header": Font(name="Calibri", bold=True, size=10, color="FFFFFF"),
    "data":   Font(name="Calibri", size=10),
    "bold":   Font(name="Calibri", bold=True, size=10),
}


# ── Helpers ──────────────────────────────────────────────────────────────────

def _nz(v: Any) -> bool:
    """True if v is a non-empty string after stripping (None → False)."""
    if v is None:
        return False
    return bool(str(v).strip())


def _norm(v: Any) -> str:
    return str(v).strip() if v is not None else ""


# ══════════════════════════════════════════════════════════════════════════════
# Step 1 — AnnexChecker (consumes annex_data dict)
# ══════════════════════════════════════════════════════════════════════════════

class AnnexChecker:
    """Runs A0–A7 against the synthesised "annex view" of the SFD.

    Input: the `annex_data` dict produced by `_build_legacy_inputs` —
    `registry`, `entities` (RiskEntityValues — R<n>-<Label> sheets) and
    `lookups` (LOVs from `LOV_Catalogue` + `LOV_Values`).
    """

    def __init__(self, annex_data: dict, source_name: str = "<xlsx>", verbose: bool = True):
        self.annex_data: dict = annex_data or {}
        self.source_name      = source_name
        self.verbose          = verbose
        self.findings: list[dict] = []   # {check, level, level_code, score, msg, ok}

    # ── finding helper ────────────────────────────────────────────────────────

    def _add(self, check_id: str, msg: str, ok: bool = False) -> None:
        lvl, lc, score = CRIT[check_id]
        self.findings.append({
            "check": check_id, "level": lvl, "level_code": lc,
            "score": score, "msg": msg, "ok": ok,
        })
        if self.verbose:
            tag = "OK" if ok else "!!"
            print(f"  [{tag}][{check_id}/{lc}] {msg}")

    def _print(self, *args, **kwargs) -> None:
        if self.verbose:
            print(*args, **kwargs)

    # ── checks ────────────────────────────────────────────────────────────────

    def check_A0(self) -> None:
        self._print("\n-- A0 [Bloquant] -- _SheetRegistry must exist and have >= 1 row --")
        registry = self.annex_data.get("registry") or []
        if not registry:
            self._add("A0", "_SheetRegistry sheet is ABSENT or empty")
        else:
            self._add("A0",
                      f"_SheetRegistry found with {len(registry)} declared sheets",
                      ok=True)

    def check_A1(self) -> None:
        self._print("\n-- A1 [Bloquant] -- every Required=True sheet must be present --")
        missing = {m["sheet_name"] for m in self.annex_data.get("missing_sheets") or []}
        any_required = False
        for r in self.annex_data.get("registry") or []:
            if not r.get("required"):
                continue
            any_required = True
            sn = r["sheet_name"]
            if sn in missing:
                self._add("A1", f"Required sheet '{sn}' is MISSING from the annex")
            else:
                self._add("A1", f"Required sheet '{sn}' is PRESENT", ok=True)
        if not any_required:
            self._print("  (no Required=True entries in registry — check skipped)")

    def check_A2(self) -> None:
        self._print("\n-- A2 [Bloquant] -- column structure matches declared SheetType --")
        entities = self.annex_data.get("entities") or {}
        lookups  = self.annex_data.get("lookups")  or {}
        missing  = {m["sheet_name"] for m in self.annex_data.get("missing_sheets") or []}

        for r in self.annex_data.get("registry") or []:
            sn  = r["sheet_name"]
            sty = (r.get("sheet_type") or "").lower()
            if sn in missing:
                self._add("A2", f"Sheet '{sn}' absent — cannot check columns (see A1)")
                continue
            if sty == "lov":
                if sn in lookups:
                    self._add("A2", f"Sheet '{sn}' (type=LOV) - column structure OK", ok=True)
                elif sn in entities:
                    self._add("A2",
                              f"Sheet '{sn}' (type=LOV) - has Risque column "
                              f"but declared LOV (unexpected)")
                else:
                    self._add("A2",
                              f"Sheet '{sn}' (type=LOV) - column structure invalid "
                              f"(Code/Libelle not found)")
            elif sty in ("riskentityvalues", "riskentitityvalues", "riskentiityvalues"):
                if sn in entities:
                    self._add("A2",
                              f"Sheet '{sn}' (type=RiskEntityValues) - column structure OK",
                              ok=True)
                elif sn in lookups:
                    self._add("A2",
                              f"Sheet '{sn}' (type=RiskEntityValues) - missing Risque "
                              f"column (only Code/Libelle present)")
                else:
                    self._add("A2",
                              f"Sheet '{sn}' (type=RiskEntityValues) - "
                              f"column structure invalid")
            else:
                self._add("A2", f"Sheet '{sn}' - unknown SheetType '{r.get('sheet_type')}' - skipped")

    def check_A3(self) -> None:
        self._print("\n-- A3 [Majeur] -- every Required=True sheet must have >= 1 data row --")
        entities = self.annex_data.get("entities") or {}
        lookups  = self.annex_data.get("lookups")  or {}
        missing  = {m["sheet_name"] for m in self.annex_data.get("missing_sheets") or []}

        for r in self.annex_data.get("registry") or []:
            if not r.get("required"):
                continue
            sn = r["sheet_name"]
            if sn in missing:
                self._add("A3", f"Sheet '{sn}' absent - cannot count rows (see A1)")
                continue
            rows = ((entities.get(sn) or {}).get("rows")
                    or (lookups.get(sn) or {}).get("rows"))
            if not rows:
                self._add("A3", f"Sheet '{sn}' - Required=True but contains NO data rows")
            else:
                self._add("A3", f"Sheet '{sn}' - {len(rows)} data row(s) found", ok=True)

    def check_A4(self) -> None:
        self._print("\n-- A4 [Bloquant] -- Code must be unique within each sheet --")
        entities = self.annex_data.get("entities") or {}
        lookups  = self.annex_data.get("lookups")  or {}

        all_sheets = {**entities, **lookups}
        for sn in sorted(all_sheets.keys()):
            entry = all_sheets[sn]
            rows = entry.get("rows") or []
            codes = [_norm(r.get("code")) for r in rows if r.get("code") is not None]
            codes = [c for c in codes if c]
            dupes = sorted({c for c in codes if codes.count(c) > 1})
            if dupes:
                self._add("A4", f"Sheet '{sn}' - duplicate Code(s): {dupes}")
            else:
                self._add("A4",
                          f"Sheet '{sn}' - all Code values unique ({len(codes)} rows)",
                          ok=True)

    def check_A5(self) -> None:
        self._print("\n-- A5 [Bloquant] -- Code/Libelle never null; Risque never null for RiskEntityValues --")
        entities = self.annex_data.get("entities") or {}
        lookups  = self.annex_data.get("lookups")  or {}

        # LOV sheets — Code + Libelle
        for sn in sorted(lookups.keys()):
            rows = lookups[sn].get("rows") or []
            issues = []
            for i, r in enumerate(rows, start=2):
                if not _nz(r.get("code")):
                    issues.append(f"row {i}: Code is null")
                if not _nz(r.get("label")):
                    issues.append(f"row {i}: Libelle is null")
            if issues:
                self._add("A5",
                          f"Sheet '{sn}' - {len(issues)} null value(s): "
                          f"{issues[:5]}{'...' if len(issues) > 5 else ''}")
            else:
                self._add("A5", f"Sheet '{sn}' - no null values in mandatory fields", ok=True)

        # RiskEntityValues — Code + Libelle + Risque
        for sn in sorted(entities.keys()):
            rows = entities[sn].get("rows") or []
            issues = []
            for i, r in enumerate(rows, start=2):
                if not _nz(r.get("code")):
                    issues.append(f"row {i}: Code is null")
                if not _nz(r.get("libelle")):
                    issues.append(f"row {i}: Libelle is null")
                if not _nz(r.get("risque")):
                    issues.append(f"row {i}: Risque is null")
            if issues:
                self._add("A5",
                          f"Sheet '{sn}' - {len(issues)} null value(s): "
                          f"{issues[:5]}{'...' if len(issues) > 5 else ''}")
            else:
                self._add("A5", f"Sheet '{sn}' - no null values in mandatory fields", ok=True)

    def check_A6(self) -> None:
        self._print("\n-- A6 [Mineur] -- Risque values are non-empty strings (format sanity) --")
        entities = self.annex_data.get("entities") or {}
        if not entities:
            self._print("  (no RiskEntityValues sheets declared - check skipped)")
            return
        for sn in sorted(entities.keys()):
            rows = entities[sn].get("rows") or []
            bad = [f"row {i}: empty Risque" for i, r in enumerate(rows, 2)
                   if not _nz(r.get("risque"))]
            if bad:
                self._add("A6",
                          f"Sheet '{sn}' - {len(bad)} empty Risque value(s): "
                          f"{bad[:5]}{'...' if len(bad) > 5 else ''}")
            else:
                self._add("A6", f"Sheet '{sn}' - all Risque values non-empty", ok=True)

    def check_A7(self) -> None:
        self._print("\n-- A7 [Majeur] -- every A_ data sheet must be declared in _SheetRegistry --")
        unknown = self.annex_data.get("unknown_sheets") or []
        unknown_names = {u["name"] for u in unknown}
        declared_present = (
            {sn for sn in (self.annex_data.get("entities") or {})}
            | {sn for sn in (self.annex_data.get("lookups") or {})}
        ) - unknown_names
        for sn in sorted(declared_present):
            self._add("A7", f"Sheet '{sn}' is declared in _SheetRegistry", ok=True)
        for u in unknown:
            self._add("A7", f"Sheet '{u['name']}' is PRESENT but NOT declared in _SheetRegistry")

    # ── Run all ───────────────────────────────────────────────────────────────

    def run_all(self) -> None:
        self._print("=" * 70)
        self._print(f"LOV-Risk Annex Checker - Step 1 (A0-A7)")
        self._print(f"Source : {self.source_name}")
        self._print("=" * 70)
        self.check_A0()
        self.check_A1()
        self.check_A2()
        self.check_A3()
        self.check_A4()
        self.check_A5()
        self.check_A6()
        self.check_A7()


# ══════════════════════════════════════════════════════════════════════════════
# Verdict aggregation
# ══════════════════════════════════════════════════════════════════════════════

def _compute_verdict(findings: list[dict]) -> tuple[int, int, str]:
    """Return (crit_fail, crit_all, verdict). `na` findings (check not
    evaluated — e.g. cascade skip) count in neither score."""
    by_check: dict[str, list[bool]] = {}
    for f in findings:
        if f.get("na"):
            continue
        by_check.setdefault(f["check"], []).append(f["ok"])

    crit_fail = 0
    crit_all  = 0
    for cid, oks in by_check.items():
        _, _, score = CRIT[cid]
        crit_all += score
        if False in oks:
            crit_fail += score

    bloquant_ids = {"A0", "A1", "A2", "A4", "A5", "B1", "C1a", "C1b", "D1"}
    majeur_ids   = {"A3", "A7", "C2", "D2"}
    mineur_ids   = {"A6", "C3", "D3"}

    bloquant_fail = any(False in by_check.get(c, [True]) for c in bloquant_ids)
    majeur_fail   = any(False in by_check.get(c, [True]) for c in majeur_ids)
    mineur_fail   = any(False in by_check.get(c, [True]) for c in mineur_ids)

    verdict = ("Bloquant" if bloquant_fail
               else "Majeur"   if majeur_fail
               else "Mineur"   if mineur_fail
               else "Conforme")
    return crit_fail, crit_all, verdict


# ══════════════════════════════════════════════════════════════════════════════
# Excel — LOV findings as ONE sheet of the single output workbook.
# The orchestrator either appends the sheet to the updated Checklist (full
# mode) or builds a standalone workbook around it (lov-only modes).
# ══════════════════════════════════════════════════════════════════════════════

FINDINGS_SHEET_NAME = "LOV & Risk Entities"


def _fill_findings_ws(ws, findings: list[dict], *, mode: str, source: str) -> None:
    """Fill one worksheet with the styled findings rows + summary block."""
    headers = ["Check", "Level", "Score", "Status", "Message"]
    for c, h in enumerate(headers, 1):
        cell = ws.cell(row=1, column=c, value=h)
        cell.font      = _FONT["header"]
        cell.fill      = _FILL["header"]
        cell.border    = _BORDER
        cell.alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[1].height = 22
    for i, w in enumerate([10, 12, 8, 8, 90], 1):
        ws.column_dimensions[get_column_letter(i)].width = w

    for r, f in enumerate(findings, start=2):
        if f.get("na"):
            status, fill = "N/A", _FILL["section"]
        else:
            status = "PASS" if f["ok"] else "FAIL"
            fill   = _FILL["pass"] if f["ok"] else _FILL[f["level"]]
        vals = [f["check"], f["level"], f["score"], status, f["msg"]]
        for c, v in enumerate(vals, 1):
            cell = ws.cell(row=r, column=c, value=v)
            cell.fill      = fill
            cell.font      = _FONT["data"]
            cell.border    = _BORDER
            cell.alignment = Alignment(
                horizontal="center" if c <= 4 else "left",
                vertical="center", wrap_text=(c == 5),
            )
        ws.row_dimensions[r].height = 15

    # Summary
    r = len(findings) + 3
    crit_fail, crit_all, verdict = _compute_verdict(findings)
    crit_pct = round(crit_fail / crit_all * 100, 1) if crit_all else 0.0
    for label, val in [
        ("Mode",                          mode),
        ("Score criticité (fail/total)",  f"{crit_fail} / {crit_all}"),
        ("Taux non-conformité",           f"{crit_pct}%"),
        ("Verdict global",                verdict),
    ]:
        cell_l = ws.cell(row=r, column=1, value=label)
        cell_v = ws.cell(row=r, column=2, value=val)
        for cell in (cell_l, cell_v):
            cell.font      = _FONT["bold"]
            cell.fill      = _FILL.get(verdict, _FILL["section"])
            cell.border    = _BORDER
            cell.alignment = Alignment(horizontal="left", vertical="center")
        r += 1

    ws.cell(row=r + 1, column=1,
            value=f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M')}  |  "
                  f"Source: {Path(source).name}")


def append_findings_sheet(xlsx_path: str, findings: list[dict],
                          *, mode: str, source: str) -> None:
    """Append (or replace) the LOV findings sheet in an existing workbook —
    the updated Checklist, so the tool emits ONE Excel file."""
    from openpyxl import load_workbook
    wb = load_workbook(xlsx_path)
    if FINDINGS_SHEET_NAME in wb.sheetnames:
        del wb[FINDINGS_SHEET_NAME]
    ws = wb.create_sheet(FINDINGS_SHEET_NAME)
    _fill_findings_ws(ws, findings, mode=mode, source=source)
    wb.save(xlsx_path)


def write_findings_workbook(output_path: str, findings: list[dict],
                            *, mode: str, source: str) -> None:
    """Standalone findings workbook — used in lov-only modes, where there is
    no Checklist to host the sheet (still one Excel file per run)."""
    wb_out = Workbook()
    ws = wb_out.active
    ws.title = FINDINGS_SHEET_NAME
    _fill_findings_ws(ws, findings, mode=mode, source=source)
    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    wb_out.save(output_path)


# ══════════════════════════════════════════════════════════════════════════════
# qcheck dispatch — `run(ctx)`
# ══════════════════════════════════════════════════════════════════════════════

def _error_verdict(tool_id: str, check_id: str, message: str) -> dict:
    return {
        "tool":  tool_id,
        "phase": "DEF",
        "checks": [{
            "id":          check_id,
            "status":      "ERROR",
            "expected":    "sfd_data dict from extractor + LOV catalogue from SFD",
            "actual":      message,
            "criticality": "Bloquant",
        }],
    }


# ── SFD → legacy (annex_data, sfd_data) adapter ──────────────────────────────

def _build_legacy_inputs(sfd_data: dict, lov_data: dict) -> tuple[dict, dict]:
    """Reshape kyc_sfd + kyc_referentiels outputs into the (annex_data, sfd_legacy)
    dicts that `AnnexChecker` and `lib/sfd_crosscheck.run_cross_check` already
    consume. No semantic change to the checks — just input plumbing.

    Mapping (new SFD-only world → legacy annex/sfd shape):
        registry entry per declared LOV (sheet_type=LOV)
            ← kyc_referentiels.discovered_lovs[*].declared_name
        registry entry per R<n>-<Label> sheet (sheet_type=RiskEntityValues)
            ← keys of kyc_sfd.risk_entity_values, with linked_entity backfilled
              from EntiteRisque's `API Key` column where `Entité de Risque`
              matches the R-sheet label.
        annex.lookups[<lov_code>] rows = {code, label}
            ← discovered_lov.rows
        annex.entities[<R-label>] rows = {code, libelle, risque}
            ← risk_entity_values[<R-label>].rows (Label FR / Risk level)
        sfd_legacy.entities.NiveauRisque = sfd_data.entities.NiveauRisque
        sfd_legacy.entities.EntiteRisque rows are augmented with a synthesised
            `Values sheet` key = `Entité de Risque` value, so C1b/D2 match
            against R-sheet labels in the synthesised registry. (The literal
            `Référence Valeurs` column is the French display label and would
            not match `Country`/`Onboarding Channel`/... directly.)
        sfd_legacy.entities.FormFields = aggregated KYCFormField + WFFormField
            with `_source_sheet` set on every row.
    """
    annex_data: dict[str, Any] = {
        "registry":       [],
        "entities":       {},
        "lookups":        {},
        "unknown_sheets": [],
        "missing_sheets": [],
    }

    entities_in = sfd_data.get("entities") or {}

    # The kyc_sfd extractor emits V1.1 entity names (RiskEntity, RiskLevel);
    # legacy hand-edited SFDs may still carry the V2.2 ones. Accept both.
    er_entry = entities_in.get("EntiteRisque") or entities_in.get("RiskEntity") or {}
    er_rows  = er_entry.get("rows") or []

    def _er_ent(r: dict) -> str:   # entity display name
        return _norm(r.get("Entité de Risque") or r.get("Entité Risque")
                     or r.get("Risk Entity") or r.get("Entity"))

    def _er_api(r: dict) -> str:   # API key
        return _norm(r.get("API Key") or r.get("Entity code") or r.get("Code"))

    def _er_ref(r: dict) -> str:   # values reference ("R1-Country", sheet label…)
        return _norm(r.get("Référence Valeurs") or r.get("Reference Values")
                     or r.get("Values sheet"))

    # EntiteRisque API Key keyed by entity name (e.g., Country → country)
    api_by_entity: dict[str, str] = {}
    for r in er_rows:
        ent, api = _er_ent(r), _er_api(r)
        if ent and api and ent not in api_by_entity:
            api_by_entity[ent] = api

    # Risk-entity values → registry (sheet_type=RiskEntityValues) + annex.entities
    for label, entry in (sfd_data.get("risk_entity_values") or {}).items():
        # V1.1 RiskEntities rows point at a values list three different ways:
        # entity display name ('Onboarding Channel'), API key ('channel' —
        # also the RSK_Lists code, i.e. usually == label) and the 'Référence
        # Valeurs' label ('R2-Onboarding Channel'). Collect all of them as
        # registry ALIASES so C1b/C2/D2 reference-matching resolves whichever
        # spelling a FormField or RiskEntity row uses.
        label_l = _norm(label).lower()
        aliases: set[str] = set()
        linked  = ""
        for r in er_rows:
            ent, api, ref = _er_ent(r), _er_api(r), _er_ref(r)
            ref_stripped = _R_SHEET_PREFIX_RX.sub("", ref)
            row_names = {x.lower() for x in (ent, api, ref, ref_stripped) if x}
            if label_l in row_names:
                aliases |= {x for x in (ent, api, ref, ref_stripped) if x}
                linked = linked or api
        linked = linked or api_by_entity.get(label, "")
        annex_data["registry"].append({
            "sheet_name":    label,
            "sheet_type":    "RiskEntityValues",
            "required":      True,
            "linked_entity": linked,
            "aliases":       sorted(aliases - {label}),
            "description":   "",
        })
        out_rows: list[dict[str, Any]] = []
        for r in (entry.get("rows") or []):
            out_rows.append({
                "code":    r.get("Code") or r.get("code"),
                "libelle": (r.get("Label FR") or r.get("Label")
                            or r.get("Libellé") or r.get("Libelle")),
                "risque":  r.get("Risk level") or r.get("Risque") or r.get("Niveau"),
            })
        annex_data["entities"][label] = {
            "source_sheet":  entry.get("source_sheet"),
            "linked_entity": linked,
            "required":      True,
            "columns":       ["Code", "Libelle", "Risque"],
            "rows":          out_rows,
        }

    # LOV catalogue → registry (sheet_type=LOV) + annex.lookups
    for d in (lov_data.get("discovered_lovs") or []):
        lov_code = d.get("declared_name")
        if not lov_code:
            continue
        label_fr = _norm(d.get("label_fr"))
        # Catalogue labels often carry alternate names ('Customer segment /
        # AML segment') — expose each part as a matching alias.
        lov_aliases = ({p.strip() for p in label_fr.split("/") if p.strip()}
                       if label_fr else set())
        annex_data["registry"].append({
            "sheet_name":    lov_code,
            "sheet_type":    "LOV",
            # A declared LOV is part of the catalogue contract — required
            # even while its rows are still empty, so A3 flags empty ones.
            "required":      True,
            "linked_entity": "",
            "aliases":       sorted(lov_aliases),
            "description":   label_fr,
        })
        annex_data["lookups"][lov_code] = {
            "source_sheet":  "LOV_Values",
            "linked_entity": "",
            "required":      True,
            "rows":          [{"code": r.get("code"), "label": r.get("label")}
                              for r in (d.get("rows") or [])],
        }

    # Surface kyc_referentiels warnings as missing_sheets so A0/A1 stay
    # actionable (e.g. "LOV_Catalogue not found").
    for w in (lov_data.get("warnings") or []):
        if w.get("kind") == "missing_sheet":
            annex_data["missing_sheets"].append({
                "sheet_name":    w.get("sheet"),
                "sheet_type":    "LOV",
                "required":      True,
                "linked_entity": "",
            })

    # Legacy sfd_data shape consumed by sfd_crosscheck.
    legacy_entities: dict[str, Any] = {
        "NiveauRisque":  (entities_in.get("NiveauRisque")
                          or entities_in.get("RiskLevel")),
        "EntiteRisque":  None,
        "FormFields":    {"source_sheets": [], "rows": []},
        "LOVCatalogue":  None,
        "LOVValues":     None,
    }

    if er_entry:
        synth_rows: list[dict[str, Any]] = []
        cols = list(er_entry.get("columns") or [])
        for r in er_rows:
            r2 = dict(r)
            ent = _er_ent(r2)
            if ent and not r2.get("Values sheet"):
                r2["Values sheet"] = ent
            synth_rows.append(r2)
        if "Values sheet" not in cols:
            cols = cols + ["Values sheet"]
        legacy_entities["EntiteRisque"] = {
            "source_sheet": er_entry.get("source_sheet"),
            "columns":      cols,
            "rows":         synth_rows,
        }

    # All form-field entities: KYCFormField + every *FormField the extractor
    # emitted (V1.1: WFEERFormField, WFScanFormField, WFRecertificationFormField,
    # WFInitiationFormField — the V2.2 'WFFormField' name only appears on
    # legacy SFDs). Previously only KYCFormField + WFFormField were scanned,
    # so V1.1 WF-form LOV references were invisible to C2/D3.
    for ff_key, ff in sorted(entities_in.items()):
        if ff_key != "KYCFormField" and not ff_key.endswith("FormField"):
            continue
        if not ff:
            continue
        src_sheet = ff.get("source_sheet")
        if src_sheet:
            legacy_entities["FormFields"]["source_sheets"].append(src_sheet)
        for r in (ff.get("rows") or []):
            rd = dict(r)
            rd.setdefault("_source_sheet", src_sheet or ff_key)
            legacy_entities["FormFields"]["rows"].append(rd)

    legacy_sfd: dict[str, Any] = {
        "entities": legacy_entities,
        "lookups":  sfd_data.get("lookups") or {},
    }

    return annex_data, legacy_sfd


def _parse_lov_catalogue(sfd_path: str | Path) -> dict:
    """Parse the SFD's `LOV_Catalogue` + `LOV_Values` sheets via the
    `kyc_referentiels` profile. Run in-process — the manifest declares only
    one extractor (`kyc_sfd`), and the LOV side is not part of `kyc_sfd`'s
    output, so we open the workbook a second time here. Returns an empty
    shell with a warning if the path is unreadable.
    """
    from openpyxl import load_workbook
    from core.extractors.kyc_referentiels import parse as parse_referentiels
    wb = load_workbook(str(sfd_path), read_only=True, data_only=True)
    try:
        return parse_referentiels(wb)
    finally:
        wb.close()


def _findings_to_canonical_verdict(tool_id: str, findings: list[dict], mode: str) -> dict:
    """Map per-finding records to the canonical {tool, phase, checks: [...]} shape."""
    checks: list[dict] = []

    # Stable id: <check_id>:<short hash of message> to allow multiple findings
    # per check id without collision.
    seen: dict[str, int] = {}
    for f in findings:
        cid = f["check"]
        seen[cid] = seen.get(cid, 0) + 1
        idx = seen[cid]
        unique_id = f"{cid}#{idx}" if idx > 1 else cid
        checks.append({
            "id":          unique_id,
            "status":      ("NA" if f.get("na") else "OK" if f["ok"] else "KO"),
            "expected":    f"{cid} conforme",
            "actual":      f["msg"],
            "criticality": f["level"],
        })

    crit_fail, crit_all, verdict = _compute_verdict(findings)
    checks.append({
        "id":          "VERDICT",
        "status":      "OK" if verdict == "Conforme" else "KO",
        "expected":    "Conforme",
        "actual":      verdict,
        "criticality": verdict if verdict != "Conforme" else "Conforme",
    })

    return {
        "tool":  tool_id,
        "phase": "DEF",
        "checks": checks,
        "meta": {
            "mode":      mode,
            "crit_fail": crit_fail,
            "crit_all":  crit_all,
            "verdict":   verdict,
        },
    }


def run_suite(ctx, mode: str = "full"):
    """LOV / risk-entity entry point, called by the runner_hook orchestrator.

    Reads the pre-extracted SFD dict from `ctx.args["sfd_data"]` (populated by
    `core.runner._apply_extractors` via the `kyc_sfd` profile) and parses the
    LOV catalogue in-process from the same file. Dispatches Step 1 and/or
    Step 2 based on `mode` (step1 / step2 / full — decided by the
    orchestrator from the `--mode` flag, NOT read from ctx.args).

    Does NO Excel I/O: returns the canonical verdict dict with the raw
    findings attached under the `findings` key — the orchestrator pops that
    key and writes the findings sheet into the single output workbook.
    """
    tool_id = TOOL_ID
    mode = (mode or "full").lower()
    sfd_data = ctx.args.get("sfd_data")
    source_path = ctx.args.get("sfd") or ctx.args.get("xlsx") or "<sfd.xlsx>"

    if not sfd_data:
        return _error_verdict(
            tool_id, "INPUT",
            "ctx.args['sfd_data'] missing — extractor did not run. "
            "Check that manifest.yaml declares "
            "`extract: {profile: kyc_sfd, as: sfd_data}` on the sfd input.",
        )

    try:
        lov_data = _parse_lov_catalogue(source_path)
    except Exception as e:
        return _error_verdict(
            tool_id, "LOV_EXTRACT",
            f"Could not parse LOV catalogue from {source_path}: "
            f"{type(e).__name__}: {e}",
        )

    annex_data, legacy_sfd = _build_legacy_inputs(sfd_data, lov_data)

    findings: list[dict] = []

    if mode in ("step1", "full"):
        checker = AnnexChecker(annex_data,
                               source_name=str(source_path),
                               verbose=False)
        try:
            checker.run_all()
            findings.extend(checker.findings)
        except Exception as e:
            return {
                "tool": tool_id, "phase": "DEF",
                "checks": [{
                    "id":          "STEP1",
                    "status":      "ERROR",
                    "expected":    "Step 1 (A0–A7) runs to completion",
                    "actual":      f"{type(e).__name__}: {e}",
                    "ecart":       traceback.format_exc(),
                    "criticality": "Bloquant",
                }],
            }

    if mode in ("step2", "full"):
        try:
            run_cross_check = _sibling("sfd_crosscheck").run_cross_check
            cross_findings = run_cross_check(
                annex_data,
                legacy_sfd,
                verbose=False,
            )
            findings.extend(cross_findings)
        except Exception as e:
            return {
                "tool": tool_id, "phase": "DEF",
                "checks": [{
                    "id":          "STEP2",
                    "status":      "ERROR",
                    "expected":    "Step 2 cross-check runs to completion",
                    "actual":      f"{type(e).__name__}: {e}",
                    "ecart":       traceback.format_exc(),
                    "criticality": "Bloquant",
                }],
            }

    verdict = _findings_to_canonical_verdict(tool_id, findings, mode)
    verdict["findings"] = findings   # popped by the orchestrator's Excel writer
    return verdict


# ══════════════════════════════════════════════════════════════════════════════
# In-process extraction helper (reused by the v2 runner_hook standalone CLI)
# ══════════════════════════════════════════════════════════════════════════════

def _extract_inproc(sfd_path: str) -> tuple[dict, dict]:
    """Standalone path — parse the SFD twice (kyc_sfd + kyc_referentiels) and
    return both dicts. The `_build_legacy_inputs` adapter then reshapes them.
    """
    from openpyxl import load_workbook
    from core.extractors.kyc_sfd import parse as parse_sfd
    from core.extractors.kyc_referentiels import parse as parse_lov
    wb = load_workbook(sfd_path, read_only=True, data_only=True)
    try:
        sfd_data = parse_sfd(wb)
        lov_data = parse_lov(wb)
    finally:
        wb.close()
    return sfd_data, lov_data
