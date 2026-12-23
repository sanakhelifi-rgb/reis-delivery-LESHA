---
name: bpmn-workflow
description: >
  Activiti BPMN 2.0 workflow design for the Vneuron REIS platform.
  Use when designing KYC onboarding workflows, alert investigation workflows,
  or case management processes.
argument-hint: "[workflow-type] e.g., kyc-onboarding, alert-investigation, case-management"
---

# Skill: Activiti BPMN Workflow Configuration

## Context

You are helping configure Activiti BPMN 2.0 workflows for the Vneuron REIS AML platform.
Workflows govern onboarding processes, alert investigations, and case management.

## When This Skill Applies

- Designing new BPMN workflows for KYC onboarding
- Configuring alert investigation workflows for TM/TS
- Modifying existing workflow definitions
- Adding user tasks, service tasks, gateways, and timers

## Activiti BPMN 2.0 Structure

See `examples/` for full workflow samples.

```xml
<?xml version="1.0" encoding="UTF-8"?>
<definitions xmlns="http://www.omg.org/spec/BPMN/20100524/MODEL"
             xmlns:activiti="http://activiti.org/bpmn"
             targetNamespace="http://vneuron.com/aml">
  <process id="processId" name="Process Name" isExecutable="true">
    <startEvent id="start" name="Start"/>
    <!-- tasks, gateways, flows -->
    <endEvent id="end" name="End"/>
  </process>
</definitions>
```

## Vneuron Platform Conventions

### Process ID Naming
- KYC onboarding: `kyc-{type}-onboarding` (e.g., `kyc-individual-onboarding`)
- TM alert: `tm-alert-investigation`
- TS alert: `ts-screening-alert`
- Case management: `case-{module}-management`

### User Task Patterns
- `formKey` links to FormIO form key
- `candidateGroups` maps to platform roles:
  - `ANALYST` -- Level 1 analyst
  - `SENIOR_ANALYST` -- Level 2 review
  - `COMPLIANCE_OFFICER` -- Final approval
  - `MANAGER` -- Escalation
  - `KYC_OFFICER` -- KYC-specific tasks

### Standard Service Tasks (Platform Beans)
- `${riskScoringService}` -- Execute risk scoring engine
- `${sanctionsScreeningService}` -- Trigger sanctions check
- `${notificationService}` -- Send email/notification
- `${documentGenerationService}` -- Generate PDF documents
- `${caseCreationService}` -- Create investigation case
- `${escalationService}` -- Escalate to next level
- `${auditLogService}` -- Record audit trail entry

### Timer Events
```xml
<boundaryEvent id="timer1" attachedToRef="taskId" cancelActivity="false">
  <timerEventDefinition>
    <timeDuration>P2D</timeDuration> <!-- 2 days SLA -->
  </timerEventDefinition>
</boundaryEvent>
```

## Standard Workflow Patterns

### 4-Eye Review (Maker-Checker)
```
Start -> Analyst Review -> Senior Review -> [Approved?]
                                             |-- Yes -> Complete
                                             |-- No  -> Return to Analyst
```

### Escalation Pattern
```
Task -> [Timer: 2 days] -> Auto-escalate to Manager
```

### Risk-Based Routing
```
Risk Scoring -> [Score >= High?]
                 |-- Yes -> Enhanced Due Diligence path
                 |-- No  -> [Score >= Medium?]
                              |-- Yes -> Standard review
                              |-- No  -> Auto-approve
```

## Example Files

- `examples/maker-checker-pattern.bpmn20.xml` -- 4-eye review workflow

## Validation Checklist

1. All sequence flows are connected (no orphan nodes)
2. Every gateway has at least 2 outgoing flows with conditions
3. Default flow is set on exclusive gateways
4. All user tasks have `formKey` and `candidateGroups`
5. Process ID follows naming convention
6. Timer durations match SLA requirements
7. Service task beans exist in platform
8. XML is valid BPMN 2.0 schema
9. Start and end events are present
10. No dead-end paths exist
