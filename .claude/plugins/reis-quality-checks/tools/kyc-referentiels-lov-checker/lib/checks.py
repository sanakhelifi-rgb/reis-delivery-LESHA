# -*- coding: utf-8 -*-
"""
checks.py — Phase 3 : per-LOV conformity checks.

Runs C1–C4 after Discovery (Phase 1) and Resolution (Phase 2). For each LOV:

  CQ-1 Completeness
    C1a Bloquant  : every referentiel code exists in Reis
    C1b Mineur    : every enabled Reis code is listed in referentiel (stray)

  CQ-2 Labels
    C2a Bloquant  : matched pair labels agree (normalized)
    C2b Majeur    : code divergent — pair established by label only

  CQ-3 Technical integrity
    C3a Majeur    : Reis source non-empty when referentiel is non-empty
    C3b Mineur    : no duplicate codes within the Reis source
    C3c Mineur    : no null/empty name/value in enabled Reis rows

  CQ-4 Activation
    C4a Majeur    : every referentiel code is enabled in Reis
    C4b Info      : disabled Reis codes not covered by referentiel
"""

from __future__ import annotations

from dataclasses import dataclass, field

from fuzzy import norm_code, norm_label


# ── Data model ────────────────────────────────────────────────────────────────

@dataclass
class Finding:
    lov_sheet: str
    criterion: str       # "C1a", "C1b", "C2a", ...
    severity: str        # "Bloquant" | "Majeur" | "Mineur" | "Info"
    code: str = ""
    label_ref: str = ""
    label_db: str = ""
    message: str = ""


@dataclass
class CompletenessRow:
    lov_sheet: str
    code_ref: str
    code_db: str
    label_ref: str
    label_db: str
    status: str          # "OK" | "MANQUANT_DB" | "STRAY_DB" | "CODE_DIVERGENT"
                         # | "LABEL_DIVERGENT" | "INACTIVE" | "NOT_CHECKED"
    match_by: str        # "code" | "label" | "none"


@dataclass
class LovCheckResult:
    lov_sheet: str
    source_kind: str     # "lov_tag" | "table" | "none"
    source_label: str    # friendly description, e.g. "lov_tag:identity_type"
    ref_count: int
    db_count: int
    db_enabled_count: int
    completeness: list[CompletenessRow] = field(default_factory=list)
    findings: list[Finding] = field(default_factory=list)
    not_checked_reason: str = ""

    @property
    def verdict(self) -> str:
        sev = max((_SEV_ORDER[f.severity] for f in self.findings), default=0)
        return _SEV_LABELS[sev]


_SEV_ORDER = {"Info": 0, "Mineur": 1, "Majeur": 2, "Bloquant": 3}
_SEV_LABELS = {0: "Conforme", 1: "Mineur", 2: "Majeur", 3: "Bloquant"}


# ── Matching algorithm (2 passes) ─────────────────────────────────────────────

def _match_two_pass(ref_rows: list[dict], db_rows: list[dict]
                    ) -> tuple[list[tuple[dict, dict, str]],
                               list[dict], list[dict]]:
    """Return (pairs, ref_only, db_only).

    `pairs` is a list of (ref, db, match_by) where match_by is "code" or "label".
    """
    pairs: list[tuple[dict, dict, str]] = []
    # Pass 1 — by normalized code
    db_by_code: dict[str, list[dict]] = {}
    for d in db_rows:
        db_by_code.setdefault(norm_code(d["code"]), []).append(d)
    consumed_db = set()
    ref_leftover = []
    for r in ref_rows:
        nk = norm_code(r["code"])
        if nk and nk in db_by_code and db_by_code[nk]:
            # pick first unconsumed
            for d in db_by_code[nk]:
                if id(d) not in consumed_db:
                    pairs.append((r, d, "code"))
                    consumed_db.add(id(d))
                    break
            else:
                ref_leftover.append(r)
        else:
            ref_leftover.append(r)
    db_leftover = [d for d in db_rows if id(d) not in consumed_db]

    # Pass 2 — by normalized label
    db_by_label: dict[str, list[dict]] = {}
    for d in db_leftover:
        db_by_label.setdefault(norm_label(d["label"]), []).append(d)
    consumed_db2 = set()
    ref_only: list[dict] = []
    for r in ref_leftover:
        nl = norm_label(r["label"])
        if nl and nl in db_by_label and db_by_label[nl]:
            for d in db_by_label[nl]:
                if id(d) not in consumed_db2:
                    pairs.append((r, d, "label"))
                    consumed_db2.add(id(d))
                    break
            else:
                ref_only.append(r)
        else:
            ref_only.append(r)
    db_only = [d for d in db_leftover if id(d) not in consumed_db2]

    return pairs, ref_only, db_only


# ── Per-LOV evaluation ────────────────────────────────────────────────────────

