# Example: Verify Deployed Forms in KYC UI

## Purpose

After deploying FormIO forms, verify they appear in the forms management list and render correctly.

## Steps

```
1. Login to KYC frontend (see login-flow.md)

2. browser_click → "Paramètres de workflow" menu button

3. browser_click → "Formulaires"
   → browser_snapshot
   → Verify expected forms appear in the list:
     - individual-onboarding
     - corporate-onboarding
     - alert-investigation (if screening enabled)

4. browser_click → a specific form name to open it
   → browser_snapshot
   → Verify FormIO form builder/viewer loads
   → Check form panels/tabs match configuration

5. To test form rendering in onboarding context:
   browser_click → "Services client" menu
   browser_click → "Onboarding standard"
   → browser_snapshot
   → Verify form fields render:
     - Text inputs (firstName, lastName)
     - Date pickers (dateOfBirth)
     - Select/LOV dropdowns (nationality, profession)
     - Risk fields (risk_country, risk_pep)
     - Document upload fields (doc_id_card)
   → Check conditional fields (e.g., corporate fields hidden for individual)

6. browser_take_screenshot → save evidence
```

## What to Compare Against

- Form structure: `modules/kyc/config/forms/individual-onboarding.formio.json`
- Expected field keys: check `key` property in FormIO JSON components
- LOV values: should match deployed LOV items
