#!/usr/bin/env python3
"""
Vneuron REIS -- Project Dashboard Generator
=============================================
Reads PROJECT.yaml + TODO.md and renders a self-contained, timestamped HTML
dashboard under docs/dashboards/, rebuilds the history index, and opens the
newly-created dashboard in the default browser. Nothing is written at the
repo root.

Also reads the total estimated person-days from the first *.json file found
under BOQ_DIR (filename not hardcoded). This is an interim source and will be
replaced by an Odoo-exported file once that integration lands.

Fully data-driven: no project-specific value is hardcoded. Reuses the
TODO.md parser from wbs_parser.py.
"""

import html
import json
import re
import sys
import webbrowser
from datetime import date, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from wbs_parser import (
    parse_todo,
    parse_project_yaml,
    compute_module_stats,
)


ARCHIVE_DIR = Path("docs/dashboards")
ARCHIVE_FILE_RE = re.compile(r"^project-dashboard-(\d{4}-\d{2}-\d{2})-(\d{6})\.html$")
HISTORY_LINK_TOKEN = "__HISTORY_LINK__"
BOQ_DIR = Path("docs/deliverables/01-initiation")
MAX_SUGGESTED = 7


# ---------- generic helpers ----------

def pct(done, total):
    return (done / total * 100.0) if total else 0.0


def color_for(percent):
    if percent < 25:
        return "var(--red)"
    if percent < 60:
        return "var(--orange)"
    return "var(--green)"


def status_badge(overall_pct):
    if overall_pct >= 100:
        return ("Delivered", "var(--green)")
    if overall_pct >= 75:
        return ("Stabilization", "var(--green)")
    if overall_pct >= 10:
        return ("Active", "var(--orange)")
    return ("Initiation", "var(--orange)")


def health(done_pct, start_date, target_date, today):
    if not start_date or not target_date:
        return ("Unknown", "var(--grey)", 0.0)
    span = (target_date - start_date).days
    if span <= 0:
        return ("Unknown", "var(--grey)", 0.0)
    elapsed_pct = max(0.0, min(100.0, (today - start_date).days / span * 100.0))
    gap = done_pct - elapsed_pct
    if gap >= -5:
        label, color = "On track", "var(--green)"
    elif gap >= -15:
        label, color = "Slightly behind", "var(--orange)"
    else:
        label, color = "At risk", "var(--red)"
    return (label, color, elapsed_pct)


def to_date(value):
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        try:
            return date.fromisoformat(value)
        except ValueError:
            return None
    return None


def h(value):
    return html.escape("" if value is None else str(value))


def render_progress_bar(percent, label=None, color=None, in_progress_percent=0.0):
    pc = max(0.0, min(100.0, percent))
    ip = max(0.0, min(100.0 - pc, in_progress_percent or 0.0))
    col = color or color_for(pc)
    lbl = h(label) if label else f"{pc:.0f}%"
    ip_fill = ""
    if ip > 0:
        ip_fill = (
            f'<div class="bar-fill in-progress" '
            f'style="left:{pc:.1f}%;width:{ip:.1f}%"></div>'
        )
    return (
        f'<div class="bar">'
        f'<div class="bar-fill" style="width:{pc:.1f}%;background:{col}"></div>'
        f'{ip_fill}'
        f'<span class="bar-label">{lbl}</span>'
        f'</div>'
    )


def _fmt_days(v):
    return f"{v:.1f}".rstrip("0").rstrip(".") or "0"


# ---------- data loading ----------

