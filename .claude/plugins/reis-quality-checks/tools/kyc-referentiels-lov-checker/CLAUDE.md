# CLAUDE.md — `kyc-referentiels-lov-checker`

Conformity audit of LOVs in the Reis database vs the SFD's LOV catalogue (`LOV_Catalogue` + `LOV_Values` sheets). 9 criteria (C1–C4) applied to each LOV resolved through R1→R5 strategies.

**Phase C migration done.** The tool consumes a single SFD xlsx via the `kyc_referentiels` extractor profile. The legacy separate-Referentials file (formerly named *Référentiels*) is gone — the SFD's LOV catalogue replaces it.

## Help the user

- **Confirm the SFD has the right sheets**: the profile needs `LOV_Catalogue` (with `LOV code` + `Label FR`) and `LOV_Values` (with `LOV code` + `Value code` + `Label FR`, plus optional `Is enabled (Y/N)`). If those are missing, the run emits an `INPUT` / `DISCOVERY` ERROR finding.
- **Build the snapshot** in `db` mode — guide the user through the 4 MCP queries (lov, lov_tags, lov_in_tag, information_schema.columns) plus N additional queries for each dedicated table that R3/R4 resolves to. Or rely on auto-derived `db_url` from `ctx.db`.
- **Walk through the Tier 1 workflow**: pass 1 → emit mapping JSON → reviewer edits to set `status: validated` per entry → pass 2 with the validated mapping. The mapping file is the audit trail.
- **Diagnose `NOT_CHECKED`**: a LOV that's in `LOV_Catalogue` but R5 couldn't resolve. Look at the top-3 candidates surfaced in the report. Either: (a) add an entry to `data/lov_source_hints.json` (R4), (b) supply a `--mapping-json` override (R1), or (c) add the missing `lov_tags` row in the DB (C3a will then become the failure mode instead of NOT_CHECKED — typically more actionable).
- **Diagnose empty LOV**: a `LOV code` declared in `LOV_Catalogue` with zero rows in `LOV_Values` (e.g. `legal_form` in our test fixture). Surfaces as an anomaly on the LOV's `DiscoveredLOV` entry — not a check finding. Often a TODO in the spec.
- **C2a vs C2b**: C2a means codes match but labels diverge (clear correction in DB or catalogue). C2b means labels match but codes diverge (worse — DB↔SFD interop key is broken; rename the DB code).

## Don't

- Don't suggest going back to a separate `*_Referentiels_KYC_V*.xlsx` file — the SFD-embedded catalogue is the project's chosen model.
- Don't rewrite `data/lov_source_hints.json` without checking — it's a non-prescriptive hint catalogue, but other projects depend on it. Add aliases additively.
- Don't run any DML — read-only on the DB. Corrections happen via the delivery team.
- Don't truncate the snapshot JSON — every LOV is potentially relevant.

## Known limitations

- **Y/N parsing is local to the profile.** The shared `_common.to_bool` doesn't recognize the `Y` / `N` shorthand the SFD uses for `Is enabled (Y/N)`. The profile defines its own `_yn_to_bool` to cover it. If `to_bool` ever gets broadened in `_common`, switch back.
