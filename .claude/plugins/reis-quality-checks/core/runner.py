"""core.runner — dispatches tools/<tool_id>/runner_hook.py:run(ctx) and persists.

Tool folders use hyphens (e.g. `aml-spec-checker`), which Python imports
forbid, so we load each runner_hook.py via importlib.util.spec_from_file_location
rather than importlib.import_module.
"""
from __future__ import annotations

import importlib.util
import sys
import traceback
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from types import ModuleType
from typing import Any, Callable

import yaml

from . import result_store
from .loader import ProjectContext, package_root


@dataclass
class RunResult:
    json_path: Path
    verdict: dict
    score: str
    counts: dict[str, int]
    # Report files freshly written under outputs/<tool>/ by THIS run
    # (xlsx, docx, …) — the consultant-facing deliverables. The canonical
    # JSON verdict is written silently and is NOT listed here (R16):
    # it exists for the dashboard and `qcheck report`, not for reading.
    artifacts: list[Path] = None  # type: ignore[assignment]


def run(tool_id: str, ctx: ProjectContext) -> RunResult:
    """Load tools/<tool_id>/runner_hook.py, call its run(ctx), persist verdict.

    After the tool's `run(ctx)` returns, any new .xlsx file written under
    `outputs/<tool_id>/` during this run is augmented with a "📋 Exécution"
    sheet listing the tool id, project, timestamp, full command and every
    parameter the run consumed. This gives a self-contained audit trail —
    opening any Excel report later tells you exactly what produced it.
    """
    mod = _load_tool_module(tool_id)
    if not hasattr(mod, "run"):
        raise AttributeError(
            f"tools/{tool_id}/runner_hook.py must expose a `run(ctx)` function."
        )

    # Auto-inject project-level db.schema into ctx.args so tools that accept
    # --db-schema inherit it from project.yaml when the user didn't override
    # on the CLI. CLI args still win because they're already in ctx.args
    # before this point. The `db_schema` / `schema` form is a single logical
    # setting — if EITHER is already set (CLI), don't inject either.
    if ctx.db is not None and not any(k in ctx.args for k in ("db_schema", "schema")):
        ctx.args["db_schema"] = ctx.db.schema
        ctx.args["schema"]    = ctx.db.schema

    extraction_warnings = _apply_extractors(tool_id, ctx)

    # Snapshot the outputs folder so we can detect every file the run
    # writes (xlsx, docx, mapping json, …). Keys are basenames, values
    # are mtime_ns for cases where a tool overwrites a previous file.
    out_dir = ctx.outputs_dir_for(tool_id)
    before_files: dict[str, int] = {}
    if out_dir.is_dir():
        for p in out_dir.iterdir():
            try:
                before_files[p.name] = p.stat().st_mtime_ns
            except OSError:
                pass

    run_started_at = datetime.now().isoformat(timespec="seconds")

    try:
        verdict = mod.run(ctx)
    except Exception as e:
        verdict = {
            "tool":  tool_id,
            "phase": "UNKNOWN",
            "checks": [{
                "id":       "ERROR",
                "status":   "ERROR",
                "expected": "Tool ran without raising",
                "actual":   f"{type(e).__name__}: {e}",
                "ecart":    traceback.format_exc(),
            }],
        }

    # Augment every freshly-written xlsx under outputs/<tool>/ with:
    #   - a "📋 Exécution" sheet (run identification + command + params)
    #   - two reviewer-commentary columns on every data sheet
    # Along the way, collect every fresh artifact (xlsx, docx, html, …)
    # so the CLI can point the consultant at the actual deliverables
    # instead of the machine-facing JSON verdict (R16).
    embed_warnings: list[dict] = []
    artifacts: list[Path] = []
    if out_dir.is_dir():
        for p in out_dir.iterdir():
            try:
                mtime = p.stat().st_mtime_ns
            except OSError:
                continue
            prior = before_files.get(p.name)
            if prior is not None and mtime <= prior:
                # File existed before AND wasn't rewritten this run.
                continue
            # Machine-facing verdict JSONs stay silent; other JSONs (e.g. an
            # emitted mapping file) are real deliverables and stay listed.
            is_verdict_json = (p.suffix.lower() == ".json"
                               and (p.name.startswith("qcheck-report-")
                                    or p.name.startswith("run_")))
            if not is_verdict_json:
                artifacts.append(p)
            if p.suffix.lower() != ".xlsx":
                continue
            try:
                _augment_output_xlsx(p, tool_id, ctx, verdict, run_started_at)
            except Exception as e:  # noqa: BLE001 — never let augmentation break the run
                embed_warnings.append({
                    "kind":  "xlsx_augment_failed",
                    "file":  str(p),
                    "error": f"{type(e).__name__}: {e}",
                })

    if extraction_warnings or embed_warnings:
        meta = verdict.setdefault("meta", {})
        meta_warnings = meta.setdefault("warnings", [])
        meta_warnings.extend(extraction_warnings)
        meta_warnings.extend(embed_warnings)

    json_path = result_store.write(verdict, ctx)
    counts = _count(verdict.get("checks", []))
    total = counts["OK"] + counts["KO"]
    score = f"{counts['OK']}/{total}" if total else "0/0"
    return RunResult(json_path=json_path, verdict=verdict, score=score,
                     counts=counts, artifacts=sorted(artifacts))


