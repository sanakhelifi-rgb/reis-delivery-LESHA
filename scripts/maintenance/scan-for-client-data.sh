#!/usr/bin/env bash
# ============================================================================
# Scan a template/bundle for anything belonging to a client engagement.
# ============================================================================
#
# WHY IT IS THIS BROAD
#   The first version of this check grepped text files for two strings —
#   "meditbank" and "mediterranean bank" — and reported the bundle clean. It
#   was not. What it missed, all of it real:
#
#     * the client's ABBREVIATION. Their own documents said "MIB" and "MB-",
#       never the full name, so 16 MB of approved internal compliance policy
#       PDFs sat in .claude/knowledge/ and scanned clean.
#     * BINARY content. PDFs, XLSX and DOCX are compressed; a plain grep for a
#       name inside them finds nothing.
#     * the JURISDICTION. `regulatory-requirements-libya.md` names no client
#       and identifies them completely.
#     * dated delivery artifacts — `MB- KICK-OFF - 25032026.pptx`,
#       `Vneuron_Reis_KYC_AML_Planning_17062026.xlsx`.
#     * real PEOPLE, as assignee initials in framework examples.
#
#   So: match on NAMES, ABBREVIATIONS, JURISDICTIONS and PEOPLE; check
#   FILENAMES as well as content; and treat every PDF/XLSX/DOCX/PPTX outside a
#   known product-reference path as suspect until a human clears it.
#
# EXIT
#   0 clean · 1 findings to review
#
# USAGE
#   bash scripts/maintenance/scan-for-client-data.sh [dir]     # default: repo root
# ============================================================================
set -uo pipefail

_find_repo_root() {
  local d="$1"
  while [ "$d" != "/" ] && [ -n "$d" ]; do
    if [ -f "$d/CLAUDE.md" ] && [ -d "$d/.claude" ]; then printf '%s' "$d"; return 0; fi
    d="$(dirname "$d")"
  done
  return 1
}
TARGET="${1:-$(_find_repo_root "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)")}"
[ -d "$TARGET" ] || { echo "ERROR: not a directory: $TARGET" >&2; exit 1; }

# ── What counts as client-identifying ────────────────────────────────────────
# Add a past engagement's tokens here rather than replacing the previous ones:
# a template is handed on repeatedly, and each round leaves its own traces.
NAMES='meditbank|mediterranean bank'          # noqa: client-pattern
ABBREV='\bMIB\b|\bMB[-_]'                     # noqa: client-pattern
# MB- and MB_ only: those are filename prefixes. Matching 'MB ' too flagged the
# phrase "16 MB of" in a neighbouring script — a size unit, not a client.
PLACES='libya|tripoli|benghazi'               # noqa: client-pattern
PEOPLE='hamza|belhassen|oumayma|jaffeli|molka|thabet|khammessi|elabed|khelifi|ayadi'  # noqa: client-pattern
ALL="$NAMES|$ABBREV|$PLACES|$PEOPLE"

# Paths that legitimately hold product reference material with mixed content.
PRODUCT_REF='\.claude/knowledge/(kyc|tm|ts)-reference/|\.claude/knowledge/(api|db)-reference/'

# Referential DATA files list every country and currency in the world, so a
# jurisdiction name in one of them is the data doing its job — the Libyan Dinar
# in a currency table is not a client trace. NAMES / ABBREV / PEOPLE still apply
# to these files; only PLACES is expected. (Do not widen this to all CSVs: a
# client's customer extract is also a CSV.)
REFERENTIAL_DATA='REF_[A-Z_]+\.csv|high-risk-countries\.csv|countries[a-z-]*\.csv|[a-z-]*country[a-z-]*\.csv'

# This scanner names the patterns in its own header, by necessity.
SELF="scripts/maintenance/scan-for-client-data.sh"

FINDINGS=0
_report() { FINDINGS=$((FINDINGS+1)); printf '  %s\n' "$1"; }

echo ""
echo "  Scanning $TARGET"
echo "  ────────────────────────────────────────────────────────────"

# 1 ── FILENAMES ─────────────────────────────────────────────────────────────
echo ""
echo "  [1] filenames"
hits=0
# Match the path RELATIVE to the target. Grepping the absolute path means the
# directory you happen to scan INTO decides the result: bundling into
# ~/tmp/<old-client>-template/ made every one of 567 files a "finding".
while IFS= read -r rel; do
  [ -n "$rel" ] || continue
  [ "$rel" = "$SELF" ] && continue
  _report "name: $rel"; hits=1
done < <(cd "$TARGET" && find . -type f | sed 's|^\./||' | grep -Ei "$ALL" || true)
[ "$hits" -eq 0 ] && echo "      ok"

