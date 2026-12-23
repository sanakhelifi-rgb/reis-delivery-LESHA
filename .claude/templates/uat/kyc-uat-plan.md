# KYC UAT Test Plan — ${CLIENT_NAME}

> Template: copy to `modules/kyc/uat/test-plans/` before customizing.

## Prerequisites

- [ ] KYC frontend accessible at `${REIS_KYC_URL}`
- [ ] All KYC config artifacts deployed (forms, workflows, rules, risk entities)
- [ ] Seed data loaded (test customers, LOV items)
- [ ] Test user has appropriate roles and permissions

---

## TC-KYC-01: Individual Onboarding Form

| Step | Action | Expected Result |
|------|--------|----------------|
| 1 | Services client → Onboarding standard | Onboarding form loads |
| 2 | Select "Personne Physique" (individual) | Individual form panels appear |
| 3 | Verify identity fields | firstName, lastName, dateOfBirth, nationality present |
| 4 | Verify address fields | address, city, country present |
| 5 | Verify risk fields | risk_country, risk_pep, risk_activity visible |
| 6 | Verify document upload | doc_id_card, doc_proof_address upload fields |
| 7 | Fill all mandatory fields | No validation errors |
| 8 | Submit form | Workflow started, task created |

**Config source:** `modules/kyc/config/forms/individual-onboarding.formio.json`

## TC-KYC-02: Corporate Onboarding Form

| Step | Action | Expected Result |
|------|--------|----------------|
| 1 | Select "Personne Morale" (corporate) | Corporate form panels appear |
| 2 | Verify company fields | companyName, registrationNumber, incorporationDate |
| 3 | Verify beneficial owner grid | Add/remove beneficial owners works |
| 4 | Verify document upload | doc_registration, doc_statutes upload fields |
| 5 | Fill and submit | Workflow started |

**Config source:** `modules/kyc/config/forms/corporate-onboarding.formio.json`

## TC-KYC-03: Risk Scoring

| Step | Action | Expected Result |
|------|--------|----------------|
| 1 | Complete an onboarding (TC-KYC-01) | Customer created |
| 2 | Open customer card | Risk score displayed |
| 3 | Verify risk level | Level matches scoring rules (Low/Medium/High/Very High) |
| 4 | Verify risk entities | Country, PEP, activity sector scores visible |
| 5 | Check risk breakdown | Individual entity scores sum to total |

**Config source:** `modules/kyc/config/rules/kyc-risk-scoring.rule.dsl`

## TC-KYC-04: Onboarding Workflow

| Step | Action | Expected Result |
|------|--------|----------------|
| 1 | Submit onboarding form | Task appears in "Mes tâches" |
| 2 | Open task | Form loads in task context |
| 3 | Approve/reject | Status transitions correctly |
| 4 | Check next step | Next task assigned (if multi-step workflow) |
| 5 | Complete all steps | Customer status = Active |

**Config source:** `modules/kyc/config/workflows/individual-onboarding.bpmn20.xml`

## TC-KYC-05: Screening Alerts

| Step | Action | Expected Result |
|------|--------|----------------|
| 1 | Create customer matching a sanctions list entry | Alert generated |
| 2 | Navigate to Alertes de screening | Alert appears in list |
| 3 | Open alert | Alert details with match information |
| 4 | Process alert (confirm/dismiss) | Status updates correctly |

## TC-KYC-06: Case Management

| Step | Action | Expected Result |
|------|--------|----------------|
| 1 | Open a customer with completed onboarding | Customer card loads |
| 2 | Verify document attachments | Uploaded documents visible |
| 3 | Verify timeline/history | Onboarding steps logged |
| 4 | Trigger recertification | Recertification task created |

## TC-KYC-07: Reports

| Step | Action | Expected Result |
|------|--------|----------------|
| 1 | Navigate to Liste des rapports | Report list loads |
| 2 | Verify KYC reports present | STR/SAR report, activity report visible |
| 3 | Generate a report | Report generates without error |
| 4 | Download/view report | PDF renders correctly |

**Config source:** `modules/kyc/config/reports/*.jrxml`

---

## Results

| # | Test Case | Status | Notes | Screenshot |
|---|-----------|--------|-------|------------|
| TC-KYC-01 | Individual Onboarding Form | | | |
| TC-KYC-02 | Corporate Onboarding Form | | | |
| TC-KYC-03 | Risk Scoring | | | |
| TC-KYC-04 | Onboarding Workflow | | | |
| TC-KYC-05 | Screening Alerts | | | |
| TC-KYC-06 | Case Management | | | |
| TC-KYC-07 | Reports | | | |

**Date:** YYYY-MM-DD
**Tester:**
**Overall:** PASS / FAIL
