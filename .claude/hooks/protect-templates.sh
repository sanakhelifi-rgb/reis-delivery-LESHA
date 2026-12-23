#!/bin/bash
# ============================================================
# PreToolUse Hook: Protect Template Files
# ============================================================
# Blocks any write/edit to .claude/templates/ directory.
# Templates are read-only starting points -- copy to
# modules/{mod}/config/ before customizing.
# ============================================================

INPUT=$(cat)
FILE_PATH=$(echo "$INPUT" | jq -r '.tool_input.file_path // .tool_input.filePath // empty' 2>/dev/null)

# If we couldn't extract a file path, allow the action
if [ -z "$FILE_PATH" ]; then
  exit 0
fi

# Check if the file path is within .claude/templates/
if [[ "$FILE_PATH" == *".claude/templates/"* ]]; then
  echo "BLOCKED: Cannot modify files in .claude/templates/" >&2
  echo "Templates are read-only starting points." >&2
  echo "Copy the template to modules/{module}/config/ first, then customize the copy." >&2
  exit 2
fi

exit 0
