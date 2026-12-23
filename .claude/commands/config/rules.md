---
name: config-rules
description: Draft REIS business, scan and queue rules from the Olfa SFD and reconcile them with the install
argument-hint: "[--sfd <path-to-SFD.xlsx>]"
---

# /config:rules

Part **6 of 8** of the configuration pipeline. Next: `/config:queues`. Run the parts in order — each uses what the ones before it created.

**Follow `.claude/plugins/reis-config/commands/config-rules.md` exactly.**
Read it now and carry out every step in it.

That file is the single source of truth for this command — it is not duplicated
here on purpose. An earlier duplicate of these instructions drifted out of step
and taught a wrong database tenant for months.

Shared contract for all parts: `.claude/plugins/reis-config/commands/_lifecycle.md`
Wiring authority: `.claude/plugins/reis-config/_index.yaml`