# ── Run-metadata embedding ────────────────────────────────────────────────

# Key substrings that mark a value as sensitive — masked in the embedded sheet.
_SECRET_KEY_HINTS = ("password", "secret", "api_key", "api-key", "token")

# Args the engine injects after extraction — they're parsed dicts, not user-
# supplied parameters, so they don't belong in the "params used" table.
_ENGINE_INJECTED_ARGS = {"sfd_data", "spec_data", "referentiels_data",
                        "sfd_data_yaml_path", "spec_data_yaml_path",
                        "referentiels_data_yaml_path"}


def _is_secret_key(k: str) -> bool:
    kl = str(k).lower()
    return any(s in kl for s in _SECRET_KEY_HINTS)


def _user_args(args: dict) -> list[tuple[str, str]]:
    """Pairs of (key, displayable-value) for the params table — sensitive
    values masked, engine-injected dicts excluded."""
    out: list[tuple[str, str]] = []
    for k, v in (args or {}).items():
        if k.startswith("_") or k in _ENGINE_INJECTED_ARGS:
            continue
        if v is None or v == "" or v is False:
            continue
        if isinstance(v, (dict, list)):
            continue  # extractor output / opaque
        display = "****" if _is_secret_key(k) else str(v)
        out.append((k.replace("_", "-"), display))
    return out


def _short_verdict(verdict: dict) -> str:
    counts: dict[str, int] = {}
    for c in verdict.get("checks", []) or []:
        if c.get("id") in ("VERDICT", "INPUT"):
            continue
        s = str(c.get("status", "")).upper()
        if s:
            counts[s] = counts.get(s, 0) + 1
    if not counts:
        return "—"
    order = ["OK", "KO", "NA", "ERROR"]
    return " · ".join(f"{counts[s]} {s}" for s in order if s in counts)


_METADATA_SHEET_NAME = "📋 Exécution"
_DELIVERY_COL_HEADER = "Commentaire Delivery"
_QUALITY_COL_HEADER  = "Commentaire CQ"


def _augment_output_xlsx(
    xlsx_path: Path,
    tool_id: str,
    ctx: ProjectContext,
    verdict: dict,
    run_started_at: str,
) -> None:
    """Augment a tool-produced xlsx with:
      1. A "📋 Exécution" sheet (run identification + command + params).
      2. Two reviewer-commentary columns (Delivery / CQ) on every data sheet.

    Idempotent — re-running this on a workbook that already has either
    augmentation cleanly replaces / skips, rather than duplicating.
    """
    from openpyxl import load_workbook

    wb = load_workbook(xlsx_path)
    _inject_metadata_sheet(wb, tool_id, ctx, verdict, run_started_at)
    for sheet_name in list(wb.sheetnames):
        if sheet_name == _METADATA_SHEET_NAME:
            continue
        try:
            _inject_commentary_columns(wb[sheet_name])
        except Exception:
            # Commentary columns are best-effort cosmetics. The Exécution
            # sheet (the actual audit trail) is the primary value of this
            # function — never let a cosmetic failure on one sheet prevent
            # the metadata from being saved on the rest of the workbook.
            pass
    wb.save(xlsx_path)


