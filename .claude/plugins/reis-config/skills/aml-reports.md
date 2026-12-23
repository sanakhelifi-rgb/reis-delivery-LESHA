---
name: aml-reports
description: Platform behaviour governing AML regulatory and operational reports on REIS 5.3.0 — what the product does, independent of how this plugin builds it
part: aml-reports
---

# AML reports — how they actually work

Domain knowledge for the part compliance hands to a regulator or a committee. Verified against a
live 5.3.0 install.

> **Read `_index.yaml` first.** It is the authority on wiring. This file explains *why*.

---

## The catalogue is the basis — the SQL is the judgement

The AML report catalogue ships a JRXML per report plus a bilingual specification. Each JRXML is
several hundred to a thousand lines of product-vetted SQL against the REIS schema.

**That SQL is the judgement in a report; the labels are not.** So a catalogue file is the *basis*
and only the human-visible strings change: the static text, and the literals the SQL decodes for
display. Re-authoring a report from a field table discards the only part that is hard to get right
and produces something that renders correctly and returns nothing.

Two rules follow. Match **whole strings, never substrings** — words like `Type`, `Name` and `Client`
appear inside column names, field names and SQL identifiers, and a loose replace rewrites the query
silently. And after translating, **re-parse as XML and compare the structural counts** against the
source: a translation that damaged the query must fail there, not at injection.

A report with **no catalogue entry** means authoring new report SQL. That is a different kind of
work with a different risk, and the consultant must know which reports are product-vetted and which
are not.

## Where a report lives, and why it might not appear

| fact | consequence |
|---|---|
| `report.type` is the **REIS module name** | a repo folder name is not it — a wrong value injects perfectly and the report never appears in the module |
| JRXML is a Postgres **large object** (`binary_content`) | never text in `report.content` |
| a report with **no role grant** is invisible to everyone | the grant is part of injecting a report, not a later step |
| the export **recipient** is not an access grant | it is where a scheduled export is sent; access comes from the sections matrix |

The type value is undocumented, and an install holding only one module's reports cannot confirm it
by example. That is a thing to verify, not to reason about.

## The fields sheet ships with a default

The report-fields sheet arrives pre-filled and is easy to return untouched. **Identical field lists
across different reports mean unfilled, not specified** — a scan-status report and a statistics
report cannot have the same three columns. When that happens, build from the catalogue
specifications and offer to write the real fields back into the sheet, so the spec ends up
describing what was delivered.

Leave the data-source and engine-key columns **empty** for a JRXML report. These reports read SQL
against the schema; they do not resolve engine API keys, so a filled-in key is not merely generic —
it describes a mechanism the report does not use, and a reader will believe it.

## Rendering is not validation

For any template-based output: "the PDF renders" proves very little. The renderer treats an invalid
property and an unavailable font as non-fatal — it logs, substitutes, and still produces a complete,
plausible document with different metrics from the one that was designed. Gate on the renderer's
error output, not on the existence of a file.

## Empty is usually a stock finding

A report that lists but returns nothing is most often reading a table the client's integration has
not filled yet. That is a **stock** finding, not a report defect — and saying which it is saves a
day of looking in the wrong place.

## Everything above fails silently

A wrong type injects. A missing grant injects. A mistranslated query injects and returns zero rows.
Every one of them produces a report that exists, opens, and is wrong or absent — with no error at
any point.

<!-- BEGIN GENERATED — traps from schemas/platform-traps.yaml. Everything ABOVE is authored: edit it freely. -->
<!-- register-checksum: 2999bed994c8fc1c -->

## The traps, and how far to trust each one

| tier | count | means |
|---|---|---|
| `decompile-proven` | 2 | read out of the build's bytecode — the strongest claim in this file |
| `observed-elsewhere` | 4 | measured on ANOTHER 5.3.0 install and NOT verified here — a thing to CHECK, never a thing to assert to a client |

A 5.3.0 build is not automatically the same install. Where a trap carries a `check`, run it before repeating the claim to a client.

### The 6 traps governing this part

#### AML-42 — `decompile-proven`

