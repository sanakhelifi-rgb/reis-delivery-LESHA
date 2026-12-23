---
name: config-forms
description: Configure REIS customer and task forms (FormIO) and their calculated-value bindings
argument-hint: "[--sfd <path-to-SFD.xlsx>]"
---

# /config:forms

Part **4 of 8** of the configuration pipeline. Next: `/config:workflows`. Run the parts in order — each uses what the ones before it created.

**Follow `.claude/plugins/reis-config/commands/config-forms.md` exactly.**
Read it now and carry out every step in it.

That file is the single source of truth for this command — it is not duplicated
here on purpose. An earlier duplicate of these instructions drifted out of step
and taught a wrong database tenant for months.

Shared contract for all parts: `.claude/plugins/reis-config/commands/_lifecycle.md`
Wiring authority: `.claude/plugins/reis-config/_index.yaml`