def _inject_metadata_sheet(
    wb,
    tool_id: str,
    ctx: ProjectContext,
    verdict: dict,
    run_started_at: str,
) -> None:
    """In-place: append (or replace) the 📋 Exécution sheet."""
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side

    SHEET_NAME = _METADATA_SHEET_NAME

    # Remember which sheet was active before we touch the workbook, so that
    # Excel still opens on the tool's primary results sheet (Résumé / Synthèse)
    # rather than this metadata tab — even though the tab itself sits first.
    prior_active = wb.active.title if wb.sheetnames else None

    if SHEET_NAME in wb.sheetnames:
        del wb[SHEET_NAME]
    ws = wb.create_sheet(SHEET_NAME, 0)

    if prior_active and prior_active != SHEET_NAME and prior_active in wb.sheetnames:
        wb.active = wb.sheetnames.index(prior_active)
    elif len(wb.sheetnames) > 1:
        wb.active = 1  # first non-metadata sheet (handles re-augment edge case)

    # Styles
    title_font = Font(bold=True, size=14, color="FFFFFF")
    title_fill = PatternFill("solid", fgColor="1F3864")
    header_font = Font(bold=True)
    label_font = Font(bold=True)
    mono_font = Font(name="Consolas", size=10)
    thin = Side(style="thin", color="BFBFBF")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    wrap_top = Alignment(wrap_text=True, vertical="top")

    user_pairs = _user_args(ctx.args)

    # Reconstruct the qcheck command line.
    cmd_lines = [f"qcheck run --tool {tool_id} --project {ctx.project}"]
    for k, v in user_pairs:
        # Quote values that contain spaces; never quote the flag.
        needs_quote = any(c.isspace() for c in v) or any(c in v for c in "\\/")
        val = f'"{v}"' if needs_quote else v
        cmd_lines.append(f"  --{k} {val}")
    command_str = " \\\n".join(cmd_lines)

    # ── Title ─────────────────────────────────────────────────────────
    ws["A1"] = "📋 Métadonnées d'exécution"
    ws["A1"].font = title_font
    ws["A1"].fill = title_fill
    ws.merge_cells("A1:B1")
    ws.row_dimensions[1].height = 24
    ws["A1"].alignment = Alignment(horizontal="center", vertical="center")

    # ── Identification block ──────────────────────────────────────────
    rows = [
        ("Tool",             tool_id),
        ("Projet",           ctx.project),
        ("Phase",            verdict.get("phase", "—")),
        ("Date d'exécution", run_started_at),
        ("Verdict",          _short_verdict(verdict)),
    ]
    r = 3
    for k, v in rows:
        ws.cell(row=r, column=1, value=k).font = label_font
        ws.cell(row=r, column=1).border = border
        ws.cell(row=r, column=2, value=str(v)).border = border
        r += 1

    # ── Command ───────────────────────────────────────────────────────
    r += 1
    ws.cell(row=r, column=1, value="Commande exécutée").font = header_font
    ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=2)
    r += 1
    cell = ws.cell(row=r, column=1, value=command_str)
    cell.font = mono_font
    cell.alignment = wrap_top
    cell.border = border
    ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=2)
    # Set a reasonable height for the multi-line command (16pt per line).
    line_count = command_str.count("\n") + 1
    ws.row_dimensions[r].height = max(20, 16 * line_count)
    r += 2

    # ── Params table ──────────────────────────────────────────────────
    ws.cell(row=r, column=1, value="Paramètres utilisés").font = header_font
    ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=2)
    r += 1
    ws.cell(row=r, column=1, value="Paramètre").font = label_font
    ws.cell(row=r, column=1).border = border
    ws.cell(row=r, column=2, value="Valeur").font = label_font
    ws.cell(row=r, column=2).border = border
    r += 1
    if not user_pairs:
        ws.cell(row=r, column=1, value="(aucun paramètre user fourni)").font = Font(italic=True)
        ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=2)
        r += 1
    else:
        for k, v in user_pairs:
            ws.cell(row=r, column=1, value=k).border = border
            ws.cell(row=r, column=2, value=v).border = border
            ws.cell(row=r, column=2).alignment = Alignment(wrap_text=True, vertical="top")
            r += 1

    # Column widths.
    ws.column_dimensions["A"].width = 28
    ws.column_dimensions["B"].width = 100


