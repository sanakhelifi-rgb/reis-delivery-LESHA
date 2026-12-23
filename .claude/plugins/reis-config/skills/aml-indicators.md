---
name: aml-indicators
description: Platform behaviour governing AML ML-TF indicators, assignment rules and thresholds on REIS 5.3.0 — what the product does, independent of how this plugin builds it
part: aml-indicators
---

# ML-TF indicators — how they actually work

Domain knowledge for the part that decides **whether an alert is ever raised**. Everything here was
verified against a live 5.3.0 install or read out of the build; where a claim used to be wrong, it
says so, because those errors shipped.

> **Read `_index.yaml` first.** It is the authority on wiring: sheets, artifacts, headers,
> injector, audits, dependencies. This file explains *why*; the spine says *what*.

---

## An indicator is four objects, not one

```
threshold_entity          the named constant          #MaxTotalAmount_<Rule>
      │  per-segment override
threshold_entity_value    the bar, per segment
      │
rules type 5              ASSIGNMENT — MEASURES        #Sum_<Rule> = aggregate(...)
      │
rules type 3              TRANSACTION_MONITORING — COMPARES, and carries the score
```

The division of labour is the thing to understand before writing any DSL. The **assignment rule
measures** and returns a number. The **threshold is the bar** — a named constant, so it can be
retuned and varied per segment without anyone editing DSL. The **indicator compares the two** and
carries the alert's weight.

`rules.type` is **5 = ASSIGNMENT, 3 = TRANSACTION_MONITORING, 2 = CLIENT_CATEGORY**, verified live
by creating one of each in the UI and reading the rows back. The cached schema doc says
`0 = ASSIGNMENT, 5 = CLIENT_CATEGORY`; **both are wrong**, and type 0 rows are KYC business rules.
Take rule type integers from the install, never from a document.

Indicator weight lives in **`scoring_level_id`**. The `score` column stays 0 — setting it does
nothing and reads as if it did.

## Dependency order, and why it is load-bearing

```
segments → thresholds → threshold values → assignment rules → indicators
```

REIS does **not** error on an unresolved `#name`. Every one of these edges fails by evaluating to
nothing and letting the rule quietly never fire:

- a threshold value naming a segment that does not exist applies to **nobody** — `category` is a
  plain varchar with no foreign key
- an indicator referencing a `#name` that no threshold defines evaluates to null
- an assignment rule whose formula does not **assign to its own name** defines no variable at all

That last one is the expensive one, and it is not obvious: the variable's name is taken from the
text **before the first `=` in the code**, not from the rule's name. A rule called one thing and
assigning another is legal, and the mismatch is invisible.

## What the SFD gives you, and what it does not

The indicator sheet gives the business description: code, rule name, score, cumulative period,
frequency. The threshold sheet gives one value per (indicator, segment).

It does **not** give — and none of these may be invented silently:

- the threshold **parameter name** the DSL references. The threshold sheet's own code is a
  sheet-local identifier, not the REIS name.
- the **default value**. The sheet holds per-segment values only.
- the **DSL**, for either the assignment rule or the indicator.

And the sheet is **amount-shaped**: a count the indicator compares against — agencies, transactions,
days — may exist only as prose in the description column. Read the descriptions, not just the
threshold sheet.

## Live truth over baked knowledge

The scenario catalogue is a **starting point, not an answer**. Two defects were found in the very
first catalogue formula used on a delivery: a field that exists as a real column but holds nothing
for this client's integration, so the rule parsed and returned 0 forever; and a function absent from
the build entirely.

So for every formula, whatever its origin: map each field to the column the integration actually
fills, confirm the field exists, and **execute it**. A formula nobody has run does not go into a CSV.

On an empty transaction table every aggregation returns 0. That proves the formula **parses and
resolves**. It proves nothing about whether it measures the right thing — say so plainly rather than
letting a clean run read as a working indicator.

## Everything above fails silently

Nothing in this part raises an error when it is wrong. A bad field name parses. An unresolved
`#name` evaluates to null. A threshold on a misspelled segment applies to nobody. An assignment rule
that assigns nothing deploys, enables, and never runs. The install looks healthy in every case, and
the only symptom is an alert that never arrives — which is indistinguishable from a quiet week.

That is why this part is audited by execution rather than by reading.

<!-- BEGIN GENERATED — traps from schemas/platform-traps.yaml. Everything ABOVE is authored: edit it freely. -->
<!-- register-checksum: 2999bed994c8fc1c -->

## The traps, and how far to trust each one

| tier | count | means |
|---|---|---|
| `decompile-proven` | 4 | read out of the build's bytecode — the strongest claim in this file |
| `verified-here` | 4 | re-run against THIS install, with the date and what was measured |
| `observed-elsewhere` | 21 | measured on ANOTHER 5.3.0 install and NOT verified here — a thing to CHECK, never a thing to assert to a client |

