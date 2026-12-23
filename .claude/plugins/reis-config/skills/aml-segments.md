---
name: aml-segments
description: Platform behaviour governing AML customer segments on REIS 5.3.0 — what the product does, independent of how this plugin builds it
part: aml-segments
---

# Customer segments — how they actually work

Domain knowledge for the part every threshold hangs off. Verified against a live 5.3.0 install.

> **Read `_index.yaml` first.** It is the authority on wiring. This file explains *why*.

---

## A segment IS a rule

There is no standalone segment entity, and nothing to "add a category". A segment is a row in
`rules` with **`type = 2`** (CLIENT_CATEGORY) whose **name is the segment** and whose `code` is the
boolean expression deciding membership.

That name is the engine key. It is, verbatim and case-sensitively, the
`threshold_entity_value.category` string **and** the `customers_categories` name — with **no foreign
key** between them and no validation anywhere. Choose it once, short and stable: renaming after
deploy silently detaches every threshold value pointing at it, and nothing in the database complains.

## Injecting a segment assigns nobody

Membership rows appear only when a **dynamic segmentation scan** runs. So a freshly injected
segment is correct, deployed, enabled — and empty. That is not a fault, and it is worth saying out
loud before anyone reads an empty distribution as a broken configuration.

One consequence is easy to miss: a segment nobody matches yet has no `customers_categories` row, so
its per-segment thresholds resolve against nothing and apply to nobody. Latent rather than broken —
the row appears the first time a customer matches — but a threshold sheet covering six segments on an
install showing five categories is a state worth reporting rather than passing over.

## The risk level is a function, not a field

`customer.riskLevel` **does not exist** on the customer entity. The KYC risk level comes from
`getRiskLevel()`, which returns the level's **code** — and that code set is the client's own KYC risk
referential, read from the deployed KYC configuration, never assumed.

`customer.riskValue` does exist, and is the more dangerous of the two: it reads a column that may be
NULL for the entire base, in which case it evaluates to 0 for everyone. A formula built on it then
returns a clean, confident, uniformly wrong answer — it cannot tell "unrated" from "low risk".

If segments key off KYC risk at all, **the KYC risk configuration must be deployed and customers
recalculated first**, or segmentation silently under-covers.

## Formulas fail by returning false

SpEL short-circuits, so a wrong field name or an absent attribute does not raise — it yields a clean
`false`, and the segment matches nobody. Reading a formula cannot distinguish that from a correct
formula on a base that genuinely has no matches.

The only way to tell them apart is to **execute each formula against a customer that should match
and one that should not**. On an empty or unrated base, report the coverage as UNVERIFIED rather
than passing.

## Everything above fails silently

A misnamed segment injects. A detached threshold injects. A formula reading a non-existent field
injects and evaluates false forever. None of it errors, and all of it looks like a quiet base.

<!-- BEGIN GENERATED — traps from schemas/platform-traps.yaml. Everything ABOVE is authored: edit it freely. -->
<!-- register-checksum: 2999bed994c8fc1c -->

## The traps, and how far to trust each one

| tier | count | means |
|---|---|---|
| `decompile-proven` | 2 | read out of the build's bytecode — the strongest claim in this file |
| `verified-here` | 2 | re-run against THIS install, with the date and what was measured |
| `observed-elsewhere` | 6 | measured on ANOTHER 5.3.0 install and NOT verified here — a thing to CHECK, never a thing to assert to a client |

A 5.3.0 build is not automatically the same install. Where a trap carries a `check`, run it before repeating the claim to a client.

### The 10 traps governing this part

#### AML-25 — `decompile-proven`

**Rule.** CUSTOMER-MONITORING has NO watermark and alert creation has NO dedup: re-running it on unchanged data RE-CREATES every still-true customer-base alert. Do NOT schedule it nightly until dedup is resolved. The only suppression channel is save_aggregated_entities = true, which additionally REQUIRES a non-NULL rules.window_aml_entity_type (the id-injection switch NPEs on NULL and the engine swallows rule exceptions, so the rule silently stops firing)

