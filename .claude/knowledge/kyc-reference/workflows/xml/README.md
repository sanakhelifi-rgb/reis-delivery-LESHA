# BPMN catalogue — the XML companion to the `.docx` patterns

The folder above holds Vneuron's product catalogue of standard KYC workflows: 19 `.docx`, each
specifying one pattern's tasks, forms, roles and mail templates. **None of them contains BPMN.**

This folder is that missing half. One `<pattern>.bpmn20.xml` per pattern, so the question
*"what does WF_KYC_PVER_2 actually look like in Activiti?"* has an answer you can read.

---

## What these are, and what they are not

**Reference only. Never inject one.** The process that gets authored and injected comes from the
client's SFD — sheets 5.1 (EER), 6.2 (Scan), 7.3 (Recertification). Same rule as the 24 reference
JRXML and `templates/jasper/`: look at them for shape, take nothing from them.

Read an entry for:

- **Activiti element syntax** — `userTask` / `serviceTask` / `exclusiveGateway` / `boundaryEvent`
  with `timerEventDefinition`, `formProperty`, `executionListener`, and a full `BPMNDiagram`
- **The real vocabulary** — this is the point. The workflows agent is told *never to invent a*
  `delegateExpression` *or a* `formKey`. This is where it learns which ones exist:
  `${acceptCustomerV2}`, `${blocCustomerV2}`, `${personValidation}`,
  `${scheduleRecertificationV2}`, `${setAlertsToCompleted}`, and the listeners
  `${onboardingListener}`, `${taskCreatedListener}`, `${addTaskInfoListener}`,
  `${customerAuditListener}`, `${appendCustomerNameTaskListener}`, `${batchValidationListener}`
- **How a pattern of a given grade is really shaped** — how many decision levels, where the
  gateways sit, which steps are system tasks

**Double-brace tokens** (`{{ROLE_DECISION_LEVEL_1}}`) mark values the SFD supplies. They do not
resolve. Deploying an entry unchanged fails loudly — that is deliberate.

## Every entry is sanitized, and faithful

Entries are derived from **processes that are actually deployed and running**, never authored from
the `.docx` prose. That distinction matters: invented XML would become the format anchor with
nothing to check it against, which is exactly how the old v1 pipeline misled people for months.

Two consequences worth stating plainly:

1. **Client values are removed** — role names, mail recipients, process names. An entry ships to
   other consultants, so anything belonging to one engagement comes out.
2. **Defects are NOT removed.** A real process sometimes contains real mistakes, and an entry that
   quietly fixed them would misrepresent what REIS accepts. Each entry's header records what is
   wrong with it and why. Read the header before copying anything.

## Inventory

| Pattern | Grade | XML |
|---|---|---|
| `WF_KYC_EER_1` | 1 decision level | — |
| **`WF_KYC_EER_2`** | **2 levels: opinion → decision** | **✔ present** |
| `WF_KYC_EER_3` | 3 levels (+ info request) | — |
| `WF_KYC_EER_5` | 5 levels | — |
| `WF_KYC_INIT_1/2` | EER initiation, 2 processing levels | — |
| `WF_KYC_PVAL_0..4` | post-scan validation — **`_0` has no user tasks** | — |
| `WF_KYC_PVER_0..4` | post-scan, before treatment — **`_0` has no user tasks** | — |
| `WF_KYC_RECRT_1..3` | recertification | — |

Highest value to add next, because they are the shapes least like EER and the ones an agent is most
likely to get wrong:

- a **`PVAL`/`PVER`** entry — the post-scan chain **loops**: a reject on the second review goes
  *back* to the first, not forward. Drop that flow and a rejected case dead-ends silently.
- a **`RECRT`** entry — event-started (no human start task), usually opens with a mail
  `serviceTask`, and usually *ends by handing off to another process*.

## Adding an entry

```bash
# 1. pull what is deployed (read-only, byte-for-byte, client-scoped output)
python .claude/plugins/reis-config/scripts/export-workflows.py --list
python .claude/plugins/reis-config/scripts/export-workflows.py

# 2. see what would leak before writing anything
python .claude/plugins/reis-config/scripts/sanitize-workflow.py \
    modules/kyc/exported-workflows/<process>.bpmn20.xml \
    --pattern WF_KYC_PVER_2 --check-only

# 3. replace each client value, then write
python .claude/plugins/reis-config/scripts/sanitize-workflow.py \
    modules/kyc/exported-workflows/<process>.bpmn20.xml \
    --pattern WF_KYC_PVER_2 \
    --describe "..." \
    --replace "Some Role Name={{ROLE_REVIEWER_1}}" \
    --replace "someone@client.example={{MAIL_TO}}" \
    --block <CLIENT_SHORT_CODE> \
    --note "anything a reader must know before copying this"
```

The sanitizer **refuses to write** while an email address, an IP, a non-standard URL or a
`--block`ed term survives. That refusal is the safety net — do not work around it by editing the
file by hand afterwards.

Identify the pattern by **counting the decision levels** the source process implements, and confirm
against the matching `.docx`. Naming an entry after the wrong grade is worse than leaving it out.

## Caveat on the `.docx` next door

They are product documents describing other deployments' conventions: take the pattern and the
vocabulary, take no client value. And read the description rather than trusting the filename —
`WF_KYC_RECRT_3`'s text still says "WF_KYC_RECRT_2", a copy-paste slip in the source document.
