---
name: formio-config
description: >
  KYC form configuration using FormIO JSON for the Vneuron REIS platform.
  Use when creating or modifying onboarding forms, alert investigation forms,
  or any FormIO-based UI configuration.
argument-hint: "[form-type] e.g., individual-onboarding, corporate-onboarding, alert-investigation"
---

# Skill: FormIO KYC Form Configuration

## Context

You are helping configure KYC forms using the FormIO JSON builder for the Vneuron REIS AML platform.
Forms are defined as JSON and loaded into the platform's form rendering engine.

## When This Skill Applies

- Creating new KYC onboarding forms (individual, corporate)
- Modifying existing FormIO JSON configurations
- Adding validation rules to form fields
- Creating alert investigation forms for TM/TS modules

## FormIO JSON Structure

All forms use `"display": "wizard"` for multi-step onboarding. See `examples/` for full samples.

Top-level structure:
```json
{
  "display": "wizard",
  "components": [
    {
      "title": "Step Title",
      "type": "panel",
      "components": [ ...field definitions... ]
    }
  ]
}
```

## Standard Field Types

- `textfield` -- Free text input
- `textarea` -- Multi-line text
- `number` -- Numeric input
- `select` -- Dropdown selection
- `selectboxes` -- Multi-select checkboxes
- `radio` -- Radio button group
- `datetime` -- Date/time picker
- `file` -- Document upload
- `email` -- Email with format validation
- `phoneNumber` -- Phone with format validation
- `address` -- Address component
- `datagrid` -- Repeatable data grid (for beneficial owners, etc.)
- `panel` -- Grouping container (used as wizard steps)
- `hidden` -- Hidden computed fields

## Vneuron Platform Conventions

- All forms use `"display": "wizard"` for multi-step onboarding
- Field keys follow camelCase: `firstName`, `dateOfBirth`, `riskScore`
- Risk-related fields use prefix `risk_`: `risk_country`, `risk_pep`, `risk_score`
- Document upload fields use prefix `doc_`: `doc_id_card`, `doc_proof_address`
- All PII fields must have `"encrypted": true` in custom properties
- Required fields at minimum: name, date of birth, nationality, ID document, address

## Example Files

- `examples/beneficial-owner-grid.json` -- Datagrid pattern for corporate KYC
- `examples/conditional-field.json` -- Conditional visibility pattern

## Error Handling

If the JSON fails validation:
1. Parse the JSON and identify syntax errors
2. Check for duplicate keys within the same scope
3. Verify all referenced conditional fields exist
4. Ensure all select/radio components have data values defined

## Validation Checklist

1. All required fields from requirements spec are present
2. Field validations match business rules (required, format, length)
3. Conditional visibility logic works correctly
4. Wizard steps are logically ordered
5. Field keys are unique and follow naming convention
6. Risk scoring fields are correctly configured
7. Document upload fields have correct file type restrictions
8. JSON is valid (parseable without errors)