**Rule.** `rules.save_aggregated_entities` defaults to FALSE, so `aggregated_transactions` / `aggregated_contracts` stay EMPTY and no alert can ever be traced back to the entities that produced it. Enable it per rule when you need that trace — but do NOT promise it as a screen: the AML UI never reads those collections

**On this install.** 2026-08-31 — FIRES: save_aggregated_entities is false on all 13 indicators; aggregated_transactions is empty.

**Why.** Measured on one tenant of a prior delivery: 88 alerts, 0 rows in aggregated_transactions, save_aggregated_entities false on all 10 deployed rules. Decompile-proven that the flag is the gate — ELRuleEngine.executeRule reads it into a local, calls injectCurrentRuleMonitoredIds() before evaluation, and after a TRUE result calls buildSelectionEvaluation() to record the contributing ids; both branches are skipped when false. The entity model fully supports it (TransactionAlert maps aggregatedTransactions / aggregatedOperations / aggregatedContracts) and TransactionAlertService joins QAggregatedTransactionEntry — but only inside prepareQueryAlerts, i.e. as a SEARCH FILTER. A grep of the deployed Angular bundle for 'aggregated' returns ZERO consumer references, so enabling the flag buys DB-level auditability, a JRXML « détail d'alerte » report and richer alert search — not an on-screen list. Say that plainly in the recette book rather than letting the client infer a drill-down that does not exist.

**Check.** SELECT name, save_aggregated_entities FROM {schema}.rules WHERE type=3 AND is_expression_language -- must match the intent recorded per indicator; if any is true, assert SELECT count(*) FROM {schema}.aggregated_transactions > 0 after a scan that fired that rule

#### AML-43 — `decompile-proven`

**Rule.** An XSL-FO report/declaration template MUST be named with a bare `.fo` extension — the template upload screen rejects anything else, including `.fo.xml`. The check is client-side only, so a DB-injected template with a wrong extension RENDERS PERFECTLY while being impossible to re-upload through the supported path. Name the artifact `.fo` from the start and store that exact name in templates.file_name

**Verified here.** 2026-08-31 NOT VERIFIED — no XSL-FO template exists on this install yet — the 0 result is vacuous, not a verification.

**Why.** Bundle-proven: the template form submits only when `this.template.fileBlob.name.endsWith('.fo')` (KYC app, templates/list module) — a single hard gate, no dialog explaining it, and the file picker offers no accept filter to warn you. Apache FOP itself is indifferent to the filename, so an injected `.fo.xml` produces a correct PDF and every functional test passes; the defect surfaces only when a human (typically the integrator, at handover, on another tenant) tries to load the same file through the UI and is silently refused. Two further notes: template management lives in the KYC application even for AML declarations, so the consultant looking for it in the AML menus will not find it; and the `.formio.json` / `.fo` pairing is OUR naming convention for the form and its layout — only the `.fo` half is platform-constrained. a prior delivery, caught 2026-08-26 by the client on a delivered, working, PDF-proven DS declaration template.

**Check.** SELECT id, file_name FROM {schema}.templates WHERE file_name NOT LIKE '%.fo' -- must return 0 rows; and the staged artifact on disk carries the identical name (a repo file called *.fo.xml is a defect even when the deployed blob works)

#### AML-44 — `observed-elsewhere`

**Rule.** « The PDF renders » is NOT validation for an XSL-FO template. Apache FOP treats an invalid property value and an unavailable font as NON-FATAL — it logs an ERROR, substitutes, and still produces a complete document. Gate every .fo through a FOP run and REQUIRE zero ERROR, zero font substitution and zero missing glyph. ⚠ CORRECTED 2026-08-27 — this trap first said to normalise font-family to the PDF base-14 families and the generics. That is WRONG on REIS and causes an HTTP 500: the platform renders PDF/A-1b, which demands that EVERY font be embedded, and base-14 families are referenced rather than embedded. Restrict font-family to the families carrying an embed-url in the platform's own FOP config, and see AML-47

