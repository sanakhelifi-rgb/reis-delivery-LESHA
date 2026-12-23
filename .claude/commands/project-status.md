# /project-status — Project Status Report

Generate a concise project status report.

## Steps

1. Read `PROJECT.yaml` to get project metadata (client, status, go-live date, enabled modules)
2. Read `TODO.md` and parse all task statuses
3. For each module and chantier, calculate:
   - Total tasks (only for enabled modules)
   - Completed `[x]`, in-progress `[~]`, blocked `[!]`, not started `[ ]`
   - Completion percentage
4. Identify:
   - Blocked tasks and their reasons
   - Upcoming review gates (`🔒 GATE`) and their readiness
   - Next actionable tasks on the critical path
5. Calculate days remaining to target go-live date

## Output Format

```
Project: {client} ({code}) | Status: {status}
Go-live: {date} ({N} days remaining)

Module Progress:
  PM + SETUP:  ████░░░░░░ 40% (11/27)
  KYC:         ██░░░░░░░░ 15% (11/74)
    SFD ████████░░ 80% | STD ░░░░░░░░░░ 0% | Config ░░░░░░░░░░ 0% | ...
  AML:         ░░░░░░░░░░  0% (0/59)
  TFS:         ░░░░░░░░░░  0% (0/49)

Blocked: {count}
  - {code}: {reason}

Next Gates:
  - {code}: {gate description} ({N}/{M} prerequisites done)

Suggested Next:
  - {code}: {description} (assigned: {role})
```
