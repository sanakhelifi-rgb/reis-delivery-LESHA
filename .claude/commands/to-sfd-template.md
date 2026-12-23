---
name: to-sfd-template
description: Convert a client KYC/AML spec into Olfa's technical SFD and drive it to a clean qcheck verdict (auto-fix loop, max 10 rounds); on persistent failure, emit a bilingual EN/FR client-adjustment note.
argument-hint: "<path-to-client-spec.xlsx> [kyc|aml]"
skill: to-sfd-template
allowed-tools:
  - Bash
  - Read
  - Write
  - Edit
  - Glob
---

# /to-sfd-template — Client Spec → Olfa's SFD (qcheck-clean)

Invoke the **`to-sfd-template`** skill to convert a client spec into Olfa's SFD and run the qcheck fix-loop.

## Usage
```
/to-sfd-template <path-to-client-spec.xlsx> [kyc|aml]
```
- `<path-to-client-spec.xlsx>` — the client's data-confirmation spec (required).
- `[kyc|aml]` — module; optional (auto-detected from the spec if omitted).

## What it does
1. Checks the **vendored** toolkit runs via the repo-root launcher (`./qcheck doctor`) — **flags and stops** if not. No `pip install`; never a bare `qcheck` off PATH.
2. Scaffolds `reis-quality-toolkit/{quality-checks,inputs}/<CLIENT>/` on the first run for a
   client — it holds client data, so it is created here, not shipped in the repo.
3. Seeds the SFD from `.claude/plugins/reis-quality-checks/sfd-templates/SFD-<KYC|AML>-TEMPLATE.xlsx`
   (read-only product; copied out, never edited in place).
4. Fills it from the client spec (mapping + value normalization).
5. Runs `./qcheck run --tool <kyc|aml>-spec-checker --sfd …`, reads the report, fixes KOs, re-runs — **looping up to 10 rounds** until the verdict is clean (KYC 27/27, AML 15/15).
6. **On success**: returns the passing SFD + report paths.
   **After 10 failed rounds**: returns the SFD + report + a **bilingual EN/FR** note listing the residual (data-side) anomalies for the client to adjust.

## Instructions for Claude
Load and follow `.claude/skills/to-sfd-template/SKILL.md` exactly, using the arguments above. Do not exceed 10 qcheck rounds. Do not fabricate a qcheck result — always run the real CLI.
