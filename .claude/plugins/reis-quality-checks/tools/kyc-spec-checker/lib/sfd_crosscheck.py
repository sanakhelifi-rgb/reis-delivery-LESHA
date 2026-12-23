# -*- coding: utf-8 -*-
"""
sfd_crosscheck.py — Step 2 cross-check (B1, C1a/b, C2, C3, D1–D3)
==================================================================
Part of `kyc-spec-checker` (lineage: verbatim check logic from
`kyc-lov-risk-checker/lib/sfd_crosscheck.py`; the standalone CLI and
report writer were dropped — the runner_hook orchestrator owns both).

Consumes the `annex_data` / `sfd_data` dicts produced by
`lov_suite._build_legacy_inputs` (which reshapes the `kyc_sfd` +
`kyc_referentiels` extractor outputs into the legacy two-half shape). This
module holds pure check logic — no sheet or column discovery, no I/O.

Entry point:
  • `run_cross_check(annex_data, sfd_data, *, verbose) -> list[Finding]`
        Called from `lov_suite.run_suite(ctx, mode)`.

Reference matching: registry entries are synthesised from the V1.1 LOV
catalogue (`LQT_Lists` grouped by `Liste`, plus declarations in `3.4 LOVs`
on client SFDs) and from `R<n>-<Label>` sheets (`sheet_name = Label`).
`3.2 RiskEntities` rows are matched by the `Risk Entity` / `Entité de Risque`
column (injected as a `Values sheet` key in the adapter); FormFields are
matched by the `Reference LOV` column. The legacy `A_`-prefix and the new
V1.1 `LIST:LQT[Liste=X]` / legacy `LIST:foo` syntaxes are all supported.
"""

from __future__ import annotations

import re
from typing import Any


# ── Criticality ───────────────────────────────────────────────────────────────
CRIT = {
    "B1":  ("Bloquant", "B", 100),
    "C1a": ("Bloquant", "B", 100),
    "C1b": ("Bloquant", "B", 100),
    "C2":  ("Majeur",   "M",  50),
    "C3":  ("Mineur",   "m",  20),
    "D1":  ("Bloquant", "B", 100),
    "D2":  ("Majeur",   "M",  50),
    "D3":  ("Mineur",   "m",  20),
}

VALUES_SHEET_VARIANTS = [
    "Values sheet", "Référence Valeurs", "Reference Valeurs",
    "Référence valeurs", "Reference valeurs", "ReferenceValeurs",
    "Valeurs", "Sheet",
]
ENTITY_CODE_VARIANTS = ["Entity code", "Code entité", "API Key", "Code"]
NIVEAU_CODE_VARIANTS = ["Code"]
FIELD_TYPE_VARIANTS  = ["Type"]

# FormField columns that carry a plain LOV/entity identifier (no LIST: prefix).
# Modern SFDs use a dedicated column; older ones embedded `LIST:foo` in `Type`.
LOV_REF_COL_VARIANTS = [
    "Reference LOV", "LOV ref", "LOV_ref", "Référence LOV", "Reference_LOV",
    "Référence Valeur LOV", "LOV reference", "Ref LOV", "RefLOV",
]

_LIST_REF_RX = re.compile(r"\bLIST\s*:\s*([^,;]+?)\s*(?=,|;|LIST\s*:|$)", re.IGNORECASE)
# V1.1 reference syntax: `LIST:LQT[Liste=DocumentType]` or `LIST:3.4 LOVs`.
# Legacy V2.2 syntax (still in some hand-edited SFDs): `LIST:DocumentType` /
# `LIST:Country`. The lax regex above matches anything up to the next
# whitespace / comma / semicolon; `_extract_list_payload` below extracts the
# semantic LOV name from either form.
_LQT_BRACKETED_RX = re.compile(r"^LQT\s*\[\s*Liste\s*=\s*([^\]]+)\s*\]\s*$", re.IGNORECASE)


def _extract_list_payload(raw: str) -> str:
    """Turn a regex-captured `LIST:...` payload into the semantic LOV name.

    V1.1: `LQT[Liste=DocumentType]` → `DocumentType`
          `3.4 LOVs`               → `3.4 LOVs` (literal — sheet reference)
    V2.2: any plain identifier      → unchanged
    """
    s = (raw or "").strip()
    if not s:
        return ""
    m = _LQT_BRACKETED_RX.match(s)
    if m:
        return m.group(1).strip()
    return s


