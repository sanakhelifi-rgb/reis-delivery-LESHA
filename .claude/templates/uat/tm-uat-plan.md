# TM/AML UAT Test Plan — ${CLIENT_NAME}

> Template: copy to `modules/tm/uat/test-plans/` before customizing.

## Prerequisites

- [ ] AML frontend accessible at `${REIS_AML_URL}`
- [ ] TM config artifacts deployed (scenarios, alert workflows, forms)
- [ ] Seed data loaded (test customers, transactions, thresholds)
- [ ] AML scenarios activated in platform admin

---

## TC-TM-01: Alert List

| Step | Action | Expected Result |
|------|--------|----------------|
| 1 | Login to AML frontend | Dashboard loads |
| 2 | Navigate to alert list | Alert management page loads |
| 3 | Verify filters work | Filter by status, scenario, severity |
| 4 | Verify columns | Alert ID, customer, scenario, severity, status visible |

## TC-TM-02: Alert Investigation Form

| Step | Action | Expected Result |
|------|--------|----------------|
| 1 | Open an alert | Alert details page loads |
| 2 | Verify investigation form | FormIO form renders with expected fields |
| 3 | Verify transaction details | Associated transactions displayed |
| 4 | Fill investigation notes | Text fields accept input |
| 5 | Select investigation outcome | Dropdown options available |

**Config source:** `modules/tm/config/forms/alert-investigation.formio.json`

## TC-TM-03: Alert Workflow

| Step | Action | Expected Result |
|------|--------|----------------|
| 1 | Open a new alert | Status = New |
| 2 | Assign alert | Status → Assigned, task created |
| 3 | Start investigation | Status → Under Investigation |
| 4 | Complete investigation | Status → Investigated |
| 5 | Approve/escalate/close | Final status transition works |

**Config source:** `modules/tm/config/workflows/alert-investigation.bpmn20.xml`

## TC-TM-04: Scenario Management

| Step | Action | Expected Result |
|------|--------|----------------|
| 1 | Navigate to scenario management | Scenarios list loads |
| 2 | Verify deployed scenarios | SCN-001, SCN-002, SCN-003 visible |
| 3 | Check scenario status | Active/inactive flags correct |
| 4 | View scenario details | Thresholds, entity type, product scope visible |

**Config source:** `modules/tm/config/scenarios/*.scenario.dsl`

## TC-TM-05: Scan Management

| Step | Action | Expected Result |
|------|--------|----------------|
| 1 | Navigate to scan management | Scan page loads |
| 2 | Trigger on-demand scan | Scan starts without error |
| 3 | Monitor scan progress | Progress indicator updates |
| 4 | Verify scan results | Alerts generated (if matching data exists) |

## TC-TM-06: TM Reports

| Step | Action | Expected Result |
|------|--------|----------------|
| 1 | Navigate to report list | Reports page loads |
| 2 | Verify TM reports present | Operational activity report visible |
| 3 | Generate report | Report generates successfully |
| 4 | View report output | PDF with correct data |

**Config source:** `modules/tm/config/reports/*.jrxml`

---

## Results

| # | Test Case | Status | Notes | Screenshot |
|---|-----------|--------|-------|------------|
| TC-TM-01 | Alert List | | | |
| TC-TM-02 | Alert Investigation Form | | | |
| TC-TM-03 | Alert Workflow | | | |
| TC-TM-04 | Scenario Management | | | |
| TC-TM-05 | Scan Management | | | |
| TC-TM-06 | TM Reports | | | |

**Date:** YYYY-MM-DD
**Tester:**
**Overall:** PASS / FAIL
