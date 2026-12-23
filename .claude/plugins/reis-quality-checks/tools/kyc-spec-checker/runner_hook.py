# -*- coding: utf-8 -*-
"""
runner_hook.py — kyc-spec-checker (V1.1)
========================================
Unified KYC SFD checker: physical merge of `kyc-sfd-xlsx-checker` (template
conformity, C1–C12 × 17 entities) and `kyc-lov-risk-checker` (LOV /
risk-entity cohesion, A0–A7 + B1/C/D) into ONE tool reading ONE SFD xlsx and
emitting ONE JSON verdict + ONE Excel workbook. The two legacy tools are
untouched and still runnable; this tool carries its own copies of their
check logic under `lib/` so it can evolve independently. Targets the V1.1
SFD template (`Config_Template_KYC_V1_1.xlsx`); legacy V2.2 entity names are
aliased internally.

Layout:
  runner_hook.py        — this orchestrator: mode dispatch, verdict merge,
                          single-workbook assembly, standalone CLI. The only
                          file the engine loads.
  lib/template_suite.py — C1–C12 template-conformity suite (ex kyc-sfd-xlsx-checker)
  lib/template_schema.py— template-YAML → validation-rules derivation
  lib/lov_suite.py      — A0–A7 LOV/risk-entity cohesion + adapter (ex kyc-lov-risk-checker)
  lib/sfd_crosscheck.py — B1/C1a/C1b/C2/C3/D1–D3 cross-check (pure logic)
  data/                 — Config_Template_KYC_V*.xlsx + canonical Checklist

Check-ID namespacing in the merged verdict:
  - template suite ids are unchanged: `C1:FicheProjet`, …, `C12:Role`;
  - LOV suite ids are prefixed: `LOV:A0`, `LOV:C2`, `LOV:D3#2`, … — the
    prefix removes the C2/C3 collision between the two historic suites.

Modes (`--mode`):
  full       — both suites (default)
  template   — C1–C12 only
  lov        — LOV suite, both steps
  lov-step1  — LOV suite, A0–A7 only
  lov-step2  — LOV suite, cross-check only

Outputs — ONE of each per run:
  - one merged canonical JSON verdict (`{tool, phase, checks, meta}`);
  - one Excel workbook at `--output` (or auto-generated):
      · full / template modes — the updated Checklist; in full mode the LOV
        findings are appended to it as a "LOV & Risk Entities" sheet;
      · lov-only modes — a standalone findings workbook (no checklist);
  - `--dry-run` skips the Excel artifact entirely.

Two entry points:
  • `run(ctx)` — qcheck dispatch (engine pre-extracts `ctx.args["sfd_data"]`
                 via the `kyc_sfd` profile declared in manifest.yaml).
  • `main()`   — standalone CLI: `python runner_hook.py --sfd <file>`.
"""

from __future__ import annotations

import argparse
import importlib.util
import sys
from datetime import datetime
from pathlib import Path

THIS = Path(__file__).resolve().parent

# Allow `from core...` in standalone/dev runs (toolkit root = tools/ parent).
_TOOLKIT_ROOT = THIS.parent.parent
if str(_TOOLKIT_ROOT) not in sys.path:
    sys.path.insert(0, str(_TOOLKIT_ROOT))

TOOL_ID = "kyc-spec-checker"
PHASE   = "DEF"

_MODES = ("full", "template", "lov", "lov-step1", "lov-step2")
_LOV_SUBMODE = {"full": "full", "lov": "full",
                "lov-step1": "step1", "lov-step2": "step2"}
_SEV_RANK = {"Conforme": 0, "Mineur": 1, "Majeur": 2, "Bloquant": 3}


def _lib(name: str):
    """Load a module from lib/ by file path under a unique module name —
    never via `import lib...` (the legacy v1 tools register a `lib` package
    in sys.modules; a plain import could resolve to THEIR copy once both
    tools have run in the same qcheck session)."""
    unique = f"_kyc_spec_checker_{name}"
    mod = sys.modules.get(unique)
    if mod is None:
        path = THIS / "lib" / f"{name}.py"
        spec = importlib.util.spec_from_file_location(unique, path)
        mod = importlib.util.module_from_spec(spec)
        sys.modules[unique] = mod
        spec.loader.exec_module(mod)
    return mod


