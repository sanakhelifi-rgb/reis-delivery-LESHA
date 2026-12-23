---
name: aml-queues
description: Platform behaviour governing AML alert queues, case types, task forms and access modes on REIS 5.3.0 — what the product does, independent of how this plugin builds it
part: aml-queues
---

# Queues and case handling — how they actually work

Domain knowledge for the part that decides **who sees an alert, and what they may do to it**.
Verified against a live 5.3.0 install; several entries below are behaviours the documentation does
not describe at all, and those are marked.

> **Read `_index.yaml` first.** It is the authority on wiring. This file explains *why*.

---

## A queue chain is a maker-checker control with no workflow

```
analyst queue  --next_queue-->  director queue  -->  archived on completion
```

There is no BPMN here, and none should ever be generated for AML alerts. Four settings carry the
entire control, and **each fails silently**:

| setting | when it is wrong |
|---|---|
| `next_queue` | the case never moves |
| `exclude_user` | one person can be maker *and* checker — the control does not exist |
| `exit_access_mode` | the case hops but keeps the **previous** mode, so the checker gets EDIT on the maker's form and VIEW on their own |
| roles | a queue with no role is invisible to **everyone**, administrators included |

`exit_access_mode` deserves singling out: **Confluence documents it nowhere** — not in the queue
properties table, not in the access-modes tab — yet the column exists, the seeded KYC analyst queue
uses it, and leaving it unset inverts the checker's permissions while the chain looks correct end to
end. Treat it as install-verified only, and tell the client it exists rather than let them discover it.

## Six tables, in dependency order

| # | table | what it is |
|---|---|---|
| 1 | `batch_queues` | the queue |
| 2 | `batch_queue_in_roles` | who may work it |
| 3 | `case_config` | a case type **version** |
| 4 | `forms` | task forms (`type = 8`) |
| 5 | `case_config_task` | the task list of **one** version |
| 6 | `case_access_mode` + `case_config_task_permission_level` | EDIT/VIEW per (mode, task) |

`exit_access_mode` is a foreign key into (6), so it can only be set after those rows exist — which
is why it is applied in a final stage rather than with the queue itself.

## A version is a version, and tasks belong to one

A `case_config` row **is** a version; only one may be deployed per case type. Task rows belong to a
**specific** version. So creating a new version and retiring the old leaves the new one with **no
tasks** unless they are carried forward — the product's "create a draft copy" duplicates the task
list, and writing a bare row does not. A case type with no tasks opens an empty case.

Permissions are per **(mode, task)**, not per mode. An access mode that already exists still needs
rows for a newly added task, and adding a task to a live case config is the *normal* way this
configuration grows. A task with no permission row is invisible to that role while every dry run
reports success.

Which mode a new case opens in is decided by the **start mode** on the case configuration version —
not by the queue. That is why a case created directly in a checker queue still opens in the maker's
mode.

## Names are not unique, and that one is destructive

A REIS install seeds one queue called `Default` **per case type**. Resolving a queue by name alone
returns whichever has the lowest id. Configuring one case type's `Default` has overwritten another's
— `case_type` and `type` rewritten, a working seeded queue destroyed, and every line of the diff
looking plausible. Always resolve a queue by **(name, case_type)**.

## Where a new case lands is not configurable

A DS case is generated automatically and routed to the seeded `Default` queue for its case type.
**There is no setting that redirects it** — no initial-queue column exists in any table. So either
that `Default` queue becomes the first step of the chain, or new cases never reach a custom queue.
It is a decision for the consultant, not a default to pick.

The generation itself is automatic but **not** on "the checker confirmed": two conditions must both
hold — the alert case is **finalized**, *and* at least one linked alert carries the requires-DS
status. Either alone raises nothing, and alerts sitting at that status in an unfinalized case look
exactly like a broken chain while being correct.

## Decision options do nothing by themselves

A decision list on a task form — confirm, reject, request more information — is **data**. Selecting
an option moves, reopens and reassigns nothing; the chain runs one way and there is no back-route.
Whenever a spec names an option implying an action, that is a question, not a feature.

## Everything above fails silently

Every failure in this part injects cleanly and reports success. The chain still runs with the
control switched off; the case still hops with the permissions inverted; the task is simply absent
for one role. There is no error anywhere — only a UI that behaves differently from the specification
nobody re-read.