**Why.** a prior delivery, found by the CLIENT on a delivered, PDF-proven the national FIU declaration (2026-08-26). One file carried FOUR defect classes, none of which stopped the render or changed the page count: `text-align="rignt"` (a FOP ERROR, silently ignored, so the signature was never right-aligned); `font-family="Sans cerif"` on 96 runs and `SCalibri` on one (typos -> unresolvable -> substituted); Calibri on 221 runs and Cambria on one (real Microsoft fonts, absent from any FOP install, so every run was re-rendered in a fallback face with different metrics — the validated PDF was not typographically the designed document); and four Word bullets encoded at U+F0B7 in the private-use area, which have no glyph coverage and simply vanished. Root cause of the whole family: these files are Word->FO exports (tell-tales: a `bd:` BDoc namespace, master-name="section1", A4 expressed as 8.268x11.693in, Calibri/Cambria, PUA bullets) with hand-edits layered on top. TWO SECONDARY TRAPS worth their own check: (a) block-level properties placed on `fo:inline` are silently INERT — a correctly-spelled text-align on an inline does nothing, so fixing only the spelling does not fix the layout; the attribute must move to the enclosing fo:block; (b) rendering an UNSUBSTITUTED template emits overflow warnings on the placeholder tokens themselves (they are longer than real values) — do not chase those, re-check after generation instead.

**Check.** run .claude/validators/validate-fo.sh on every .fo before promotion — it enforces the .fo extension (AML-43), XML well-formedness, an enumerated-value whitelist per FO property, a base-14/generic font whitelist, PUA-glyph absence, block-properties-on-inline detection, and a FOP render gate failing on any ERROR / 'not found' / 'Glyph'. Never accept a template on the evidence of a produced PDF alone.

#### AML-45 — `observed-elsewhere`

**Rule.** A case report reached through « Paramètres de screening > Modèles de rapports » is an XSLT over the case DTO — NOT a literal FO with placeholders. `CasePDFProvider` prefers the `search_report_configuration` row flagged `is_default` for that `report_type` and falls back to `WEB-INF/classes/templates/case-{type}.fo` only when none exists, so the DB row wins and no server file needs touching. There is NO `<vneuron_KEY>` substitution on this path: values must be bound in XPath. Form fields arrive keyed `<taskName with spaces as underscores>__<fieldKey>` — so RENAMING the form task silently breaks every binding in the template

**Verified here.** 2026-08-31 NOT VERIFIED — no XSLT case-report template exists yet — vacuous.

**Why.** Two mechanisms coexist and are easy to confuse, with opposite contracts. (1) `{schema}.templates` + `<vneuron_KEY>` + POST /templates/generate/{id}: per-tenant, form-driven, substitution-based. (2) `search_report_configuration` (report_type e.g. DS_CASE_REPORT) + XSLT over the DTO: drives the download button on the case itself. Uploading a literal-FO template into (2) yields the right layout with EVERY FIELD EMPTY — it renders, so it looks like a layout problem rather than a wiring one. Conversely uploading an XSLT into (1) cannot work at all. Node shape in the DTO XML: <formSubmission><key/><type/>{stringValue|booleanValue|intValue}<children/></formSubmission>, where objects and array items become nested <children>; array items carry NO key (address them positionally). The key prefix is the case_config_task `taskName`, not the form name or code — measured on a prior delivery: taskName « Déclaration de soupçon » produced keys `Déclaration_de_soupçon__libelleDeLorganisme`. Also note `is_default` is a per-report_type flag with no uniqueness constraint, so stacking uploads leaves several enabled rows and only the flagged one is used.

**Check.** SELECT id, name, report_type, is_default FROM {schema}.search_report_configuration ORDER BY report_type, id -- exactly one is_default per report_type in use; then confirm the shape matches the slot: an is_default row whose content starts with '<xsl:stylesheet' for a case report, or a {schema}.templates row whose content starts with '<fo:root' for a form-driven document. Cross-check the key prefix against the live taskName: SELECT parameters ->> 'taskName' FROM {schema}.case_config_task WHERE parameters ? 'formCode'

#### AML-46 — `observed-elsewhere`

