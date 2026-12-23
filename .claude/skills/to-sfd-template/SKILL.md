---
name: to-sfd-template
description: Convert a client KYC or AML spec (the data-confirmation Excel the client fills and returns) into Olfa's technical SFD, then run qcheck and auto-fix in a loop (max 10 rounds) until the verdict is clean. On persistent failure, emit the SFD + report + a bilingual EN/FR note asking the client to adjust the SFD. Use when a consultant says "convert the spec to the SFD", "build the SFD from the spec", "/to-sfd-template", or needs a qcheck-passing SFD from a client spec.
---

# to-sfd-template — Client Spec → Olfa's SFD (qcheck-clean)

Automates the manual work of turning a **client spec** into **Olfa's technical SFD** and driving it to a clean **qcheck** verdict. Works for **KYC** and **AML**.

- **Source** — the client spec (the data-confirmation workbook the client fills and returns), e.g. `SPEC-KYC-<CLIENT>.xlsx`, `spec-aml-<client>.xlsx`.
- **Target** — **Olfa's SFD** (the structured technical SFD passed to qcheck): `SFD-<KYC|AML>-<CLIENT>-V<n>.xlsx` under `docs/deliverables/03-specifications/<kyc|aml>/`.
- **Blank templates** — `.claude/plugins/reis-quality-checks/sfd-templates/SFD-KYC-TEMPLATE.xlsx`
  and `SFD-AML-TEMPLATE.xlsx`. They ship WITH the plugin because they are product, not client
  data — every engagement starts from the same two files. **Read-only: copy, never edit in place.**
- **Checker** — the **vendored** toolkit in this repo, run through the repo-root launcher:
  `./qcheck run --tool kyc-spec-checker|aml-spec-checker` (Windows: `qcheck.cmd`, or
  `python .claude/plugins/reis-quality-checks/qcheck.py`). No `pip install` of the toolkit — the
  code lives in `.claude/plugins/reis-quality-checks/`. See its `VENDORED.md`.

`Config_Template_{KYC,AML}_V1.1` is qcheck's *internal* reference — never the target. The target is always the filled **SFD template** above.

## Procedure

### 0. Preflight
- Verify the checker runs: `./qcheck doctor` from the repo root (exit 0). **Do not use a bare `qcheck`** — that resolves to whatever is on PATH, which may be a different, separately-installed version. Always go through the repo-root launcher.
  **If it fails, STOP** and tell the user what `doctor` reported — normally missing third-party deps, fixed with `python -m pip install -r .claude/plugins/reis-quality-checks/requirements.txt`. The toolkit itself is never pip-installed. Do not fabricate results.
- Resolve inputs: **spec path** (required) and **module** (`kyc`|`aml`). If module not given, detect it: filename (`kyc`/`aml`), or spec sheet names (KYC → *Individual/Organization KYC Form, Customer Risk Rating*; AML → *List of indicators, Customer Category, Workflow AML*).
- Resolve the **client code** — use `PROJECT.yaml` -> `project.short_code`, which is the same code the artifact folders and the qcheck workspace use. Only fall back to the spec's ProjectInfo if that is unset.

### 0b. Scaffold the workspace — FIRST RUN ON A CLIENT ONLY

`reis-quality-toolkit/` is **not** in a fresh clone. It holds client data, so it is created here,
on first use, and never shipped. Skip this whole step if `reis-quality-toolkit/quality-checks/<CLIENT>/`
already exists — it is the consultant's, and re-running must not overwrite their `project.yaml`.

```bash
CLIENT=<CLIENT>            # same code as PROJECT.yaml -> project.short_code
mkdir -p "reis-quality-toolkit/quality-checks/$CLIENT"          "reis-quality-toolkit/inputs/$CLIENT/csv-exports"
```

Then write `reis-quality-toolkit/quality-checks/<CLIENT>/project.yaml`:

```yaml
project: <CLIENT>
modules: [KYC, AML]          # only the modules enabled in PROJECT.yaml
project_path: ./docs/
llm: false
inputs:                      # relative to reis-quality-toolkit/inputs/<CLIENT>/
  kyc_sfd: kyc-sfd.xlsx
  aml_sfd: aml-sfd.xlsx
  csv_dir: csv-exports/
db:                          # the install being configured
  host: localhost
  port: 5432
  name: <db>
  user: <user>
  schema: public
```