<!-- BEGIN GENERATED — traps from schemas/platform-traps.yaml. Everything ABOVE is authored: edit it freely. -->
<!-- register-checksum: 2999bed994c8fc1c -->

## The traps, and how far to trust each one

| tier | count | means |
|---|---|---|
| `decompile-proven` | 2 | read out of the build's bytecode — the strongest claim in this file |
| `verified-here` | 3 | re-run against THIS install, with the date and what was measured |
| `observed-elsewhere` | 6 | measured on ANOTHER 5.3.0 install and NOT verified here — a thing to CHECK, never a thing to assert to a client |

A 5.3.0 build is not automatically the same install. Where a trap carries a `check`, run it before repeating the claim to a client.

### The 11 traps governing this part

#### AML-25 — `decompile-proven`

**Rule.** CUSTOMER-MONITORING has NO watermark and alert creation has NO dedup: re-running it on unchanged data RE-CREATES every still-true customer-base alert. Do NOT schedule it nightly until dedup is resolved. The only suppression channel is save_aggregated_entities = true, which additionally REQUIRES a non-NULL rules.window_aml_entity_type (the id-injection switch NPEs on NULL and the engine swallows rule exceptions, so the rule silently stops firing)

**Why.** Live: a customer-monitoring re-run on unchanged data added a full set of verbatim duplicate alerts (same rule × customer × period, all in NEW status), all attached to the SAME cases (the case helper reuses the ACTIVE case per customer × queue, so duplicates pile up inside the case). Decompiled: the customer reader has no monitored predicate (customers.monitored is written, never read back) and alert creation never consults existing alerts, their status or any period key — so marking an alert handled CANNOT suppress a re-alert. Contract- and transaction-monitoring re-runs are inert by contrast, and dynamic segmentation with re-evaluate is idempotent. CAUTION on the flag: the exclusion is scoped PER CUSTOMER, not per rule, so enabling it hides a flow from all OTHER indicators too.

**Check.** before scheduling a customer-base scan: run it twice on unchanged data and assert SELECT count(*) FROM {schema}.aml_transaction_alert is stable; if save_aggregated_entities is enabled, assert SELECT count(*) FROM {schema}.rules WHERE save_aggregated_entities AND window_aml_entity_type IS NULL returns 0

#### AML-30 — `decompile-proven`

**Rule.** A queue with exclude_user = true makes the platform stamp cases.excluded_user with the id of the user who finished the case, and EVERY case-list / access / claim path then filters that user out. This is four-eyes segregation of duties: the same person CANNOT process a case in two consecutive queues. Plan UAT, demos and the recette book with at least TWO real users per chain (one per queue role) — a single admin account cannot walk the process end to end

**Why.** Live: after a correct hand-off the case was invisible to the operator in the target queue under every filter, the access endpoint returned false and the claim was refused — while the DB showed the case correctly queued. An isolation matrix cleared queue, access mode, sub-status and assignment; a column diff isolated cases.excluded_user. Decompiled: the finish path sets excludedUser when the queue's excludeUser flag is true, and the case filter adds excludedUser IS NULL OR excludedUser.id <> currentUser. NOT a defect — the control is working. Ruled out on this path: access-mode start/default flags (never read by the list endpoint) and the allowed-for-user lists (manual-transfer targets, not visibility filters). Quirk: an EMPTY grid filter model defaults the queue filter to the literal Default, so {} is not « unfiltered ».

**Check.** before UAT/demo of any multi-queue chain: SELECT name, exclude_user FROM {schema}.batch_queues WHERE exclude_user IS TRUE — for each, confirm ≥2 distinct enabled users hold the roles of the consecutive queues (batch_queue_in_roles × users_in_roles). Diagnostic-only single-operator workaround: UPDATE {schema}.cases SET excluded_user = NULL WHERE id = '<case>'. Disabling the control (exclude_user=false) is a client/PV decision, never a config convenience

#### AML-21 — `verified-here`