**Rule.** An XSLT report template is compiled to Java bytecode by XSLTC, where a single string constant is capped at 65535 bytes. An embedded base64 image larger than that kills the whole template at load time with `UTFDataFormatException: encoded string ... too long`. Split the data URI across two or more xsl:variable constants and reassemble with an attribute value template — never recompress the client's logo to work around it

**Why.** a prior delivery, 2026-08-26: converting the the national FIU layout to XSLT failed instantly on a 71 608-byte base64 the national FIU logo — 0 pages, and the error names the translet class (`This Templates does not contain a class with the name 'die.verwandlung.…'`) rather than the image, so it reads as a corrupt stylesheet. The same image is harmless in a LITERAL FO template, because nothing compiles it — which is why a layout can work in one slot and be fatal in the other (AML-45). Fix that preserves the artwork byte-for-byte: two variables under the limit plus `src="{concat($IMG1,$IMG2)}"`. Watch the quoting when generating this — an XPath string literal inside an XML attribute needs SINGLE quotes (`select="'data:…'"`); double-wrapping produces `select=""data:…""` and a SAXParseException that looks unrelated.

**Check.** for every XSLT template: extract each data: URI and assert len(base64) < 65535, or that it is assembled from multiple variables; then load the stylesheet once (fop -xml sample.xml -xsl template.fo) and require a non-zero page count — a template that never compiles reports 0 pages, not an error per page

#### AML-47 — `observed-elsewhere`

**Rule.** REIS renders case reports as **PDF/A-1b**, and that profile is strict where plain FOP is permissive. Three consequences, each an HTTP 500 on /cases/print/{caseId} rather than a warning: (1) TRANSPARENCY IS FORBIDDEN — an RGBA/LA PNG in a data: URI kills the render, so flatten every image onto white; (2) EVERY FONT MUST BE EMBEDDED, base-14 included — only the families declared with an embed-url in WEB-INF/classes/foParserConfig/USERCONFIG2.XML are usable (Calibri normal+bold and the Noto stack on 5.3); (3) NO ITALIC FACE IS REGISTERED for any family, so font-style="italic" falls back to a base-14 oblique and is rejected. Validate with `fop -pdfprofile PDF/A-1b -c <config>` or the gate proves nothing

**Why.** a prior delivery, 2026-08-27, found by the client after the template had been validated locally: `TransparencyDisallowedException: PDF/A-1b does not allow the use of transparency` on a the national FIU logo with an alpha channel. A plain `fop -fo … -pdf` run renders it happily — PDF/A is OFF by default in the CLI and ON in the product — so local verification passed a template that 500s live. Fixing the image then surfaced `PDFConformanceException … Offending font: /Times-Bold`, which had been INTRODUCED by normalising fonts to base-14 (see the correction on AML-44): the generics serif/sans-serif resolve to Times/Helvetica, which FOP references instead of embedding. Confirmation that this is the platform's intent, not a local quirk: all three shipped templates (case-ds.fo, case-aml.fo, customer_card_template.fo) use only Calibri and the Noto stack and contain ZERO italic, and USERCONFIG2.XML carries the comment « Required because PDF/A-1b refuses base-14 fallback (Times-Bold) ». Flattening the logo also cut its base64 from 71 608 to 54 528 bytes, incidentally clearing the XSLTC limit of AML-46. To reproduce the gate off-server, copy USERCONFIG2.XML and rewrite its embed-url values from `classpath:` to `file:///` — the classpath protocol is resolved only by REIS's ClasspathAwareResourceResolver, and FOP CLI fails with « unknown protocol: classpath ».

**Check.** run .claude/validators/validate-fo.sh with FOP_CONF pointing at a file:///-rewritten copy of USERCONFIG2.XML: it renders with -pdfprofile PDF/A-1b and statically rejects non-embedded font families, any font-style="italic", RGBA/LA images in data: URIs, and base64 constants over 65535. Keep the SAFE font list in the validator in step with the embed-url entries in USERCONFIG2.XML — a platform upgrade can change them

---

Every platform surprise this delivery pays for belongs in `schemas/platform-traps.yaml`, in the same shape, so the next delivery inherits the debugging instead of repeating it. Then re-run `scripts/build-skills.py` — the doctrine above is untouched by it.