A 5.3.0 build is not automatically the same install. Where a trap carries a `check`, run it before repeating the claim to a client.

### The 29 traps governing this part

#### AML-22 — `decompile-proven`

**Rule.** The threshold CSV importer SILENTLY DROPS '*' (default) rows — and a '*'-only file is a complete no-op returning HTTP 200. After ANY CSV import, INSERT/UPDATE the entity defaults via psql and verify every threshold_entity default column is non-null

**Why.** Decompiled ThresholdEntityService.importThresholds: the '*' branch populates an unsaved local entity object (and never sets the percentage slot at all). Live consequence: a batch of imports left every entity default NULL and the default-only files imported nothing. The engine reads psql-written defaults correctly, so the workaround is sound; an R&D raise is the real fix.

**Check.** post-import: SELECT name FROM {schema}.threshold_entity WHERE COALESCE(int_threshold, long_threshold, decimal_threshold, percentage_threshold) IS NULL returns 0 rows

#### AML-25 — `decompile-proven`

**Rule.** CUSTOMER-MONITORING has NO watermark and alert creation has NO dedup: re-running it on unchanged data RE-CREATES every still-true customer-base alert. Do NOT schedule it nightly until dedup is resolved. The only suppression channel is save_aggregated_entities = true, which additionally REQUIRES a non-NULL rules.window_aml_entity_type (the id-injection switch NPEs on NULL and the engine swallows rule exceptions, so the rule silently stops firing)

**Why.** Live: a customer-monitoring re-run on unchanged data added a full set of verbatim duplicate alerts (same rule × customer × period, all in NEW status), all attached to the SAME cases (the case helper reuses the ACTIVE case per customer × queue, so duplicates pile up inside the case). Decompiled: the customer reader has no monitored predicate (customers.monitored is written, never read back) and alert creation never consults existing alerts, their status or any period key — so marking an alert handled CANNOT suppress a re-alert. Contract- and transaction-monitoring re-runs are inert by contrast, and dynamic segmentation with re-evaluate is idempotent. CAUTION on the flag: the exclusion is scoped PER CUSTOMER, not per rule, so enabling it hides a flow from all OTHER indicators too.

**Check.** before scheduling a customer-base scan: run it twice on unchanged data and assert SELECT count(*) FROM {schema}.aml_transaction_alert is stable; if save_aggregated_entities is enabled, assert SELECT count(*) FROM {schema}.rules WHERE save_aggregated_entities AND window_aml_entity_type IS NULL returns 0

#### AML-40 — `decompile-proven`

**Rule.** `aml_transaction_alert.documentation` — the only per-alert text the analyst sees — is a FreeMarker render of `rules.description`, NOT a copy of it. The description IS the template: write `${VariableName!'n/d'}` in it and the alert shows live values. The renderer is gated by `reis.aml.dynamic-doc` (true by default in application.properties) and its variable map is `SPELEvaluationContext.getAssignedVars()`, which holds (a) every threshold resolved FOR THAT CUSTOMER'S SEGMENT, keyed by threshold-entity name, and (b) the results of assignment rules (AML-41). ALWAYS use the `!'default'` operator: an undefined name makes FreeMarker throw, and the catch leaves documentation EMPTY

**On this install.** 2026-08-31 — FIRES: 13 of 13 indicators have descriptions with no ${...} placeholder, so alert documentation carries a static label instead of the measured value.

**Why.** Decompile-proven (BaseRuleEngine, build 6.0.0): `if (dynamicDoc) renderDocumentation(rule, alert, ctx.getAssignedVars())`, and renderDocumentation does setTemplate(rule.getDescription()) + setVars(assignedVars) -> TemplateServiceImpl -> freemarker.template.Template.process. The threshold half needs NO extra config: CustomerThresholdBuilder.updateAssignmentContext does `getAssignedVars().put(thresholdName, thresholdValue)` — the very map that makes `#MaxTotalAmount_X` resolve in conditions — so `${MaxTotalAmount_X}` renders the segment-specific value with zero new artifacts. This inverts a natural assumption: SFDs that specify a parameterised alert message (« Montant cumulé ${Sum} supérieur à ${Max} ») are describing a mechanism the platform ACTUALLY HAS, and a delivery that reports it as unsupported is wrong (a prior delivery, corrected 2026-08-26 after 88 alerts shipped with one-line labels). Failure mode is quiet in both directions: no placeholders = a useless label that still looks like a description; a bad placeholder = TemplateException caught and logged by TemplateServiceImpl, documentation NULL, scan still COMPLETED. Note the description doubles as the configuration-screen label, so the consultant reads the template and the analyst reads the render — accept that or maintain two texts. Already-created alerts are NOT re-rendered: documentation is frozen at creation, so a fix only benefits later scans. LIVE-PROVEN (2026-08-26): one scan, 10 alerts, 0 NULL documentation / 0 unrendered '${' / 0 fallbacks to the default token, across four indicators. Cosmetic caveat measured at the same time: values render RAW (an amount came out as `30000000.00`, a rate as `175.00`) — for a readable figure wrap it as `${(Var?string(",##0"))!'n/d'}`, keeping the default OUTSIDE `?string`, which throws on an absent variable.

