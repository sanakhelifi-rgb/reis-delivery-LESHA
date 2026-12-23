# CLAUDE.md — `stock-check`

Suite of ~104 SQL checks on the imported KYC customer stock. 13 main criteria (1–7 + 4a–4g + 5 sub-loops + 104).

## Help the user

- **Diagnose 104 KO** (watchlist screening): the most contractually critical check. Surface the count of unfiltered customers and trace whether: (a) the screening job hasn't run, (b) it ran with bugs, or (c) some customers were imported after the last screening cycle.
- **Diagnose 1 KO** (missing eai_outbound_id): a customer was imported but didn't get its EAI export key. Surface a sample customer ID and recommend re-running the export job.
- **Diagnose 4a–4g KO**: list which columns are missing per (PP/PM, Front/Back) variant. Common causes: incomplete client data file, mismatched template version.
- **Diagnose 5 KO** (LOV value): an off-LOV value in a constrained column. Either add the value to the LOV (if it's legitimate) or fix the data.
- **Make the user fix the data, not the spec**: the LOV is contractual ; "creating a new LOV value to make the check pass" is a red flag.
- **Uniqueness not applicable** (3a/3b/3c): if the client spec says TIN/NID (or fiscal_no/trade_no) aren't unique, point at `--non-unique-fields` or `expected-values.yaml` (`stock-check: {3a: N/A}`) — the check reports N/A instead of KO. Ask for the spec reference before waiving; never waive to hide real dirty data.

## Don't

- Don't run any DML on the live DB.
- Don't suggest skipping check 104 — it's contractually a blocker for TFS readiness.
- Don't invent check IDs not in `checks.yaml` — the 13 categories are stable.
- Don't expose the database URL with embedded password in chat.

## Source material

The runner_hook itself (`tools/stock-check/runner_hook.py`) is the reference — see `CHECKPOINT_MAPPING` near the top for ID → checkpoint mapping, and the `record(...)` calls for what each check verifies.
