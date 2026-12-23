---
name: config-aml-reports
description: Configure REIS AML regulatory and operational reports (JRXML) from the Olfa AML SFD
argument-hint: "[--sfd <path-to-SFD-AML.xlsx>]"
---

# /config:aml-reports

Part **5 of 5** of the AML configuration pipeline. Next: none — this is the last AML part implemented. Run the parts in order — each uses what the ones before it created.

AML parts read the **AML** SFD and are listed under `parts_tm`, separately from the KYC parts. A KYC `/config:*` command pointed at an AML SFD finds none of its sheets.

**Follow `.claude/plugins/reis-config/commands/config-aml-reports.md` exactly.**
Read it now and carry out every step in it.

That file is the single source of truth for this command — it is not duplicated
here on purpose. An earlier duplicate of these instructions drifted out of step
and taught a wrong database tenant for months.

Shared contract for all parts: `.claude/plugins/reis-config/commands/_lifecycle.md`
Wiring authority: `.claude/plugins/reis-config/_index.yaml` (`parts_tm`)
