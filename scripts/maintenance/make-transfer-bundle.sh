#!/usr/bin/env bash
# ============================================================================
# Produce a CLEAN copy of this repo to hand to another delivery team.
# ============================================================================
#
# WHY THIS EXISTS
#   Handing over a working repo by copying the folder ships the current
#   engagement with it. Verified on this repo, all of it invisible until you
#   look: PROJECT.yaml naming the client, TODO.md carrying that delivery's
#   finished task log and completion entries, the client's own spec workbooks
#   under .claude/knowledge/*/specs/, filled SFDs under docs/deliverables/, and
#   the qcheck workspace with its outputs and .env.
#
#   That is one client's data reaching another client's team. It is also
#   confusing on its own terms: the new consultant opens TODO.md and finds
#   somebody else's project already done.
#
# WHAT SHIPS
#   The framework: .claude/ (plugins, skills, commands, rules, knowledge
#   REFERENCE material), scripts/, docs/ guides, TODO.md as a clean WBS, and a
#   PROJECT.yaml stripped back to placeholders.
#
# WHAT DOES NOT
#   Anything belonging to an engagement — see EXCLUDE below. When in doubt the
#   rule is: if it names a client, it stays.
#
# USAGE
#   bash scripts/maintenance/make-transfer-bundle.sh ../reis-delivery-template
#   bash scripts/maintenance/make-transfer-bundle.sh ../out --keep-git    # keep history
# ============================================================================
set -euo pipefail

DEST="${1:-}"
KEEP_GIT="${2:-}"
if [ -z "$DEST" ]; then
  echo "usage: bash scripts/maintenance/make-transfer-bundle.sh <destination-dir> [--keep-git]" >&2
  exit 1
fi
# Repo root, found by MARKER not by depth. This script used to assume it sat
# one level under the root ("$SCRIPT_DIR/.."); moving it into scripts/run/ made
# that resolve to scripts/ and the script then ran against the wrong directory.
# Walking up to a known marker survives any future reshuffle.
_find_repo_root() {
  local d="$1"
  while [ "$d" != "/" ] && [ -n "$d" ]; do
    if [ -f "$d/CLAUDE.md" ] && [ -d "$d/.claude" ]; then printf '%s' "$d"; return 0; fi
    d="$(dirname "$d")"
  done
  return 1
}
SRC="$(_find_repo_root "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)")" || {
  echo "ERROR: could not locate the repo root to copy from." >&2
  exit 1
}
if [ -e "$DEST" ] && [ -n "$(ls -A "$DEST" 2>/dev/null)" ]; then
  echo "ERROR: $DEST exists and is not empty. Refusing to overwrite." >&2
  exit 1
fi
mkdir -p "$DEST"
DEST="$(cd "$DEST" && pwd)"

# ── What never leaves this repo ──────────────────────────────────────────────
EXCLUDE=(
  '.git'                       # unless --keep-git
  '__pycache__' '*.pyc' '*.pyo' '.pytest_cache'
  # -- engagement data --------------------------------------------------------
  'reis-quality-toolkit'       # the client's qcheck workspace: config, outputs, .env
  'modules'                    # generated per project by init-project.sh
  'docs/deliverables'          # filled SFDs, install reports, signed deliverables
  'docs/drafts'
  'docs/dashboards'
  '.claude/knowledge/kyc-reference/specs'   # the CLIENT's own spec workbooks
  '.claude/knowledge/tm-reference/specs'
  '.claude/knowledge/ts-reference/specs'
  # The client's own policy documents: approved internal AML/CFT, sanctions and
  # customer-risk-methodology policy PDFs — 16 MB of them — lived here and
  # scanned clean, because their filenames and README used only the client's
  # abbreviation. Reference material ships; documents RECEIVED
  # FROM a client never do.
  '.claude/knowledge/regulatory-sources'
  'project-manifest.json'      # the previous project's setup answers
  '.claude/projects'           # per-repo Claude memory: notes about THIS delivery
  '.ruff_cache' '.mypy_cache'
  # Loose client documents that landed in the knowledge base. Reference material
  # (schemas, catalogues, product guides) ships; anything naming a client does not.
  '*Mediterranean Bank*' '*MEDITBANK*' '*Technical Proposal*'   # noqa: client-pattern
  # -- machine / secrets ------------------------------------------------------
  # NOTE: `.mcp.json` is NOT excluded. It was, and that was wrong: it declares
  # the MCP servers the whole grounding workflow depends on (delivery-db,
  # reis-aml, atlassian, playwright) and contains NO secrets — every credential
  # is a `${VAR}` reference resolved from settings.local.json. Its only literals
  # are Vneuron's own Atlassian URLs, shared by every delivery. Ship it.
  '.claude/settings.local.json'   # the secrets themselves: never
  '.claude/settings.json'
  '.env' '*.env'
  '.playwright-mcp'
  'aggjar'
  '*.sample-data.*'
)
[ "$KEEP_GIT" = "--keep-git" ] && EXCLUDE=("${EXCLUDE[@]/.git}")

