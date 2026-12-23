---
name: aml-roles
description: Platform behaviour governing AML roles and permissions on REIS 5.3.0 — what the product does, independent of how this plugin builds it
part: aml-roles
---

# AML roles — how they actually work

Domain knowledge for the part everything else in AML depends on for visibility. Verified against a
live 5.3.0 install.

> **Read `_index.yaml` first.** It is the authority on wiring. This file explains *why*.

---

## A custom role is a bag of default roles

REIS ships a large set of **Default** roles — the `RCS_*`, `SUBMENU_*`, `TECHNICAL_*` families —
each granting one capability. A client-facing role like an analyst or a director persona is a
**composite**: a custom row in `roles` plus `composite_roles` links naming the defaults it
aggregates. Never recreate a Default role; reference it by name.

Composites resolve **by name**. A child that does not exist is not an error — the grant is simply
absent, and the user quietly cannot do the thing.

## Visibility is a chain, and every link is silent

```
capability  ->  Default role  ->  composite role  ->  user
                                        │
                                        └-> granted on a queue / report / section
```

Every step fails by absence:

- a **queue with no role** is invisible to every user, administrators included
- a **role nobody holds** makes everything granted to it invisible in practice — which reads as a
  queue or reporting bug and is a user-administration gap
- a **report with no role grant** is injected and unreachable

None of these raise anything. The object exists, the configuration looks complete, and the screen is
empty.

## AML roles aggregate AML defaults

An AML section grants AML defaults. Putting a KYC persona inside an AML role is a **silent
over-grant**: it deploys, it works, and the holder can see more than the client agreed. The two
module vocabularies look similar enough that this is easy to do by pattern-matching.

## Deploying is itself a permission

`TECHNICAL_CONFIG_VALIDATOR` is what allows a configuration to be moved to DEPLOYED. If nobody on
the install holds it, nothing this plugin builds can ever be validated through the UI, no matter how
correct it is. Check that somebody holds it *before* building, not at handover.

## The four-eyes question is a role question

A maker-checker chain needs **two people with different roles**, not two queues. A single account
holding both roles can configure the chain, inject it, and never once exercise it — the exclusion
control makes the case invisible to the very person testing. If the checker role has no holder, the
chain cannot be walked end to end and no amount of queue configuration changes that.

## Everything above fails silently

There is no error for a missing grant, an empty role or an absent validator. The configuration is
present and correct; the user simply sees nothing, and reports it as something else.

<!-- BEGIN GENERATED — traps from schemas/platform-traps.yaml. Everything ABOVE is authored: edit it freely. -->
<!-- register-checksum: 2999bed994c8fc1c -->

## The traps, and how far to trust each one

| tier | count | means |
|---|---|---|
| `decompile-proven` | 1 | read out of the build's bytecode — the strongest claim in this file |
| `verified-here` | 1 | re-run against THIS install, with the date and what was measured |
| `observed-elsewhere` | 1 | measured on ANOTHER 5.3.0 install and NOT verified here — a thing to CHECK, never a thing to assert to a client |

A 5.3.0 build is not automatically the same install. Where a trap carries a `check`, run it before repeating the claim to a client.

### The 3 traps governing this part

#### AML-30 — `decompile-proven`

**Rule.** A queue with exclude_user = true makes the platform stamp cases.excluded_user with the id of the user who finished the case, and EVERY case-list / access / claim path then filters that user out. This is four-eyes segregation of duties: the same person CANNOT process a case in two consecutive queues. Plan UAT, demos and the recette book with at least TWO real users per chain (one per queue role) — a single admin account cannot walk the process end to end

**Why.** Live: after a correct hand-off the case was invisible to the operator in the target queue under every filter, the access endpoint returned false and the claim was refused — while the DB showed the case correctly queued. An isolation matrix cleared queue, access mode, sub-status and assignment; a column diff isolated cases.excluded_user. Decompiled: the finish path sets excludedUser when the queue's excludeUser flag is true, and the case filter adds excludedUser IS NULL OR excludedUser.id <> currentUser. NOT a defect — the control is working. Ruled out on this path: access-mode start/default flags (never read by the list endpoint) and the allowed-for-user lists (manual-transfer targets, not visibility filters). Quirk: an EMPTY grid filter model defaults the queue filter to the literal Default, so {} is not « unfiltered ».

**Check.** before UAT/demo of any multi-queue chain: SELECT name, exclude_user FROM {schema}.batch_queues WHERE exclude_user IS TRUE — for each, confirm ≥2 distinct enabled users hold the roles of the consecutive queues (batch_queue_in_roles × users_in_roles). Diagnostic-only single-operator workaround: UPDATE {schema}.cases SET excluded_user = NULL WHERE id = '<case>'. Disabling the control (exclude_user=false) is a client/PV decision, never a config convenience

#### AML-14 — `verified-here`

**Rule.** Rule activation needs ALL of: status DEPLOYED (a direct DEPLOYED create requires TECHNICAL_CONFIG_VALIDATOR — otherwise create PENDING then re-upsert), is_enabled true, validation_start_date ≤ today, and validation_end_date NON-NULL far-future (platform convention 2040-12-31 — see AML-23 for why null is fatal)

**Verified here.** 2026-08-31 on this install — 0 enabled AML rules sit outside their validity window.

**Why.** The rule form defaults both dates to today, so a rule silently expires the same day and stops firing with no warning.

**Check.** post-deploy: SELECT name FROM {schema}.rules WHERE is_expression_language AND is_enabled AND (validation_start_date > now() OR validation_end_date < now() OR validation_end_date IS NULL) returns 0 rows

#### AML-19 — `observed-elsewhere`

**Rule.** 5.3 AML alert handling is CASE-based (CMMN): generate case configurations (case_config / case_config_task / access modes) + queue chains for the alert case type and the DS case type — NEVER a BPMN workflow for AML alerts (KYC onboarding BPMN is unaffected). One DEPLOYED config per case type; deploy via « Configurations des cas » (Brouillon → En attente → Déployée, TECHNICAL_CONFIG_VALIDATOR). Superseding keeps the old row DEPLOYED and flips its is_enabled

**Why.** Release Notes 5.3 §2.1 (CMMN generalization) + the case chapters of the user guide, confirmed live: the installer seeds DEPLOYED case_configs and the legacy case_workflow bridge table is empty. SFDs are still written in workflow vocabulary (a prior delivery: a 12-step alert-treatment diagram) — that text must be MAPPED to case tasks + queues and the mapping flagged for client confirmation, not implemented literally.

**Check.** no *.bpmn20.xml generated for the alert chain; 42-case-configs.csv and 43-access-modes.csv generated instead; post-deploy: exactly one is_enabled DEPLOYED case_config per configured case_type

---

Every platform surprise this delivery pays for belongs in `schemas/platform-traps.yaml`, in the same shape, so the next delivery inherits the debugging instead of repeating it. Then re-run `scripts/build-skills.py` — the doctrine above is untouched by it.
