#!/bin/bash
# Validates data mapping YAML files
# Usage: ./validate-mapping.sh <path-to-mapping-yaml>

FILE=$1

if [ -z "$FILE" ]; then
  echo "Usage: ./validate-mapping.sh <mapping-yaml-file>"
  exit 1
fi

if [ ! -f "$FILE" ]; then
  echo "FAIL: File not found: $FILE"
  exit 1
fi

# Git Bash hands out MSYS paths (/c/Users/...) which NATIVE WINDOWS PYTHON CANNOT
# OPEN, so a perfectly valid file gets reported as malformed. MSYS auto-converts
# path-shaped ARGV arguments, but these paths sit inside a Python source string,
# where no conversion happens. Normalise for Python; keep $FILE for messages and
# for tools invoked with it as an argument (xmllint et al. are fine as-is).
FILE_PY="$FILE"
if command -v cygpath >/dev/null 2>&1; then
  FILE_PY="$(cygpath -m "$FILE" 2>/dev/null || echo "$FILE")"
fi

echo "Validating data mapping: $FILE"
echo "================================================"

# Resolve a Python that actually RUNS. `"$PY"` exists on Windows as a Microsoft
# Store stub that exits non-zero, so testing the name is not enough — execute it.
PY=""
for _c in python3 python py; do
  if command -v "$_c" >/dev/null 2>&1 && "$_c" -c "import sys" >/dev/null 2>&1; then
    PY="$_c"; break
  fi
done
if [ -z "$PY" ]; then
  echo "FAIL: no working Python interpreter found (tried "$PY", python, py)"
  exit 1
fi

ERRORS=0

"$PY" -c "
import yaml, sys

try:
    with open('$FILE_PY', 'r') as f:
        data = yaml.safe_load(f)
    print('PASS: Valid YAML syntax')
except Exception as e:
    print(f'FAIL: Invalid YAML: {e}')
    sys.exit(1)

errors = []
mapping = data.get('mapping', {})

if not mapping:
    errors.append('Missing top-level \"mapping\" key')
else:
    # Check required sections
    for section in ['name', 'source', 'target', 'fields']:
        if section not in mapping:
            errors.append(f'Missing required section: {section}')

    # Validate target entity
    target = mapping.get('target', {})
    valid_entities = ['customer', 'account', 'transaction']
    if target.get('entity') not in valid_entities:
        errors.append(f'Invalid target entity: {target.get(\"entity\")} (expected: {valid_entities})')

    # Validate fields
    fields = mapping.get('fields', [])
    if not fields:
        errors.append('No field mappings defined')
    else:
        valid_types = ['STRING', 'INTEGER', 'DECIMAL', 'DATE', 'BOOLEAN', 'DATETIME']
        target_fields = []
        for i, field in enumerate(fields):
            if 'source' not in field:
                errors.append(f'Field {i}: missing \"source\"')
            if 'target' not in field:
                errors.append(f'Field {i}: missing \"target\"')
            if field.get('type') and field['type'] not in valid_types:
                errors.append(f'Field {i}: invalid type \"{field[\"type\"]}\"')
            if field.get('target'):
                target_fields.append(field['target'])

        # Check for duplicate targets
        dupes = set([f for f in target_fields if target_fields.count(f) > 1])
        if dupes:
            errors.append(f'Duplicate target fields: {dupes}')

        print(f'   Found {len(fields)} field mappings')

if errors:
    for e in errors:
        print(f'FAIL: {e}')
    sys.exit(1)
else:
    print('PASS: Mapping structure is valid')
" 2>/dev/null || ERRORS=$((ERRORS + 1))

echo "================================================"
if [ $ERRORS -eq 0 ]; then
  echo "VALIDATION PASSED"
  exit 0
else
  echo "VALIDATION FAILED ($ERRORS errors)"
  exit 1
fi
