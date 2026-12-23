#!/bin/bash
# Validates Jasper JRXML report template files
# Usage: ./validate-jrxml.sh <path-to-jrxml-file>

FILE=$1

if [ -z "$FILE" ]; then
  echo "Usage: ./validate-jrxml.sh <jrxml-file>"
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

echo "Validating JRXML report: $FILE"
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

# 1. Check file extension
if [[ "$FILE" != *.jrxml ]]; then
  echo "FAIL: File does not have .jrxml extension"
  ERRORS=$((ERRORS + 1))
else
  echo "PASS: Correct .jrxml extension"
fi

# 2. XML syntax validation
if command -v xmllint &>/dev/null; then
  if ! xmllint --noout "$FILE" 2>/dev/null; then
    echo "FAIL: Invalid XML syntax (xmllint)"
    ERRORS=$((ERRORS + 1))
  else
    echo "PASS: Valid XML syntax (xmllint)"
  fi
else
  if ! "$PY" -c "import xml.etree.ElementTree as ET; ET.parse('$FILE_PY')" 2>/dev/null; then
    echo "FAIL: Invalid XML syntax"
    ERRORS=$((ERRORS + 1))
  else
    echo "PASS: Valid XML syntax"
  fi
fi

# 3. JRXML structure validation
"$PY" -c "
import xml.etree.ElementTree as ET
import sys

tree = ET.parse('$FILE_PY')
root = tree.getroot()

errors = []

# Namespace handling -- JasperReports uses a default namespace
ns_uri = root.tag.split('}')[0].lstrip('{') if '}' in root.tag else ''
ns = {'jr': ns_uri} if ns_uri else {}

def find(parent, tag):
    \"\"\"Find elements with or without namespace.\"\"\"
    if ns:
        results = parent.findall(f'.//jr:{tag}', ns)
    else:
        results = parent.findall(f'.//{tag}')
    return results

# Check root element is jasperReport
local_tag = root.tag.split('}')[-1] if '}' in root.tag else root.tag
if local_tag != 'jasperReport':
    errors.append(f'Root element is <{local_tag}>, expected <jasperReport>')

# Check for at least one band element
bands = find(root, 'band')
if not bands:
    errors.append('No <band> elements found (report has no content bands)')

# Check for queryString element
query_strings = find(root, 'queryString')
if not query_strings:
    errors.append('No <queryString> element found (report needs a data source)')
else:
    # Check queryString is not empty
    for qs in query_strings:
        text = (qs.text or '').strip()
        # Also check for CDATA content
        if not text:
            errors.append('Empty <queryString> element (no SQL query defined)')

# Check for empty textFieldExpression elements
text_exprs = find(root, 'textFieldExpression')
empty_exprs = 0
for expr in text_exprs:
    text = (expr.text or '').strip()
    if not text:
        empty_exprs += 1
if empty_exprs > 0:
    errors.append(f'{empty_exprs} empty <textFieldExpression> element(s) found')

# Collect stats for summary
params = find(root, 'parameter')
fields = find(root, 'field')
text_fields = find(root, 'textField')
subreports = find(root, 'subreport')

if errors:
    for e in errors:
        print(f'FAIL: {e}')
    sys.exit(1)
else:
    print('PASS: JRXML structure is valid')
    print(f'   Found: {len(bands)} band(s), {len(params)} parameter(s), {len(fields)} field(s), {len(text_fields)} text field(s)')
    if subreports:
        print(f'   Subreports: {len(subreports)}')
" 2>/dev/null || ERRORS=$((ERRORS + 1))

echo "================================================"
if [ $ERRORS -eq 0 ]; then
  echo "VALIDATION PASSED"
  exit 0
else
  echo "VALIDATION FAILED ($ERRORS errors)"
  exit 1
fi