def _inject_commentary_columns(ws) -> None:
    """In-place: append `Commentaire Delivery` + `Commentaire CQ` columns
    to a data sheet. Idempotent — if the columns are already present
    (by name), the sheet is left unchanged.

    Heuristic for "data sheet": find the FIRST row containing ≥ 3 non-empty
    string cells; treat that as the header. Anchor the new columns at the
    rightmost non-empty cell of that header row. Sheets without a
    detectable tabular header (pure key/value summaries) are skipped.
    """
    from openpyxl.cell import MergedCell
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    # Detect the header row.
    header_row = None
    header_last_col = 0
    scan_max = min(20, ws.max_row or 0)
    for r in range(1, scan_max + 1):
        cells = [ws.cell(row=r, column=c).value for c in range(1, (ws.max_column or 0) + 1)]
        string_cells = [c for c in cells if isinstance(c, str) and c.strip()]
        if len(string_cells) >= 3:
            header_row = r
            for c in range(len(cells), 0, -1):
                v = cells[c - 1]
                if v is not None and str(v).strip():
                    header_last_col = c
                    break
            break
    if header_row is None or header_last_col == 0:
        return  # not a tabular sheet

    # Idempotency — bail if either column header is already present.
    existing = [ws.cell(row=header_row, column=c).value
                for c in range(1, (ws.max_column or 0) + 1)]
    if _DELIVERY_COL_HEADER in existing or _QUALITY_COL_HEADER in existing:
        return

    # Skip when the target columns would land inside a merged range — writing
    # to a MergedCell raises AttributeError. Sheets like the kyc-sfd-xlsx-checker
    # Checklist use merged header cells for visual grouping; the metadata sheet
    # is the audit trail consultants need, the commentary columns are nice-to-have.
    for offset in (1, 2):
        target = ws.cell(row=header_row, column=header_last_col + offset)
        if isinstance(target, MergedCell):
            return

    # Copy the visual style from the rightmost existing header cell so the
    # new columns look like they belong to the original table.
    ref = ws.cell(row=header_row, column=header_last_col)
    new_font = None
    new_fill = None
    try:
        if ref.font:
            new_font = Font(name=ref.font.name, size=ref.font.size,
                            bold=ref.font.bold, color=ref.font.color)
        if ref.fill and getattr(ref.fill, "patternType", None):
            new_fill = PatternFill(patternType=ref.fill.patternType,
                                    fgColor=ref.fill.fgColor,
                                    bgColor=ref.fill.bgColor)
    except Exception:
        # If style copy fails (rare openpyxl quirks), fall back to defaults.
        new_font = Font(bold=True)

    for offset, header in enumerate([_DELIVERY_COL_HEADER, _QUALITY_COL_HEADER], start=1):
        col = header_last_col + offset
        cell = ws.cell(row=header_row, column=col, value=header)
        if new_font: cell.font = new_font
        if new_fill: cell.fill = new_fill
        cell.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
        ws.column_dimensions[get_column_letter(col)].width = 40


def dispatch_via_main(
    tool_id: str,
    phase: str,
    main_fn: Callable[[], Any],
    ctx: ProjectContext,
) -> dict:
    """Generic adapter for tools whose runner_hook hasn't yet exposed a rich
    per-check `run(ctx)`. Translates `ctx.args` -> argv, calls `main_fn()`,
    captures the exit code, returns a one-row stub verdict.

    Used by all tools except the reference (`aml-spec-checker`) until
    they get full per-check verdicts in a follow-up content-fill pass.
    """
    argv = [f"{tool_id}-runner_hook"] + _ctx_args_to_argv(ctx.args)
    saved = sys.argv
    sys.argv = argv
    rc: int = 0
    err: str | None = None
    try:
        try:
            main_fn()
        except SystemExit as e:
            try:
                rc = int(e.code) if e.code is not None else 0
            except (ValueError, TypeError):
                rc = 1
        except Exception as e:
            err = f"{type(e).__name__}: {e}"
            rc = 2
    finally:
        sys.argv = saved

    if err:
        return {
            "tool":  tool_id,
            "phase": phase,
            "checks": [{
                "id":       "ERROR",
                "status":   "ERROR",
                "expected": "Tool ran without raising",
                "actual":   err,
            }],
        }
    return {
        "tool":  tool_id,
        "phase": phase,
        "checks": [{
            "id":       "RUN",
            "status":   "OK" if rc == 0 else ("KO" if rc == 1 else "ERROR"),
            "expected": "Standalone exit code 0 (success) or 1 (findings)",
            "actual":   f"Exit code {rc}",
        }],
    }


