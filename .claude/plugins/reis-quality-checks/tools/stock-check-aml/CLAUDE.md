# CLAUDE.md — `stock-check-aml`

Pre-MEP AML stock verification. 5 blocker criteria covering volumes (C1/C2/C2b), historical depth (C3/C3b), MONITORED (C4a/b/c), sweep + alerts (C5).

## Help the user

- **Collect the 5 required parameters first** — without them the tool can't run. The expected counts come from the client's stock file; `mep-date` is the contractual go-live date; `pth-max-days` is the contractual historical depth (commonly 730 days = 2 years).
- **Diagnose C5 (no alerts)**: the AML sweep job has never run on the imported stock. Verify with the client team that the job is scheduled to run after import + before MEP.
- **Diagnose C5 (open alerts)**: surface alert IDs and ages. The contractual procedure is to force-close them with a documented reason before MEP.
- **Diagnose C4a NULL**: contracts where `monitored IS NULL` are treated as KO (NULL is distinct from TRUE per RP_KYC_8). Common cause: the import job's `monitored` flag wasn't set.
- **Skip path explained**: if the user doesn't provide `expected-operation-count`, the operation-table checks (C2b / C3b / C4c) are reported as `SKIP`. Make this visible in your summary.

## Don't

- Don't run any DML on the live DB.
- Don't accept C5 OK with 0 alerts — that's KO per spec.
- Don't relax a `blocker` check by overriding `expected-values.yaml` without a documented PM derogation — these are contractual since 2025-10-01 (V4).