TAR_EXCL=()
for e in "${EXCLUDE[@]}"; do [ -n "$e" ] && TAR_EXCL+=(--exclude="$e"); done

echo "  copying framework ..."
( cd "$SRC" && tar -cf - "${TAR_EXCL[@]}" . ) | ( cd "$DEST" && tar -xf - )

# ── Folders that ship as STRUCTURE ONLY ──────────────────────────────────────
# These hold the engagement's own documents, so their CONTENTS never travel —
# but their SHAPE is part of the framework. A consultant should find the phase
# folders already laid out and drop deliverables into them, not invent a
# convention per project (and `docs/deliverables/README.md` documents exactly
# this layout, so shipping the doc without the folders would be odd).
#
# The tree is DERIVED from the source rather than hard-coded, so it cannot drift
# out of sync when a phase folder is added or renamed here.
#
# A whitelist of framework files inside them still ships, with client names
# scrubbed: they describe the structure, not the client's data.
STRUCTURE_ONLY=( 'docs/deliverables' 'docs/drafts' 'docs/dashboards' )
STRUCTURE_KEEP=( 'docs/deliverables/README.md' )

echo "  laying out empty deliverable folders ..."
for base in "${STRUCTURE_ONLY[@]}"; do
  [ -d "$SRC/$base" ] || continue
  while IFS= read -r d; do
    rel="${d#"$SRC"/}"
    mkdir -p "$DEST/$rel"
    # .gitkeep so the layout survives a commit — git does not track empty dirs
    printf '# Structure ships with the template; contents are per-engagement.
'       > "$DEST/$rel/.gitkeep"
  done < <(find "$SRC/$base" -type d)
done
for f in "${STRUCTURE_KEEP[@]}"; do
  [ -f "$SRC/$f" ] || continue
  mkdir -p "$DEST/$(dirname "$f")"
  cp "$SRC/$f" "$DEST/$f"
  # the doc is framework, but its title names the engagement it was written for
  "${PY:-python}" - "$DEST/$f" <<'PYEOF'
import re, sys
from pathlib import Path
p = Path(sys.argv[1])
t = p.read_text(encoding="utf-8")
t = re.sub(r'(?i)mediterranean bank', '<Client Name>', t)   # noqa: client-pattern
t = re.sub(r'(?i)meditbank', '<CLIENT>', t)                 # noqa: client-pattern
t = re.sub(r'PRJ-\d{4}-\d+', 'PRJ-YYYY-NNN', t)
p.write_text(t, encoding="utf-8")
PYEOF
  echo "      kept $f (client names scrubbed)"
done

# ── Reset the project identity to placeholders ───────────────────────────────
# PROJECT.yaml is regenerated by init-project.sh anyway, but shipping the old
# client's name invites someone to just edit it in place and miss a field.
if [ -f "$DEST/PROJECT.yaml" ]; then
  rm -f "$DEST/PROJECT.yaml"
  echo "  PROJECT.yaml removed — init-project.sh writes a fresh one for the new client"
fi