**Check.** SELECT count(*) FROM {schema}.rules WHERE type=3 AND is_expression_language AND description NOT LIKE '%${%' -- every segmented indicator should carry at least one placeholder; confirm the switch with grep -n 'reis.aml.dynamic-doc' webapps/kyc-web-restful/WEB-INF/classes/application.properties; then after a scan SELECT documentation FROM {schema}.aml_transaction_alert ORDER BY id DESC LIMIT 1 and assert it differs from rules.description AND contains no literal '${' (an unrendered token means the variable never bound)

#### AML-42 — `decompile-proven`

**Rule.** `rules.save_aggregated_entities` defaults to FALSE, so `aggregated_transactions` / `aggregated_contracts` stay EMPTY and no alert can ever be traced back to the entities that produced it. Enable it per rule when you need that trace — but do NOT promise it as a screen: the AML UI never reads those collections

**On this install.** 2026-08-31 — FIRES: save_aggregated_entities is false on all 13 indicators; aggregated_transactions is empty.

**Why.** Measured on one tenant of a prior delivery: 88 alerts, 0 rows in aggregated_transactions, save_aggregated_entities false on all 10 deployed rules. Decompile-proven that the flag is the gate — ELRuleEngine.executeRule reads it into a local, calls injectCurrentRuleMonitoredIds() before evaluation, and after a TRUE result calls buildSelectionEvaluation() to record the contributing ids; both branches are skipped when false. The entity model fully supports it (TransactionAlert maps aggregatedTransactions / aggregatedOperations / aggregatedContracts) and TransactionAlertService joins QAggregatedTransactionEntry — but only inside prepareQueryAlerts, i.e. as a SEARCH FILTER. A grep of the deployed Angular bundle for 'aggregated' returns ZERO consumer references, so enabling the flag buys DB-level auditability, a JRXML « détail d'alerte » report and richer alert search — not an on-screen list. Say that plainly in the recette book rather than letting the client infer a drill-down that does not exist.

**Check.** SELECT name, save_aggregated_entities FROM {schema}.rules WHERE type=3 AND is_expression_language -- must match the intent recorded per indicator; if any is true, assert SELECT count(*) FROM {schema}.aggregated_transactions > 0 after a scan that fired that rule

#### AML-13 — `verified-here`

**Rule.** Rule scoring resolves scoring_level BY NAME against the live {schema}.scoring_level — never a hardcoded id, and never the SFD's spelling: use the exact live string

**Verified here.** 2026-08-31 on this install — 5 scoring levels present and resolvable by name; every indicator's scoring_level_id resolves.

**Why.** scoring_level ids differ per tenant and per seed, so a hardcoded id points at the wrong severity silently. The seeded LABELS are also not guaranteed to match the SFD's typography (a prior delivery: the live row reads Elevé without the accent while the SFD writes Élevé — a name lookup on the SFD spelling returns nothing).

**Check.** payload generator emits scoringLevelId from a name lookup; grep staging for 'scoring_level_id:' returns nothing (crossrefs V8); each staged name matches SELECT name FROM {schema}.scoring_level exactly

#### AML-14 — `verified-here`

**Rule.** Rule activation needs ALL of: status DEPLOYED (a direct DEPLOYED create requires TECHNICAL_CONFIG_VALIDATOR — otherwise create PENDING then re-upsert), is_enabled true, validation_start_date ≤ today, and validation_end_date NON-NULL far-future (platform convention 2040-12-31 — see AML-23 for why null is fatal)

**Verified here.** 2026-08-31 on this install — 0 enabled AML rules sit outside their validity window.

**Why.** The rule form defaults both dates to today, so a rule silently expires the same day and stops firing with no warning.

**Check.** post-deploy: SELECT name FROM {schema}.rules WHERE is_expression_language AND is_enabled AND (validation_start_date > now() OR validation_end_date < now() OR validation_end_date IS NULL) returns 0 rows

#### AML-23 — `verified-here`

**Rule.** AML rules (is_expression_language = true) MUST carry a NON-NULL validation_end_date (far-future, platform convention 2040-12-31), and rules/upsert IGNORES both validity dates on create AND NULLS them on update — so the psql date-set step is mandatory after EVERY upsert, re-deploys included