# ── Helpers ───────────────────────────────────────────────────────────────────

def _norm(v: Any) -> str:
    return str(v).strip() if v is not None else ""


def _row_get(row: dict, variants: list[str]) -> Any:
    """Return first non-None value from row[v] for v in variants."""
    for v in variants:
        if v in row and row[v] is not None and str(row[v]).strip():
            return row[v]
    return None


_R_PREFIX_RX   = re.compile(r"^r\d+\s*-\s*")     # "R2-Onboarding Channel"
_LOV_PREFIX_RX = re.compile(r"^lov\s*:\s*")      # "LOV: Branch"


def _canon(name: Any) -> str:
    """Canonical form for registry/reference matching: lowercase, trimmed,
    legacy `A_` prefix, V1.1 `R<n>-` sheet prefix and `LOV:` ref prefix
    stripped, underscores treated as spaces, whitespace collapsed. Applied
    to BOTH sides so 'R1-Country', 'Country' and 'country' all meet."""
    s = _norm(name).lower()
    s = _LOV_PREFIX_RX.sub("", s)
    s = _R_PREFIX_RX.sub("", s)
    if s.startswith("a_"):
        s = s[2:]
    s = s.replace("_", " ")
    return " ".join(s.split())


def _registry_names(annex_data: dict) -> set[str]:
    """Canonicalised registry names ∪ their aliases (entity display name,
    API key, 'Référence Valeurs' label, catalogue label parts — attached by
    the adapter in lov_suite._build_legacy_inputs)."""
    names: set[str] = set()
    for r in annex_data.get("registry") or []:
        for n in [r.get("sheet_name")] + list(r.get("aliases") or []):
            c = _canon(n)
            if c:
                names.add(c)
    return names


def _name_matches_registry(ref: str, registry_names: set[str]) -> bool:
    """Match `ref` against the canonicalised registry-name set."""
    if not ref:
        return False
    return _canon(ref) in registry_names


def _is_inline_enum(ref: str) -> bool:
    """True when a `Reference LOV` cell holds an inline enumeration
    ('YES;NO', 'Accept / Reject') rather than a LOV name — those are not
    registry references; they surface as N/A findings, not failures."""
    return ";" in ref or "/" in ref


def _collect_form_refs(rows: list[dict]) -> dict[str, list[str]]:
    """Harvest LOV/risk-entity refs from FormField rows.

    Two sources:
      • Plain identifier in a `Reference LOV` column (or variant). This is
        what modern SFDs use (`Reference LOV = Country`).
      • Legacy `LIST:foo` strings embedded in any cell value. Older SFDs
        carried the ref inline in the `Type` column.

    Returns {ref_value: [source_sheet, ...]}. Inline enums (`YES;NO`,
    `Accept;Reject;...`) come through verbatim — they won't match the
    registry and surface as C2 findings, which is the correct behaviour.
    """
    refs: dict[str, list[str]] = {}
    for r in rows:
        src = r.get("_source_sheet", "?")
        for col in LOV_REF_COL_VARIANTS:
            if col not in r:
                continue
            v = r[col]
            if v is None:
                continue
            sv = str(v).strip()
            if not sv:
                continue
            refs.setdefault(sv, []).append(src)
        for v in r.values():
            if not isinstance(v, str):
                continue
            for m in _LIST_REF_RX.finditer(v):
                payload = _extract_list_payload(m.group(1))
                if payload:
                    refs.setdefault(payload, []).append(src)
    return refs


def _add_finding(out: list[dict], check_id: str, msg: str, ok: bool = False,
                 verbose: bool = False, na: bool = False) -> None:
    """Record one finding. `na=True` marks a check that could NOT be
    evaluated (cascade skip, inline enum, …): it is reported — never
    silently dropped — but counts in neither the pass nor the fail score."""
    lvl, lc, score = CRIT[check_id]
    out.append({
        "check": check_id, "level": lvl, "level_code": lc,
        "score": score, "msg": msg, "ok": True if na else ok, "na": na,
    })
    if verbose:
        tag = "NA" if na else ("OK" if ok else "!!")
        print(f"  [{tag}][{check_id}/{lc}] {msg}")


