---
name: config-status
description: Show how far the REIS configuration has got, and whether the parts still agree
argument-hint: "[--sfd <path-to-SFD.xlsx>]"
---

# /config:status

Cross-part check. Run it after any part to confirm the parts still agree with each other.

**Follow `.claude/plugins/reis-config/commands/config-status.md` exactly.**
Read it now and carry out every step in it.

That file is the single source of truth for this command — it is not duplicated
here on purpose. An earlier duplicate of these instructions drifted out of step
and taught a wrong database tenant for months.

Shared contract for all parts: `.claude/plugins/reis-config/commands/_lifecycle.md`
Wiring authority: `.claude/plugins/reis-config/_index.yaml`