**Rule.** Case task forms MUST be inserted with forms.type = 8 (FormsType.CASECONFIGURATION) — the case-config FORM_SUBMISSION picker calls forms/find/type/CASECONFIGURATION and lists ONLY type-8 forms. type = 1 (WORKFLOW) is for Activiti task forms (KYC onboarding). Full enum: 0 ONBOARDING, 1 WORKFLOW, 2 REPORTING, 3 RELATION, 4 PROSPECT, 5 DOC, 6 INITIALIZEWF, 7 CUSTOMERIMPORT, 8 CASECONFIGURATION. Binding is BY FORM CODE: case_config_task.parameters = {"formCode": "<forms.code>", "taskName": "<label>"}

**Verified here.** 2026-08-31 on this install — 0 FORM_SUBMISSION bindings point at a form that is not type 8 (6 type-8 forms, 4 bound).

**Why.** Live: a forms payload inserted with type=1 made the case-config form picker return an empty list, so the FORM_SUBMISSION binding was impossible; root-caused by decompiling FormsType. Corollary used deliberately: a reference-only form stays type 1 so it CANNOT be bound.

**Check.** pre-deploy: SELECT count(*) FROM {schema}.forms WHERE type=8 AND code IN (<case task form codes>) equals the number of form_code bindings in 45-case-tasks.csv (cross-checked against 44-forms.csv, which must carry type 8 for every case task form)

#### AML-29 — `verified-here`

**Rule.** A queue that must HAND OFF (next_queue and/or exit_access_mode set) MUST have exiting_alert_status != 1 (COMPLETED) — use 0 with a sub-status. Never leave the column NULL either

**Verified here.** 2026-08-31 on this install — 0 hand-off queues exit with status COMPLETED; both analyst queues exit 0/2.