def load_estimated_days(directory=BOQ_DIR):
    """
    Read the total estimated person-days from the first *.json file in
    `directory`. Looks for common keys and falls back to `None` if not found.
    Interim source — to be replaced by an Odoo-exported file.
    """
    if not directory.exists():
        return None
    candidates = sorted(directory.glob("*.json"))
    if not candidates:
        return None
    try:
        data = json.loads(candidates[0].read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    # Try common shapes: grand_total_workload.total, total_estimated, totals.estimated
    grand = data.get("grand_total_workload") if isinstance(data, dict) else None
    if isinstance(grand, dict) and grand.get("total") is not None:
        return float(grand["total"])
    for key in ("total_estimated", "estimated_days", "total_person_days"):
        if isinstance(data, dict) and data.get(key) is not None:
            try:
                return float(data[key])
            except (TypeError, ValueError):
                continue
    return None


# ---------- suggested next tasks ----------

def same_chantier_predecessors_cleared(task, tasks):
    """
    Predecessors in the same chantier are considered cleared if each is either
    done or currently in progress (i.e. not still pending/blocked).
    """
    code = task["code"]
    mod_ch_prefix = f"{task['module']}-{task['chantier']}-"
    my_num_str = re.sub(r'[BC]$', '', code.split("-")[-1])
    my_num = int(my_num_str) if my_num_str.isdigit() else 999
    for other_code, other in tasks.items():
        if other_code == code:
            continue
        if not other_code.startswith(mod_ch_prefix):
            continue
        other_num_str = re.sub(r'[BC]$', '', other_code.split("-")[-1])
        other_num = int(other_num_str) if other_num_str.isdigit() else 999
        if other_num < my_num or (other_num == my_num and other_code < code):
            if not (other["done"] or other["in_progress"]):
                return False
    return True


def chantier_is_started(modules, module_key, chantier_key):
    """
    A chantier is considered 'started' if its PROJECT.yaml status is anything
    other than 'not_started', OR if any of its tasks are done/in-progress.
    """
    mod = modules.get(module_key)
    if not mod:
        return False
    ch = mod["chantiers"].get(chantier_key)
    if not ch:
        return False
    if ch.get("status") and ch["status"] != "not_started":
        return True
    return (ch["done"] > 0) or (ch["in_progress"] > 0)


def _task_number(code):
    tail = code.split("-")[-1]
    num_str = re.sub(r'[BC]$', '', tail)
    return int(num_str) if num_str.isdigit() else 999


def suggested_next_tasks(tasks, modules):
    """
    One actionable task per started chantier (enabled modules only) — the
    earliest non-done, non-blocked, non-gate task whose same-chantier
    predecessors are all done or in progress. Capped at MAX_SUGGESTED.
    Chantiers with in-progress work are surfaced first.
    """
    enabled_modules = {m for m, cfg in modules.items() if cfg["enabled"]}
    by_chantier = {}
    for task in tasks.values():
        if task["done"] or task["blocked"] or task["is_gate"]:
            continue
        if task["module"] not in enabled_modules:
            continue
        if not chantier_is_started(modules, task["module"], task["chantier"]):
            continue
        if not same_chantier_predecessors_cleared(task, tasks):
            continue
        key = (task["module"], task["chantier"])
        prev = by_chantier.get(key)
        if prev is None or _task_number(task["code"]) < _task_number(prev["code"]):
            by_chantier[key] = task

    picks = list(by_chantier.values())
    picks.sort(key=lambda t: (0 if t["in_progress"] else 1, t["code"]))
    return picks[:MAX_SUGGESTED]


# ---------- rendering ----------

def render_module_card(mod_key, mod):
    is_enabled = mod["enabled"]
    card_class = "card module" + ("" if is_enabled else " disabled")
    module_pct = pct(mod["done"], mod["total"])
    module_ip_pct = pct(mod["in_progress"], mod["total"])
    badge = ""
    if not is_enabled:
        badge = '<span class="badge out-of-scope">Out of Scope</span>'
    elif mod["is_transverse"]:
        badge = '<span class="badge transverse">Transverse</span>'
    ip_badge = ""
    if is_enabled and mod["in_progress"]:
        ip_badge = f'<span class="badge in-progress">{mod["in_progress"]} in progress</span>'

    chantier_rows = []
    for ch_key, ch in mod["chantiers"].items():
        ch_pct = pct(ch["done"], ch["total"])
        ch_ip_pct = pct(ch["in_progress"], ch["total"])
        chantier_rows.append(
            '<div class="chantier-row">'
            f'<div class="chantier-label">{h(ch_key)}</div>'
            f'{render_progress_bar(ch_pct, in_progress_percent=ch_ip_pct)}'
            f'<div class="chantier-counts">{ch["done"]}/{ch["total"]}</div>'
            "</div>"
        )

    description = h(mod.get("description") or "")
    return (
        f'<div class="{card_class}">'
        f'<div class="module-head">'
        f'<h3>{h(mod_key)} {badge} {ip_badge}</h3>'
        f'<div class="module-total">{mod["done"]}/{mod["total"]}</div>'
        "</div>"
        + (f'<div class="muted small">{description}</div>' if description else "")
        + f'<div class="module-bar">{render_progress_bar(module_pct, in_progress_percent=module_ip_pct)}</div>'
        + '<div class="chantier-list">' + "".join(chantier_rows) + "</div>"
        + "</div>"
    )


def render_suggested_section(next_tasks):
    if not next_tasks:
        body = '<div class="muted">No tasks are immediately actionable in started chantiers.</div>'
    else:
        rows = []
        for t in next_tasks:
            rows.append(
                '<tr>'
                f'<td class="code">{h(t["code"])}</td>'
                f'<td>{h(t["name"])}</td>'
                f'<td>{h(t["assignee"] or "—")}</td>'
                f'<td>{h(t["module"])}</td>'
                "</tr>"
            )
        body = (
            '<table class="wn-table"><thead><tr>'
            '<th>Task ID</th><th>Description</th><th>Role</th><th>Module</th>'
            "</tr></thead><tbody>" + "".join(rows) + "</tbody></table>"
        )
    return (
        '<section class="section">'
        '<h2>Suggested Next Tasks</h2>'
        '<div class="muted small" style="margin-bottom:8px;">'
        'Upcoming work drawn from chantiers that are already in progress.'
        '</div>'
        f'<div class="card">{body}</div>'
        '</section>'
    )


# ---------- page assembly ----------

def build_html(
    project,
    client_name,
    status_label,
    status_color,
    target_go_live,
    days_remaining,
    modules,
    global_done,
    global_total,
    blocked_count,
    health_label,
    health_color,
    elapsed_pct,
    done_pct,
    estimated_days,
    next_tasks,
    generated_at,
):
    module_cards_html = "".join(
        render_module_card(mod_key, mod) for mod_key, mod in modules.items()
    )

    suggested_html = render_suggested_section(next_tasks)

    estimated_tile = ""
    if estimated_days is not None:
        estimated_tile = (
            '<div class="item">'
            f'<span class="num">{_fmt_days(estimated_days)}</span>'
            '<span class="lbl">Estimated person-days</span>'
            '</div>'
        )

    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>{h(project.get('name', 'Project Dashboard'))} — Project Dashboard</title>
<style>
:root {{
  --bg: #f8fafc; --fg: #111827; --muted: #6b7280; --card: #ffffff;
  --border: #e5e7eb; --red: #dc2626; --orange: #f59e0b; --green: #16a34a;
  --grey: #9ca3af; --in-progress: #3b82f6;
  --chip-bg: #eef2ff; --chip-fg: #3730a3;
}}
* {{ box-sizing: border-box; }}
body {{
  margin: 0; padding: 24px; background: var(--bg); color: var(--fg);
  font-family: system-ui, -apple-system, "Segoe UI", Roboto, sans-serif;
  font-size: 14px; line-height: 1.45;
}}
h1, h2, h3 {{ margin: 0 0 8px 0; font-weight: 600; }}
h1 {{ font-size: 22px; }}
h2 {{ font-size: 17px; margin-top: 0; }}
h3 {{ font-size: 15px; }}
.muted {{ color: var(--muted); }}
.small {{ font-size: 12px; }}

.header {{
  display: flex; justify-content: space-between; align-items: flex-start;
  gap: 16px; flex-wrap: wrap; padding: 18px 20px; background: var(--card);
  border: 1px solid var(--border); border-radius: 12px; margin-bottom: 16px;
}}
.header .identity h1 {{ margin-bottom: 4px; }}
.header .meta-row {{ display: flex; gap: 16px; flex-wrap: wrap; align-items: center; }}
.badge {{
  display: inline-block; padding: 2px 8px; border-radius: 999px;
  font-size: 11px; font-weight: 600; letter-spacing: 0.02em;
  background: var(--chip-bg); color: var(--chip-fg); margin-left: 6px;
}}
.badge.out-of-scope {{ background: #f3f4f6; color: var(--muted); }}
.badge.transverse   {{ background: #ecfeff; color: #155e75; }}
.badge.in-progress  {{ background: #fef3c7; color: #92400e; }}
.status-badge {{
  padding: 6px 14px; border-radius: 999px; font-weight: 600; color: #fff;
}}
.kpi {{
  display: flex; gap: 24px; flex-wrap: wrap; align-items: center;
}}
.kpi .item {{ display: flex; flex-direction: column; }}
.kpi .item .num {{ font-size: 20px; font-weight: 700; }}
.kpi .item .lbl {{ color: var(--muted); font-size: 11px; text-transform: uppercase; letter-spacing: 0.05em; }}

.grid {{ display: grid; gap: 16px; }}
.modules {{ grid-template-columns: repeat(auto-fill, minmax(320px, 1fr)); }}

.card {{
  background: var(--card); border: 1px solid var(--border); border-radius: 12px;
  padding: 16px; box-shadow: 0 1px 2px rgba(0,0,0,0.03);
}}
.card.disabled {{
  background: #f9fafb; color: var(--grey); border-style: dashed;
}}
.card.disabled .chantier-row .bar-fill {{ background: var(--grey) !important; }}
.module-head {{
  display: flex; justify-content: space-between; align-items: baseline;
  gap: 8px;
}}
.module-total {{ font-variant-numeric: tabular-nums; color: var(--muted); font-size: 12px; }}
.module-bar {{ margin: 10px 0 14px 0; }}

.bar {{
  position: relative; width: 100%; height: 18px; background: #f3f4f6;
  border-radius: 999px; overflow: hidden;
}}
.bar-fill {{ position: absolute; top: 0; left: 0; height: 100%; transition: width 0.2s; }}
.bar-fill.in-progress {{
  background: repeating-linear-gradient(
    45deg,
    var(--in-progress),
    var(--in-progress) 6px,
    rgba(255,255,255,0.25) 6px,
    rgba(255,255,255,0.25) 10px
  );
}}
.card.disabled .bar-fill.in-progress {{ background: var(--grey) !important; }}
.bar-label {{
  position: absolute; inset: 0; display: flex; align-items: center; justify-content: center;
  font-size: 11px; font-weight: 600; color: #1f2937; text-shadow: 0 0 2px rgba(255,255,255,0.6);
}}

.chantier-list {{ display: flex; flex-direction: column; gap: 6px; }}
.chantier-row {{
  display: grid; grid-template-columns: 100px 1fr 48px; align-items: center; gap: 10px;
}}
.chantier-label {{ font-size: 12px; font-weight: 600; color: #374151; }}
.chantier-counts {{ font-size: 11px; color: var(--muted); text-align: right; font-variant-numeric: tabular-nums; }}

.section {{ margin-top: 24px; }}
.section > h2 {{ margin-bottom: 10px; }}

.wn-table {{ width: 100%; border-collapse: collapse; }}
.wn-table th, .wn-table td {{
  text-align: left; padding: 10px 12px; border-bottom: 1px solid var(--border); font-size: 13px;
}}
.wn-table th {{
  font-weight: 600; color: var(--muted); font-size: 11px; text-transform: uppercase; letter-spacing: 0.04em;
}}
.wn-table td.code {{ font-family: ui-monospace, "SF Mono", Menlo, Consolas, monospace; font-size: 12px; }}
.wn-table tr:last-child td {{ border-bottom: 0; }}

.footer {{ margin-top: 20px; color: var(--muted); font-size: 12px; text-align: center; }}

.legend {{
  display: flex; gap: 16px; flex-wrap: wrap; margin: 0 0 12px 0;
  color: var(--muted); font-size: 12px;
}}
.legend-item {{ display: inline-flex; align-items: center; gap: 6px; }}
.swatch {{
  width: 14px; height: 10px; border-radius: 3px; display: inline-block;
}}
.swatch-ip {{
  background: repeating-linear-gradient(
    45deg,
    var(--in-progress),
    var(--in-progress) 4px,
    rgba(255,255,255,0.25) 4px,
    rgba(255,255,255,0.25) 7px
  );
}}
</style>
</head>
<body>

<div class="header">
  <div class="identity">
    <h1>{h(project.get('name', ''))} <span class="muted small">({h(project.get('code', ''))})</span></h1>
    <div class="muted">Client: {h(client_name)}</div>
    <div class="meta-row" style="margin-top: 8px;">
      <span class="status-badge" style="background:{status_color}">{h(status_label)}</span>
      <span>Go-live: <strong>{h(target_go_live or '—')}</strong></span>
      <span class="muted">{h(days_remaining)} days remaining</span>
    </div>
  </div>
  <div class="kpi">
    <div class="item"><span class="num">{global_done}/{global_total}</span><span class="lbl">Tasks done</span></div>
    <div class="item"><span class="num" style="color:{color_for(done_pct)}">{done_pct:.0f}%</span><span class="lbl">Completion</span></div>
    <div class="item"><span class="num" style="color:{'var(--red)' if blocked_count else 'var(--fg)'}">{blocked_count}</span><span class="lbl">Blocked</span></div>
    <div class="item"><span class="num" style="color:{health_color}">{h(health_label)}</span><span class="lbl">{done_pct:.0f}% done / {elapsed_pct:.0f}% elapsed</span></div>
    {estimated_tile}
  </div>
</div>

<h2>Module Progress</h2>
<div class="legend">
  <span class="legend-item"><span class="swatch" style="background:var(--green)"></span>Done &gt; 60%</span>
  <span class="legend-item"><span class="swatch" style="background:var(--orange)"></span>Done 25–60%</span>
  <span class="legend-item"><span class="swatch" style="background:var(--red)"></span>Done &lt; 25%</span>
  <span class="legend-item"><span class="swatch swatch-ip"></span>In progress</span>
</div>
<div class="grid modules">
  {module_cards_html}
</div>

{suggested_html}

<div class="footer">
  Generated {h(generated_at)} from TODO.md + PROJECT.yaml
  &nbsp;·&nbsp;
  <a href="{HISTORY_LINK_TOKEN}">View previous dashboards</a>
</div>

</body>
</html>
"""


# ---------- archive + index ----------

def build_index_html(archive_dir, project_name, project_code):
    """
    Scan archive_dir for dated dashboard files and render a self-contained index
    page listing them newest-first. Written to archive_dir/index.html.
    """
    entries = []
    for p in archive_dir.glob("project-dashboard-*.html"):
        m = ARCHIVE_FILE_RE.match(p.name)
        if not m:
            continue
        d, t = m.group(1), m.group(2)
        try:
            ts = datetime.strptime(f"{d} {t}", "%Y-%m-%d %H%M%S")
        except ValueError:
            continue
        size_kb = p.stat().st_size / 1024.0
        entries.append((ts, p.name, size_kb))
    entries.sort(key=lambda e: e[0], reverse=True)

    rows = []
    for ts, name, size_kb in entries:
        rows.append(
            "<tr>"
            f'<td class="ts">{ts.strftime("%Y-%m-%d")}</td>'
            f'<td class="ts">{ts.strftime("%H:%M:%S")}</td>'
            f'<td><a href="{h(name)}">{h(name)}</a></td>'
            f'<td class="size">{size_kb:.0f} KB</td>'
            "</tr>"
        )
    table_or_empty = (
        '<table class="tbl"><thead><tr>'
        "<th>Date</th><th>Time</th><th>File</th><th>Size</th>"
        "</tr></thead><tbody>" + "".join(rows) + "</tbody></table>"
    ) if rows else '<p class="muted">No archived dashboards yet.</p>'

    title = f"{project_name} — Dashboard History" if project_name else "Dashboard History"

    return f"""<!doctype html>
<html lang="en"><head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>{h(title)}</title>
<style>
:root {{ --bg:#f8fafc; --fg:#111827; --muted:#6b7280; --card:#fff; --border:#e5e7eb; }}
* {{ box-sizing: border-box; }}
body {{ margin:0; padding:24px; background:var(--bg); color:var(--fg);
  font-family: system-ui,-apple-system,"Segoe UI",Roboto,sans-serif; font-size:14px; }}
h1 {{ font-size: 20px; margin: 0 0 4px 0; }}
.muted {{ color: var(--muted); }}
.small {{ font-size: 12px; }}
.card {{ background:var(--card); border:1px solid var(--border); border-radius:12px;
  padding:16px; margin-top:16px; }}
.tbl {{ width:100%; border-collapse: collapse; }}
.tbl th, .tbl td {{ text-align:left; padding:10px 12px;
  border-bottom:1px solid var(--border); font-size:13px; }}
.tbl th {{ font-weight:600; color:var(--muted); font-size:11px;
  text-transform:uppercase; letter-spacing:0.04em; }}
.tbl td.ts, .tbl td.size {{ font-variant-numeric: tabular-nums; color:var(--muted); }}
.tbl tr:last-child td {{ border-bottom:0; }}
.tbl a {{ color:#3730a3; text-decoration: none; }}
.tbl a:hover {{ text-decoration: underline; }}
</style>
</head><body>
<h1>{h(title)} <span class="muted small">({h(project_code)})</span></h1>
<div class="muted small">Archive of every generated dashboard, newest first. The top row is the latest run.</div>
<div class="card">{table_or_empty}</div>
</body></html>
"""


def write_archive_and_index(root_html, project_name, project_code, now):
    """
    Copy the generated dashboard into ARCHIVE_DIR with a timestamped filename,
    then rewrite the archive index. Returns (archive_path, index_path).
    """
    ARCHIVE_DIR.mkdir(parents=True, exist_ok=True)
    stamp = now.strftime("%Y-%m-%d-%H%M%S")
    archive_path = ARCHIVE_DIR / f"project-dashboard-{stamp}.html"
    # In the archive copy, the history link points to index.html in the same folder.
    archive_path.write_text(
        root_html.replace(HISTORY_LINK_TOKEN, "index.html"),
        encoding="utf-8",
    )
    index_path = ARCHIVE_DIR / "index.html"
    index_path.write_text(
        build_index_html(ARCHIVE_DIR, project_name, project_code),
        encoding="utf-8",
    )
    return archive_path, index_path


# ---------- entry point ----------

def main():
    project_yaml = parse_project_yaml("PROJECT.yaml")
    tasks = parse_todo("TODO.md")
    modules = compute_module_stats(tasks, project_yaml)

    estimated_days = load_estimated_days()

    project = (project_yaml or {}).get("project", {}) or {}
    client_name = (project.get("client") or {}).get("name", "")
    start_date = to_date(project.get("start_date"))
    target_date = to_date(project.get("target_go_live"))
    today = date.today()
    days_remaining = (target_date - today).days if target_date else "—"

    enabled_modules = {m for m, cfg in modules.items() if cfg["enabled"]}
    global_done = sum(m["done"] for k, m in modules.items() if k in enabled_modules)
    global_total = sum(m["total"] for k, m in modules.items() if k in enabled_modules)
    done_pct = pct(global_done, global_total)
    blocked_count = sum(1 for t in tasks.values() if t["blocked"])

    status_label, status_color = status_badge(done_pct)
    health_label, health_color, elapsed_pct = health(done_pct, start_date, target_date, today)

    next_tasks = suggested_next_tasks(tasks, modules)

    now = datetime.now()
    generated_at = now.isoformat(timespec="seconds")

    html_doc = build_html(
        project=project,
        client_name=client_name,
        status_label=status_label,
        status_color=status_color,
        target_go_live=project.get("target_go_live", ""),
        days_remaining=days_remaining,
        modules=modules,
        global_done=global_done,
        global_total=global_total,
        blocked_count=blocked_count,
        health_label=health_label,
        health_color=health_color,
        elapsed_pct=elapsed_pct,
        done_pct=done_pct,
        estimated_days=estimated_days,
        next_tasks=next_tasks,
        generated_at=generated_at,
    )

    archive_path, index_path = write_archive_and_index(
        html_doc,
        project.get("name", ""),
        project.get("code", ""),
        now,
    )
    print(f"Dashboard written: {archive_path.resolve()}")
    print(f"History index:    {index_path.resolve()}")

    try:
        webbrowser.open(archive_path.resolve().as_uri())
    except Exception as err:
        print(f"(Could not auto-open browser: {err})")

    return 0


if __name__ == "__main__":
    sys.exit(main())