# ══════════════════════════════════════════════════════════════════════════════
# Per-check functions
# ══════════════════════════════════════════════════════════════════════════════

def _check_b1(annex_data: dict, sfd_data: dict, findings: list[dict],
              verbose: bool) -> None:
    """B1 — annex Risque values must exist in NiveauRisque.Code (SFD)."""
    if verbose:
        print("\n-- B1 [Bloquant] -- Risque values in annex must exist in NiveauRisque.Code --")

    nr = (sfd_data.get("entities") or {}).get("NiveauRisque") or {}
    valid_codes = {
        _norm(r.get("Code") or r.get("code"))
        for r in (nr.get("rows") or [])
        if (r.get("Code") or r.get("code"))
    }

    entities = annex_data.get("entities") or {}
    if not valid_codes:
        _add_finding(findings, "B1",
                     "NiveauRisque sheet not found or empty in SFD - cannot validate",
                     verbose=verbose)
        return

    if not entities:
        _add_finding(findings, "B1",
                     "No RiskEntityValues sheets declared on annex side - check N/A",
                     ok=True, verbose=verbose)
        return

    for sn in sorted(entities.keys()):
        rows = entities[sn].get("rows") or []
        used = {_norm(r.get("risque")) for r in rows if r.get("risque")}
        invalid = sorted(used - valid_codes)
        if invalid:
            _add_finding(findings, "B1",
                         f"Sheet '{sn}' - invalid Risque values: {invalid}  "
                         f"(valid: {sorted(valid_codes)})",
                         verbose=verbose)
        else:
            _add_finding(findings, "B1",
                         f"Sheet '{sn}' - all Risque values valid {sorted(used)}",
                         ok=True, verbose=verbose)


def _check_c1a(annex_data: dict, sfd_data: dict, findings: list[dict],
               verbose: bool) -> None:
    """C1a — every EntiteRisque row in SFD must have Values sheet filled."""
    if verbose:
        print("\n-- C1a [Bloquant] -- every EntiteRisque row must have Values sheet --")

    er = (sfd_data.get("entities") or {}).get("EntiteRisque") or {}
    rows = er.get("rows") or []
    if not rows:
        _add_finding(findings, "C1a",
                     "EntiteRisque sheet not found or empty in SFD",
                     verbose=verbose)
        return

    missing_rows = []
    for i, r in enumerate(rows, start=2):
        if not _row_get(r, VALUES_SHEET_VARIANTS):
            entity = _row_get(r, ENTITY_CODE_VARIANTS) or f"row {i}"
            missing_rows.append(str(entity))
    if missing_rows:
        _add_finding(findings, "C1a",
                     f"{len(missing_rows)} EntiteRisque row(s) without Values sheet: "
                     f"{missing_rows[:5]}{'...' if len(missing_rows) > 5 else ''}",
                     verbose=verbose)
    else:
        _add_finding(findings, "C1a",
                     f"All {len(rows)} EntiteRisque row(s) have Values sheet filled",
                     ok=True, verbose=verbose)


def _check_c1b(annex_data: dict, sfd_data: dict, findings: list[dict],
               verbose: bool) -> None:
    """C1b — every Values sheet value must match a SheetName in annex registry."""
    if verbose:
        print("\n-- C1b [Bloquant] -- Values sheet must match a SheetName in annex registry --")

    er = (sfd_data.get("entities") or {}).get("EntiteRisque") or {}
    rows = er.get("rows") or []
    registry_names = _registry_names(annex_data)
    if not rows or not registry_names:
        _add_finding(findings, "C1b",
                     "Non évalué — EntiteRisque introuvable/vide ou registre vide "
                     "(cascade C1a/A0).",
                     na=True, verbose=verbose)
        return

    bad: list[str] = []
    for r in rows:
        vsheet = _row_get(r, VALUES_SHEET_VARIANTS)
        if not vsheet:
            continue  # C1a already covers null case
        if not _name_matches_registry(_norm(vsheet), registry_names):
            entity = _row_get(r, ENTITY_CODE_VARIANTS) or "?"
            bad.append(f"{entity}->{vsheet}")
    if bad:
        _add_finding(findings, "C1b",
                     f"{len(bad)} EntiteRisque Values sheet(s) not in annex registry: "
                     f"{bad[:5]}{'...' if len(bad) > 5 else ''}",
                     verbose=verbose)
    else:
        _add_finding(findings, "C1b",
                     "All EntiteRisque Values sheet references match annex registry",
                     ok=True, verbose=verbose)