def check_lov(sheet_name: str,
              ref_rows: list[dict],          # [{code, label, row_index}, ...]
              db_rows: list[dict],           # [{code, label, is_enabled, ...}, ...]
              source_kind: str,
              source_label: str) -> LovCheckResult:
    """Run CQ-1..CQ-4 on a single LOV."""
    enabled_rows = [d for d in db_rows if d.get("is_enabled") is not False]
    result = LovCheckResult(
        lov_sheet=sheet_name,
        source_kind=source_kind,
        source_label=source_label,
        ref_count=len(ref_rows),
        db_count=len(db_rows),
        db_enabled_count=len(enabled_rows),
    )

    # C3a Reis source must be non-empty when referentiel has rows
    if ref_rows and not db_rows:
        result.findings.append(Finding(
            lov_sheet=sheet_name, criterion="C3a", severity="Majeur",
            message=f"Source Reis '{source_label}' ne retourne aucune ligne "
                    f"alors que le référentiel en contient {len(ref_rows)}",
        ))

    # C3b duplicate codes in Reis
    seen_codes: dict[str, int] = {}
    for d in db_rows:
        nc = norm_code(d["code"])
        if nc:
            seen_codes[nc] = seen_codes.get(nc, 0) + 1
    for nc, n in seen_codes.items():
        if n > 1:
            result.findings.append(Finding(
                lov_sheet=sheet_name, criterion="C3b", severity="Mineur",
                code=nc,
                message=f"Code '{nc}' dupliqué {n} fois côté Reis (source {source_label})",
            ))

    # C3c null/empty name/value in enabled rows
    for d in enabled_rows:
        if not d.get("code") or not d.get("label"):
            result.findings.append(Finding(
                lov_sheet=sheet_name, criterion="C3c", severity="Mineur",
                code=str(d.get("code") or ""),
                label_db=str(d.get("label") or ""),
                message=f"Ligne Reis active avec code ou libellé vide (id={d.get('id')})",
            ))

    # 2-pass matching for C1/C2/C4
    pairs, ref_only, db_only = _match_two_pass(ref_rows, db_rows)

    for r, d, match_by in pairs:
        status = "OK"
        if match_by == "label":
            # C2b code divergent
            result.findings.append(Finding(
                lov_sheet=sheet_name, criterion="C2b", severity="Majeur",
                code=r["code"], label_ref=r["label"], label_db=d["label"],
                message=f"Code divergent — même libellé, codes différents "
                        f"(réf='{r['code']}' ↔ DB='{d['code']}')",
            ))
            status = "CODE_DIVERGENT"
        # C2a label divergence
        if match_by == "code" and norm_label(r["label"]) != norm_label(d["label"]):
            result.findings.append(Finding(
                lov_sheet=sheet_name, criterion="C2a", severity="Bloquant",
                code=r["code"], label_ref=r["label"], label_db=d["label"],
                message=f"Libellé divergent pour code '{r['code']}': "
                        f"réf='{r['label']}' ↔ DB='{d['label']}'",
            ))
            status = "LABEL_DIVERGENT" if status == "OK" else status
        # C4a activation
        if d.get("is_enabled") is False:
            result.findings.append(Finding(
                lov_sheet=sheet_name, criterion="C4a", severity="Majeur",
                code=r["code"], label_ref=r["label"], label_db=d["label"],
                message=f"Code '{r['code']}' du référentiel est désactivé en Reis",
            ))
            if status == "OK":
                status = "INACTIVE"
        result.completeness.append(CompletenessRow(
            lov_sheet=sheet_name,
            code_ref=r["code"], code_db=d["code"],
            label_ref=r["label"], label_db=d["label"],
            status=status, match_by=match_by,
        ))

    # C1a missing in DB
    for r in ref_only:
        result.findings.append(Finding(
            lov_sheet=sheet_name, criterion="C1a", severity="Bloquant",
            code=r["code"], label_ref=r["label"],
            message=f"Code '{r['code']}' du référentiel absent de Reis "
                    f"(source {source_label})",
        ))
        result.completeness.append(CompletenessRow(
            lov_sheet=sheet_name,
            code_ref=r["code"], code_db="",
            label_ref=r["label"], label_db="",
            status="MANQUANT_DB", match_by="none",
        ))

    # C1b stray in DB (only count enabled rows)
    enabled_db_ids = {id(d) for d in enabled_rows}
    for d in db_only:
        if id(d) not in enabled_db_ids:
            # C4b informational
            result.findings.append(Finding(
                lov_sheet=sheet_name, criterion="C4b", severity="Info",
                code=d["code"], label_db=d["label"],
                message=f"Code Reis '{d['code']}' désactivé, non listé au référentiel",
            ))
            continue
        result.findings.append(Finding(
            lov_sheet=sheet_name, criterion="C1b", severity="Mineur",
            code=d["code"], label_db=d["label"],
            message=f"Code Reis '{d['code']}' actif mais non listé au référentiel",
        ))
        result.completeness.append(CompletenessRow(
            lov_sheet=sheet_name,
            code_ref="", code_db=d["code"],
            label_ref="", label_db=d["label"],
            status="STRAY_DB", match_by="none",
        ))

    return result


def not_checked(sheet_name: str, reason: str, ref_count: int = 0) -> LovCheckResult:
    return LovCheckResult(
        lov_sheet=sheet_name,
        source_kind="none",
        source_label="",
        ref_count=ref_count,
        db_count=0,
        db_enabled_count=0,
        not_checked_reason=reason,
    )
