"""xlsx → YAML extraction orchestrator.

Public API:
    extract(profile, xlsx_path, *, out_dir, template_path=None, force=False)
        → (parsed_dict, written_yaml_path)

How it fits in:
  - `core.runner._apply_extractors(tool_id, ctx)` invokes this once per input
    that declares an `extract:` block in `tools/<id>/manifest.yaml`.
  - `qcheck extract --profile <name> --in <xlsx>` invokes it directly.

Freshness:
  - YAML files live at `<out_dir>/<profile>/<source_stem>.yaml`.
  - Each YAML carries `meta.source_sha256`. On re-entry, the current xlsx is
    hashed; if the digest matches the stored one, the existing YAML is loaded
    and returned (no re-parse).
  - `force=True` bypasses the check.

The YAML is a *derived* artifact. Consumers (tools) should consume the dict
returned in-memory; the on-disk file is for human inspection / debugging.
"""
from __future__ import annotations

import datetime as _dt
import hashlib
import importlib
from pathlib import Path
from typing import Any

import yaml
from openpyxl import load_workbook

from .extractors import get_parser, known_profiles


EXTRACTOR_VERSION = "0.1.0"


def extract(
    profile: str,
    xlsx_path: Path | str,
    *,
    out_dir: Path | str,
    template_path: Path | str | None = None,
    force: bool = False,
) -> tuple[dict, Path]:
    """Extract a workbook into a normalized dict and persist as YAML.

    Returns (parsed_dict, yaml_path).
    """
    xlsx_path = Path(xlsx_path).resolve()
    if not xlsx_path.is_file():
        raise FileNotFoundError(f"Source xlsx not found: {xlsx_path}")

    out_dir = Path(out_dir).resolve()
    yaml_dir = out_dir / profile
    yaml_dir.mkdir(parents=True, exist_ok=True)
    yaml_path = yaml_dir / (xlsx_path.stem + ".yaml")

    current_sha = _sha256(xlsx_path)

    # Freshness check
    if not force and yaml_path.is_file():
        try:
            cached = yaml.safe_load(yaml_path.read_text(encoding="utf-8")) or {}
            if (cached.get("meta") or {}).get("source_sha256") == current_sha:
                return cached, yaml_path
        except (yaml.YAMLError, OSError):
            pass  # corrupt cache — fall through to re-extract

    # Validate profile + load parser
    if profile not in known_profiles():
        raise ValueError(
            f"Unknown profile: {profile!r}. Known profiles: {known_profiles()}"
        )
    parse = get_parser(profile)

    # Parse
    wb = load_workbook(xlsx_path, data_only=True, read_only=True)
    template_wb = None
    if template_path is not None:
        template_path = Path(template_path).resolve()
        if not template_path.is_file():
            raise FileNotFoundError(f"Template xlsx not found: {template_path}")
        template_wb = load_workbook(template_path, data_only=True, read_only=True)

    try:
        parsed = parse(wb, template_wb=template_wb)
    finally:
        wb.close()
        if template_wb is not None:
            template_wb.close()

    # Wrap with meta
    parsed = dict(parsed)  # don't mutate caller's dict
    parsed["meta"] = {
        "source_file":       str(xlsx_path),
        "source_sha256":     current_sha,
        "source_mtime":      _iso(xlsx_path.stat().st_mtime),
        "template_file":     str(template_path) if template_path else None,
        "extractor_version": EXTRACTOR_VERSION,
        "extracted_at":      _now_iso(),
        "warnings":          parsed.pop("warnings", []),
    }

    # Write
    yaml_path.write_text(
        yaml.safe_dump(_yaml_safe(parsed), sort_keys=False, allow_unicode=True, width=120),
        encoding="utf-8",
    )

    return parsed, yaml_path


# ── helpers ────────────────────────────────────────────────────────────────

def _yaml_safe(obj: Any) -> Any:
    """Recursively coerce values yaml.safe_dump can't represent.

    openpyxl returns time-of-day cells (e.g. "Heure Exec" = 22:00) as
    `datetime.time`, which SafeDumper has no representer for and would crash
    on. datetime/date are fine — only time needs coercion. Applied to a copy;
    the in-memory dict returned to callers keeps the native types.
    """
    if isinstance(obj, _dt.time):
        return obj.isoformat()
    if isinstance(obj, dict):
        return {k: _yaml_safe(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_yaml_safe(v) for v in obj]
    return obj


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _iso(epoch: float) -> str:
    return _dt.datetime.fromtimestamp(epoch, tz=_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _now_iso() -> str:
    return _dt.datetime.now(tz=_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