and `reis-quality-toolkit/quality-checks/.gitignore` (outputs and secrets never get committed):

```
**/.env
**/outputs/
**/extracted/
```

Secrets — DB password, API keys — go in `quality-checks/<CLIENT>/.env`, **never** in `project.yaml`.
`qcheck init <CLIENT>` does the same thing interactively; it prompts for root, modules and DB, so
prefer the explicit form above when running unattended.

### 1. Seed the SFD from the blank template
- Copy `.claude/plugins/reis-quality-checks/sfd-templates/SFD-<KYC|AML>-TEMPLATE.xlsx` →
  `docs/deliverables/03-specifications/<kyc|aml>/SFD-<KYC|AML>-<CLIENT>-V1.0.xlsx`.
- The template is **read-only product**. Copy it out first; never edit it in the plugin.
- Edit the COPY with **openpyxl** (`data_only=False`) to preserve structure/styles. Never re-serialize via other tools.
- Drop a copy (or a link) into `reis-quality-toolkit/inputs/<CLIENT>/` as `kyc-sfd.xlsx` / `aml-sfd.xlsx`
  so later `./qcheck run` calls resolve it from `project.yaml` without an explicit `--sfd`.

### 2. Fill from the spec (mapping)
Fill every data sheet + `1.1 ProjectInfo` from the client spec.

**The template is its own reference — do not look for a previous client's SFD.** A finished SFD from
another engagement is that client's data and is deliberately NOT shipped, so pointing at one gives a
fresh clone a dead path. Everything you need to know about shape is in the workbook you just copied:
every column is typed, required-vs-optional is colour-coded in the header, and the constrained cells
carry a real dropdown. `_Instructions` states the conventions.

When a column's meaning is genuinely unclear, the authority is the checker's own reference
(`.claude/plugins/reis-quality-checks/tools/<kyc|aml>-spec-checker/data/Config_Template_*.xlsx`),
which declares each field's type, `Required` rule and `Reference` LOV. That is the same file
`qcheck` validates against, so it can never disagree with the verdict you are trying to reach.
**Take a constrained value from the cell's dropdown**, never invent the wording: the AML queue
columns in particular are matched literally downstream by `reis-config`'s `aml_vocab`, and a
plausible-looking synonym is exactly what breaks injection later.

**KYC spec → SFD** (high level): watchlists→`2.2 ScreeningLists`/`2.4 ScreeningData`; LOV sheets (party type/subtype/category, gender, marital, employment, states, residence status, party status, branches, id doc types)→`LOV_Lists`/`RSK_Lists`+`3.4 LOVs`; countries→`RSK_Lists` per risk entity; Customer Risk Rating + Risk Levels→`3.1 RiskLevels`/`3.2 RiskEntities`/`3.3 BusinessRules`; Individual & Organization KYC Form→`4.2 KYC_Forms`; KYC Reports→`9.1 Reports`/`9.2 Report_Fields`; roles→`10.1 Roles`; workflows→`5.x`/`8.x`; recertification→`7.x`.

**AML spec → SFD**: Customer Category→`2.1 Segments`/`2.2 SegmentCriteria` (entity type × risk level); List of indicators→`3.1 Indicators` (+ per-risk thresholds→`4.1 Thresholds`, indicator × segment); Reports AML→`6.1 Reports`/`6.2 Report_Fields`; Transaction Codes→reference; Workflow AML + template defaults→`5.x`; roles→`8.1 Roles`/`8.2 SectionsAccess`; stock→`7.1 Stock`.

**Value mappings**: score qualitative→LQT numeric (Very Low 1 · Low 5 · Medium 25 · High 100 · Very High 300); frequency (daily→QUOTIDIEN, weekly→HEBDOMADAIRE, monthly→MENSUEL); parse messy amounts ("50K"→50000, "2k"→2000, "1$"→1, "2000 USD"→2000); entity types PP/PM/OBNL.

