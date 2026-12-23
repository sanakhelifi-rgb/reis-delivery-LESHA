# /onboard-project — Onboard an Existing Project

Guided onboarding for projects that are already in progress. The PM answers a few questions, and Claude sets up the repo with the right state.

## Steps

1. **Gather project info** — Ask the PM these questions one at a time (don't dump all at once):

   a. Client name and project code?
   b. Which modules are active? (KYC, AML, TFS)
   c. **For each active module, what phase are you currently in?**
      Show this list and ask them to pick one per module:
      ```
      1. SFD        — Writing functional specs
      2. STD        — Writing technical specs
      3. Stock      — Importing client data
      4. Config     — Building configuration
      5. Recette    — Testing / UAT
      6. Formations — Training
      7. DeplProd   — Deploying to production
      8. GoLive     — Going live
      9. Handover   — Transferring to support
      ```
   d. Team members and roles? (PM, SA, FC, IE — name and modules)
   e. Target go-live date?
   f. Environment URLs if available? (KYC app, AML app, backend, DB)

2. **Generate PROJECT.yaml** — Create it with:
   - `project.status: in_progress`
   - `project.start_date`: today (or ask if they know the actual start)
   - For each module, set chantier statuses:
     - All chantiers **before** the current phase → `completed`
     - The current phase → `in_progress`
     - All chantiers **after** → `not_started`

3. **Run init-project.sh** — Execute `bash scripts/run/init-project.sh` to create module folders.

4. **Update TODO.md** — For each module, bulk-mark tasks:
   - All tasks in **completed chantiers** → `[x]` with note `migrated`
   - Current chantier tasks → leave as `[ ]` (PM will track from here)
   - Update the Progress Summary table
   - Add a single Completion Log entry:
     ```
     | {today} | {MODULE}-MIGRATION | Onboarded: phases up to {phase} marked complete | {PM initials} | -- | Migrated from existing project |
     ```

5. **Confirm and summarize** — Show the PM:
   ```
   Project onboarded: {client} ({code})

   Modules:
     KYC: Resuming at {phase} ({N} tasks remaining)
     AML: Resuming at {phase} ({N} tasks remaining)

   Next steps:
     - Import any existing config artifacts into modules/{mod}/config/
     - Run /project-status to verify
     - Use /start-task to begin tracking from here
   ```

## Important

- Keep it conversational and simple — one question at a time
- Don't ask about completed artifacts — we're tracking forward, not backfilling
- If the PM doesn't know exact dates or URLs, skip them (can be added later)
- All chantiers before the current phase are marked complete as a block — don't ask task-by-task
