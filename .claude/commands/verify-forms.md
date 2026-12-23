---
name: verify-forms
description: Verify FormIO forms are correctly deployed — compare config files vs DB vs UI
argument-hint: "kyc | tm | <path-to-formio.json>"
allowed-tools:
  - Bash
  - Read
  - Glob
  - mcp__delivery-db__query_database
  - mcp__playwright__browser_navigate
  - mcp__playwright__browser_snapshot
  - mcp__playwright__browser_click
  - mcp__playwright__browser_fill_form
  - mcp__playwright__browser_evaluate
  - mcp__playwright__browser_take_screenshot
  - mcp__playwright__browser_close
---

# /verify-forms — Verify Deployed FormIO Forms

## Purpose

Three-layer verification that FormIO forms are correctly deployed:
1. **File → DB**: Does the form JSON in `modules/{mod}/config/forms/` match what's in the `forms` table?
2. **DB → UI**: Does the form appear in the KYC Formulaires page?
3. **Field comparison**: Do the field keys in the file match the field keys in the DB?

## Usage

```
/verify-forms kyc                    # Verify all KYC forms
/verify-forms tm                     # Verify all TM forms
/verify-forms modules/kyc/config/forms/individual-onboarding.formio.json   # Verify single form
```

## Execution Flow

### Step 1: Discover form files

```python
# For module:
Glob("modules/{mod}/config/forms/*.formio.json")

# Or single file from argument
```

### Step 2: Extract field keys from each file

Read the FormIO JSON and recursively extract all component `key` values:

```python
def extract_keys(components, prefix=""):
    """Recursively extract field keys from FormIO components."""
    keys = []
    for comp in components:
        key = comp.get("key", "")
        comp_type = comp.get("type", "")
        if key:
            keys.append({"key": key, "type": comp_type, "label": comp.get("label", "")})
        # Recurse into nested components (panels, columns, tabs, etc.)
        if "components" in comp:
            keys.extend(extract_keys(comp["components"]))
        if "columns" in comp:
            for col in comp["columns"]:
                if "components" in col:
                    keys.extend(extract_keys(col["components"]))
    return keys
```

### Step 3: Check DB for each form

Query the forms table by code (derived from filename):

```sql
SELECT id, name, code, status, entity_type,
       jsonb_array_length(COALESCE(jsonbcontent->'components', '[]'::jsonb)) as component_count
FROM forms
WHERE code = '{form_code}'
```

Then extract keys from DB jsonbcontent using recursive JSON query:

```sql
-- Get all keys recursively from the stored JSON
WITH RECURSIVE comp_tree AS (
  SELECT jsonb_array_elements(jsonbcontent->'components') as comp
  FROM forms WHERE code = '{form_code}'
  UNION ALL
  SELECT jsonb_array_elements(comp->'components')
  FROM comp_tree WHERE comp->'components' IS NOT NULL
)
SELECT comp->>'key' as key, comp->>'type' as type, comp->>'label' as label
FROM comp_tree
WHERE comp->>'key' IS NOT NULL
```

### Step 4: Compare file keys vs DB keys

```
For each form:
  file_keys = extract_keys(file_json["components"])
  db_keys = query_db_keys(form_code)

  missing_in_db = file_keys - db_keys     # In file but not in DB
  extra_in_db = db_keys - file_keys       # In DB but not in file
  matching = file_keys & db_keys          # Present in both

  If missing_in_db: DRIFT DETECTED — form needs redeployment
  If extra_in_db: DB has modifications not in the config file
  If matching == file_keys: MATCH — form is in sync
```

### Step 5: UI verification (optional, if Playwright available)

1. Login to KYC frontend
2. Navigate to Paramètres de workflow → Formulaires
3. Snapshot: verify each form code appears in the list
4. Check status column = "Approuvé"

### Step 6: Generate report

```markdown
# Form Verification Report — {module}

**Date:** YYYY-MM-DD HH:MM

## Summary

| Form | File | DB | UI | Status |
|------|------|----|----|--------|
| individual-onboarding | 15 fields | 15 fields | Visible | IN SYNC |
| corporate-onboarding | 12 fields | 12 fields | Visible | IN SYNC |
| alert-investigation | 8 fields | 0 fields | Missing | NOT DEPLOYED |

## Detail: individual-onboarding

| Key | Type | Label | In File | In DB |
|-----|------|-------|---------|-------|
| firstName | textfield | First Name | ✓ | ✓ |
| lastName | textfield | Last Name | ✓ | ✓ |
| dateOfBirth | datetime | Date of Birth | ✓ | ✓ |
| newField | textfield | New Field | ✓ | ✗ ← DRIFT |
```

## Notes

- Form `code` is derived from filename: `individual-onboarding.formio.json` → `individual-onboarding`
- If a form is in the file but not in DB: suggest running `/deploy-config`
- If a form is in DB with different fields: the file was updated but not redeployed
- Recursive key extraction handles nested panels, columns, tabs, and fieldsets