def _check_c2(annex_data: dict, sfd_data: dict, findings: list[dict],
              verbose: bool) -> None:
    """C2 — every LOV ref in KYC/WF FormFields must exist in the registry.

    Refs come from both the modern `Reference LOV` column (plain identifier)
    and the legacy `LIST:foo` inline strings.
    """
    if verbose:
        print("\n-- C2 [Majeur] -- FormField LOV refs must exist in registry --")

    ff = (sfd_data.get("entities") or {}).get("FormFields") or {}
    rows = ff.get("rows") or []
    registry_names = _registry_names(annex_data)

    refs = _collect_form_refs(rows)
    if not refs:
        _add_finding(findings, "C2",
                     "No LOV references found in FormField rows",
                     ok=True, verbose=verbose)
        return

    bad: list[str] = []
    inline: list[str] = []
    for ref in sorted(refs.keys()):
        if _is_inline_enum(ref):
            inline.append(ref)
        elif not _name_matches_registry(ref, registry_names):
            bad.append(ref)
    if inline:
        _add_finding(findings, "C2",
                     f"{len(inline)} 'Reference LOV' value(s) are inline enumerations, "
                     f"not LOV references (to review): {inline}",
                     na=True, verbose=verbose)
    if bad:
        _add_finding(findings, "C2",
                     f"{len(bad)} LOV ref(s) not in registry: {bad}",
                     verbose=verbose)
    elif not inline or len(refs) > len(inline):
        matched = sorted(set(refs) - set(inline))
        _add_finding(findings, "C2",
                     f"All {len(matched)} LOV ref(s) match registry: {matched}",
                     ok=True, verbose=verbose)


def _check_c3(annex_data: dict, sfd_data: dict, findings: list[dict],
              verbose: bool) -> None:
    """C3 — LinkedEntity in annex registry must match an Entity code in SFD EntiteRisque."""
    if verbose:
        print("\n-- C3 [Mineur] -- RiskEntityValues LinkedEntity must match EntiteRisque --")

    er = (sfd_data.get("entities") or {}).get("EntiteRisque") or {}
    rows = er.get("rows") or []
    entity_codes = {
        _norm(_row_get(r, ENTITY_CODE_VARIANTS)).lower()
        for r in rows
        if _row_get(r, ENTITY_CODE_VARIANTS)
    }
    if not entity_codes:
        _add_finding(findings, "C3",
                     "Non évalué — EntiteRisque introuvable/vide (cascade C1a).",
                     na=True, verbose=verbose)
        return

    for reg in annex_data.get("registry") or []:
        sty = (reg.get("sheet_type") or "").lower()
        if sty not in ("riskentityvalues", "riskentitityvalues", "riskentiityvalues"):
            continue
        le = _norm(reg.get("linked_entity"))
        if not le:
            continue
        if le.lower() not in entity_codes:
            _add_finding(findings, "C3",
                         f"Sheet '{reg['sheet_name']}' LinkedEntity '{le}' "
                         f"NOT found in EntiteRisque",
                         verbose=verbose)
        else:
            _add_finding(findings, "C3",
                         f"Sheet '{reg['sheet_name']}' LinkedEntity '{le}' matches "
                         f"EntiteRisque",
                         ok=True, verbose=verbose)


def _check_d1(annex_data: dict, sfd_data: dict, findings: list[dict],
              verbose: bool) -> None:
    """D1 — distinct Risque codes in annex absent from NiveauRisque.Code."""
    if verbose:
        print("\n-- D1 [Bloquant] -- distinct Risque codes in annex absent from NiveauRisque --")

    nr = (sfd_data.get("entities") or {}).get("NiveauRisque") or {}
    valid_codes = {
        _norm(r.get("Code") or r.get("code"))
        for r in (nr.get("rows") or [])
        if (r.get("Code") or r.get("code"))
    }

    used: set[str] = set()
    for entry in (annex_data.get("entities") or {}).values():
        for r in entry.get("rows") or []:
            if r.get("risque"):
                used.add(_norm(r["risque"]))
    if not used:
        _add_finding(findings, "D1",
                     "No Risque codes used in annex - check N/A",
                     ok=True, verbose=verbose)
        return

    absent = sorted(used - valid_codes)
    if absent:
        _add_finding(findings, "D1",
                     f"Risque codes absent from NiveauRisque.Code: {absent}",
                     verbose=verbose)
    else:
        _add_finding(findings, "D1",
                     f"All annex Risque codes {sorted(used)} present in SFD",
                     ok=True, verbose=verbose)