def _ctx_args_to_argv(args: dict[str, Any]) -> list[str]:
    out: list[str] = []
    for key, value in args.items():
        flag = f"--{key.replace('_', '-')}"
        if value is True:
            out.append(flag)
        elif value is False or value is None or value == "":
            continue
        else:
            out.append(flag)
            out.append(str(value))
    return out


def _count(checks: list[dict]) -> dict[str, int]:
    counts = {"OK": 0, "KO": 0, "NA": 0, "TBD": 0, "ERROR": 0}
    for c in checks:
        s = c.get("status", "ERROR")
        counts[s] = counts.get(s, 0) + 1
    return counts


def _apply_extractors(tool_id: str, ctx: ProjectContext) -> list[dict[str, Any]]:
    """Run any xlsx → YAML extractors declared in the tool's manifest.yaml.

    For each input that declares an `extract:` sub-key, run the named profile
    on the file path held under `ctx.args[<input>]` and inject the parsed dict
    under `ctx.args[<extract.as>]`. Extraction errors are returned as warning
    dicts (the run proceeds — the tool may still read the xlsx directly during
    the migration window).

    Manifest schema:
        inputs:
          sfd:
            type: file
            extensions: [.xlsx]
            extract:
              profile: kyc_sfd        # required
              as: sfd_data            # required — ctx.args key for the parsed dict
              template: path/to/...   # optional, relative to package_root or absolute
    """
    manifest_path = package_root() / "tools" / tool_id / "manifest.yaml"
    if not manifest_path.exists():
        return []

    try:
        manifest = yaml.safe_load(manifest_path.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError:
        return [{"kind": "manifest_unreadable", "tool": tool_id}]

    inputs_schema = manifest.get("inputs") or {}
    if not inputs_schema:
        return []

    # Lazy import — avoid circular dep at module load time.
    from .extractor import extract

    force = bool(ctx.args.get("re_extract") or ctx.args.get("re-extract"))
    out_dir = ctx.config_dir / "extracted"

    warnings: list[dict[str, Any]] = []
    # ctx.args is part of a frozen dataclass; mutate the dict in place.
    args = ctx.args

    for key, spec in inputs_schema.items():
        if not isinstance(spec, dict):
            continue
        ex = spec.get("extract")
        if not ex or not isinstance(ex, dict):
            continue

        py_key = key.replace("-", "_")
        src = args.get(py_key) or args.get(key)
        if not src:
            continue
        src_path = Path(str(src)).expanduser()
        if not src_path.is_absolute():
            src_path = (Path.cwd() / src_path).resolve()
        if not src_path.is_file():
            warnings.append({
                "kind":    "extractor_input_missing",
                "input":   key,
                "profile": ex.get("profile"),
                "path":    str(src_path),
            })
            continue

        profile = ex.get("profile")
        as_key = ex.get("as")
        if not profile or not as_key:
            warnings.append({
                "kind":  "extractor_misconfigured",
                "input": key,
                "spec":  ex,
            })
            continue

        template_path = ex.get("template")
        if template_path:
            tp = Path(str(template_path)).expanduser()
            if not tp.is_absolute():
                tp = (package_root() / tp).resolve()
            template_path = tp if tp.is_file() else None

        try:
            parsed, yaml_path = extract(
                profile=profile,
                xlsx_path=src_path,
                out_dir=out_dir,
                template_path=template_path,
                force=force,
            )
        except Exception as e:  # noqa: BLE001 — never let extraction abort the run
            warnings.append({
                "kind":    "extractor_failed",
                "input":   key,
                "profile": profile,
                "error":   f"{type(e).__name__}: {e}",
            })
            continue

        args[as_key.replace("-", "_")] = parsed
        args[f"{as_key}_yaml_path".replace("-", "_")] = str(yaml_path)

    return warnings


def _load_tool_module(tool_id: str) -> ModuleType:
    path = package_root() / "tools" / tool_id / "runner_hook.py"
    if not path.exists():
        raise ModuleNotFoundError(
            f"No runner_hook.py at {path}. Tool '{tool_id}' is not installed in the toolkit."
        )

    # Make the tool's lib/ folder importable so runner_hook can do `from lib import ...`
    tool_dir = path.parent
    if str(tool_dir) not in sys.path:
        sys.path.insert(0, str(tool_dir))

    module_name = f"_tool_{tool_id.replace('-', '_')}_runner_hook"
    spec = importlib.util.spec_from_file_location(module_name, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"Could not load spec for {path}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = mod
    spec.loader.exec_module(mod)
    return mod
