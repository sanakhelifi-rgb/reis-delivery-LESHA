#!/usr/bin/env bash
# verify-setup.sh — Pre-flight check for REIS delivery template
# Run this after cloning the repo to verify your environment is ready.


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

# Resolve a Python that actually RUNS. On Windows `"$PY"` is a Microsoft Store
# stub that exits non-zero, so testing the NAME is not enough — execute it.
# Same failure the validators had: it made this verifier die at section 2.
PY=""
for _c in "$PY" python py; do
  if command -v "$_c" >/dev/null 2>&1 && "$_c" -c "import sys" >/dev/null 2>&1; then
    PY="$_c"; break
  fi
done

PASS=0
WARN=0
FAIL=0

pass() { echo "  [OK]  $1"; ((++PASS)); }
warn() { echo "  [!!]  $1"; ((++WARN)); }
fail() { echo "  [XX]  $1"; ((++FAIL)); }

echo "==========================================="
echo "  REIS Delivery Template — Setup Verifier"
echo "==========================================="
echo ""

# ── 1. Required files ──
echo "1. Required files"
for f in PROJECT.yaml TODO.md CLAUDE.md reference-catalogue.yaml .mcp.json; do
  if [ -f "$f" ]; then pass "$f exists"; else fail "$f is MISSING"; fi
done
echo ""

# ── 2. Python ──
echo "2. Python"
if [ -n "$PY" ]; then
  PY_VER=$("$PY" --version 2>&1 | grep -oE '[0-9]+\.[0-9]+')
  PY_MAJOR=$(echo "$PY_VER" | cut -d. -f1)
  PY_MINOR=$(echo "$PY_VER" | cut -d. -f2)
  if [ "$PY_MAJOR" -ge 3 ] && [ "$PY_MINOR" -ge 10 ]; then
    pass "Python $PY_VER (>= 3.10)"
  else
    warn "Python $PY_VER found — 3.10+ recommended"
  fi
else
  fail "Python 3 not found"
fi

# Check key Python packages
for pkg in yaml psycopg2; do
  if "$PY" -c "import $pkg" 2>/dev/null; then
    pass "Python package '$pkg' available"
  else
    warn "Python package '$pkg' not installed (needed for some scripts)"
  fi
done
echo ""

# ── 3. Java ──
echo "3. Java"
if command -v java &>/dev/null; then
  JAVA_VER=$(java -version 2>&1 | head -1 | grep -oE '[0-9]+' | head -1)
  if [ "$JAVA_VER" -ge 17 ]; then
    pass "Java $JAVA_VER (>= 17)"
  else
    warn "Java $JAVA_VER found — 17+ required for reis-aml MCP server"
  fi
else
  warn "Java not found (needed for reis-aml MCP server)"
fi

# Check AML JAR
if ls .claude/bin/reis-aml-mcp-*.jar &>/dev/null; then
  pass "REIS AML MCP JAR found in .claude/bin/"
else
  warn "REIS AML MCP JAR not found in .claude/bin/"
fi
echo ""

# ── 4. Node.js / npx ──
echo "4. Node.js"
if command -v npx &>/dev/null; then
  pass "npx available ($(npx --version 2>/dev/null || echo 'unknown version'))"
else
  warn "npx not found (needed for Playwright and Postman MCP servers)"
fi
echo ""

# ── 5. Database ──
echo "5. Database connectivity"
if [ -n "${DATABASE_URL:-}" ]; then
  pass "DATABASE_URL is set"
  if "$PY" -c "import psycopg2; psycopg2.connect('$DATABASE_URL').close()" 2>/dev/null; then
    pass "Database connection successful"
  else
    warn "DATABASE_URL is set but connection failed — check credentials and network"
  fi
else
  warn "DATABASE_URL not set (needed for config-loader.py and MCP delivery-db)"
fi
echo ""

# ── 6. MCP servers ──
echo "6. MCP configuration"
if [ -f ".mcp.json" ]; then
  pass ".mcp.json exists"
  # Check for hardcoded paths
  if grep -q "/Users/" .mcp.json 2>/dev/null; then
    warn ".mcp.json contains hardcoded user paths — should use portable commands"
  else
    pass ".mcp.json uses portable commands"
  fi
fi

if [ -f ".claude/settings.local.json" ]; then
  pass ".claude/settings.local.json exists"
else
  warn ".claude/settings.local.json not found — copy from .claude/settings.local.json.example"
fi
echo ""

# ── 7. Git ──
echo "7. Git"
if git rev-parse --is-inside-work-tree &>/dev/null; then
  pass "Git repository initialized"
  BRANCH=$(git branch --show-current 2>/dev/null || echo "unknown")
  pass "Current branch: $BRANCH"
else
  fail "Not a git repository"
fi
echo ""

# ── 8. Project initialization ──
echo "8. Project state"
if [ -d "modules" ] && [ "$(ls -A modules 2>/dev/null)" ]; then
  pass "modules/ directory exists and is populated"
  for mod in kyc tm ts; do
    if [ -d "modules/$mod" ]; then
      pass "modules/$mod/ initialized"
    fi
  done
else
  warn "modules/ is empty — run scripts/run/init-project.sh to initialize"
fi
echo ""

# ── Summary ──
echo "==========================================="
echo "  Results: $PASS passed, $WARN warnings, $FAIL failures"
echo "==========================================="

if [ $FAIL -gt 0 ]; then
  echo ""
  echo "  Fix the failures above before starting work."
  exit 1
elif [ $WARN -gt 0 ]; then
  echo ""
  echo "  Warnings are non-blocking but may limit some features."
  exit 0
else
  echo ""
  echo "  Environment is ready!"
  exit 0
fi
