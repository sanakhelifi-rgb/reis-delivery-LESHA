# TS (Transaction Screening) UAT Test Plan — ${CLIENT_NAME}

> Template: copy to `modules/ts/uat/test-plans/` before customizing.

## Prerequisites

- [ ] KYC frontend accessible at `${REIS_KYC_URL}` (screening alerts are in KYC UI)
- [ ] AML frontend accessible at `${REIS_AML_URL}` (TFS features)
- [ ] TS config artifacts deployed (screening rules, list sources, workflows)
- [ ] Sanctions/PEP lists imported
- [ ] Seed data loaded (test customers matching list entries)

---

## TC-TS-01: Screening Rules

| Step | Action | Expected Result |
|------|--------|----------------|
| 1 | Navigate to Paramètres de screening → Règles métiers | Rules list loads |
| 2 | Verify deployed rules | Screening rules from config visible |
| 3 | Check rule parameters | Thresholds, match criteria correct |

**Config source:** `modules/ts/config/rules/screening-rules.dsl`

## TC-TS-02: Sanctions/PEP Lists

| Step | Action | Expected Result |
|------|--------|----------------|
| 1 | Navigate to Listes des sanctions/PEP | List management page loads |
| 2 | Verify lists imported | Expected sanctions lists present |
| 3 | Check list stats | Entry count, last import date visible |

**Config source:** `modules/ts/config/lists/list-sources.yaml`

## TC-TS-03: Screening Alert Generation

| Step | Action | Expected Result |
|------|--------|----------------|
| 1 | Create/import customer matching a list entry | Screening triggered |
| 2 | Navigate to Alertes de screening | Alert generated for match |
| 3 | Verify match details | Matched name, list source, match score |

## TC-TS-04: Screening Alert Workflow

| Step | Action | Expected Result |
|------|--------|----------------|
| 1 | Open a screening alert | Alert details page loads |
| 2 | Verify investigation form | Fields render correctly |
| 3 | Process alert (confirm match / false positive) | Status transitions |
| 4 | Close alert | Final status recorded |

**Config source:** `modules/ts/config/workflows/screening-alert.bpmn20.xml`

---

## Results

| # | Test Case | Status | Notes | Screenshot |
|---|-----------|--------|-------|------------|
| TC-TS-01 | Screening Rules | | | |
| TC-TS-02 | Sanctions/PEP Lists | | | |
| TC-TS-03 | Alert Generation | | | |
| TC-TS-04 | Alert Workflow | | | |

**Date:** YYYY-MM-DD
**Tester:**
**Overall:** PASS / FAIL
