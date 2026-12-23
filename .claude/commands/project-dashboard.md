---
name: project-dashboard
description: Generate and open a self-contained HTML project dashboard
allowed-tools:
  - Bash
---

# /project-dashboard — HTML Dashboard

Generates a self-contained HTML dashboard from live data (`PROJECT.yaml`, `TODO.md`, and any `*.json` found under `docs/deliverables/01-initiation/` for the total estimated workload) and opens it in the default browser.

All values are dynamic — no project-specific data is hardcoded. The workload JSON filename is discovered via glob, so swapping it for an Odoo-exported file later does not require code changes.

## What it produces

Every run writes into `docs/dashboards/` (nothing is created at the repo root):

- `project-dashboard-YYYY-MM-DD-HHMMSS.html` — a dated archive preserved permanently; this is what auto-opens in the browser.
- `index.html` — regenerated each run, lists every archive newest-first so you can reopen any past dashboard. The top row is always the latest.

The footer of every dashboard has a "View previous dashboards" link pointing to `index.html` in the same folder.

Each dashboard contains:

- **Header**: project name / ID / client, status badge, go-live + days remaining, KPIs (tasks done, completion %, blocked count, health indicator, total estimated person-days when a workload file is present)
- **Module Progress**: one card per module (disabled → greyed "Out of Scope"), with per-chantier progress bars (done: red < 25 %, orange 25–60 %, green > 60 %; in-progress portion overlaid as a blue diagonal-striped segment)
- **Suggested Next Tasks**: up to 7 actionable tasks drawn only from chantiers that have already started (per `PROJECT.yaml` chantier status or task activity). Columns: Task ID · Description · Role · Module. No gate logic, no lock icons.

## Steps

1. Run the generator:
   ```
   python3 scripts/internal/generate-dashboard.py
   ```
2. It writes the dated archive copy and regenerates the history index, then opens the archive copy in the default browser.
3. Report the two absolute paths printed by the script (dashboard + index) so the user can reopen or share either.
