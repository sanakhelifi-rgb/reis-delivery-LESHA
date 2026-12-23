"""Profile registry for the xlsx → YAML extractor.

To add a new profile:
  1. Create core/extractors/<profile_name>.py exposing
     `def parse(wb, *, template_wb=None) -> dict`.
  2. Add an entry to PROFILES below.

The contract: `parse(wb)` receives an openpyxl Workbook (already opened) and
returns a dict shaped like:
    {
      "schema_version": 1,
      "profile":        "<profile_name>",
      "fiche_projet":   {<Field>: <Valeur>, ...} | {},
      "entities":       {<EntityName>: {"columns": [...], "rows": [{...}, ...]}, ...},
      "lookups":        {<LookupName>: {"source_sheet": str, "rows": [{...}, ...]}, ...},
      "unknown_sheets": [{"name": str, "row_count": int, "reason": str}, ...],
      "warnings":       [{...}, ...]   # optional, merged into meta.warnings
    }
The orchestrator (core/extractor.py) wraps this with the `meta:` block
(source_file, source_sha256, timestamps, extractor_version).
"""
from __future__ import annotations

from typing import Callable, Optional


ProfileParser = Callable[..., dict]


PROFILES: dict[str, str] = {
    "kyc_sfd":              "core.extractors.kyc_sfd",
    "kyc_config_template":  "core.extractors.kyc_config_template",
    "kyc_referentiels":     "core.extractors.kyc_referentiels",
    "aml_sfd":              "core.extractors.aml_sfd",
    "aml_config_template":  "core.extractors.aml_config_template",
}


def get_parser(profile: str) -> ProfileParser:
    """Return the `parse` function for the named profile.

    Raises KeyError if the profile isn't registered.
    """
    if profile not in PROFILES:
        raise KeyError(
            f"Unknown extractor profile: {profile!r}. "
            f"Registered profiles: {sorted(PROFILES.keys())}"
        )
    import importlib
    mod = importlib.import_module(PROFILES[profile])
    if not hasattr(mod, "parse"):
        raise AttributeError(
            f"Profile module {PROFILES[profile]!r} does not expose a `parse(wb)` function."
        )
    return mod.parse  # type: ignore[no-any-return]


def known_profiles() -> list[str]:
    """List of registered profile names. Used by `qcheck extract --help`."""
    return sorted(PROFILES.keys())
