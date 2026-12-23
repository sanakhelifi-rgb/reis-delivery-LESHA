# Example: Verify Seed Data Loaded in KYC UI

## Purpose

After running `./scripts/internal/seed-data/load-seed.sh`, verify that seed data appears correctly in the KYC frontend.

## Steps

```
1. Login to KYC frontend (see login-flow.md)

2. Check LOV items:
   - Navigate (JS click): "Liste des valeurs"
   - browser_snapshot
   - Verify: page shows "X sur 109" (or more) in pagination
   - Verify: riskLevels, product, segment, currency tags visible
   - Navigate to last page — verify currencies (TND, XOF, EUR, USD)

3. Check Risk Levels:
   - Navigate (JS click): "Niveaux de risques"
   - browser_snapshot
   - Verify 3 rows: Low Risk (0-33), Medium Risk (34-66), High Risk (67-100)

4. Check High-Risk Countries:
   - Navigate (JS click): "Pays à risque élevé"
   - browser_snapshot
   - Verify: "X sur 12" in pagination
   - Verify: Afghanistan, Iran, Corée du Nord visible

5. Check Risk Entities:
   - Navigate (JS click): "Entités de risques"
   - browser_snapshot
   - Verify 7 entities: citizenship, pays, profession, activity_sector,
     activity_country, distribution_channel, product

6. Check Org Structure:
   - Navigate (JS click): "Agences"
   - browser_snapshot
   - Verify: "Head Office" (HQ-001) appears
```

## Navigation Tip

Menu items in the REIS sidebar are outside the viewport. Use JS click:
```
browser_evaluate → () => {
  const links = document.querySelectorAll('a[approuter]');
  for (const l of links) {
    if (l.textContent.includes('TARGET_TEXT')) {
      l.scrollIntoView(); l.click(); return 'clicked';
    }
  }
  return 'not found';
}
```

## Cross-check with MCP

Combine UI verification with DB queries for complete validation:
```
mcp__delivery-db__query_database → SELECT COUNT(*) FROM lov
mcp__delivery-db__query_database → SELECT COUNT(*) FROM risk_level
mcp__delivery-db__query_database → SELECT COUNT(*) FROM high_risk_countries
```

Compare DB counts with UI pagination counts.