def _worst(verdicts: list[str]) -> str:
    """Most severe of the suite verdicts (unknown labels count as Bloquant)."""
    worst = "Conforme"
    for v in verdicts:
        if v and _SEV_RANK.get(v, 3) > _SEV_RANK[worst]:
            worst = v if v in _SEV_RANK else "Bloquant"
    return worst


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


# ══════════════════════════════════════════════════════════════════════════
# qcheck dispatch — `run(ctx)`
# ══════════════════════════════════════════════════════════════════════════

def run(ctx):
    """Run the selected suites against one SFD; merge into one verdict and
    one Excel workbook."""
    mode = str(ctx.args.get("mode") or "full").lower()
    if mode not in _MODES:
        return {
            "tool": TOOL_ID, "phase": PHASE,
            "checks": [{
                "id":          "INPUT",
                "status":      "ERROR",
                "expected":    f"--mode in {list(_MODES)}",
                "actual":      f"unknown mode '{mode}'",
                "criticality": "Bloquant",
            }],
        }

    dry_run = bool(ctx.args.get("dry_run") or ctx.args.get("dry-run"))

    checks: list[dict] = []
    meta: dict = {"mode": mode}
    suite_verdicts: list[str] = []
    findings: list[dict] = []
    had_error = False

    # ── Suite 1 — template conformity (C1–C12 × 17 entities) ─────────────
    # Writes the updated Checklist to `--output` (auto-named when omitted).
    if mode in ("full", "template"):
        tpl = _lib("template_suite").run_suite(ctx)
        tpl_meta = tpl.get("meta") or {}
        meta["template"] = tpl_meta
        sv = tpl_meta.get("verdict_global")
        for c in tpl.get("checks") or []:
            if c.get("id") == "VERDICT":
                if sv is None:
                    sv = c.get("actual")
                continue
            checks.append(c)
            if c.get("status") == "ERROR":
                had_error = True
        suite_verdicts.append(sv)

    # ── Suite 2 — LOV / risk-entity cohesion (A0–A7 + B1/C/D) ────────────
    # No Excel I/O here — findings come back for the single-workbook step.
    if mode != "template":
        lov = _lib("lov_suite").run_suite(ctx, _LOV_SUBMODE[mode])
        findings = lov.pop("findings", []) or []
        lov_meta = lov.get("meta") or {}
        meta["lov"] = lov_meta
        sv = lov_meta.get("verdict")
        for c in lov.get("checks") or []:
            if c.get("id") == "VERDICT":
                if sv is None:
                    sv = c.get("actual")
                continue
            c = dict(c)
            c["id"] = f"LOV:{c['id']}"
            checks.append(c)
            if c.get("status") == "ERROR":
                had_error = True
        suite_verdicts.append(sv)

    # ── Single Excel workbook ─────────────────────────────────────────────
    # full/template: the updated Checklist (written by the template suite);
    # full also gets the LOV findings appended as one extra sheet.
    # lov-only: a standalone findings workbook at `--output` (or auto).
    excel_path = (meta.get("template") or {}).get("checklist_path")
    if not dry_run and findings:
        lov_mod = _lib("lov_suite")
        sfd_label = str(ctx.args.get("sfd") or "<sfd.xlsx>")
        try:
            if excel_path:
                lov_mod.append_findings_sheet(
                    excel_path, findings,
                    mode=_LOV_SUBMODE[mode], source=sfd_label)
            else:
                stamp = datetime.now().strftime("%Y-%m-%d_%Hh%Mm%S")
                _default = (ctx.outputs_dir_for(TOOL_ID)
                            / f"qcheck-report-{TOOL_ID}-{stamp}.xlsx")
                out = _resolve_output_path(ctx.args.get("output"), _default)
                lov_mod.write_findings_workbook(
                    out, findings,
                    mode=_LOV_SUBMODE[mode], source=sfd_label)
                excel_path = out
        except Exception as e:  # noqa: BLE001 — Excel is secondary to the verdict
            meta.setdefault("warnings", []).append({
                "kind":  "excel_findings_failed",
                "error": f"{type(e).__name__}: {e}",
            })
    meta["excel_path"] = excel_path if not dry_run else None

    # ── Merged global verdict ─────────────────────────────────────────────
    global_verdict = _worst([v for v in suite_verdicts if v])
    if had_error and global_verdict == "Conforme":
        # An ERROR check means part of the perimeter wasn't verified at all.
        global_verdict = "Bloquant"
    meta["verdict_global"] = global_verdict

    checks.append({
        "id":          "VERDICT",
        "status":      "OK" if (global_verdict == "Conforme" and not had_error) else "KO",
        "expected":    "Conforme",
        "actual":      (f"{global_verdict} (avec erreur(s) d'exécution)"
                        if had_error else global_verdict),
        "criticality": global_verdict if global_verdict != "Conforme" else "OK",
    })

    return {"tool": TOOL_ID, "phase": PHASE, "checks": checks, "meta": meta}


