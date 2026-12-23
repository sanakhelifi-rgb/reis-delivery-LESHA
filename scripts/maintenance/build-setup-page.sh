#!/usr/bin/env bash
# ============================================================
# Build project-setup.html from template + catalogue
# ============================================================
# Converts reference-catalogue.yaml → JSON and injects it into
# project-setup.html.tpl to produce project-setup.html.
#
# Prerequisites: python3, pyyaml
# Usage: ./scripts/maintenance/build-setup-page.sh
# ============================================================


# ── Python interpreter ───────────────────────────────────────────────────────
# Not `python3`: on Windows (Git Bash / MSYS) that name is usually the Microsoft
# Store stub, which prints "Python was not found" and exits 9009 — so this script
# died on its first line for a consultant on Windows, which is most of them.
# Resolve a real interpreter once and use "$PY" everywhere below.
PY="$(command -v "$PY" 2>/dev/null || true)"
if [ -n "$PY" ] && ! "$PY" -c '' >/dev/null 2>&1; then PY=""; fi   # Store stub: exists, does nothing
[ -z "$PY" ] && PY="$(command -v python 2>/dev/null || true)"
[ -z "$PY" ] && PY="$(command -v py 2>/dev/null || true)"
if [ -z "$PY" ]; then
  echo "ERROR: no working Python found (tried python3, python, py)." >&2
  echo "       Install Python 3.10+ and make sure it is on PATH." >&2
  exit 1
fi

set -euo pipefail
cd "$(git rev-parse --show-toplevel)"

CATALOGUE="reference-catalogue.yaml"
TEMPLATE="project-setup.html.tpl"
OUTPUT="project-setup.html"

if [ ! -f "$CATALOGUE" ]; then
  echo "ERROR: $CATALOGUE not found" >&2
  exit 1
fi

if [ ! -f "$TEMPLATE" ]; then
  echo "ERROR: $TEMPLATE not found" >&2
  exit 1
fi

echo "Converting $CATALOGUE → JSON..."
CATALOGUE_JSON=$("$PY" -c "
import yaml, json, sys
with open('$CATALOGUE') as f:
    data = yaml.safe_load(f)
json.dump(data, sys.stdout, ensure_ascii=False)
")

echo "Injecting into $TEMPLATE → $OUTPUT..."
# Replace the placeholder in the template
"$PY" -c "
import sys
with open('$TEMPLATE') as f:
    tpl = f.read()
catalogue_json = sys.stdin.read()
output = tpl.replace('/* __CATALOGUE_JSON__ */', catalogue_json)
with open('$OUTPUT', 'w') as f:
    f.write(output)
" <<< "$CATALOGUE_JSON"

echo "Built $OUTPUT successfully ($(wc -c < "$OUTPUT" | tr -d ' ') bytes)"
