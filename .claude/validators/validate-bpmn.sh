#!/bin/bash
# Validates Activiti BPMN 2.0 workflow files
# Usage: ./validate-bpmn.sh <path-to-bpmn-file>

FILE=$1

if [ -z "$FILE" ]; then
  echo "Usage: ./validate-bpmn.sh <bpmn-file>"
  exit 1
fi

if [ ! -f "$FILE" ]; then
  echo "FAIL: File not found: $FILE"
  exit 1
fi

echo "Validating BPMN workflow: $FILE"
echo "================================================"

# Git Bash hands out MSYS paths (/c/Users/...) which NATIVE WINDOWS PYTHON CANNOT
# OPEN. Every check below then fails with "Invalid XML syntax" on a file that is
# perfectly valid — which is exactly why run-tests.sh reported its own valid
# fixture as failing. Normalise the path for Python; keep $FILE for messages.
FILE_PY="$FILE"
if command -v cygpath >/dev/null 2>&1; then
  FILE_PY="$(cygpath -m "$FILE" 2>/dev/null || echo "$FILE")"
fi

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

# 1. XML syntax validation
if ! "$PY" -c "import xml.etree.ElementTree as ET; ET.parse('$FILE_PY')" 2>/dev/null; then
  echo "FAIL: Invalid XML syntax"
  ERRORS=$((ERRORS + 1))
else
  echo "PASS: Valid XML syntax"
fi

# 2. BPMN structure validation
"$PY" -c "
import xml.etree.ElementTree as ET
import sys

ns = {
    'bpmn': 'http://www.omg.org/spec/BPMN/20100524/MODEL',
    'activiti': 'http://activiti.org/bpmn'
}

tree = ET.parse('$FILE_PY')
root = tree.getroot()

errors = []
warnings = []
# Defined up front so the summary below is printable even when there is no
# <process> at all. stderr is suppressed by the caller, so an unguarded NameError
# here would surface as 'VALIDATION FAILED (1 errors)' with nothing explaining it.
starts, ends, user_tasks, gateways = [], [], [], []

# Check for process element
processes = root.findall('.//bpmn:process', ns)
if not processes:
    errors.append('No <process> element found')
else:
    proc = processes[0]

    # Check start event
    starts = proc.findall('bpmn:startEvent', ns)
    if not starts:
        errors.append('No startEvent found')

    # Check end event
    ends = proc.findall('bpmn:endEvent', ns)
    if not ends:
        errors.append('No endEvent found')

    # User tasks.
    #
    # A MISSING formKey IS NOT AN ERROR. Some REIS steps are performed on a native
    # product screen rather than through a configured form — match processing and
    # match validation are the standard examples — and those userTasks correctly
    # carry no formKey. This check used to FAIL them, i.e. it rejected the way the
    # product actually works. Corrected 2026-08-03 against a running process.
    #
    # What IS an error is a task that can reach nobody: no candidateGroups AND no
    # assignee. That one really does sit in no queue.
    user_tasks = proc.findall('bpmn:userTask', ns)
    for task in user_tasks:
        task_id = task.get('id', 'unknown')
        form_key = task.get('{http://activiti.org/bpmn}formKey')
        candidate = task.get('{http://activiti.org/bpmn}candidateGroups')
        assignee = task.get('{http://activiti.org/bpmn}assignee')
        if not form_key:
            warnings.append(f'UserTask {task_id} has no activiti:formKey — correct if this '
                            f'step is performed on a REIS native screen (e.g. match '
                            f'processing); wrong if it needs a form to capture a decision')
        if not candidate and not assignee:
            errors.append(f'UserTask {task_id} has neither activiti:candidateGroups nor '
                          f'activiti:assignee — it can reach no one')

    # Gateways. A gateway is NOT required to have 2+ outgoing flows: that is only
    # true of a SPLIT. A MERGE gateway — several flows in, one out, no conditions —
    # is ordinary valid BPMN and appears in deployed REIS processes. This check
    # used to fail every merge, and the config plugin's workflows-agent had learned
    # the wrong rule from it. Corrected 2026-08-03 against a running process.
    gateways = proc.findall('bpmn:exclusiveGateway', ns)
    flows = proc.findall('bpmn:sequenceFlow', ns)

    def _has_condition(flow):
        c = flow.find('bpmn:conditionExpression', ns)
        return c is not None and (c.text or '').strip() != ''

    for gw in gateways:
        gw_id = gw.get('id')
        outgoing = [f for f in flows if f.get('sourceRef') == gw_id]
        incoming = [f for f in flows if f.get('targetRef') == gw_id]

        if len(outgoing) == 0:
            # Nothing downstream: whatever reaches this gateway stops here.
            errors.append(f'Gateway {gw_id} has no outgoing flow — a dead end')
        elif len(outgoing) == 1 and len(incoming) < 2:
            # Valid, but it decides nothing and merges nothing.
            warnings.append(f'Gateway {gw_id} has one flow in and one out — it neither '
                            f'branches nor merges, so it can be removed')
        elif len(outgoing) >= 2:
            # THE REAL RISK, which this validator never checked: BPMN allows ONE
            # unconditional flow as the default. Two or more means the branch taken
            # is decided by document order, not by the process logic.
            uncond = [f for f in outgoing if not _has_condition(f)]
            if len(uncond) >= 2:
                warnings.append(
                    f'Gateway {gw_id} has {len(uncond)} of {len(outgoing)} outgoing flows '
                    f'with no condition — at most one may be the default, so which branch '
                    f'is taken depends on order in the file, not on the process')

print(f'   Found: {len(starts)} start, {len(ends)} end, {len(user_tasks)} user tasks, '
      f'{len(gateways)} gateways')
for w in warnings:
    print(f'WARN: {w}')
if errors:
    for e in errors:
        print(f'FAIL: {e}')
    # exit with the NUMBER of problems so the shell reports the real
    # count; exiting 1 made N findings read as '1 errors'
    sys.exit(min(len(errors), 100))
else:
    print('PASS: BPMN structure is valid'
          + (f' ({len(warnings)} warning(s) above — valid, but read them)' if warnings else ''))
" 2>/dev/null
_rc=$?
if [ $_rc -ne 0 ]; then
  ERRORS=$((ERRORS + _rc))
fi

echo "================================================"
if [ $ERRORS -eq 0 ]; then
  echo "VALIDATION PASSED"
  exit 0
else
  echo "VALIDATION FAILED ($ERRORS errors)"
  exit 1
fi