**Why.** Live: a customer-monitoring re-run on unchanged data added a full set of verbatim duplicate alerts (same rule × customer × period, all in NEW status), all attached to the SAME cases (the case helper reuses the ACTIVE case per customer × queue, so duplicates pile up inside the case). Decompiled: the customer reader has no monitored predicate (customers.monitored is written, never read back) and alert creation never consults existing alerts, their status or any period key — so marking an alert handled CANNOT suppress a re-alert. Contract- and transaction-monitoring re-runs are inert by contrast, and dynamic segmentation with re-evaluate is idempotent. CAUTION on the flag: the exclusion is scoped PER CUSTOMER, not per rule, so enabling it hides a flow from all OTHER indicators too.

**Check.** before scheduling a customer-base scan: run it twice on unchanged data and assert SELECT count(*) FROM {schema}.aml_transaction_alert is stable; if save_aggregated_entities is enabled, assert SELECT count(*) FROM {schema}.rules WHERE save_aggregated_entities AND window_aml_entity_type IS NULL returns 0

#### AML-40 — `decompile-proven`

**Rule.** `aml_transaction_alert.documentation` — the only per-alert text the analyst sees — is a FreeMarker render of `rules.description`, NOT a copy of it. The description IS the template: write `${VariableName!'n/d'}` in it and the alert shows live values. The renderer is gated by `reis.aml.dynamic-doc` (true by default in application.properties) and its variable map is `SPELEvaluationContext.getAssignedVars()`, which holds (a) every threshold resolved FOR THAT CUSTOMER'S SEGMENT, keyed by threshold-entity name, and (b) the results of assignment rules (AML-41). ALWAYS use the `!'default'` operator: an undefined name makes FreeMarker throw, and the catch leaves documentation EMPTY

**On this install.** 2026-08-31 — FIRES: 13 of 13 indicators have descriptions with no ${...} placeholder, so alert documentation carries a static label instead of the measured value.

**Why.** Decompile-proven (BaseRuleEngine, build 6.0.0): `if (dynamicDoc) renderDocumentation(rule, alert, ctx.getAssignedVars())`, and renderDocumentation does setTemplate(rule.getDescription()) + setVars(assignedVars) -> TemplateServiceImpl -> freemarker.template.Template.process. The threshold half needs NO extra config: CustomerThresholdBuilder.updateAssignmentContext does `getAssignedVars().put(thresholdName, thresholdValue)` — the very map that makes `#MaxTotalAmount_X` resolve in conditions — so `${MaxTotalAmount_X}` renders the segment-specific value with zero new artifacts. This inverts a natural assumption: SFDs that specify a parameterised alert message (« Montant cumulé ${Sum} supérieur à ${Max} ») are describing a mechanism the platform ACTUALLY HAS, and a delivery that reports it as unsupported is wrong (a prior delivery, corrected 2026-08-26 after 88 alerts shipped with one-line labels). Failure mode is quiet in both directions: no placeholders = a useless label that still looks like a description; a bad placeholder = TemplateException caught and logged by TemplateServiceImpl, documentation NULL, scan still COMPLETED. Note the description doubles as the configuration-screen label, so the consultant reads the template and the analyst reads the render — accept that or maintain two texts. Already-created alerts are NOT re-rendered: documentation is frozen at creation, so a fix only benefits later scans. LIVE-PROVEN (2026-08-26): one scan, 10 alerts, 0 NULL documentation / 0 unrendered '${' / 0 fallbacks to the default token, across four indicators. Cosmetic caveat measured at the same time: values render RAW (an amount came out as `30000000.00`, a rate as `175.00`) — for a readable figure wrap it as `${(Var?string(",##0"))!'n/d'}`, keeping the default OUTSIDE `?string`, which throws on an absent variable.

**Check.** SELECT count(*) FROM {schema}.rules WHERE type=3 AND is_expression_language AND description NOT LIKE '%${%' -- every segmented indicator should carry at least one placeholder; confirm the switch with grep -n 'reis.aml.dynamic-doc' webapps/kyc-web-restful/WEB-INF/classes/application.properties; then after a scan SELECT documentation FROM {schema}.aml_transaction_alert ORDER BY id DESC LIMIT 1 and assert it differs from rules.description AND contains no literal '${' (an unrendered token means the variable never bound)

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

#### AML-02 — `observed-elsewhere`

