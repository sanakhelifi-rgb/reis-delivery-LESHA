---
name: config-risk
description: Configure the REIS risk model (levels, entities, graded values) from the Olfa SFD
argument-hint: "[--sfd <path-to-SFD.xlsx>]"
---

# /config:risk

Part **1 of 8** of the configuration pipeline. Next: `/config:lov`. Run the parts in order — each uses what the ones before it created.

**Follow `.claude/plugins/reis-config/commands/config-risk.md` exactly.**
Read it now and carry out every step in it.

That file is the single source of truth for this command — it is not duplicated
here on purpose. An earlier duplicate of these instructions drifted out of step
and taught a wrong database tenant for months.

Shared contract for all parts: `.claude/plugins/reis-config/commands/_lifecycle.md`
Wiring authority: `.claude/plugins/reis-config/_index.yaml`
