#!/bin/bash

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
# Validates generic YAML syntax
# Usage: ./validate-yaml.sh <path-to-yaml-file>

FILE=$1

if [ -z "$FILE" ]; then
  echo "Usage: ./validate-yaml.sh <yaml-file>"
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

echo "Validating YAML: $FILE"
echo "================================================"

if "$PY" -c "
import yaml, sys

try:
    with open('$FILE_PY', 'r') as f:
        data = yaml.safe_load(f)
    if data is None:
        print('WARN: File is empty or contains only comments')
    else:
        print(f'PASS: Valid YAML ({type(data).__name__} with {len(data) if hasattr(data, \"__len__\") else \"?\"} top-level entries)')
except yaml.YAMLError as e:
    print(f'FAIL: Invalid YAML syntax')
    if hasattr(e, 'problem_mark'):
        mark = e.problem_mark
        print(f'   Line {mark.line + 1}, Column {mark.column + 1}: {e.problem}')
    sys.exit(1)
" 2>/dev/null; then
  echo "================================================"
  echo "VALIDATION PASSED"
  exit 0
else
  echo "================================================"
  echo "VALIDATION FAILED"
  exit 1
fi
