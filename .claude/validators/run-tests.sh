#!/bin/bash
# Runs all validator tests against valid and invalid samples
# Usage: ./run-tests.sh
# Exit code: 0 if all tests behave as expected, 1 if any test misbehaves

set -o pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
SAMPLES_DIR="$SCRIPT_DIR/test-samples"
PASS=0
FAIL=0

check() {
  local label=$1
  local validator=$2
  local file=$3
  local expect=$4  # "pass" or "fail"

  "$SCRIPT_DIR/$validator" "$file" > /dev/null 2>&1
  local rc=$?

  if [ "$expect" = "pass" ] && [ $rc -eq 0 ]; then
    echo "  OK  $label (expected PASS, got PASS)"
    PASS=$((PASS + 1))
  elif [ "$expect" = "fail" ] && [ $rc -ne 0 ]; then
    echo "  OK  $label (expected FAIL, got FAIL)"
    PASS=$((PASS + 1))
  else
    echo "  ERR $label (expected ${expect^^}, got $([ $rc -eq 0 ] && echo PASS || echo FAIL))"
    FAIL=$((FAIL + 1))
  fi
}

echo "================================================"
echo "  Validator Test Suite"
echo "================================================"
echo ""

# -- FormIO --
echo "[validate-formio.sh]"
check "Reference form (fiche-pp-s)" validate-formio.sh "$SCRIPT_DIR/../knowledge/kyc-reference/forms/fiche-pp-s.formio.json" pass
check "Broken JSON" validate-formio.sh "$SAMPLES_DIR/formio/invalid/broken-json.formio.json" fail
check "Missing components" validate-formio.sh "$SAMPLES_DIR/formio/invalid/missing-components.formio.json" fail
check "Duplicate keys" validate-formio.sh "$SAMPLES_DIR/formio/invalid/duplicate-keys.formio.json" fail
echo ""

# -- BPMN --
echo "[validate-bpmn.sh]"
check "Valid workflow" validate-bpmn.sh "$SAMPLES_DIR/bpmn/valid/simple-workflow.bpmn20.xml" pass
check "Broken XML" validate-bpmn.sh "$SAMPLES_DIR/bpmn/invalid/broken-xml.bpmn20.xml" fail
check "Missing end event" validate-bpmn.sh "$SAMPLES_DIR/bpmn/invalid/missing-end-event.bpmn20.xml" fail
echo ""

# -- DSL --
echo "[validate-dsl.sh]"
check "Valid scenario" validate-dsl.sh "$SCRIPT_DIR/../templates/dsl/base-scenarios.scenario.dsl" pass
check "Valid risk scoring" validate-dsl.sh "$SCRIPT_DIR/../templates/dsl/kyc-risk-scoring.rule.dsl" pass
check "Old block syntax" validate-dsl.sh "$SAMPLES_DIR/dsl/invalid/old-block-syntax.dsl" fail
check "Unbalanced parens" validate-dsl.sh "$SAMPLES_DIR/dsl/invalid/unbalanced-parens.dsl" fail
echo ""

# -- JRXML --
echo "[validate-jrxml.sh]"
check "Reference AML report" validate-jrxml.sh "$SCRIPT_DIR/../knowledge/tm-reference/reports/catalogue-fr/RP_AML_1.jrxml" pass
check "Reference KYC report" validate-jrxml.sh "$SCRIPT_DIR/../knowledge/kyc-reference/reports/catalogue-fr/RP_KYC_1.jrxml" pass
check "Missing bands" validate-jrxml.sh "$SAMPLES_DIR/jrxml/invalid/missing-bands.jrxml" fail
echo ""

# -- Mapping --
echo "[validate-mapping.sh]"
check "Reference customer mapping" validate-mapping.sh "$SCRIPT_DIR/../templates/mappings/customer.mapping.yaml" pass
check "Missing fields section" validate-mapping.sh "$SAMPLES_DIR/mapping/invalid/missing-fields.mapping.yaml" fail
echo ""

# -- YAML --
echo "[validate-yaml.sh]"
check "Reference scenario YAML" validate-yaml.sh "$SCRIPT_DIR/../knowledge/tm-reference/scenarios/lot1_cash/Esp_CH_R_Reg.yaml" pass
check "Broken YAML syntax" validate-yaml.sh "$SAMPLES_DIR/yaml/invalid/broken-syntax.yaml" fail
echo ""

# -- Summary --
TOTAL=$((PASS + FAIL))
echo "================================================"
echo "  Results: $PASS/$TOTAL passed"
if [ $FAIL -gt 0 ]; then
  echo "  $FAIL test(s) MISBEHAVED"
  exit 1
else
  echo "  All tests behaved as expected"
  exit 0
fi