**Verified here.** 2026-08-31 on this install — 0 DEPLOYED AML rules carry a NULL or past validation_end_date; all 24 end 2040-12-31.

**Why.** The scan engine's rule loader filters validationEndDate >= today and SQL NULL fails that predicate: a NULL end date makes the rule INVISIBLE to every sweep even with status DEPLOYED and is_enabled true. Live: a segmentation scan logged « no rule found ! » and refused to launch against a set of perfectly valid rules; decompiled RuleServiceUtils.getRulesByType confirms the QueryDSL predicate. Every seeded platform rule carries a 2040 end date. Amended after a re-deploy test: an update carrying an id did not merely ignore the dates, it nulled already-populated columns after a 200 response.

**Check.** pre-scan: SELECT name FROM {schema}.rules WHERE is_expression_language AND is_enabled AND status='DEPLOYED' AND (validation_end_date IS NULL OR validation_end_date < current_date) returns 0 rows; scan smoke: the log shows the job « launched with the following parameters », not « no rule found ! »

#### AML-41 — `verified-here`

**Rule.** An ASSIGNMENT rule (type 5) is how a computed aggregate becomes displayable and reusable. Its `code` MUST take the form `VariableName = <expression>` — the name is taken from the text BEFORE THE FIRST `=`, not from the rule's name — and the variable then resolves both as `#VariableName` in conditions and `${VariableName}` in the description template. Set `is_customer_independent = false` for anything per-customer, and make at least one indicator REFERENCE the variable, or the rule is never evaluated

**Verified here.** 2026-08-31 on this install — all 11 type-5 rules match '^<Name> *='; each LHS name is referenced as #Name by at least one type-3 rule.

**Why.** Decompile-proven: ELRuleEngine.processAssignmentRule does `code.substring(0, code.indexOf("=")).trim()` for the name, evaluates the remainder, and RulesExecutorService.updateAssignmentContext writes it to BOTH ruleContext.getMap() and getAssignedVars(). Three silent traps follow. (1) The name comes from the CODE, so a rule named one thing and assigning another is legal and the mismatch is invisible. (2) `indexOf("=")` takes the FIRST `=` — any `==`/`>=`/`<=` must sit after the assignment operator, else the split is nonsense (a leading comparison silently becomes the variable name). (3) SCOPE: BaseRuleEngine.createContext evaluates the customer-INDEPENDENT assignment rules once per scan into globalAssignationEval, then removes them from standardAssignmentRules; the remainder is evaluated per entity in processGraph under isAssignationEligible(), and eligibility comes from the dependency graph — so an assignment rule nothing depends on can sit DEPLOYED and enabled while never running, and `${Var}` quietly renders the default. To wire the edge without changing detection semantics, add an inert clause to the consuming indicator: `and ((#Var == null) or (#Var >= 0))`. This is also the correct answer to « the SFD wants named indicators » — the `indicators:` block of a staged scenario is a plugin concept with no platform counterpart; type-5 rules are the real thing. LIVE-PROVEN end to end (2026-08-26, one customer-base indicator): a type-5 rule with is_customer_independent=false plus the inert edge rendered a DIFFERENT measured aggregate per customer in the alert text (12M and 30M on two clients), so per-entity evaluation needs neither globalAssignationEval nor any scheduler change. Same run proved the threshold half resolves PER SEGMENT — one rule rendered 10M for one client and 25M for another.

**Check.** SELECT id, name, code FROM {schema}.rules WHERE type=5 AND is_expression_language -- assert every code matches '^[A-Za-z_][A-Za-z0-9_]* *=' and that the LHS name appears as '#'||name in at least one type-3 rule's code; assert is_customer_independent = false for per-customer aggregates; after a scan, assert the rendered documentation of a consuming alert shows a NUMBER and not the default token

#### AML-01 — `observed-elsewhere`

**Rule.** Amount scaling is applied EXACTLY ONCE, on the way into 30-thresholds.csv / 31-threshold-values.csv — never again at injection, never twice. The CSV contract has no units column, so the declared unit, the engine unit and the scale factor are recorded in _discovery.aml-indicators.json and restated in the dry-run summary

**Why.** SFDs state amounts in a human display unit while the engine compares raw feed units. Unscaled values under-detect by the scale factor, double-scaled values over-detect by it — silently, in both directions. Evidence from a prior delivery: SFD in thousands of the local currency, feed in the local currency, scale_to_engine 1000.

**Check.** _discovery.aml-indicators.json records declared_unit, engine_unit and scale_to_engine; for each AMOUNT threshold: csv_value / SFD_stated_value == scale_to_engine (and == 1 for RATIO/PERIOD/COUNT); after injection threshold_entity_value.long_value == the CSV value, proving the injector applied no second scaling. Was: grep 'units:' thresholds.yaml — an artifact of the originating pipeline that this one does not produce == units.amount.scale_to_engine (and == 1 for RATIO/PERIOD/COUNT)

