"""core.reporter — renders an HTML report from a result_store JSON file.

Single-file HTML with embedded CSS, no template engine, no new dependency.
"""
from __future__ import annotations

import json
from html import escape
from pathlib import Path


_CSS = """
* { box-sizing: border-box; }
body { font-family: -apple-system, "Segoe UI", Roboto, sans-serif; max-width: 1100px; margin: 2em auto; padding: 0 1em; color: #1a1a1a; line-height: 1.5; }
header { border-bottom: 2px solid #ddd; padding-bottom: 1em; margin-bottom: 1.4em; }
h1 { margin: 0 0 0.2em; font-size: 1.7em; }
.meta { color: #666; font-size: 0.9em; margin-bottom: 0.7em; }
.score { display: inline-block; padding: 0.4em 1em; border-radius: 4px; font-weight: 600; font-size: 1.05em; }
.score-ok    { background: #d4edda; color: #155724; }
.score-ko    { background: #f8d7da; color: #721c24; }
.score-mixed { background: #fff3cd; color: #856404; }
table { width: 100%; border-collapse: collapse; margin-top: 0.5em; }
th, td { text-align: left; padding: 0.6em 0.8em; border-bottom: 1px solid #eee; vertical-align: top; }
th { background: #f6f6f6; font-weight: 600; font-size: 0.82em; text-transform: uppercase; letter-spacing: 0.04em; }
.badge { display: inline-block; padding: 0.15em 0.6em; border-radius: 3px; font-size: 0.85em; font-weight: 600; min-width: 3em; text-align: center; }
.badge-OK    { background: #d4edda; color: #155724; }
.badge-KO    { background: #f8d7da; color: #721c24; }
.badge-NA    { background: #e2e3e5; color: #383d41; }
.badge-TBD   { background: #fff3cd; color: #856404; }
.badge-ERROR { background: #f5c6cb; color: #721c24; }
code { font-family: "SF Mono", Consolas, monospace; background: #f4f4f4; padding: 0.05em 0.35em; border-radius: 2px; font-size: 0.9em; }
.ecart { color: #c0392b; font-size: 0.88em; margin-top: 0.3em; font-style: italic; }
.cell { word-break: break-word; max-width: 28em; }
"""


def render(json_path: Path) -> Path:
    """Render outputs/<project>/run_<ts>.json → outputs/<project>/report_<ts>.html."""
    json_path = Path(json_path)
    payload = json.loads(json_path.read_text(encoding="utf-8"))

    ok = sum(1 for c in payload.get("checks", []) if c.get("status") == "OK")
    ko = sum(1 for c in payload.get("checks", []) if c.get("status") == "KO")
    if ko == 0 and ok > 0:
        score_class = "score-ok"
    elif ok == 0 and ko > 0:
        score_class = "score-ko"
    else:
        score_class = "score-mixed"

    rows = []
    for c in payload.get("checks", []):
        ec = c.get("ecart") or ""
        ec_html = f"<div class='ecart'>{escape(str(ec))}</div>" if ec else ""
        status = str(c.get("status", "")).strip() or "?"
        label = c.get("label") or ""
        rows.append(
            f"<tr>"
            f"<td><code>{escape(str(c.get('id', '')))}</code></td>"
            f"<td><span class='badge badge-{escape(status)}'>{escape(status)}</span></td>"
            f"<td class='cell'>{escape(str(label))}</td>"
            f"<td class='cell'>{escape(str(c.get('expected', '')))}</td>"
            f"<td class='cell'>{escape(str(c.get('actual', '')))}{ec_html}</td>"
            f"</tr>"
        )

    title = f"{payload.get('project', '')} — {payload.get('tool', '')}"
    html = (
        f"<!doctype html>\n"
        f"<html lang=\"fr\">\n"
        f"<head>\n"
        f"  <meta charset=\"utf-8\">\n"
        f"  <title>{escape(title)}</title>\n"
        f"  <style>{_CSS}</style>\n"
        f"</head>\n"
        f"<body>\n"
        f"  <header>\n"
        f"    <h1>{escape(str(payload.get('tool', 'tool')))}</h1>\n"
        f"    <div class=\"meta\">\n"
        f"      Project: <code>{escape(str(payload.get('project', '')))}</code> ·\n"
        f"      Phase: {escape(str(payload.get('phase', '')))} ·\n"
        f"      Run at: {escape(str(payload.get('run_at', '')))}\n"
        f"    </div>\n"
        f"    <div class=\"score {score_class}\">Score : {escape(str(payload.get('score', '')))}</div>\n"
        f"  </header>\n"
        f"  <table>\n"
        f"    <thead><tr><th>ID</th><th>Status</th><th>Label</th><th>Expected</th><th>Actual</th></tr></thead>\n"
        f"    <tbody>{''.join(rows)}</tbody>\n"
        f"  </table>\n"
        f"</body>\n"
        f"</html>\n"
    )

    # New convention (per 2026-06-01 director decision):
    #   qcheck-report-<tool>-<ts>.json  →  qcheck-report-<tool>-<ts>.html
    # Legacy files (run_*.json) continue to render with the historical
    # "report_*.html" companion so existing artefacts keep their pairs.
    name = json_path.name
    if name.startswith("run_"):
        html_name = name.replace("run_", "report_").replace(".json", ".html")
    else:
        html_name = name[:-5] + ".html" if name.lower().endswith(".json") else name + ".html"
    out_path = json_path.with_name(html_name)
    out_path.write_text(html, encoding="utf-8")
    return out_path
