#!/bin/bash
# ============================================================
# PostToolUse Hook: Auto-Validate Config Files
# ============================================================
# Runs the appropriate validator after a config file is written.
# Matches file extensions to validator scripts.
# ============================================================

INPUT=$(cat)
FILE_PATH=$(echo "$INPUT" | jq -r '.tool_input.file_path // .tool_input.filePath // empty' 2>/dev/null)

# If we couldn't extract a file path, skip
if [ -z "$FILE_PATH" ]; then
  exit 0
fi

# Only validate files under modules/*/config/
if [[ "$FILE_PATH" != *"modules/"*"/config/"* ]]; then
  exit 0
fi

# Resolve validator script directory
SCRIPT_DIR="$(cd "$(dirname "$0")/.." && pwd)/validators"

# Match file extension to validator
case "$FILE_PATH" in
  *.formio.json)
    if [ -x "$SCRIPT_DIR/validate-formio.sh" ]; then
      echo "Auto-validating FormIO: $FILE_PATH"
      "$SCRIPT_DIR/validate-formio.sh" "$FILE_PATH"
    fi
    ;;
  *.bpmn20.xml)
    if [ -x "$SCRIPT_DIR/validate-bpmn.sh" ]; then
      echo "Auto-validating BPMN: $FILE_PATH"
      "$SCRIPT_DIR/validate-bpmn.sh" "$FILE_PATH"
    fi
    ;;
  *.dsl|*.scenario.dsl|*.rule.dsl)
    if [ -x "$SCRIPT_DIR/validate-dsl.sh" ]; then
      echo "Auto-validating DSL: $FILE_PATH"
      "$SCRIPT_DIR/validate-dsl.sh" "$FILE_PATH"
    fi
    ;;
  *.mapping.yaml)
    if [ -x "$SCRIPT_DIR/validate-mapping.sh" ]; then
      echo "Auto-validating Mapping: $FILE_PATH"
      "$SCRIPT_DIR/validate-mapping.sh" "$FILE_PATH"
    fi
    ;;
  *.jrxml)
    if [ -x "$SCRIPT_DIR/validate-jrxml.sh" ]; then
      echo "Auto-validating JRXML: $FILE_PATH"
      "$SCRIPT_DIR/validate-jrxml.sh" "$FILE_PATH"
    fi
    ;;
  *.yaml|*.yml)
    if [ -x "$SCRIPT_DIR/validate-yaml.sh" ]; then
      echo "Auto-validating YAML: $FILE_PATH"
      "$SCRIPT_DIR/validate-yaml.sh" "$FILE_PATH"
    fi
    ;;
esac

# Always allow the action to proceed -- validation is informational
exit 0