#### AML-02 — `observed-elsewhere`

**Rule.** Every segmented threshold's per_segment map covers EVERY segments[].code — no missing cells

**Why.** A missing cell silently falls back to the entity's '*' default at runtime — wrong threshold, no error, no log.

**Check.** validate-aml-crossrefs.sh V2: keys ⊆ codes AND count(per_segment) == count(segments[].code)

#### AML-03 — `observed-elsewhere`

**Rule.** Every compared #var in any *_dsl carries a '!= null' guard before the comparison

**Why.** A null threshold reference NPEs the rule engine and kills the WHOLE scan, not just the rule.

**Check.** validate-dsl.sh null-guard check promoted to FAIL (not WARN) for AML DSL blocks (crossrefs V4)

#### AML-04 — `observed-elsewhere`

**Rule.** Per-segment threshold values are KEYED maps ('<segment code>': <value>) — never positional arrays in staging

**Why.** SFD threshold matrices are positional (one spreadsheet column per segment); a column reorder between SFD vintages scrambles segment↔value pairing with no error anywhere.

**Check.** grep -rn 'values: \[' modules/{mod}/generated/config/ returns nothing

#### AML-05 — `observed-elsewhere`

**Rule.** Every scenario catalogue_ref resolves to a file under .claude/knowledge/tm-reference/scenarios/**, OR catalogue_status ∈ {override, no_catalogue_match} with a written justification

**Why.** SFD authors copy catalogue codes across domains. Evidence from a prior delivery: one indicator cited an insurance-catalogue code that resolved to nothing — caught only because the ref was tested, not trusted.

**Check.** validate-aml-crossrefs.sh V5: file-exists test on catalogue_ref, else assert catalogue_status + non-empty justification

#### AML-06 — `observed-elsewhere`

**Rule.** SFD sheet names drift between template revisions, and a part that silently reads an absent or empty sheet GENERATES NOTHING while reporting success. In this pipeline sfd_read.py is the only parser and it resolves sheets per part: every part must report the sheets it read, the sheets it expected and did not find, and any sheet no part reads — never generate from a partial read

**Why.** Sheet names drift between SFD vintages (a prior delivery renamed both the segments sheet and the indicators sheet between two versions) — fixed-name extraction silently reads the wrong or stale sheet.

**Check.** python scripts/sfd_read.py <SFD> --sheets lists every sheet, its row count and the part that reads it; no sheet this part needs is missing or empty, and any unread sheet carrying data is raised with the consultant. Was: grep extraction.yaml — an artifact of the originating pipeline that this one does not produce

#### AML-08 — `observed-elsewhere`

**Rule.** Identifiers are case-sensitive exact-match: #names == threshold_entity.name verbatim; DSL attribute paths are camelCase accessors (customer.entityType, transaction.amountNationalCurrency); DB columns are snake_case

**Why.** A wrong-case #var or a non-existent attribute resolves to null SILENTLY — the rule never fires and nothing is logged. Syntax validation passes. Evidence from a prior delivery: customer.customerType parses and validates but is an enum rendering CUSTOMER, so it never equals PP/PM; customer.entityType is the real discriminator.

**Check.** validate-aml-crossrefs.sh V3 (case-sensitive cross-ref of every #var) + repl/evaluate every attribute accessor against a ground-truth entity before shipping

#### AML-09 — `observed-elsewhere`

**Rule.** Segmentation is exhaustive over the monitored base, OR declares coverage: partial with a default_segment

**Why.** A customer matching no segment gets no per-segment thresholds — only the '*' entity default applies, so detection silently changes for that population. Some clients ship an explicit Default segment precisely for this.

**Check.** validate-aml-crossrefs.sh V7 pre-deploy; post-deploy: count monitored customers absent from {schema}.customers_in_categories == 0, or the count is recorded as an accepted baseline

#### AML-10 — `observed-elsewhere`

**Rule.** Every RATIO / percentage threshold declares its convention via units.ratio_convention (percent vs ratio) and the rule DSL divides accordingly

**Why.** SFDs mix 200 (=200%), 1.5 (ratio) and 0.95 in the same column; the engine just compares numbers. A convention mismatch is a 100× detection error.

**Check.** validate-aml-crossrefs.sh V6: a RATIO value > 10 with no percent declaration = FAIL

#### AML-12 — `observed-elsewhere`

**Rule.** The segmentation rule NAME is the engine key: it IS the verbatim threshold_entity_value.category string (case-sensitive, NO FK) and the customers_categories name — never rename after deploy without migrating the threshold values

**On this install.** 2026-08-31 — FIRES (latent): one segment has 15 threshold values and no customers_categories row, so they apply to nobody. The type-2 rule exists; the category row only appears when a segmentation scan first matches a customer, and none is PM low-risk yet. Note the mechanism difference: an API deploy auto-creates the category row, SQL injection does not.

**Why.** Confirmed by controlled deploy experiment: at runtime the engine picks threshold_entity_value rows by string equality against the customer's category names. A rename silently orphans every per-segment value and the engine falls back to the '*' default.

**Check.** staged segments[].label == deployed rules(type 2).name == customers_categories.name; post-deploy: SELECT DISTINCT category FROM {schema}.threshold_entity_value WHERE category <> '*' AND category NOT IN (SELECT name FROM {schema}.customers_categories) returns 0 rows

#### AML-15 — `observed-elsewhere`

**Rule.** Customer-base indicators (aml_base_type: Customer) MUST carry a selection_rule_dsl (rules.selection_code); contract/transaction-base rules have no selection-rule editor and correctly leave it NULL

**On this install.** 2026-08-31 — FIRES: 9 of 9 customer-base indicators carry no selection_code.

**Why.** The selection rule is what tells the engine which entities of the customer's perimeter the indicator evaluates. Without it the customer-base rule has no defined evaluation set. NB it does NOT make the alert investigable — customer-base alerts still carry no transaction_id and no computed values (AML-34).

**Check.** validate-aml-crossrefs.sh V10: aml_base_type == Customer ⇒ selection_rule_dsl non-null; post-deploy: SELECT name, aml_entity_type, (selection_code IS NOT NULL) FROM {schema}.rules WHERE type=3 AND is_expression_language

#### AML-16 — `observed-elsewhere`

**Rule.** NOTHING validates EL at rest (parsed_rule stays NULL for AML rules; the API upsert stores any string): validate-dsl.sh + the platform validation API (POST /kyc-web-restful/expression_language/validate, expect issues: []) — plus mcp__reis-aml__validate_dsl_rule when that MCP is connected — are MANDATORY before ANY deploy, and the result is logged per rule

**Why.** The upsert stores code as-is; a typo surfaces at scan time at the earliest, and more often never (the rule just never fires). Syntax validation is also not enough on its own — it cannot catch wrong-VALUE bugs, so ground-truth repl/evaluate is part of the gate.

**Check.** _provenance.aml-indicators.json records a per-rule execute_rule PASS for every rule in 32-assignment-rules.csv / 33-indicators.csv, timestamped BEFORE injection and newer than the CSV it validates. (The originating pipeline kept this as ENGINE-VALIDATION.md in staging; here it is the provenance sidecar the lifecycle already writes at step 2.)

#### AML-18 — `observed-elsewhere`

**Rule.** Every threshold value is either PROPOSED by the agent or CLIENT_VALIDATED. The CSV contract has no such column, so the status is recorded per threshold in _discovery.aml-indicators.json and restated in the dry-run summary. PROPOSED values are NEVER presented as client-approved, and the status is echoed in the dry run, the verify output and the deployment record

**Why.** SFDs frequently ship with threshold cells left « à définir » (a prior delivery: every cell, in the signed vintage) — the deployed numbers are then Vneuron proposals. Losing that distinction turns a proposal into an apparent client commitment, and client validation is what gates recette client.

**Check.** _discovery.aml-indicators.json carries a PROPOSED | CLIENT_VALIDATED status for every row of 30-thresholds.csv and 31-threshold-values.csv, and the dry-run summary echoes it per row

#### AML-24 — `observed-elsewhere`

**Rule.** Scans run ONE BATCH JOB PER RULE BASE TYPE (TRANSACTION-MONITORING / CUSTOMER-MONITORING / CONTRACT-MONITORING / OPERATION if used) plus DYNAMIC-SEGMENTATION: schedule a job plan for EVERY aml_entity_type carried by deployed rules, or those rules never run at night

**Why.** Live: the scheduled transaction-monitoring job evaluated only the transaction-base rule; the customer- and contract-base indicators — the large majority of the indicator set — were nightly-invisible while looking perfectly deployed. Scheduling all of them is gated by AML-25/AML-26.

**Check.** SELECT DISTINCT aml_entity_type FROM {schema}.rules WHERE is_expression_language AND type=3 AND is_enabled — every value has a matching job_plan row and a public.scheduled_tasks entry

#### AML-26 — `observed-elsewhere`

**Rule.** Contract-base and transaction-base rules are ONE-SHOT PER ROW: the readers filter is_enabled AND (monitored = false OR NULL) and flip monitored = true after the step. Any indicator that must RE-EVALUATE an existing entity over time (account dormancy/reactivation, balance drift…) cannot be a contract-base rule without a documented mechanism to reset monitored

**Why.** Live: a fresh contract-monitoring run produced ZERO alerts although the test contracts still carried the very pattern that had fired hours earlier (ContractsMonitoringService.getQueryString + the post-step UPDATE). In production, contracts are imported once and scanned once — so a dormancy indicator is structurally DEAD after the contract's first scan, and a daily schedule does not help because the reader never returns the contract again.

**Check.** for every contract-base indicator, confirm with the integrator that the feed resets monitored (or schedule an explicit reset before the scan); smoke: re-run the contract scan on unchanged data and confirm the expected alerts DO reappear

#### AML-31 — `observed-elsewhere`

**Rule.** The EL function surface is BUILD-specific: probe EVERY function, operator form and argument shape against the target build before shipping a formula — including formulas copied from the scenario catalogue AND functions advertised by the engine's own API reference. Probe each name INDIVIDUALLY: absence is per-function, not per-family (REIS 5.3: minusWeeks is ABSENT while minusMonths EXISTS). Verified absent on 5.3: minusWeeks (use minusDays(#today, 7*n)), upper (the feed must deliver canonical case), getLovListVariable, isPep(), getAlertCount(). Verified illegal: the functional and(a,b)/or(a,b) forms inside where() — chained .and()/.or() only, both proven. Verified unusable-but-PARSING: isHighRiskCountry() inside where()

**Why.** The catalogue YAMLs are authored against a different engine build and are not gospel: a formula that reads perfectly can reference a function this build does not have. Neither are the docs — the MCP DSL guide teaches the illegal and(a,b) form, and the engine's OWN get_engine_api_reference advertises isPep() and getAlertCount(), which do not exist (consequence: a PEP-gated indicator has to route through a KYC form key or the risk cartography — an SFD-time CROSS-MODULE decision, not a DSL detail, so it must surface during specification and not during config). The validation API rejects an absent function, but only if you actually run it — and NOT every defect is rejected: isHighRiskCountry() inside where() PARSES and dies at query-build, and with an argument that resolves to a literal it collapses to a constant predicate that silently filters the whole population. So a clean syntax check is necessary, never sufficient: probe each construct's EXECUTION, and expect the rejection message to vary by position for the same defect.

**Check.** _provenance.aml-indicators.json shows an execute_rule PASS per rule for the FINAL formula text (post-inlining) exactly as it appears in the CSV `code` column; every function name introduced by an adaptation appears in at least one PASS

#### AML-32 — `observed-elsewhere`

**Rule.** getVariable('k') reads the customer's LATEST KYC form submission ({schema}.form_instance.form_data ->> 'k'), NOT the {schema}.variables table — an SFD indicator keying off a « customer variable » needs that key present in a deployed KYC form, and seeding the variables table achieves nothing

**Why.** Live semantics test: the accessor resolves against form submission data; the variables table (typed named constants) is not consulted at all on this path. Projects that plan an indicator around a date or flag « held on the customer » must therefore route it to the KYC form contract, not to an AML referential — a cross-module dependency that is invisible until the rule returns null forever.

**Check.** for every getVariable('k') in the staged DSL: k is a field key of a deployed KYC form (SELECT ... FROM {schema}.forms WHERE content LIKE '%"key":"k"%'), and repl/evaluate returns a non-null value on a ground-truth customer

#### AML-33 — `observed-elsewhere`

**Rule.** Aggregate window semantics must be decided and recorded per indicator, not inherited: (a) an aggregate over an empty period returns 0, not null — so a deviation branch degenerates to `sum >= 0` and over-alerts on new or quiet entities unless a data-sufficiency gate is added; (b) avg() over groupByTimeUnit divides by the ACTIVE buckets, not the nominal range — it under-alerts on irregular activity; (c) buckets are CALENDAR periods inside a ROLLING window, so edge buckets are partial periods averaged as full ones; (d) backTo(unit, n, 'CALENDAR') gives COMPLETED calendar periods (the « mois échu » reading) and cannot be combined with a same-unit groupByTimeUnit — a body-level isCalendar flag is a no-op; (e) from(minusDays(#today, k)) re-anchors the window END, which is how a baseline window is kept disjoint from the current period

**Why.** Measured live on a full indicator set. Each item silently biases detection instead of failing: the SFD wording (« moyenne des N dernières semaines », « mois échu ») maps to several different formulas whose results differ by more than any threshold tuning, and only (d) is visible in the alert text.

**Check.** every historical-deviation indicator records its window decision (rolling vs calendar, baseline anchoring, minimum-history gate) in _discovery.aml-indicators.json — it is a consultant decision, so it belongs in the discovery record — and _provenance.aml-indicators.json carries an execute_rule result for the final formula on a ground-truth entity

#### AML-34 — `observed-elsewhere`

**Rule.** Deployed alerts carry NO computed context BY DEFAULT: summary / detailed_view_data / historical_view_data / chart_view_config / contributions stay NULL, and only transaction-base alerts carry a transaction_id. ⚠ CORRECTED 2026-08-26 — the earlier conclusion that a parameterised alert message is IMPOSSIBLE was WRONG: `documentation` is a FreeMarker render of rules.description and CAN carry live values. See AML-40 for the mechanism and AML-41 for the measured-value half. Keep this trap for the DEFAULT state (which is what an un-instrumented delivery ships) and for the three dead view columns

**Why.** Live: the analyst opening a customer- or contract-base alert sees no amount, no window and no threshold — measured on one tenant of a prior delivery, 88 alerts, all five context columns NULL. The original diagnosis of WHY was wrong. The values are absent not because the platform cannot render them but because nobody put placeholders in the description; the renderer runs on every alert regardless (AML-40). The three view columns ARE consumed by the AML UI (detailedViewData/historicalViewData/chartViewConfig appear in the Angular bundle) but NO class in the deployed build ever writes them on the rule path — TransactionAlertService only copies entity→DTO — so they belong to the ML inference path. Do not design investigability around them; design it into the description.

**Check.** SELECT name FROM {schema}.rules WHERE type=3 AND is_expression_language AND (description IS NULL OR length(description) < 20) returns 0 rows; the recette book states, per indicator, what the analyst actually sees

#### AML-38 — `observed-elsewhere`

**Rule.** MCP execute_rule binds NO context variables — neither `#threshold` names (AML-08) nor `#today` — and the engine's date helpers do not error on a null argument: `minusDays(null, k)` silently RETURNS NOW. So a baseline window validated on MCP proves only that it PARSES; its dates there are meaningless. Never quote a window/history result from a channel that did not bind #today. SCOPE: measured on MCP execute_rule; the real SCAN path does appear to bind #today correctly (a prior delivery B7 evidence below), so this is a VALIDATION-CHANNEL trap, not an engine defect — but confirm it per build rather than assuming either way

**Why.** Compounding silence. An unbound `#today` makes `minusDays(#today, 30)` evaluate to NOW, so a 'previous 30 days' baseline window collapses onto the current instant and OVERLAPS the period it is supposed to be compared against — the deviation-vs-history shape (PTH family) degenerates to comparing a period with itself, with no error, no warning and a plausible-looking numeric result. The same silence already applies to `#name` (unknown names evaluate to null), so a rule can validate AND execute AND return a number that means nothing. This is why the authoritative gates are POST /kyc-web-restful/expression_language/validate for syntax and /repl/evaluate for semantics, with MCP execute_rule demoted to a parse gate only. EVIDENCE THE SCAN PATH IS SOUND (a prior delivery, B7.1 test 7): a PTH indicator fired for a customer whose only history was a 3.5M transaction at D-8, i.e. OUTSIDE the current week. Had #today been unbound at scan time, the baseline would have started at today, excluded that history and averaged the current period's own 35M instead — which makes the deviation test far harder and would NOT have produced the observed alert. Indirect but decisive: the engine anchors the window, the validation harness does not.

**Check.** before trusting any window arithmetic: evaluate `minusDays(#today, 30)` alone on the channel in use — if it returns the CURRENT timestamp instead of T-30, the channel does not bind #today and no window result from it is admissible evidence. Cross-check the same expression on /repl/evaluate. In the dsl-audit, every window claim cites the channel that produced it.

#### AML-39 — `observed-elsewhere`

**Rule.** Reference schema docs are secondary to the live DSL: resolve every attribute path against the engine before shipping, because an unresolvable path is NOT a parse error. Known doc defect (tm-reference/schemas/SCHEMA_TRANSACTION.yaml on 5.3): it lists `branch_id`, but the DSL accessor is `transaction.branch` — `transaction.branchId` fails at query-build with an internal 'field is null' error

**Why.** A wrong attribute name behaves like a wrong country filter: no parse error, so it clears the syntax gate, then the aggregate returns nothing (or everything) at run time and the indicator reads as 'deployed and quiet'. The schema YAML is a hand-maintained document and was found wrong where the scenario catalogue was right — so neither source outranks a probe. Cheapest reliable probe: drop the outer aggregate() and submit the bare query(...) chain — the engine ECHOES its parse tree (resolved attribute paths, mode=CALENDAR, fromDate, percentile/category scope), which is the only channel that shows whether a path actually resolved.

**Check.** per indicator, one bare-query() probe per distinct attribute path, with the echoed parse tree recorded in _provenance.aml-indicators.json; any path absent from the echo is unresolved and BLOCKS the rule at the review step

---

Every platform surprise this delivery pays for belongs in `schemas/platform-traps.yaml`, in the same shape, so the next delivery inherits the debugging instead of repeating it. Then re-run `scripts/build-skills.py` — the doctrine above is untouched by it.
