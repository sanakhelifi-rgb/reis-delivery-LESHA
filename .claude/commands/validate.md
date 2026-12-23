# /validate — Run Validator on a File

Run the matching validator against a specific configuration file.

## Arguments

- `$ARGUMENTS` — Required: file path (e.g., "modules/kyc/config/forms/individual-onboarding.formio.json")

## Steps

1. Check the file exists at the given path
2. Determine the validator based on file extension:
   - `*.formio.json` → `.claude/validators/validate-formio.sh`
   - `*.bpmn20.xml` → `.claude/validators/validate-bpmn.sh`
   - `*.dsl` → `.claude/validators/validate-dsl.sh`
   - `*.jrxml` → `.claude/validators/validate-jrxml.sh`
   - `*.mapping.yaml` → `.claude/validators/validate-mapping.sh`
   - `*.yaml` / `*.yml` → `.claude/validators/validate-yaml.sh`
3. If no validator matches, report that no validator is available for this file type
4. Run the validator and display the full output
5. If validation fails, suggest fixes based on the error messages