# 2 ── TEXT CONTENT ──────────────────────────────────────────────────────────
echo ""
echo "  [2] text content"
hits=0
while IFS= read -r f; do
  [ -n "$f" ] || continue
  rel="${f#"$TARGET"/}"
  [ "$rel" = "$SELF" ] && continue
  # a referential data file may name a jurisdiction; it may not name a client
  if printf '%s' "$rel" | grep -qE "$REFERENTIAL_DATA"; then
    grep -iE "$NAMES|$ABBREV|$PEOPLE" "$f" >/dev/null 2>&1 || continue
  fi
  # a deliberate fixture marks its own line; a file is only a finding if it has
  # a matching line WITHOUT that marker
  grep -iE "$ALL" "$f" 2>/dev/null | grep -qv 'noqa: client-pattern' || continue
  _report "text: $rel"; hits=1
done < <(grep -rl -iE "$ALL" "$TARGET" \
           --include='*.md' --include='*.yaml' --include='*.yml' --include='*.json' \
           --include='*.py' --include='*.sh' --include='*.txt' --include='*.html' \
           --include='*.xml' --include='*.csv' 2>/dev/null || true)
[ "$hits" -eq 0 ] && echo "      ok"

# 3 ── BINARIES / OFFICE DOCUMENTS ───────────────────────────────────────────
# grep cannot see inside these. Anything outside a product-reference path is
# reported for a human to clear — a client deliverable is far likelier here
# than a framework asset.
echo ""
echo "  [3] documents outside product-reference paths"
hits=0
while IFS= read -r f; do
  [ -n "$f" ] || continue
  rel="${f#"$TARGET"/}"
  printf '%s' "$rel" | grep -qE "$PRODUCT_REF" && continue
  case "$rel" in
    *sfd-templates/*)  continue ;;   # the blank Olfa templates: product
    *tools/*/data/*)   continue ;;   # qcheck's bundled reference templates
    *test-samples/*)   continue ;;   # validator fixtures
    docs/WBS_REIS.xlsx) continue ;;  # the WBS master
  esac
  _report "doc: $rel"; hits=1
done < <(find "$TARGET" -type f \( -iname '*.pdf' -o -iname '*.xlsx' -o -iname '*.xls' \
           -o -iname '*.docx' -o -iname '*.doc' -o -iname '*.pptx' -o -iname '*.ppt' \) 2>/dev/null || true)
[ "$hits" -eq 0 ] && echo "      ok"

# 4 ── ENGAGEMENT DATA THAT SHOULD NOT EXIST IN A TEMPLATE ───────────────────
echo ""
echo "  [4] engagement state"
hits=0
for p in PROJECT.yaml project-manifest.json reis-quality-toolkit modules \
         .claude/settings.json .mcp.local.json; do
  [ -e "$TARGET/$p" ] && { _report "present: $p"; hits=1; }
done
# filled credentials
if [ -f "$TARGET/.claude/settings.local.json" ]; then
  filled=$("${PY:-python}" - "$TARGET/.claude/settings.local.json" <<'PYEOF' 2>/dev/null || echo ""
import json,sys
try: e=json.load(open(sys.argv[1],encoding="utf-8")).get("env",{})
except Exception: sys.exit(0)
print(",".join(k for k,v in e.items() if v))
PYEOF
)
  [ -n "$filled" ] && { _report "settings.local.json has values: $filled"; hits=1; }
fi
# TODO.md still carrying a delivery record
if [ -f "$TARGET/TODO.md" ]; then
  done_n=$(grep -c '^|.*\[x\]' "$TARGET/TODO.md" 2>/dev/null) || done_n=0
  [ "$done_n" -gt 0 ] && { _report "TODO.md has $done_n completed task row(s)"; hits=1; }
fi
# secrets
while IFS= read -r f; do
  [ -n "$f" ] || continue
  _report "secret-ish file: ${f#"$TARGET"/}"; hits=1
done < <(find "$TARGET" -type f \( -name '.env' -o -name '*.pem' -o -name '*.key' \) 2>/dev/null || true)
[ "$hits" -eq 0 ] && echo "      ok"

echo ""
echo "  ────────────────────────────────────────────────────────────"
if [ "$FINDINGS" -eq 0 ]; then
  echo "  CLEAN — nothing client-shaped found."
  echo ""
  exit 0
fi
echo "  $FINDINGS finding(s). Review each before handing this over."
echo "  A legitimate framework file that trips a pattern can be marked with"
echo "  '# noqa: client-pattern' on the offending line."
echo ""
exit 1
