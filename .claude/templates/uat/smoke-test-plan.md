# Smoke Test Plan — ${MODULE}

> Template: copy to `modules/{mod}/uat/test-plans/` before customizing.

## Prerequisites

- [ ] REIS application running and accessible
- [ ] KYC frontend: `${REIS_KYC_URL}`
- [ ] AML frontend: `${REIS_AML_URL}`
- [ ] Test credentials configured in `settings.local.json`
- [ ] Configuration artifacts deployed (forms, workflows, rules)

## Test Cases

### TC-01: Login

| Step | Action | Expected Result |
|------|--------|----------------|
| 1 | Navigate to frontend URL | Login page loads |
| 2 | Enter test credentials | Fields accept input |
| 3 | Click "Se connecter" | Dashboard loads with menu sidebar |
| 4 | Verify footer | Shows platform version |

### TC-02: Menu Navigation

| Step | Action | Expected Result |
|------|--------|----------------|
| 1 | Click each menu section header | Section expands with sub-items |
| 2 | Click a sub-item in each section | Page loads without error |
| 3 | Check for error banners | No "Une erreur est survenue." messages |

### TC-03: Form Rendering

| Step | Action | Expected Result |
|------|--------|----------------|
| 1 | Navigate to Formulaires list | Forms list loads |
| 2 | Verify expected forms present | Forms from config/forms/ appear |
| 3 | Open a form | FormIO form builder/viewer loads |
| 4 | Verify field types | Text, select, date, checkbox fields render correctly |

### TC-04: Risk Configuration

| Step | Action | Expected Result |
|------|--------|----------------|
| 1 | Navigate to Niveaux de risques | Risk levels table loads |
| 2 | Verify expected levels | Levels match risk scoring rules |
| 3 | Navigate to Entités de risques | Entities table loads |
| 4 | Verify expected entities | Entities and weights match configuration |

### TC-05: Workflow Configuration

| Step | Action | Expected Result |
|------|--------|----------------|
| 1 | Navigate to Processus déployés | Process list loads |
| 2 | Verify expected workflows | Workflows from config/workflows/ appear |
| 3 | Check process status | Deployed processes show as active |

### TC-06: Data Presence (requires seed data)

| Step | Action | Expected Result |
|------|--------|----------------|
| 1 | Navigate to customer list | Customer list loads |
| 2 | Verify sample data | At least seed/test customers visible |
| 3 | Open a customer card | Customer details page loads |

---

## Results

| # | Test Case | Status | Notes | Screenshot |
|---|-----------|--------|-------|------------|
| TC-01 | Login | | | |
| TC-02 | Menu Navigation | | | |
| TC-03 | Form Rendering | | | |
| TC-04 | Risk Configuration | | | |
| TC-05 | Workflow Configuration | | | |
| TC-06 | Data Presence | | | |

**Date:** YYYY-MM-DD
**Tester:**
**Overall:** PASS / FAIL
