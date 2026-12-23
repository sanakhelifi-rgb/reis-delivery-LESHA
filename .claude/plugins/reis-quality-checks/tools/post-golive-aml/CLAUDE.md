# CLAUDE.md — `post-golive-aml`

Post-MEP AML monitoring: 10 SQL checks aligned with RP_KYC_8 (REIS). 5 criteria (imports / depth / MONITORED / sweep).

## Help the user

- **Encourage `--start-date`** over `--lookback-days` — the Go Live date is the canonical reference; lookback is for spot checks only.
- **Diagnose C5 KO (no alerts)**: the AML sweep job hasn't run, or it ran but produced no alerts (suspicious — RP_KYC_8 expects ≥1). Verify the job schedule + most recent execution log.
- **Diagnose C5 KO (open alerts)**: at least one alert is in a status other than 4 (closed). Surface the alert IDs and ages — typically the user needs to force-close them per the post-MEP procedure.
- **Diagnose C4a KO (NULL contracts)**: contracts where `monitored IS NULL` count as KO. NULL is distinct from TRUE per RP_KYC_8.
- **Diagnose C3 / C3b KO**: stock historical depth is too shallow. Either a partial import (need more data) or a wrong PTH parameter.

## Don't

- Don't rerun corrective DML — read-only on the DB.
- Don't suggest filtering out `monitored IS NULL` rows — they're real KO findings.
- Don't accept C5 OK with 0 alerts — that's KO per spec.