**Why.** Decompile-proven (CaseServiceImpl.raiseCompleteEvent): next_queue and exit_access_mode are read ONLY in the else-branch of `if (caseStatus == COMPLETED)`. Copying the platform's Default queue values (status COMPLETED / sub-status COMPLETED) makes the FINISH button close the case in place, so the maker-checker hand-off, the access-mode flip and the checker's tasks are ALL unreachable dead config — and nothing errors. Live proof: with COMPLETED two cases closed in place; after setting status 0 / sub-status 1 the next case handed off correctly and the downstream form flipped VIEW→EDIT. NULL is worse: getExitingAlertStatus().getName() is dereferenced unguarded (NPE). Cleared as causes: finish_button_mode (only controls WHEN the button appears) and exit_rule (null-guarded additive post-step). exit_access_mode is additionally guarded to modes belonging to the SAME case config. AUDIT DUTY: KYC screening chains (EER / periodic / stock maker-checker) are routinely injected with the Default queue's COMPLETED + next_queue combination — audit them on every project. ⚠ SCOPE (verified 2026-08-17 by disassembly, a prior delivery's KYC module): this trap governs the CASE level (cases.queue_name) only. The KYC screening ALERT level has a SEPARATE finish path, SearchQueryEventService.completeSearchQuery, which reads next_queue with a null-check ONLY and has NO COMPLETED gate — so with exiting_alert_status=1 a screening ALERT still moves to the checker queue, but arrives already stamped COMPLETED/completed with the completion event (watchlist persistence, risk forcing, exit_rule) already fired at the maker step. Symptom therefore differs by level: the case closes in place, the alert hands off pre-closed. Both defeat four-eyes; do not report the KYC alert symptom as 'no hand-off'. ⚠ AMENDED 2026-08-18 (a prior delivery's KYC module retest, live): the alert-level stamp is NOT hardcoded — completeSearchQuery does setSearchQueryStatus(queue.getExitingAlertStatus()), i.e. it reads THESE SAME TWO COLUMNS. So fixing the maker queue to 0/2 fixes the alert level too: the alert then hands off as ACTIVE/FOR_VERIFICATION with finish_date NULL and NO completion side effect at the maker step (verified: watchlist_matches stayed 0, risk row untouched, is_sanctioned/is_pep not forced). One residue remains and is a platform limit, not config — see AML-36. Also do not assume the maker queue is even reachable — on the KYC batch path the entry queue comes from the job parameter keyed `queue` (BatchProcessor.initSearchProcessDTO); a plan that spells it `queueName` is silently dropped and every alert falls back to 'Default' (StringUtils.defaultIfBlank in ScreeningCaseService.mapToCase), leaving the whole chain orphaned regardless of this trap.

**Check.** SELECT id, name FROM {schema}.batch_queues WHERE next_queue IS NOT NULL AND (exiting_alert_status = 1 OR exiting_alert_status IS NULL) -- must return 0 rows, KYC queues included. THEN prove the chain is reachable at all: SELECT queue_name, count(*) FROM {schema}.cases WHERE case_type='KYC_SCREENING_ALERT' GROUP BY 1 (all rows in 'Default' = orphaned chain) AND SELECT name, value FROM {schema}.job_plan_parameters WHERE name IN ('queue','queueName') -- any 'queueName' row is a silently-dropped parameter

#### AML-35 — `verified-here`

**Rule.** Screening sweep job plans MUST carry the queue under the key `queue` — never `queueName` — and a plan's parameters can only be corrected by DELETING and RE-CREATING the plan through the API. Verify the fix in `public.scheduled_tasks.task_data`, not in `job_plan_parameters`

**Verified here.** 2026-08-31 on this install — check returns 0 on this install.

**Why.** Decompile- and live-proven (a prior delivery's KYC module, 6 weeks of silent failure). Three compounding platform behaviours: (1) NO VALIDATION — JobInstance builds parameters generically (JobParametersBuilder.addString) so any name is accepted at save AND at launch, while the reader consults one literal key only (BatchProcessor.initSearchProcessDTO: ldc "queue" -> OfflineSearchQuery.setQueueName); an unknown key is silently dropped and ScreeningCaseService.mapToCase falls back to the literal 'Default' via StringUtils.defaultIfBlank, so every alert lands in a real, populated queue and nothing looks wrong — the sweep still reports COMPLETED. (2) NO UPDATE PATH — POST /jobs/save-job-plan is INSERT-ONLY (dtoToJobPlan does `new JobPlan()`, no id, no lookup; JobCrudController exposes only findall + deletejob/{id}), so re-posting duplicates the plan AND its scheduler row (SchedulerClient.createIfNotExists, no cancel) and the sweep would run twice. (3) THE PARAMETERS ARE FROZEN IN A SERIALIZED BLOB — the scheduled launch never re-reads job_plan_parameters: DbSchedulerJobInstance.buildJobParameters copies the Map deserialized from public.scheduled_tasks.task_data, written once at save time by DbSchedulerService.getData(JobPlan). A psql rename of the parameter row therefore makes the config READ as fixed while every scheduled run keeps sending the old key — the worst outcome on delivered config; startup does not heal it (reScheduleAllPlans skips any plan whose jobExistsInScheduler is true). Note the platform's own Angular sweep dialog emits the CORRECT key (`new Param("queue", selectedQueueId)`) and no server class uses queueName as a job-parameter key — this trap bites SCRIPTED plan creation. Aggravating: POST /jobs/startjob/{jobName} swallows NoSuchJobException and returns HTTP 200, so a wrong job key also looks like success. Also dead: `threshold` and `fuzziness` are read by no job — effective fuzziness is batch.settings.fuzziness in application.properties.

**Check.** SELECT count(*) FROM {schema}.job_plan_parameters WHERE name = 'queueName' -- must be 0; then for each screening plan SELECT id, job_name FROM {schema}.job_plan WHERE job_name IN ('Profiling','Daily-Profiling','Import-Profiling') and confirm a `queue` param exists; then the AUTHORITATIVE check -- SELECT task_instance, strpos(encode(task_data,'hex'),'7400057175657565')>0 AS has_queue, strpos(encode(task_data,'hex'),'71756575654e616d65')>0 AS has_dead_key FROM public.scheduled_tasks WHERE task_name='reis-jobs' (has_queue must be true and has_dead_key false on every row, and there must be NO orphan row for a deleted plan id). Repair sequence: POST /kyc-web-restful/job/deletejob/{id} then POST /jobs/save-job-plan with key `queue` -- deletejob is NOT @Transactional and flattens every failure to a bare 404, so always verify in SQL. Accept that plan ids change.

#### AML-19 — `observed-elsewhere`

**Rule.** 5.3 AML alert handling is CASE-based (CMMN): generate case configurations (case_config / case_config_task / access modes) + queue chains for the alert case type and the DS case type — NEVER a BPMN workflow for AML alerts (KYC onboarding BPMN is unaffected). One DEPLOYED config per case type; deploy via « Configurations des cas » (Brouillon → En attente → Déployée, TECHNICAL_CONFIG_VALIDATOR). Superseding keeps the old row DEPLOYED and flips its is_enabled

**Why.** Release Notes 5.3 §2.1 (CMMN generalization) + the case chapters of the user guide, confirmed live: the installer seeds DEPLOYED case_configs and the legacy case_workflow bridge table is empty. SFDs are still written in workflow vocabulary (a prior delivery: a 12-step alert-treatment diagram) — that text must be MAPPED to case tasks + queues and the mapping flagged for client confirmation, not implemented literally.

**Check.** no *.bpmn20.xml generated for the alert chain; 42-case-configs.csv and 43-access-modes.csv generated instead; post-deploy: exactly one is_enabled DEPLOYED case_config per configured case_type

#### AML-20 — `observed-elsewhere`

**Rule.** Do not assume alert/DS side-effects exist out of the box — there is no documented « DS confirmed → force customer risk » hook. Such SFD requirements go to CONFIG-OPEN-ITEMS with an owner; no generated artifact may claim to implement them

**Why.** The DS chapter documents Confirmer/Rejeter + comment only, and the non-event was proven live on two complete case paths (agent-only closure and full maker-checker chain): the customer risk level did not change. Known extension point, PARTIALLY answered: post-case-closure / POST_CASE_CREATION rule hooks DO execute and expose an action API (e.g. a move-to-queue action) — a candidate mechanism, but it must be proven per project before anything is promised.

**Check.** CONFIG-OPEN-ITEMS carries the side-effect item with an owner; staged artifacts describe it as status: OPEN_ITEM only

#### AML-28 — `observed-elsewhere`

**Rule.** Child cases created by the platform (the DS case spawned from an alert case) are routed to the hardcoded platform Default queue — no configuration feeds their queue. Never promise SFD routing for DS/child cases from case-config alone: either accept Default + a procedure, or prove the post-case-creation rule hook (move-to-queue action) on the target build

**On this install.** 2026-08-31 — EXPECTED HERE: 2 DS cases sit in the Default queue because this delivery deliberately configured the seeded Default DS queue AS the analyst step. The trap reads a Default queue as unimplemented routing; here it is the implemented routing.

**Why.** Live: correctly configured DS queues were never used — the DS case was created with the literal queue name Default (caseDto.setQueueName("Default") in the creation path), and the DS case is generated on alert-case CLOSURE, not on the « Require DS » button as SFDs usually assume. The only candidate mechanism found is the POST_CASE_CREATION rule hook, which does execute and exposes a move-to-queue action (see AML-20).

**Check.** post-deploy smoke: create one child/DS case and read SELECT case_type, queue_name FROM {schema}.cases WHERE case_type = '<child case type>' — if it reads Default, the SFD routing is NOT implemented and belongs in CONFIG-OPEN-ITEMS

#### AML-36 — `observed-elsewhere`

**Rule.** On a KYC screening chain there are TWO independent finish endpoints, and the CASE-level one closes the attached alert even on a hand-off queue. Recette scripts and operator instructions must state which one the maker triggers; never claim the checker receives a fully open alert

**Why.** Live (a prior delivery's KYC module, that delivery's escalation log constat 10). POST /search/raiseFinishEvent/{searchQueryId} (SearchQueryEventService.completeSearchQuery) moves the ALERT only — the case does not budge — and correctly honours the queue's exiting_alert_status/sub (AML-29 amendment). POST /cases/raiseFinishEvent/{caseId} (CaseServiceImpl.raiseCompleteEvent) moves the CASE and applies next_queue, but ALSO stamps the attached alert COMPLETED + finish_date (getSearchQuery() != null branch) one second before writing the type-1 case_action row, with no regard for next_queue being set. Net effect: the checker gets an OPEN case (case_status 0, finish_date NULL) whose UNDERLYING ALERT IS ALREADY CLOSED — four-eyes survives mechanically but is defeated semantically. No configuration knob removes the case-finish from the maker. Escalated to R&D; deliver with a written PV reservation. (Also: a flat body on /search/raiseFinishEvent/ returns 400 'Failed to read request' — the id is a PATH variable, body {} is enough.)

**Check.** walk one case per chain and record BOTH levels: after the maker's alert finish assert search_query status/sub = 0/2 and finish_date IS NULL; after the maker's case finish assert cases.queue_name = next_queue, case_status = 0, finish_date IS NULL, a case_action row with action_type = 1, AND re-read the alert -- if search_query_status = 1 the residue is present and must appear in the recette reservations

#### AML-37 — `observed-elsewhere`

**Rule.** A tenant created from the UI with « predefined configuration » is a SHALLOW clone — never assume it is usable. Verified gaps vs the parent schema: forms arrive with `content` populated but `jsonbcontent` NULL (FORMS-01 violation); `risk_value` is EMPTY while `risk_level`/`risk_entity` are copied (risk scoring cannot compute); LOV tags/values are NOT copied (url-select dropdowns render empty); workflows are partially carried and partially deployed. ALWAYS run /extract-config against the new schema and diff it against the parent before using the tenant.

**Why.** Live 2026-08-18 (tenant `test`, parent `public`, REIS 5.3.0): identical name sets for forms/risk_entity/report/relation types/queues/case configs — which makes row COUNTS look reassuring — while 12/12 forms had a NULL jsonbcontent, 0 of 483 risk values arrived, and 1 of 12 LOV tags. A count-based check would have passed it.

**Check.** per new tenant: SELECT count(*) FROM {schema}.forms WHERE content IS NULL OR jsonbcontent IS NULL -- expect 0; SELECT count(*) FROM {schema}.risk_value -- expect parity with the parent; compare lov_tags name sets; compare workflows_def + act_re_procdef counts

#### AML-45 — `observed-elsewhere`

**Rule.** A case report reached through « Paramètres de screening > Modèles de rapports » is an XSLT over the case DTO — NOT a literal FO with placeholders. `CasePDFProvider` prefers the `search_report_configuration` row flagged `is_default` for that `report_type` and falls back to `WEB-INF/classes/templates/case-{type}.fo` only when none exists, so the DB row wins and no server file needs touching. There is NO `<vneuron_KEY>` substitution on this path: values must be bound in XPath. Form fields arrive keyed `<taskName with spaces as underscores>__<fieldKey>` — so RENAMING the form task silently breaks every binding in the template

**Verified here.** 2026-08-31 NOT VERIFIED — no XSLT case-report template exists yet — vacuous.

**Why.** Two mechanisms coexist and are easy to confuse, with opposite contracts. (1) `{schema}.templates` + `<vneuron_KEY>` + POST /templates/generate/{id}: per-tenant, form-driven, substitution-based. (2) `search_report_configuration` (report_type e.g. DS_CASE_REPORT) + XSLT over the DTO: drives the download button on the case itself. Uploading a literal-FO template into (2) yields the right layout with EVERY FIELD EMPTY — it renders, so it looks like a layout problem rather than a wiring one. Conversely uploading an XSLT into (1) cannot work at all. Node shape in the DTO XML: <formSubmission><key/><type/>{stringValue|booleanValue|intValue}<children/></formSubmission>, where objects and array items become nested <children>; array items carry NO key (address them positionally). The key prefix is the case_config_task `taskName`, not the form name or code — measured on a prior delivery: taskName « Déclaration de soupçon » produced keys `Déclaration_de_soupçon__libelleDeLorganisme`. Also note `is_default` is a per-report_type flag with no uniqueness constraint, so stacking uploads leaves several enabled rows and only the flagged one is used.

**Check.** SELECT id, name, report_type, is_default FROM {schema}.search_report_configuration ORDER BY report_type, id -- exactly one is_default per report_type in use; then confirm the shape matches the slot: an is_default row whose content starts with '<xsl:stylesheet' for a case report, or a {schema}.templates row whose content starts with '<fo:root' for a form-driven document. Cross-check the key prefix against the live taskName: SELECT parameters ->> 'taskName' FROM {schema}.case_config_task WHERE parameters ? 'formCode'

---

Every platform surprise this delivery pays for belongs in `schemas/platform-traps.yaml`, in the same shape, so the next delivery inherits the debugging instead of repeating it. Then re-run `scripts/build-skills.py` — the doctrine above is untouched by it.
