---
name: config-queues
description: Configure REIS post-scan alert queues and their routing chain from the Olfa SFD
argument-hint: "[--sfd <path-to-SFD.xlsx>]"
---

# /config:queues

Part **7 of 8** of the configuration pipeline. Next: `/config:reports`. Run the parts in order — each uses what the ones before it created.

**Follow `.claude/plugins/reis-config/commands/config-queues.md` exactly.**
Read it now and carry out every step in it.

That file is the single source of truth for this command — it is not duplicated
here on purpose. An earlier duplicate of these instructions drifted out of step
and taught a wrong database tenant for months.

Shared contract for all parts: `.claude/plugins/reis-config/commands/_lifecycle.md`
Wiring authority: `.claude/plugins/reis-config/_index.yaml`