### 3. Run qcheck
`./qcheck run --tool <kyc-spec-checker|aml-spec-checker> --project <CLIENT> --sfd "<abs path to SFD>"`
(pass `--sfd` so it does not prompt). The report lands under `reis-quality-toolkit/quality-checks/<CLIENT>/outputs/<tool>/`.

### 4. Read report → fix → re-run  (loop, **max 10 rounds**)
Open the latest `qcheck-report-*.xlsx`; read the `Résumé` and each `Cx`/`CQx` sheet for KO rows. Apply fixes, re-run `./qcheck`. **Stop when `Verdict global : OK`** (KYC 27/27, AML 15/15). **Never exceed 10 rounds.**

**Known recurring fixes** (apply proactively — these come from real runs):
- **Accented headers** — the blank template ships de-accented headers; the checker wants accents. Rename to expected: `Libelle→Libellé`, `Priorite→Priorité`, `Role→Rôle`, `Frequence Controle→Fréquence Contrôle`, `Periode de Cumul→Période de Cumul`, `Variables Controlees→Variables Contrôlées`, `Seuil par Defaut→Seuil par Défaut`, `Source Donnees→Source Données`, `Cle API Reis→Clé API Reis`, `Delai→Délai`, `Type Tache→Type Tâche`, `Condition Declenchement→Condition Déclenchement`, `Regle post-creation→Règle post-création`, `Regle post-cloture→Règle post-clôture`, `Active→Activé`, `Roles→Rôles`, `Secteur d'activite→Secteur d'activité`, `Mode d'integration→Mode d'intégration`, `Reglementation applicable→Réglementation applicable`, `Nombre/Liste d'entites→…entités`, Queues multi-word labels (`Statut de l'alerte sortante`, `État d'alerte sortante`, `Exclure l'utilisateur`, `Confirmation de l'action TERMINER`, `L'utilisateur peut définir …`). Match accent-insensitively (`unicodedata` NFKD) to be robust.
- **Boolean formula cells** — templates store booleans as **`=FALSE()`/`=TRUE()` formulas** which the checker reads as *empty* (C3). Replace every such cell workbook-wide with a **literal Python bool** (`Multivaleur`, `Required`, `Activé`, `Actif`, `Start Mode`, feature flags…).
- **AML `7.1 Stock`** — checker expects parameters as **column headers (horizontal)**, not a vertical key/value table: transpose (row 1 = parameter names, row 2 = values).
- **LOV values** — send **codes not labels**; use the accepted list the report prints (e.g. `Source Données` must be `ALERTE` not `ALERT`). If a needed value (e.g. a Chef de Projet code) is missing from the checker's referential, flag it — do not silently pick a wrong one.
- **AML thresholds** — every threshold needs `Seuil par Défaut = TRUE` (CQ4).
- **Cross-refs** — `Code Segment`/`Code Indicateur`/`Code Rapport` in child sheets must exist in their parent sheet.

### 5. Outcome
- **Success (clean verdict):** report the passing SFD path + qcheck report path + final score.
- **Failure after 10 rounds:** deliver the SFD + the latest report, list the remaining anomalies, and append the **bilingual client note** below (fill in the residual points). The residual issues at this stage are data-side (client must decide values), so the client adjusts the SFD.

```
⚠️ Action required — SFD adjustment / Ajustement du SFD requis

EN: After automated conversion and 10 validation rounds, the following points could not be
resolved automatically because they require your decision on the data. Please adjust the SFD
(sheet · field · issue) and return it:
<list residual anomalies: sheet — field — reason>

FR: Après conversion automatique et 10 cycles de validation, les points suivants n'ont pas pu
être corrigés automatiquement car ils nécessitent votre décision sur les données. Merci
d'ajuster le SFD (feuille · champ · problème) et de le renvoyer :
<mêmes anomalies résiduelles>
```

## Notes
- Keep the loop **bounded at 10**; never loop infinitely.
- Do all workbook edits with openpyxl on the SFD copy — do not touch the blank templates in the toolkit.
- The skill is client-agnostic: derive client name, module, and values from the provided spec.
