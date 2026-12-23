# CLAUDE.md — `kyc-spec-checker` (V1.1)

Unified KYC SFD checker: template conformity (C1–C12 × 32 entities) + LOV /
risk-entity cohesion (`LOV:A0`–`LOV:D3`). One SFD in → **one merged JSON
verdict + one Excel workbook** out (Checklist grid + Récap + a
"LOV & Risk Entities" findings sheet in the same file). Physical merge of
`kyc-sfd-xlsx-checker` + `kyc-lov-risk-checker`; the legacy tools are
**untouched and still shipped** — don't route fixes for this tool into them
or vice-versa. "V1.1" = the SFD template generation it targets.

## Help the user

- **Pick the mode**: `full` (default) before a delivery review; `template`
  or `lov` / `lov-step1` / `lov-step2` for targeted re-runs after a fix.
- **Read the merged verdict**: ids `C<n>:<Entity>` = template suite;
  ids `LOV:*` = cohesion suite; one final `VERDICT` row (worst of both).
- **One Excel only**: `--output` names the single workbook. In lov-only
  modes there is no Checklist — the workbook holds just the findings sheet.
- **Default to `--output` instead of overwriting the canonical checklist**:
  the checklist in `data/` is a clean source — it's auto-copied to the
  output path, never written in place.
- **Diagnose C1 KO** (missing sheet): confirm the entity is in scope for the
  delivery before suggesting it be added.
- **Module flags are V1.1 names** (QA Lot A): `Report` drives ReportingConfig;
  `Recertification periodique` OR `evenementielle` drives RecertificationConfig
  (logical OR — a `MODULE_FLAGS` list value means OR). Legacy V2.2 names
  (`Reportings`, `Recertification`) are still accepted for old SFDs.
- **Diagnose C9 / LOV:C2 KO together**: a typo in a LOV value often fires
  both (different angles on the same data). Fix the SFD value once; don't
  treat them as two independent problems.
- **Diagnose LOV:B1 / LOV:D1 KO**: the R-sheets/RSK lists ship a risk-level
  taxonomy that `3.1 RiskLevels` doesn't declare. Align one side — check
  both directions before suggesting which.
- **Diagnose LOV:C1b KO**: the R-sheet's `<Label>` must equal the
  `Risk Entity` / `Entité de Risque` value verbatim. Matching is by entity
  name, NOT by `Référence Valeurs` (localised display label).
- **LOV:D3 findings are often legitimate** (LOV reserved for a future
  module). Don't suggest deletion without confirming.

## Don't

- Don't modify the template `Config_Template_KYC_V*.xlsx` or the canonical
  checklist in `data/` — contractual references.
- Don't suggest "fixing" a C9 / LOV:C2 violation by adding the value to the
  template — LOV values are governed by the spec, not the SFD.
- Don't modify the SFD workbook programmatically — this tool is read-only
  verification; fixes are routed back to the delivery team.
- Don't reintroduce a second Excel output (the legacy LOV report) — the
  single-workbook contract is the point of this tool. LOV findings belong in
  the "LOV & Risk Entities" sheet of the one output file.
- Don't replace the `_sibling`/`_lib` path-based module loading with plain
  `from lib import …` imports — the legacy tools register a `lib` package
  in `sys.modules`, and a plain import can silently resolve to THEIR copy
  when several tools run in one qcheck session.
- Don't deprecate or edit the legacy pair (`kyc-sfd-xlsx-checker`,
  `kyc-lov-risk-checker`) as part of work on this tool — retiring them is a
  separate decision.

## Adaptation status

DONE: the V1.1↔V2.2 name-translation pass (alias fix, schema aliasing, V1.1
adapter keys, canonical reference matching, Shape-B C2, V1.1 C4 key,
`LIST:LQT[Liste=X]` resolution, conditional Required on FicheProjet, visible
cascade N/As, inline-enum N/As) + **QA Lot A** (module flags aligned with
ProjectInfo V1.1, OR rule on the two recertification flags) + **QA Lot C**
(C11 FKs derived from the template's `LIST:<sheet>` refs; CROSS_ENTITY_REFS
kept as override; Checklist C11 cells re-activated for the six FK-bearing
entities) + **QA Lot B** (perimeter 17 → 32 entities: ENTITY_ORDER + module
flags + canonical Checklist grid extended; LOV/LOV_List/RSK_List stay with
the LOV suite; apostrophe-glyph normalisation in column matching)
+ **QA Lot D** (CARDINALITY minimums for the 13 new mandatory entities;
`_c12_fiche_projet` module table extended; `RecertificationTrigger` gated
on event-driven recertification only; `OPTIONAL_ENTITIES` = {Tag,
ReportForm} — presence never mandatory, dangling refs covered by C11).
Still open (QA plan order):

1. **Lot E** — final docs/naming pass.
3. Deduplicate C9 ↔ LOV:C2 and C11 ↔ LOV:B1/D1/C1b findings.
4. LOV/risk-entity name collision (`legal_form`) masks empty LOVs in A3.
5. Review the remaining structural N/A cells (e.g. C10:NiveauRisque).
6. Share the single `kyc_sfd` extraction end-to-end (the LOV suite still
   re-opens the workbook for `kyc_referentiels.parse`).