# ══════════════════════════════════════════════════════════════════════════
# Standalone CLI — `main()`
# ══════════════════════════════════════════════════════════════════════════

class _StandaloneCtx:
    """Minimal ProjectContext stand-in for off-runner invocations."""

    def __init__(self, args: dict, root: Path):
        self.args       = args
        self.project    = "standalone"
        self.config_dir = root            # template-extraction cache → <root>/extracted

    def outputs_dir_for(self, tool_id: str) -> Path:
        d = self.config_dir / "outputs" / tool_id
        d.mkdir(parents=True, exist_ok=True)
        return d


def main() -> None:
    p = argparse.ArgumentParser(
        description="kyc-spec-checker (V1.1) — unified KYC SFD checker "
                    "(template conformity C1–C12 + LOV/risk-entity cohesion). "
                    "One JSON verdict + one Excel workbook per run.",
    )
    p.add_argument("--sfd", required=True, help="KYC SFD xlsx to verify.")
    p.add_argument("--template",
                   help="Config Template xlsx (default: highest version in data/).")
    p.add_argument("--checklist",
                   help="Source Checklist xlsx (default: canonical copy in data/).")
    p.add_argument("--output",
                   help="Path of the single Excel output (updated Checklist, "
                        "with the LOV findings sheet in full mode; standalone "
                        "findings workbook in lov modes). Auto when omitted.")
    p.add_argument("--mode", choices=_MODES, default="full")
    p.add_argument("--dry-run", action="store_true", dest="dry_run",
                   help="Print results without writing the Excel artifact.")
    a = p.parse_args()

    if not Path(a.sfd).is_file():
        print(f"ERROR: SFD file not found: {a.sfd}", file=sys.stderr)
        sys.exit(2)

    args = {
        "sfd":       a.sfd,
        "template":  a.template,
        "checklist": a.checklist,
        "output":    a.output,
        "mode":      a.mode,
        "dry_run":   a.dry_run,
    }

    # In-process extraction (the engine normally injects sfd_data via the
    # manifest's `extract:` declaration). The template suite can fall back
    # to reading the xlsx directly; the LOV suite requires the extractor.
    try:
        sfd_data, _lov_data = _lib("lov_suite")._extract_inproc(a.sfd)
        args["sfd_data"] = sfd_data
    except Exception as e:  # noqa: BLE001
        print(f"WARNING: in-process extraction failed "
              f"({type(e).__name__}: {e}) — template suite will re-read the "
              f"xlsx directly; LOV suite will report an INPUT error.",
              file=sys.stderr)

    ctx = _StandaloneCtx(args, Path.cwd())
    verdict = run(ctx)

    # ── Console summary ───────────────────────────────────────────────────
    counts: dict[str, int] = {}
    for c in verdict["checks"]:
        if c["id"] == "VERDICT":
            continue
        counts[c["status"]] = counts.get(c["status"], 0) + 1
    meta = verdict.get("meta") or {}

    print("\n" + "=" * 70)
    print(f"kyc-spec-checker (V1.1)  —  mode: {a.mode}")
    print("=" * 70)
    print("  " + "  ".join(f"{k}={v}" for k, v in sorted(counts.items())))
    if "template" in meta:
        t = meta["template"]
        print(f"  Template suite : verdict={t.get('verdict_global')}  "
              f"criticité={t.get('criticite_fail')}/{t.get('criticite_all')} "
              f"({t.get('criticite_pct')}%)")
    if "lov" in meta:
        l = meta["lov"]
        print(f"  LOV suite      : verdict={l.get('verdict')}  "
              f"criticité={l.get('crit_fail')}/{l.get('crit_all')}")
    if meta.get("excel_path"):
        print(f"  Excel          : {meta['excel_path']}")
    print(f"\n  VERDICT GLOBAL : {meta.get('verdict_global')}")

    failed  = any(c["status"] in ("KO", "ERROR") for c in verdict["checks"])
    errored = any(c["status"] == "ERROR" for c in verdict["checks"])
    sys.exit(2 if errored else (1 if failed else 0))


if __name__ == "__main__":
    main()
