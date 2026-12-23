# Example: Verify Risk Configuration in KYC UI

## Purpose

After deploying risk configuration (levels, entities, values), verify they appear correctly in the KYC frontend.

## Steps

```
1. Login to KYC frontend (see login-flow.md)

2. browser_snapshot → find "Paramètres de risques" menu button

3. browser_click → "Paramètres de risques" to expand menu

4. browser_click → "Niveaux de risques"
   → browser_snapshot
   → Verify expected risk levels present (e.g., Low, Medium, High, Very High)

5. browser_click → "Entités de risques"
   → browser_snapshot
   → Verify expected entities present (e.g., NATIONALITY, ACTIVITY_SECTOR, PEP_STATUS)
   → Check weights are set correctly

6. browser_click → "Pays à risque élevé"
   → browser_snapshot
   → Verify high-risk countries list matches configuration

7. browser_take_screenshot → save to modules/kyc/uat/test-results/screenshots/
```

## What to Compare Against

- Risk levels: `modules/kyc/config/rules/kyc-risk-scoring.rule.dsl`
- Risk entities: generated from SFD via `/config:risk`
- Countries: client-specific high-risk country list
