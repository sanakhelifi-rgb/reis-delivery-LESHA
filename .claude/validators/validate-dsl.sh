#!/bin/bash
# Validates SpEL-based DSL rule and scenario files for the REIS AML engine
# Usage: ./validate-dsl.sh <path-to-dsl-file>

FILE=$1

if [ -z "$FILE" ]; then
  echo "Usage: ./validate-dsl.sh <dsl-file>"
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

echo "Validating DSL: $FILE"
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

# Check file extension
if [[ "$FILE" != *.dsl ]]; then
  echo "FAIL: File does not have .dsl extension"
  ERRORS=$((ERRORS + 1))
fi

# Check file is non-empty
if [ ! -s "$FILE" ]; then
  echo "FAIL: File is empty"
  exit 1
fi

# Main validation via Python
"$PY" -c "
import re, sys

with open('$FILE_PY', 'r') as f:
    content = f.read()
    lines = content.splitlines()

errors = []
warnings = []

# Strip comments to get effective content
effective_lines = []
in_block_comment = False
for line in lines:
    stripped = line.strip()
    if in_block_comment:
        if '*/' in stripped:
            in_block_comment = False
        continue
    if stripped.startswith('/*'):
        if '*/' not in stripped:
            in_block_comment = True
        continue
    if stripped.startswith('//') or stripped == '':
        continue
    effective_lines.append(stripped)

effective_content = '\n'.join(effective_lines)

# If there is effective (non-comment) content, check for SpEL patterns
spel_patterns = [
    r'aggregate\s*\(',
    r'query\s*\(',
    r'\.sum\s*\(',
    r'\.count\s*\(',
    r'\.avg\s*\(',
    r'\.min\s*\(',
    r'\.max\s*\(',
    r'\.percentile\s*\(',
    r'\.abs\s*\(',
    r'\.backTo\s*\(',
    r'\.where\s*\(',
    r'\.allCustomers\s*\(',
    r'\.perCategoryScope\s*\(',
    r'\.groupByTimeUnit\s*\(',
    r'\.from\s*\(',
    r'equal\s*\(',
    r'different\s*\(',
    r'greater\s*\(',
    r'greaterOrEqual\s*\(',
    r'less\s*\(',
    r'lessOrEqual\s*\(',
    r'\band\s*\(',
    r'\bor\s*\(',
    r'#\w+',                         # threshold references like #seg_4
    r'transaction\.',
    r'customer\.',
    r'contract\.',
    r'operation\.',
    r'getRiskEntityValue\s*\(',
    r'getVariable\s*\(',
    r'\.contains\s*\(',
]

if effective_content:
    matched_patterns = []
    for pat in spel_patterns:
        if re.search(pat, effective_content):
            matched_patterns.append(pat)

    if not matched_patterns:
        errors.append('No SpEL DSL patterns found in effective content')
        errors.append('Expected patterns like: aggregate(), query(), .sum(), .backTo(), #threshold, transaction.*, customer.*, getRiskEntityValue(), etc.')
else:
    # File is all comments -- this is acceptable (metadata-only or documentation file)
    pass

# Check for naming convention in comments
name_match = re.search(r'//\s*(?:Rule|Scenario|Name):\s*([\w-]+)', content, re.IGNORECASE)
if name_match:
    name = name_match.group(1)
    if re.match(r'^(KYC-RSK|BIZ-\w+|SCR|SCN)-\d{3}', name):
        pass  # valid
    else:
        warnings.append(f'Rule/scenario name \"{name}\" may not follow naming convention (KYC-RSK-NNN, BIZ-XX-NNN, SCR-NNN, SCN-NNN)')

# Check parentheses balance in effective content
if effective_content:
    parens = effective_content.count('(') - effective_content.count(')')
    if parens != 0:
        errors.append(f'Unbalanced parentheses: {\"missing )\" if parens > 0 else \"extra )\"} (off by {abs(parens)})')

# Null-safety check: warn when #threshold variables are compared without null guard
# REIS engine throws NPE if a threshold is null when used in a comparison
if effective_content:
    # Find all threshold variables used in comparisons
    comparison_vars = set(re.findall(r'(#\w+)\s*(?:[><=!]+|>=|<=)', effective_content))
    comparison_vars |= set(re.findall(r'(?:[><=!]+|>=|<=)\s*(#\w+)', effective_content))
    # Also match functional comparisons: greaterOrEqual(#var, ...) or aggregate().sum() >= #var
    comparison_vars |= set(re.findall(r'(?:greater|less|greaterOrEqual|lessOrEqual|equal|different)\s*\(\s*(#\w+)', effective_content))

    for var in sorted(comparison_vars):
        null_check_pattern = rf'{re.escape(var)}\s*!=\s*null'
        if not re.search(null_check_pattern, effective_content):
            warnings.append(f'Threshold {var} used in comparison without null guard ({var} != null)')

# Report results
for w in warnings:
    print(f'WARN: {w}')

if errors:
    for e in errors:
        print(f'FAIL: {e}')
    sys.exit(1)
else:
    # Count what we found
    has_aggregate = bool(re.search(r'aggregate\s*\(', effective_content)) if effective_content else False
    has_monitoring = bool(re.search(r'#\w+.*[><=]', effective_content)) if effective_content else False
    has_risk_lookup = bool(re.search(r'getRiskEntityValue', effective_content)) if effective_content else False

    parts = []
    if has_aggregate:
        parts.append('aggregate queries')
    if has_monitoring:
        parts.append('threshold comparisons')
    if has_risk_lookup:
        parts.append('risk entity lookups')
    if not effective_content:
        parts.append('metadata/comments only')

    detail = ', '.join(parts) if parts else 'SpEL expressions'
    print(f'PASS: Valid REIS SpEL DSL ({detail})')
" 2>/dev/null || ERRORS=$((ERRORS + 1))

echo "================================================"
if [ $ERRORS -eq 0 ]; then
  echo "VALIDATION PASSED"
  exit 0
else
  echo "VALIDATION FAILED ($ERRORS errors)"
  exit 1
fi