# ── An empty settings.local.json to fill in ──────────────────────────────────
# The file is gitignored, so it can never arrive from a copy — and without it
# every `${VAR}` in .mcp.json resolves to nothing and every MCP server fails to
# start, which reads like a broken template rather than a missing step.
# So: ship the SHAPE with no values. Keys present, blank, in the order .mcp.json
# consumes them, so filling it in is obvious and `verify-setup.sh` can see it.
SETTINGS="$DEST/.claude/settings.local.json"
if [ ! -f "$SETTINGS" ]; then
  mkdir -p "$(dirname "$SETTINGS")"
  cat > "$SETTINGS" <<'JSONEOF'
{
  "_comment_1": "FILL THIS IN. Machine- and engagement-specific; gitignored, never committed.",
  "_comment_2": "Every value here is referenced as ${NAME} from .mcp.json. Leave a key blank to disable that server.",
  "env": {
    "DATABASE_URL": "",
    "REIS_AML_MCP_JAR_PATH": "",
    "REIS_AML_DATASOURCE_URL": "",
    "REIS_AML_DATASOURCE_USERNAME": "",
    "REIS_AML_DATASOURCE_PASSWORD": "",
    "ATLASSIAN_USERNAME": "",
    "ATLASSIAN_API_TOKEN": "",
    "REIS_KYC_URL": "",
    "REIS_AML_URL": "",
    "REIS_BACKEND_URL": "",
    "REIS_TEST_USERNAME": "",
    "REIS_TEST_PASSWORD": "",
    "POSTMAN_API_KEY": ""
  },
  "permissions": { "allow": [] },
  "enableAllProjectMcpServers": false,
  "enabledMcpjsonServers": ["delivery-db", "reis-aml", "atlassian", "playwright"]
}
JSONEOF
  echo "  .claude/settings.local.json created — empty, gitignored, ready to fill"
fi

# ── TODO.md: keep the WBS, drop the delivery record ──────────────────────────
# Statuses and the completion log are THIS delivery's history. The task list
# itself is the framework and must survive.
if [ -f "$DEST/TODO.md" ]; then
  "${PY:-python}" - "$DEST/TODO.md" <<'PYEOF'
import re, sys
from pathlib import Path
p = Path(sys.argv[1]); out, in_log = [], False
for line in p.read_text(encoding="utf-8").splitlines(keepends=True):
    if re.match(r'^#+\s*.*Completion Log', line, re.I):
        in_log = True
        out.append(line)
        out.append("\n_Cleared for handover. Rows are added as tasks complete._\n\n")
        continue
    if in_log:
        if line.startswith("#"):            # next section: resume copying
            in_log = False
        elif line.lstrip().startswith("|"):  # a logged row: drop it
            continue
    # reset every status marker to not-started, and drop the assignee note
    line = re.sub(r'\|\s*\[[x~!]\][^|]*\|', '| [ ] |', line)
    # THE ARTIFACT COLUMN IS DELIVERY DATA, NOT FRAMEWORK. It names the files
    # one engagement produced — 'MB- KICK-OFF - 25032026.pptx',   # noqa: client-pattern
    # 'regulatory-requirements-libya.md', a dated planning workbook. Substituting  # noqa: client-pattern
    # the client name is not enough: the abbreviation, the jurisdiction and the
    # dates all survive it. So blank the column. Naming conventions live in
    # .claude/rules/naming-conventions.md, which ships.
    if re.match(r'^\|\s*\d+\s*\|', line) and line.rstrip().endswith('|'):
        cells = line.split('|')
        if len(cells) >= 9 and cells[-2].strip() not in ('', '--'):
            cells[-2] = ' -- '
            line = '|'.join(cells)
    # the footer records who last touched THIS delivery
    line = re.sub(r'\*\*Updated by:\*\*.*', '**Updated by:** --', line)
    line = re.sub(r'\*\*Last updated:\*\*.*', '**Last updated:** --', line)
    out.append(line)
p.write_text("".join(out), encoding="utf-8")
PYEOF
  echo "  TODO.md statuses reset, completion log cleared"
fi

# ── Verify nothing client-shaped survived ────────────────────────────────────
echo ""
echo "  running the client-data scan ..."
# The real scan, not a grep for one client's name — see the script's header for
# what a two-string grep missed. A finding does not abort the bundle: the copy
# is already made, and a human decides. But it is printed loudly.
if bash "$SRC/scripts/maintenance/scan-for-client-data.sh" "$DEST"; then
  :
else
  echo "  ⚠ the scan found something. Review it BEFORE handing this over."
fi

cat <<EOF

  Bundle ready: $DEST

  The receiving consultant then runs:
    1. bash scripts/run/init-project.sh          (writes PROJECT.yaml, creates modules/)
    2. edit .claude/settings.local.json      (DATABASE_URL + MCP servers)
    3. python -m pip install -r .claude/plugins/reis-quality-checks/requirements.txt
    4. ./qcheck doctor                       (must exit 0)
    5. /to-sfd-template                      (scaffolds reis-quality-toolkit/, builds the SFD)
EOF