**Rule.** Every segmented threshold's per_segment map covers EVERY segments[].code — no missing cells

**Why.** A missing cell silently falls back to the entity's '*' default at runtime — wrong threshold, no error, no log.

**Check.** validate-aml-crossrefs.sh V2: keys ⊆ codes AND count(per_segment) == count(segments[].code)

#### AML-04 — `observed-elsewhere`

**Rule.** Per-segment threshold values are KEYED maps ('<segment code>': <value>) — never positional arrays in staging

**Why.** SFD threshold matrices are positional (one spreadsheet column per segment); a column reorder between SFD vintages scrambles segment↔value pairing with no error anywhere.

**Check.** grep -rn 'values: \[' modules/{mod}/generated/config/ returns nothing

#### AML-07 — `observed-elsewhere`

**Rule.** AML rules deploy via authenticated REST POST /rules/upsert (or the rules UI); raw SQL INSERT into rules is break-glass ONLY and must add the compensating steps; « Import des configurations » is front-end settings, NEVER business config

**Why.** Controlled experiment: SQL insert does execute (EL is not pre-compiled) but SKIPS the rules_aud audit rows and the auto customers_categories row that a type-2 save creates; the import screen accepts only linkconfig/featureconfig/environment.json.

**Check.** deployment report lists a per-rule API response; post-deploy: SELECT r.name FROM {schema}.rules r WHERE r.type=2 AND r.is_enabled AND NOT EXISTS (SELECT 1 FROM {schema}.customers_categories c WHERE c.name=r.name) returns 0 rows

#### AML-09 — `observed-elsewhere`

**Rule.** Segmentation is exhaustive over the monitored base, OR declares coverage: partial with a default_segment

**Why.** A customer matching no segment gets no per-segment thresholds — only the '*' entity default applies, so detection silently changes for that population. Some clients ship an explicit Default segment precisely for this.

**Check.** validate-aml-crossrefs.sh V7 pre-deploy; post-deploy: count monitored customers absent from {schema}.customers_in_categories == 0, or the count is recorded as an accepted baseline

#### AML-12 — `observed-elsewhere`

**Rule.** The segmentation rule NAME is the engine key: it IS the verbatim threshold_entity_value.category string (case-sensitive, NO FK) and the customers_categories name — never rename after deploy without migrating the threshold values

**On this install.** 2026-08-31 — FIRES (latent): one segment has 15 threshold values and no customers_categories row, so they apply to nobody. The type-2 rule exists; the category row only appears when a segmentation scan first matches a customer, and none is PM low-risk yet. Note the mechanism difference: an API deploy auto-creates the category row, SQL injection does not.

**Why.** Confirmed by controlled deploy experiment: at runtime the engine picks threshold_entity_value rows by string equality against the customer's category names. A rename silently orphans every per-segment value and the engine falls back to the '*' default.

**Check.** staged segments[].label == deployed rules(type 2).name == customers_categories.name; post-deploy: SELECT DISTINCT category FROM {schema}.threshold_entity_value WHERE category <> '*' AND category NOT IN (SELECT name FROM {schema}.customers_categories) returns 0 rows

#### AML-24 — `observed-elsewhere`

**Rule.** Scans run ONE BATCH JOB PER RULE BASE TYPE (TRANSACTION-MONITORING / CUSTOMER-MONITORING / CONTRACT-MONITORING / OPERATION if used) plus DYNAMIC-SEGMENTATION: schedule a job plan for EVERY aml_entity_type carried by deployed rules, or those rules never run at night

**Why.** Live: the scheduled transaction-monitoring job evaluated only the transaction-base rule; the customer- and contract-base indicators — the large majority of the indicator set — were nightly-invisible while looking perfectly deployed. Scheduling all of them is gated by AML-25/AML-26.

**Check.** SELECT DISTINCT aml_entity_type FROM {schema}.rules WHERE is_expression_language AND type=3 AND is_enabled — every value has a matching job_plan row and a public.scheduled_tasks entry

---

Every platform surprise this delivery pays for belongs in `schemas/platform-traps.yaml`, in the same shape, so the next delivery inherits the debugging instead of repeating it. Then re-run `scripts/build-skills.py` — the doctrine above is untouched by it.