def _check_d2(annex_data: dict, sfd_data: dict, findings: list[dict],
              verbose: bool) -> None:
    """D2 — EntiteRisque rows where Values sheet is absent from annex registry."""
    if verbose:
        print("\n-- D2 [Majeur] -- EntiteRisque Values sheet missing from annex --")

    er = (sfd_data.get("entities") or {}).get("EntiteRisque") or {}
    rows = er.get("rows") or []
    registry_names = _registry_names(annex_data)
    if not rows:
        _add_finding(findings, "D2",
                     "Non évalué — EntiteRisque introuvable/vide (cascade C1a).",
                     na=True, verbose=verbose)
        return

    absent: list[str] = []
    for r in rows:
        vsheet = _row_get(r, VALUES_SHEET_VARIANTS)
        if not vsheet:
            continue
        if not _name_matches_registry(_norm(vsheet), registry_names):
            absent.append(_norm(vsheet))

    if absent:
        _add_finding(findings, "D2",
                     f"EntiteRisque Values sheet(s) absent from annex registry: "
                     f"{sorted(set(absent))}",
                     verbose=verbose)
    else:
        _add_finding(findings, "D2",
                     "All EntiteRisque Values sheets resolve to annex registry",
                     ok=True, verbose=verbose)


def _check_d3(annex_data: dict, sfd_data: dict, findings: list[dict],
              verbose: bool) -> None:
    """D3 — registry LOVs not referenced by any FormField (orphan candidates)."""
    if verbose:
        print("\n-- D3 [Mineur] -- LOVs in registry not referenced by any FormField --")

    lookups = annex_data.get("lookups") or {}
    if not lookups:
        _add_finding(findings, "D3",
                     "Non évalué — aucun catalogue LOV (cascade A0).",
                     na=True, verbose=verbose)
        return

    ff = (sfd_data.get("entities") or {}).get("FormFields") or {}
    refs = {_canon(ref) for ref in _collect_form_refs(ff.get("rows") or [])}

    # Per-LOV aliases from the registry (catalogue label parts, etc.).
    aliases_by_lov: dict[str, list[str]] = {
        r.get("sheet_name"): list(r.get("aliases") or [])
        for r in (annex_data.get("registry") or [])
        if (r.get("sheet_type") or "").lower() == "lov"
    }

    for sn in sorted(lookups.keys()):
        names = {_canon(sn)} | {_canon(a) for a in aliases_by_lov.get(sn, [])}
        if names & refs:
            _add_finding(findings, "D3",
                         f"LOV '{sn}' referenced by a FormField",
                         ok=True, verbose=verbose)
        else:
            _add_finding(findings, "D3",
                         f"LOV '{sn}' NOT referenced by any FormField (orphan)",
                         verbose=verbose)


# ══════════════════════════════════════════════════════════════════════════════
# Orchestrator
# ══════════════════════════════════════════════════════════════════════════════

def run_cross_check(annex_data: dict, sfd_data: dict, *, verbose: bool = False
                    ) -> list[dict]:
    """Run B1, C1a, C1b, C2, C3, D1, D2, D3. Returns list of Finding dicts."""
    findings: list[dict] = []
    if verbose:
        print("=" * 70)
        print("LOV-Risk Cross-Checker - Step 2 (B1, C1a/b, C2, C3, D1-D3)")
        print("=" * 70)

    _check_b1(annex_data, sfd_data, findings, verbose)
    _check_c1a(annex_data, sfd_data, findings, verbose)
    _check_c1b(annex_data, sfd_data, findings, verbose)
    _check_c2(annex_data, sfd_data, findings, verbose)
    _check_c3(annex_data, sfd_data, findings, verbose)
    _check_d1(annex_data, sfd_data, findings, verbose)
    _check_d2(annex_data, sfd_data, findings, verbose)
    _check_d3(annex_data, sfd_data, findings, verbose)
    return findings
