#!/bin/bash
# Validates FormIO JSON configuration files
# Usage: ./validate-formio.sh <path-to-formio-json>

FILE=$1

if [ -z "$FILE" ]; then
  echo "Usage: ./validate-formio.sh <formio-json-file>"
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

echo "Validating FormIO configuration: $FILE"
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

# 1. JSON syntax validation
if ! "$PY" -c "import json; json.load(open('$FILE_PY'))" 2>/dev/null; then
  echo "FAIL: Invalid JSON syntax"
  ERRORS=$((ERRORS + 1))
else
  echo "PASS: Valid JSON syntax"
fi

# 2. Check required top-level structure
if "$PY" -c "
import json, sys
data = json.load(open('$FILE_PY'))
if 'components' not in data:
    print('FAIL: Missing top-level \"components\" array')
    sys.exit(1)
if 'display' not in data:
    print('WARN: Missing \"display\" property (recommend \"wizard\")')
print('PASS: Top-level structure valid')
" 2>/dev/null; then
  :
else
  ERRORS=$((ERRORS + 1))
fi

# 3. Check for duplicate keys
"$PY" -c "
import json, sys
data = json.load(open('$FILE_PY'))
keys = []
def extract_keys(components):
    for comp in components:
        if 'key' in comp:
            keys.append(comp['key'])
        if 'components' in comp:
            extract_keys(comp['components'])
        if 'columns' in comp:
            for col in comp['columns']:
                if 'components' in col:
                    extract_keys(col['components'])

extract_keys(data.get('components', []))
duplicates = set([k for k in keys if keys.count(k) > 1])
if duplicates:
    print(f'FAIL: Duplicate keys found: {duplicates}')
    sys.exit(1)
else:
    print(f'PASS: All {len(keys)} field keys are unique')
" 2>/dev/null || ERRORS=$((ERRORS + 1))

# 4. Check naming convention (camelCase)
"$PY" -c "
import json, re, sys
data = json.load(open('$FILE_PY'))
keys = []
def extract_keys(components):
    for comp in components:
        if 'key' in comp:
            keys.append(comp['key'])
        if 'components' in comp:
            extract_keys(comp['components'])
extract_keys(data.get('components', []))
bad_keys = [k for k in keys if not re.match(r'^[a-z][a-zA-Z0-9_]*$', k)]
if bad_keys:
    print(f'WARN: Keys not in camelCase: {bad_keys[:5]}')
else:
    print('PASS: All keys follow naming convention')
" 2>/dev/null

echo "================================================"
if [ $ERRORS -eq 0 ]; then
  echo "VALIDATION PASSED"
  exit 0
else
  echo "VALIDATION FAILED ($ERRORS errors)"
  exit 1
fi
