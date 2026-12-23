# -*- coding: utf-8 -*-
"""
runner_hook.py — kyc-referentiels-lov-checker
=============================================

Input model (Phase C migration, V1.1 template):

  • The tool consumes a single KYC SFD xlsx. As of the V1.1 template the
    LOV values live in `LQT_Lists` (flat reference table — header
    `Liste/Code/Libellé`), and the LOV catalogue declarations live in
    `3.4 LOVs` (Shape A entity sheet). The legacy two-file (separate
    Référentiels) workflow and the V2.2 `LOV_Catalogue` + `LOV_Values`
    sheet pair are both gone.

  • The xlsx is parsed once by `core/extractors/kyc_referentiels.py`. Through
    qcheck the parsed dict is injected at `ctx.args["referentiels_data"]`;
    the tool's runner never touches openpyxl.

  • Standalone CLI (`python runner_hook.py --xlsx ...`) calls the profile
    parser in-process so the two paths converge.

Pipeline (unchanged from the previous version, only the discovery source moves):

  1. Discovery       — list[DiscoveredLOV] from the extracted dict
  2. Load snapshot   — db (snapshot/url) or csv
  3. Resolution      — R1→R5 per LOV
  4. Checks          — C1a/b, C2a/b, C3a/b/c, C4a/b per resolved LOV
  5. Report          — Excel + optional mapping JSON
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import traceback
from datetime import datetime
from pathlib import Path
from typing import Any

THIS = Path(__file__).resolve().parent
# Gotcha #1 fix — the `lib/` modules use bare imports.
sys.path.insert(0, str(THIS))
sys.path.insert(0, str(THIS / "lib"))

# Make the toolkit root importable for `from core.extractors... import parse`
_TOOLKIT_ROOT = THIS.parent.parent
if str(_TOOLKIT_ROOT) not in sys.path:
    sys.path.insert(0, str(_TOOLKIT_ROOT))

import discover
import resolve as resolve_mod
import checks
import source_csv
import source_db
import report_writer


# ══════════════════════════════════════════════════════════════════════════════
# Standalone-CLI argparse
# ══════════════════════════════════════════════════════════════════════════════

def _parse_args():
    ap = argparse.ArgumentParser(description="kyc-referentiels-lov-checker CLI")
    ap.add_argument("--xlsx", required=True,
                    help="Path to the KYC SFD xlsx (V1.1: contains LQT_Lists + 3.4 LOVs).")
    ap.add_argument("--db-mode", choices=["db", "csv"], required=True)
    ap.add_argument("--db-schema", default="public")
    ap.add_argument("--db-snapshot",
                    help="(db mode) Pre-built JSON snapshot — alternative to --db-url")
    ap.add_argument("--db-url",
                    help="(db mode) postgresql://user:pass@host:port/dbname")
    ap.add_argument("--lov-csv")
    ap.add_argument("--lov-tags-csv")
    ap.add_argument("--lov-in-tag-csv")
    ap.add_argument("--extra-table-csv", action="append", default=[],
                    help="NAME=PATH — optional, repeatable")
    ap.add_argument("--mapping-json",
                    help="Override JSON from a prior reviewed run (Tier 1 pass 2)")
    ap.add_argument("--hints-json",
                    help="Custom hints catalog (defaults to data/lov_source_hints.json)")
    ap.add_argument("--emit-mapping",
                    help="Write resolved mapping JSON to this path for human review")
    ap.add_argument("--force-emit", action="store_true",
                    help="Overwrite --emit-mapping target even if it already exists "
                         "(default: refuse to clobber reviewer edits).")
    ap.add_argument("--output",
                    help="Path for Excel report (auto-generated if omitted).")
    ap.add_argument("--project-name")
    return ap.parse_args()


def _validate_args(ns):
    if ns.db_mode == "db":
        if not ns.db_snapshot and not ns.db_url:
            sys.exit("--db-mode db requires either --db-snapshot <file> or --db-url <postgresql://…>")
    else:
        if not (ns.lov_csv and ns.lov_tags_csv and ns.lov_in_tag_csv):
            sys.exit("--lov-csv, --lov-tags-csv, --lov-in-tag-csv are required in csv mode")


# ══════════════════════════════════════════════════════════════════════════════
# Helpers
# ══════════════════════════════════════════════════════════════════════════════

def _extract_referentiels_inproc(xlsx_path: str) -> dict:
    """Standalone path — invoke the kyc_referentiels profile parser directly."""
    from openpyxl import load_workbook
    from core.extractors.kyc_referentiels import parse
    wb = load_workbook(xlsx_path, read_only=True, data_only=True)
    try:
        return parse(wb)
    finally:
        wb.close()


def _load_snapshot(ns) -> dict:
    if ns.db_mode == "db":
        if ns.db_snapshot:
            return source_db.load_snapshot(ns.db_snapshot)
        return source_db.query_base_snapshot(ns.db_url, ns.db_schema)
    extras = source_csv.parse_extra_table_arg(ns.extra_table_csv)
    return source_csv.build_snapshot(ns.lov_csv, ns.lov_tags_csv,
                                     ns.lov_in_tag_csv, extras)


def _collect_db_rows(snapshot: dict, source) -> list[dict]:
    if source is None:
        return []
    if source.kind == "lov_tag":
        return source_db.values_by_tag(snapshot, source.tag)
    if source.kind == "table":
        return source_db.values_by_table(
            snapshot, source.table,
            source.code_col, source.label_col,
            source.is_enabled_col,
        )
    return []


def _run_phases(ns, discovered, *, verbose: bool) -> tuple[list, list, dict]:
    """Phases 2–4. Returns (resolutions, lov_results, snapshot).

    Pure orchestration — calls into resolve_mod, source_db/csv, and checks
    unchanged. No check-logic changes.
    """
    if verbose:
        print(f"[2/4] Loading Reis snapshot ({ns.db_mode} mode)")
    snapshot = _load_snapshot(ns)
    lov_tags = source_db.lov_tag_names(snapshot)
    tables   = source_db.tables_catalog(snapshot)
    if verbose:
        print(f"      • {len(snapshot['lov'])} lov rows, {len(lov_tags)} tags, "
              f"{len(tables)} extra tables")

    # Phase 3 — Resolve
    if verbose:
        print("[3/4] Resolving Reis source per LOV")
    hints    = resolve_mod.load_hints(ns.hints_json)
    override = resolve_mod.load_override(ns.mapping_json)
    resolvable = [d for d in discovered if d.sheet_name or d.declared_name]
    # discovered_name carries the LOV code (e.g. "civilite") for direct matching.
    sheet_names = [d.declared_name or d.sheet_name for d in resolvable]
    resolutions = resolve_mod.resolve_all(
        sheet_names, lov_tags, tables, hints, override,
    )
    if verbose:
        for r in resolutions:
            src_desc = (
                f"lov_tag:{r.source.tag}" if r.source and r.source.kind == "lov_tag"
                else f"table:{r.source.table}" if r.source else "—"
            )
            print(f"      • {r.sheet_name:30s} → {src_desc}  "
                  f"[{r.strategy}, score={r.confidence}]")

    emit_status: str | None = None
    if ns.emit_mapping:
        project = ns.project_name or Path(ns.xlsx).stem
        emit_status = resolve_mod.emit_mapping_json(
            resolutions, ns.emit_mapping,
            project=project, force=bool(getattr(ns, "force_emit", False)),
            lov_tags=lov_tags, tables=tables,
        )
        if verbose:
            print(f"      {emit_status}")
    ns._emit_status = emit_status

    res_by_name = {r.sheet_name: r for r in resolutions}

    # Phase 3.5 — Lazy-fetch extra tables in live --db-url mode
    if ns.db_mode == "db" and ns.db_url and not ns.db_snapshot:
        for r in resolutions:
            if r.source and r.source.kind == "table" and r.source.table:
                tname = r.source.table
                if tname in snapshot["extra_tables"]:
                    continue
                cols = tables.get(tname, [])
                needed = [c for c in [r.source.code_col, r.source.label_col,
                                      r.source.is_enabled_col, "id"] if c]
                needed = [c for c in needed if c in cols]
                if not needed:
                    continue
                snapshot["extra_tables"][tname] = source_db.query_extra_table(
                    ns.db_url, ns.db_schema, tname, needed,
                )
                if verbose:
                    print(f"      • fetched extra table {tname} "
                          f"({len(snapshot['extra_tables'][tname])} rows)")

    # Phase 4 — Checks
    if verbose:
        print("[4/4] Running checks per LOV")
    lov_results: list[checks.LovCheckResult] = []
    for d in discovered:
        ref_rows = [{"code": r.code, "label": r.label, "row_index": r.row_index}
                    for r in d.rows]
        # discovered_name is the lookup key in the new LOV_Catalogue model
        lookup_key = d.declared_name or d.sheet_name
        if not lookup_key:
            lov_results.append(checks.not_checked(
                d.declared_name or "(unresolved)",
                reason="LOV introuvable dans le catalogue",
                ref_count=len(ref_rows),
            ))
            continue
        r = res_by_name.get(lookup_key)
        if r is None or r.source is None:
            if r and r.strategy == "R1_OVERRIDE":
                reason = (f"Rejeté par le reviewer : {r.note}" if r.note
                          else "Rejeté par le reviewer (mapping JSON)")
            else:
                cand = ", ".join(r.candidates) if r else ""
                reason = f"Source Reis non résolue (candidats : {cand or 'aucun'})"
            lov_results.append(checks.not_checked(
                lookup_key, reason=reason, ref_count=len(ref_rows),
            ))
            continue
        db_rows = _collect_db_rows(snapshot, r.source)
        src_label = (
            f"lov_tag:{r.source.tag}" if r.source.kind == "lov_tag"
            else f"table:{r.source.table}"
        )
        lov_results.append(checks.check_lov(
            lookup_key, ref_rows, db_rows,
            source_kind=r.source.kind,
            source_label=src_label,
        ))
    return resolutions, lov_results, snapshot


# ══════════════════════════════════════════════════════════════════════════════
# Standalone CLI entry
# ══════════════════════════════════════════════════════════════════════════════

def _format_db_source(db_mode: str | None, db_url: str | None,
                      db_snapshot: str | None, db_schema: str | None,
                      lov_csv: str | None = None) -> str | None:
    """Human-readable source line for the report header.

    Returns None when the call is in CSV mode and no useful breakdown
    applies (the report writer will just omit the line in that case).
    """
    mode = (db_mode or "").lower().strip()
    if mode == "csv":
        return f"csv (lov={lov_csv})" if lov_csv else "csv"
    schema = (db_schema or "public").strip() or "public"
    if db_snapshot:
        return f"db-snapshot ({db_snapshot}, schema={schema})"
    dbname = None
    if db_url:
        try:
            from urllib.parse import urlparse
            dbname = (urlparse(db_url).path or "").lstrip("/").strip() or None
        except Exception:
            dbname = None
    if dbname:
        return f"db (database={dbname}, schema={schema})"
    return f"db (schema={schema})"


def main():
    ns = _parse_args()
    _validate_args(ns)

    project = ns.project_name or Path(ns.xlsx).stem
    if not ns.output:
        out_dir = Path("outputs") / "kyc-referentiels-lov-checker"
        out_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y-%m-%d_%Hh%Mm%S")
        ns.output = str(out_dir / f"qcheck-report-kyc-referentiels-lov-checker-{stamp}.xlsx")

    # Phase 1 — extract LOV catalogue from the SFD via the profile
    print(f"[1/4] Extracting LOV catalogue from {ns.xlsx}")
    extracted = _extract_referentiels_inproc(ns.xlsx)
    discovered = discover.discover_from_extracted(extracted)
    for d in discovered:
        print(f"      • {d.declared_name:25s}  "
              f"({d.detection}, {len(d.rows)} rows)")

    # Phases 2–4 + Excel report
    resolutions, lov_results, _snapshot = _run_phases(ns, discovered, verbose=True)
    db_source = _format_db_source(ns.db_mode, ns.db_url, ns.db_snapshot,
                                  ns.db_schema, ns.lov_csv)
    verdict, sev_counts = report_writer.write_report(
        ns.output, project, discovered, resolutions, lov_results,
        db_source=db_source,
    )

    print(f"\nVerdict global : {verdict}")
    print(f"  Bloquant={sev_counts['Bloquant']}  Majeur={sev_counts['Majeur']}  "
          f"Mineur={sev_counts['Mineur']}  Info={sev_counts['Info']}")
    print(f"Rapport écrit : {ns.output}")


# ══════════════════════════════════════════════════════════════════════════════
# qcheck dispatch — `run(ctx)`
# ══════════════════════════════════════════════════════════════════════════════

def _resolve_output_path(raw, default_path) -> str:
    """Resolve a user-supplied ``--output`` into a concrete file path.

    Accepts a full file path OR a directory — users often pass just the
    destination folder:
      • empty / None                          → ``default_path`` (auto location)
      • an existing dir, a trailing ``/``/``\\``,
        or a value with no file extension      → ``<folder>/<default basename>``
      • a full file path                       → used verbatim
    The parent directory is always created.
    """
    from pathlib import Path
    default_path = Path(default_path)
    if not raw:
        target = default_path
    else:
        p = Path(str(raw)).expanduser()
        raw_str = str(raw)
        if p.is_dir() or raw_str.endswith(("/", "\\")) or p.suffix == "":
            target = p / default_path.name
        else:
            target = p
    target.parent.mkdir(parents=True, exist_ok=True)
    return str(target)


def _ctx_to_argparse_namespace(ctx, tool_id: str):
    """Build the argparse-like Namespace the phases expect from ctx.args.

    Auto-derives `db_url` from `ctx.db` when in db mode without snapshot/url
    (per agent-handoff/03-phase-b-recipe.md step 5).
    """
    a = ctx.args
    try:
        stamp = datetime.now().strftime("%Y-%m-%d_%Hh%Mm%S")
        _default = ctx.outputs_dir_for(tool_id) / f"qcheck-report-{tool_id}-{stamp}.xlsx"
        # `--output` may be a full file path OR just a destination folder.
        output = _resolve_output_path(a.get("output"), _default)
    except Exception:
        output = a.get("output")

    db_url = a.get("db_url")
    if (not db_url
            and (a.get("db_mode") or "csv") == "db"
            and not a.get("db_snapshot")
            and getattr(ctx, "db", None) is not None):
        try:
            db_url = ctx.db.url()
        except Exception:
            db_url = None

    # Auto-default --emit-mapping to outputs/<tool-id>/mapping.json so the
    # reviewer always finds it under the project's quality-checks folder.
    # Explicit --emit-mapping still wins. emit_mapping_json refuses to
    # overwrite existing files unless --force-emit is set, so re-runs
    # preserve manual edits.
    emit_mapping = a.get("emit_mapping")
    emit_was_auto = False
    if not emit_mapping:
        try:
            emit_mapping = str(ctx.outputs_dir_for(tool_id) / "mapping.json")
            emit_was_auto = True
        except Exception:
            emit_mapping = None

    return argparse.Namespace(
        xlsx            = a.get("xlsx"),
        db_mode         = a.get("db_mode") or "csv",
        db_schema       = a.get("db_schema") or "public",
        db_url          = db_url,
        db_snapshot     = a.get("db_snapshot"),
        lov_csv         = a.get("lov_csv"),
        lov_tags_csv    = a.get("lov_tags_csv"),
        lov_in_tag_csv  = a.get("lov_in_tag_csv"),
        extra_table_csv = a.get("extra_table_csv") or [],
        mapping_json    = a.get("mapping_json"),
        hints_json      = a.get("hints_json"),
        emit_mapping    = emit_mapping,
        emit_was_auto   = emit_was_auto,
        force_emit      = bool(a.get("force_emit")),
        output          = output,
        project_name    = a.get("project_name") or getattr(ctx, "project", ""),
    )


_SEVERITY_TO_STATUS = {
    "Bloquant": "KO",
    "Majeur":   "KO",
    "Mineur":   "KO",
    "Info":     "OK",
}


def _mapping_summary(resolutions: list, user_override: dict | None) -> dict:
    """Per-status counts over the entity-level LOV→referentiel mapping.

    Mirrors the `status` semantics of the emitted mapping JSON:
      auto_accepted   — heuristic resolved an SFD LOV to a referentiel target
      to_review       — heuristic found no target (reviewer must decide)
      validated       — reviewer confirmed via --mapping-json (R1_OVERRIDE + source set)
      rejected        — reviewer explicitly marked the LOV unmappable (R1_OVERRIDE + no source)
    """
    overridden_keys = set((user_override or {}).get("sheets", {}).keys())
    n_auto = n_review = n_validated = n_rejected = 0
    for r in resolutions:
        is_user = r.sheet_name in overridden_keys or r.strategy == "R1_OVERRIDE"
        has_target = r.source is not None
        if is_user:
            if has_target:
                n_validated += 1
            else:
                n_rejected += 1
        else:
            if has_target:
                n_auto += 1
            else:
                n_review += 1
    total = len(resolutions)
    matched = n_auto + n_validated
    pct = (100.0 * matched / total) if total else 0.0
    return {
        "total":         total,
        "matched":       matched,
        "pct":           round(pct, 1),
        "auto_accepted": n_auto,
        "to_review":     n_review,
        "validated":     n_validated,
        "rejected":      n_rejected,
    }


def _print_mapping_summary(s: dict, emit_path: str | None,
                           has_mapping: bool) -> None:
    if not s.get("total"):
        return
    print(f"[INFO] Mapping conformity   : {s['matched']}/{s['total']}  ({s['pct']:.1f}%)")
    print(f"[INFO]   auto-matched ........ {s['auto_accepted']}")
    if s['validated'] or has_mapping:
        print(f"[INFO]   validated (reviewed). {s['validated']}")
    print(f"[INFO]   unmatched (review) .. {s['to_review']}")
    if s['rejected']:
        print(f"[INFO]   rejected by reviewer. {s['rejected']}")
    if s['to_review'] and not has_mapping and emit_path:
        print(f"[HINT] Edit {emit_path} (set statuses) then re-run "
              f"with --mapping-json <that file>.")


def _findings_to_canonical_verdict(tool_id: str, lov_results: list,
                                    verdict: str, sev_counts: dict) -> dict:
    """Map LovCheckResult.findings → canonical {tool, phase, checks: [...]} shape."""
    checks_out: list[dict] = []
    seen: dict[str, int] = {}

    for res in lov_results:
        if res.not_checked_reason:
            cid = f"NOT_CHECKED:{res.lov_sheet}"
            seen[cid] = seen.get(cid, 0) + 1
            idx = seen[cid]
            checks_out.append({
                "id":          f"{cid}#{idx}" if idx > 1 else cid,
                "status":      "TBD",
                "expected":    "LOV résolue et vérifiée",
                "actual":      res.not_checked_reason,
                "criticality": "Mineur",
            })
            continue
        for f in res.findings:
            base_id = f"{f.criterion}:{res.lov_sheet}"
            seen[base_id] = seen.get(base_id, 0) + 1
            idx = seen[base_id]
            unique_id = f"{base_id}#{idx}" if idx > 1 else base_id
            status = _SEVERITY_TO_STATUS.get(f.severity, "KO")
            checks_out.append({
                "id":          unique_id,
                "status":      status,
                "expected":    f"{f.criterion} conforme",
                "actual":      f.message,
                "criticality": f.severity,
            })

    checks_out.append({
        "id":          "VERDICT",
        "status":      "OK" if verdict == "Conforme" else "KO",
        "expected":    "Conforme",
        "actual":      verdict,
        "criticality": verdict if verdict != "Conforme" else "Conforme",
    })

    return {
        "tool":  tool_id,
        "phase": "BUILD",
        "checks": checks_out,
        "meta": {
            "verdict":   verdict,
            "sev_counts": sev_counts,
            "lov_count": len(lov_results),
        },
    }


def _error_verdict(tool_id: str, check_id: str, message: str,
                    ecart: str | None = None) -> dict:
    row = {
        "id":          check_id,
        "status":      "ERROR",
        "expected":    "input + extractor available",
        "actual":      message,
        "criticality": "Bloquant",
    }
    if ecart:
        row["ecart"] = ecart
    return {"tool": tool_id, "phase": "BUILD", "checks": [row]}


def run(ctx):
    """qcheck dispatch — Phase C migration.

    Reads the pre-extracted LOV-catalogue dict from
    `ctx.args["referentiels_data"]` (populated by `core.runner._apply_extractors`),
    drives the same R1→R5 + C1–C4 pipeline as `main()`, and returns the canonical
    verdict shape.
    """
    tool_id = "kyc-referentiels-lov-checker"
    args = _ctx_to_argparse_namespace(ctx, tool_id)

    # ── Discovery from extracted dict ────────────────────────────────────────
    # Three sources, in priority order:
    #   1. ctx.args["referentiels_data"] — populated by core.runner._apply_extractors
    #      when --xlsx points at a real .xlsx file.
    #   2. --xlsx <file.json> — load the JSON directly. Useful for replaying
    #      a previous extraction or feeding a referentiel built outside REIS.
    #      Must contain at minimum `discovered_lovs[]` with the same shape
    #      the `kyc_referentiels` profile produces.
    #   3. --xlsx <file.xlsx> with the engine's extractor bypassed/failed —
    #      run the extractor in-process as a fallback.
    extracted = ctx.args.get("referentiels_data")
    if extracted is None and args.xlsx:
        src = str(args.xlsx)
        if src.lower().endswith(".json"):
            try:
                with open(src, "r", encoding="utf-8") as f:
                    extracted = json.load(f)
                if not isinstance(extracted, dict):
                    return _error_verdict(tool_id, "INPUT",
                        f"JSON root must be an object, got {type(extracted).__name__}.")
                if "discovered_lovs" not in extracted:
                    return _error_verdict(tool_id, "INPUT",
                        "JSON is missing required key `discovered_lovs`. "
                        "Provide either a real .xlsx referentiels file, or a JSON "
                        "with the same shape as the `kyc_referentiels` extractor output.")
            except (OSError, json.JSONDecodeError) as e:
                return _error_verdict(tool_id, "INPUT",
                    f"Cannot read JSON referentiel: {type(e).__name__}: {e}",
                    ecart=traceback.format_exc())
        else:
            try:
                extracted = _extract_referentiels_inproc(args.xlsx)
            except Exception as e:
                return _error_verdict(tool_id, "EXTRACTOR",
                    f"Profile parse failed: {type(e).__name__}: {e}",
                    ecart=traceback.format_exc())
    if extracted is None:
        return _error_verdict(tool_id, "INPUT",
            "Neither ctx.args['referentiels_data'] nor --xlsx provided; "
            "cannot discover LOVs.")

    discovered = discover.discover_from_extracted(extracted)
    if not discovered:
        return _error_verdict(tool_id, "DISCOVERY",
            "No LOVs discovered. Verify the xlsx contains LQT_Lists (and optionally 3.4 LOVs) per the V1.1 template.")

    # ── Phases 2–4 ───────────────────────────────────────────────────────────
    try:
        resolutions, lov_results, _snapshot = _run_phases(args, discovered, verbose=False)
    except SystemExit as e:
        return _error_verdict(tool_id, "DB_LOAD", str(e))
    except Exception as e:
        return _error_verdict(tool_id, "PHASES",
            f"{type(e).__name__}: {e}", ecart=traceback.format_exc())

    # ── Console: mapping conformity summary ──────────────────────────────────
    emit_status = getattr(args, "_emit_status", None)
    if emit_status:
        print(f"[INFO] {emit_status}")
        if getattr(args, "emit_was_auto", False):
            print(f"[INFO]   (auto-saved under the project's outputs folder; "
                  f"pass --emit-mapping <path> to override)")
    user_override = resolve_mod.load_override(args.mapping_json) if args.mapping_json else None
    mapping_summary = _mapping_summary(resolutions, user_override)
    _print_mapping_summary(mapping_summary, args.emit_mapping, bool(args.mapping_json))

    # ── Excel report (best-effort) ───────────────────────────────────────────
    verdict, sev_counts = "Conforme", {"Bloquant": 0, "Majeur": 0, "Mineur": 0, "Info": 0}
    if args.output:
        try:
            project = args.project_name or Path(args.xlsx or "report").stem
            db_source = _format_db_source(
                args.db_mode, args.db_url, args.db_snapshot,
                args.db_schema, getattr(args, "lov_csv", None),
            )
            verdict, sev_counts = report_writer.write_report(
                args.output, project, discovered, resolutions, lov_results,
                db_source=db_source,
            )
        except Exception:
            # Compute verdict in-memory if the report write failed
            verdict, sev_counts = _compute_verdict_inmemory(lov_results)
    else:
        verdict, sev_counts = _compute_verdict_inmemory(lov_results)

    canonical = _findings_to_canonical_verdict(tool_id, lov_results, verdict, sev_counts)
    # Surface the emit-mapping outcome + per-status mapping summary so the
    # dashboard run log and the JSON verdict tell the reviewer where to act.
    if emit_status:
        meta = canonical.setdefault("meta", {})
        meta["emit_mapping"] = {
            "path":   args.emit_mapping,
            "status": emit_status,
            "auto":   getattr(args, "emit_was_auto", False),
        }
    if mapping_summary.get("total"):
        canonical.setdefault("meta", {})["mapping_summary"] = mapping_summary
    return canonical


def _compute_verdict_inmemory(lov_results: list) -> tuple[str, dict]:
    """Fallback verdict computation when the Excel report writer is bypassed."""
    counts = {"Bloquant": 0, "Majeur": 0, "Mineur": 0, "Info": 0}
    for res in lov_results:
        for f in res.findings:
            counts[f.severity] = counts.get(f.severity, 0) + 1
    if counts["Bloquant"]:
        v = "Bloquant"
    elif counts["Majeur"]:
        v = "Majeur"
    elif counts["Mineur"]:
        v = "Mineur"
    else:
        v = "Conforme"
    return v, counts


if __name__ == "__main__":
    os.environ.setdefault("PYTHONIOENCODING", "utf-8")
    main()
