"""
WorkWise Report Generator - Creates interactive HTML report from report.json.
Run: python3 report.py --session-dir ~/.workwise-skill-sessions/sessions/2026-03-23_1914

Reads report.json from the session directory and generates report.html —
a standalone dark-themed page with all 10 accountability report sections.
"""

import argparse
import json
import html
import sys
from pathlib import Path


def fmt_duration(seconds: int) -> str:
    if seconds < 60:
        return f"{seconds}s"
    m, s = divmod(seconds, 60)
    if m < 60:
        return f"{m}m"
    h, m = divmod(m, 60)
    return f"{h}h {m}m"


def status_color(status: str) -> str:
    return {
        "completed": "#238636",
        "partial": "#d29922",
        "not_started": "#da3633",
        "abandoned": "#8b949e",
    }.get(status, "#8b949e")


def status_icon(status: str) -> str:
    return {
        "completed": "&#10003;",
        "partial": "&#9679;",
        "not_started": "&#10007;",
        "abandoned": "&#8856;",
    }.get(status, "?")


def category_color(cat: str) -> str:
    colors = {
        "coding": "#58a6ff", "research": "#d2a8ff", "design": "#a259ff",
        "communication": "#ffa657", "browsing": "#f78166", "distraction": "#da3633",
        "idle/unfocused": "#da3633", "planning": "#7ee787", "review": "#79c0ff",
        "testing": "#56d364", "documentation": "#e3b341", "meeting": "#bb9af7",
    }
    return colors.get(cat.lower(), "#8b949e")


def focus_color(score: int) -> str:
    if score >= 7:
        return "#238636"
    if score >= 4:
        return "#d29922"
    return "#da3633"


def _bar_blocks(pct: float, max_blocks: int = 20) -> str:
    full = int(pct / 100 * max_blocks)
    half = 1 if (pct / 100 * max_blocks - full) >= 0.5 else 0
    return "\u2588" * full + ("\u258c" if half else "")


def generate_html(report: dict, session_dir: Path) -> str:
    name = report.get("session_name", session_dir.name)
    duration = report.get("duration_seconds", 0)
    overview = report.get("session_overview", "")
    goals = report.get("goals", [])
    scorecard = report.get("goal_scorecard", [])
    work = report.get("work_accomplished", [])
    time_alloc = report.get("time_allocation", [])
    focus = report.get("focus_analysis", {})
    wasted = report.get("wasted_time", [])
    tech = report.get("technical_decisions", [])
    sc = report.get("scorecard", {})
    recs = report.get("recommendations", [])
    client = report.get("client_summary", "")

    focus_score = focus.get("focus_score", sc.get("focus_score", 0))
    fc = focus_color(focus_score)

    # --- Section 1: Overview ---
    overview_html = f'<div class="prose">{html.escape(overview)}</div>' if overview else '<div class="empty">No overview.</div>'

    # --- Section 2: Goal Scorecard ---
    goals_html = ""
    for g in scorecard:
        s = g.get("status", "not_started")
        sc_c = status_color(s)
        si = status_icon(s)
        done = html.escape(g.get("what_was_done", ""))
        remains = html.escape(g.get("what_remains", ""))
        goals_html += f"""
        <div class="goal-card">
            <div class="goal-header">
                <span class="goal-status" style="color:{sc_c}">{si}</span>
                <span class="goal-name">{html.escape(g.get('goal', ''))}</span>
                <span class="goal-status-label" style="background:{sc_c}20;color:{sc_c}">{s.replace('_', ' ').title()}</span>
            </div>
            <div class="goal-details">
                <div class="goal-time">Time spent: <strong>{fmt_duration(g.get('time_spent_seconds', 0))}</strong></div>
                {f'<div class="goal-done"><strong>Done:</strong> {done}</div>' if done else ''}
                {f'<div class="goal-remains"><strong>Remains:</strong> {remains}</div>' if remains else ''}
            </div>
        </div>"""
    if not goals_html:
        goals_html = '<div class="empty">No goals were set for this session.</div>'

    # --- Section 3: Work Accomplished ---
    work_html = ""
    if work:
        work_html = "<ul class='work-list'>" + "".join(f"<li>{html.escape(w)}</li>" for w in work) + "</ul>"
    else:
        work_html = '<div class="empty">No deliverables recorded.</div>'

    # --- Section 4: Time Allocation ---
    alloc_html = ""
    for t in time_alloc:
        cat = t.get("category", "other")
        secs = t.get("seconds", 0)
        pct = t.get("percent", 0)
        bars = _bar_blocks(pct)
        alloc_html += f"""
        <div class="breakdown-bar">
            <div class="bar-label" style="color:{category_color(cat)}">{html.escape(cat.title())}</div>
            <div style="flex:1"><div class="bar-fill" style="width:{pct}%;background:{category_color(cat)}">{bars}</div></div>
            <div class="bar-pct">{fmt_duration(secs)} ({pct}%)</div>
        </div>"""
    if not alloc_html:
        alloc_html = '<div class="empty">No time data.</div>'

    # --- Section 5: Focus Analysis ---
    longest_task = focus.get("longest_deep_work_task", "")
    longest_secs = focus.get("longest_deep_work_seconds", 0)
    switches = focus.get("context_switches", sc.get("context_switches", 0))
    procrastination = focus.get("procrastination_notes", "")

    distractions_html = ""
    for d in focus.get("distractions", []):
        distractions_html += f"""
        <div class="distraction-row">
            <span class="distraction-time">{html.escape(str(d.get('start', '')))}</span>
            <span class="distraction-desc">{html.escape(d.get('description', ''))}</span>
            <span class="distraction-dur">{fmt_duration(d.get('duration_seconds', 0))}</span>
        </div>"""

    # --- Section 6: Wasted Time ---
    wasted_html = ""
    total_wasted = 0
    for w in wasted:
        total_wasted += w.get("duration_seconds", 0)
        justified_cls = "justified" if w.get("justified") else "unjustified"
        wasted_html += f"""
        <div class="wasted-row {justified_cls}">
            <div class="wasted-time">{html.escape(str(w.get('start', '')))} &ndash; {html.escape(str(w.get('end', '')))}</div>
            <div class="wasted-desc">{html.escape(w.get('description', ''))}</div>
            <div class="wasted-dur">{fmt_duration(w.get('duration_seconds', 0))}</div>
            <div class="wasted-note">{html.escape(w.get('justification_note', ''))}</div>
        </div>"""
    if not wasted_html:
        wasted_html = '<div class="empty" style="color:var(--green)">No wasted time detected. Nice work.</div>'

    wasted_pct = round(total_wasted / duration * 100, 1) if duration else 0

    # --- Section 7: Technical Decisions ---
    tech_html = ""
    if tech:
        tech_html = "<ul class='work-list'>" + "".join(f"<li>{html.escape(t)}</li>" for t in tech) + "</ul>"

    # --- Section 8: Scorecard ---
    deep_work_pct = sc.get("deep_work_percent", 0)
    on_task = 100 - wasted_pct
    scorecard_table = f"""
    <table class="scorecard-table">
        <tr><td>Duration</td><td><strong>{html.escape(sc.get('duration_formatted', fmt_duration(duration)))}</strong></td></tr>
        <tr><td>Focus Score</td><td><strong style="color:{fc}">{focus_score}/10</strong></td></tr>
        <tr><td>Deep Work Ratio</td><td><strong>{deep_work_pct}%</strong></td></tr>
        <tr><td>Goals Completed</td><td><strong>{html.escape(str(sc.get('goals_completed', '')))}</strong></td></tr>
        <tr><td>Context Switches</td><td><strong>{switches}</strong></td></tr>
        <tr><td>Longest Focus Block</td><td><strong>{html.escape(str(sc.get('longest_focus_block', '')))}</strong></td></tr>
        <tr><td>Wasted Time</td><td><strong style="color:{'var(--red)' if wasted_pct > 15 else 'var(--text)'}">{html.escape(str(sc.get('wasted_time', f'{fmt_duration(total_wasted)} ({wasted_pct}%)')))}</strong></td></tr>
    </table>"""

    # --- Section 9: Recommendations ---
    recs_html = ""
    for r in recs:
        if isinstance(r, dict):
            recs_html += f"""
            <div class="rec-card">
                <div class="rec-what"><strong>Do:</strong> {html.escape(r.get('what', ''))}</div>
                <div class="rec-why"><strong>Why:</strong> {html.escape(r.get('why', ''))}</div>
                <div class="rec-how"><strong>How:</strong> {html.escape(r.get('how', ''))}</div>
            </div>"""
        else:
            recs_html += f'<div class="rec-card"><div class="rec-what">{html.escape(str(r))}</div></div>'
    if not recs_html:
        recs_html = '<div class="empty">No recommendations.</div>'

    # --- Section 10: Client Summary ---
    client_html = f'<div class="client-block">{html.escape(client)}</div>' if client else '<div class="empty">No client summary.</div>'

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8"><meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>WorkWise Report - {html.escape(name)}</title>
<style>
:root {{
    --bg: #0d1117; --card: #161b22; --border: #30363d;
    --text: #c9d1d9; --text-muted: #8b949e; --accent: #58a6ff;
    --green: #238636; --yellow: #d29922; --red: #da3633;
}}
* {{ margin: 0; padding: 0; box-sizing: border-box; }}
body {{ font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif;
       background: var(--bg); color: var(--text); line-height: 1.6; }}
.container {{ max-width: 1000px; margin: 0 auto; padding: 24px; }}
.header {{ text-align: center; padding: 32px 0 24px; border-bottom: 1px solid var(--border); margin-bottom: 24px; }}
.header h1 {{ font-size: 24px; margin-bottom: 8px; }}
.header .meta {{ color: var(--text-muted); font-size: 14px; }}
.card {{ background: var(--card); border: 1px solid var(--border); border-radius: 8px;
        padding: 20px; margin-bottom: 20px; }}
.card h2 {{ font-size: 16px; font-weight: 600; margin-bottom: 16px; color: var(--text);
           padding-bottom: 8px; border-bottom: 1px solid var(--border); }}
.card h2 .section-num {{ color: var(--accent); margin-right: 8px; }}
.prose {{ font-size: 14px; line-height: 1.8; }}
.metrics-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(130px, 1fr)); gap: 12px; }}
.metric {{ text-align: center; padding: 16px; background: var(--bg); border-radius: 8px; }}
.metric-value {{ font-size: 28px; font-weight: 700; }}
.metric-label {{ font-size: 11px; color: var(--text-muted); text-transform: uppercase; letter-spacing: 0.5px; margin-top: 4px; }}
.goal-card {{ background: var(--bg); border-radius: 8px; padding: 16px; margin-bottom: 12px; }}
.goal-header {{ display: flex; align-items: center; gap: 10px; margin-bottom: 8px; }}
.goal-status {{ font-size: 18px; }}
.goal-name {{ font-weight: 600; flex: 1; }}
.goal-status-label {{ padding: 2px 10px; border-radius: 12px; font-size: 12px; font-weight: 500; }}
.goal-details {{ padding-left: 28px; font-size: 13px; }}
.goal-time {{ color: var(--text-muted); margin-bottom: 4px; }}
.goal-done, .goal-remains {{ margin-bottom: 4px; color: var(--text-muted); }}
.work-list {{ padding-left: 20px; font-size: 14px; }}
.work-list li {{ margin-bottom: 8px; }}
.breakdown-bar {{ display: flex; align-items: center; gap: 10px; margin: 6px 0; }}
.breakdown-bar .bar-fill {{ height: 24px; border-radius: 4px; min-width: 3px; display: flex;
    align-items: center; padding-left: 6px; font-size: 11px; color: rgba(255,255,255,0.8);
    font-family: monospace; letter-spacing: -1px; overflow: hidden; white-space: nowrap; }}
.breakdown-bar .bar-label {{ font-size: 13px; min-width: 130px; font-weight: 500; }}
.breakdown-bar .bar-pct {{ font-size: 13px; color: var(--text-muted); min-width: 110px; text-align: right; }}
.focus-grid {{ display: grid; grid-template-columns: 1fr 1fr; gap: 12px; margin-bottom: 16px; }}
@media (max-width: 600px) {{ .focus-grid {{ grid-template-columns: 1fr; }} }}
.focus-item {{ background: var(--bg); border-radius: 8px; padding: 14px; }}
.focus-item .label {{ font-size: 11px; color: var(--text-muted); text-transform: uppercase; letter-spacing: 0.5px; margin-bottom: 4px; }}
.focus-item .value {{ font-size: 18px; font-weight: 600; }}
.distraction-row {{ display: flex; gap: 12px; padding: 8px 0; border-bottom: 1px solid var(--border); font-size: 13px; }}
.distraction-time {{ color: var(--text-muted); min-width: 50px; }}
.distraction-desc {{ flex: 1; }}
.distraction-dur {{ color: var(--red); font-weight: 500; min-width: 50px; text-align: right; }}
.wasted-row {{ padding: 12px; margin-bottom: 8px; border-radius: 8px; background: var(--bg); font-size: 13px; }}
.wasted-row.unjustified {{ border-left: 3px solid var(--red); }}
.wasted-row.justified {{ border-left: 3px solid var(--yellow); }}
.wasted-time {{ color: var(--text-muted); margin-bottom: 4px; }}
.wasted-desc {{ font-weight: 500; margin-bottom: 4px; }}
.wasted-dur {{ color: var(--red); font-weight: 600; margin-bottom: 4px; }}
.wasted-note {{ color: var(--text-muted); font-style: italic; }}
.scorecard-table {{ width: 100%; font-size: 14px; }}
.scorecard-table td {{ padding: 10px 12px; border-bottom: 1px solid var(--border); }}
.scorecard-table td:first-child {{ color: var(--text-muted); width: 50%; }}
.rec-card {{ background: var(--bg); border-radius: 8px; padding: 16px; margin-bottom: 12px;
             border-left: 3px solid var(--accent); }}
.rec-what {{ font-size: 14px; font-weight: 500; margin-bottom: 6px; }}
.rec-why {{ font-size: 13px; color: var(--text-muted); margin-bottom: 4px; }}
.rec-how {{ font-size: 13px; color: var(--accent); }}
.client-block {{ background: var(--bg); border-radius: 8px; padding: 20px; white-space: pre-wrap;
                 font-size: 14px; line-height: 1.7; border-left: 3px solid var(--green); }}
.empty {{ text-align: center; padding: 20px; color: var(--text-muted); font-style: italic; }}
.two-col {{ display: grid; grid-template-columns: 1fr 1fr; gap: 20px; }}
@media (max-width: 700px) {{ .two-col {{ grid-template-columns: 1fr; }} }}
.procrastination {{ background: var(--bg); border-radius: 8px; padding: 12px; margin-top: 12px;
                    font-size: 13px; color: var(--text-muted); border-left: 3px solid var(--yellow); }}
.privacy-note {{ text-align: center; padding: 12px; color: var(--text-muted); font-size: 12px; }}
</style>
</head>
<body>
<div class="container">
    <div class="header">
        <h1>WorkWise Accountability Report</h1>
        <div class="meta">{html.escape(name)} &middot; {html.escape(sc.get('duration_formatted', fmt_duration(duration)))}</div>
    </div>

    <!-- Scorecard (top-level metrics) -->
    <div class="card">
        <div class="metrics-grid">
            <div class="metric">
                <div class="metric-value" style="color:{fc}">{focus_score}/10</div>
                <div class="metric-label">Focus Score</div>
            </div>
            <div class="metric">
                <div class="metric-value" style="color:var(--green)">{deep_work_pct}%</div>
                <div class="metric-label">Deep Work</div>
            </div>
            <div class="metric">
                <div class="metric-value">{switches}</div>
                <div class="metric-label">Context Switches</div>
            </div>
            <div class="metric">
                <div class="metric-value" style="color:{'var(--red)' if wasted_pct > 15 else 'var(--text)'}">{fmt_duration(total_wasted)}</div>
                <div class="metric-label">Wasted Time</div>
            </div>
            <div class="metric">
                <div class="metric-value">{html.escape(sc.get('duration_formatted', fmt_duration(duration)))}</div>
                <div class="metric-label">Duration</div>
            </div>
        </div>
    </div>

    <!-- 1. Session Overview -->
    <div class="card">
        <h2><span class="section-num">1</span>Session Overview</h2>
        {overview_html}
    </div>

    <!-- 2. Goal Tracking -->
    <div class="card">
        <h2><span class="section-num">2</span>Goal Tracking</h2>
        {goals_html}
    </div>

    <!-- 3. Work Accomplished -->
    <div class="card">
        <h2><span class="section-num">3</span>Work Accomplished</h2>
        {work_html}
    </div>

    <!-- 4. Time Allocation -->
    <div class="card">
        <h2><span class="section-num">4</span>Time Allocation</h2>
        {alloc_html}
    </div>

    <!-- 5. Focus Analysis -->
    <div class="card">
        <h2><span class="section-num">5</span>Focus Analysis</h2>
        <div class="focus-grid">
            <div class="focus-item">
                <div class="label">Longest Deep Work</div>
                <div class="value">{fmt_duration(longest_secs)}</div>
                <div style="font-size:12px;color:var(--text-muted);margin-top:4px">{html.escape(longest_task)}</div>
            </div>
            <div class="focus-item">
                <div class="label">Context Switches</div>
                <div class="value">{switches}</div>
            </div>
        </div>
        {f'<h3 style="font-size:13px;color:var(--text-muted);margin-bottom:8px">Distractions</h3>{distractions_html}' if distractions_html else '<div class="empty">No distractions detected.</div>'}
        {f'<div class="procrastination"><strong>Procrastination:</strong> {html.escape(procrastination)}</div>' if procrastination else ''}
    </div>

    <!-- 6. Wasted Time -->
    <div class="card">
        <h2><span class="section-num">6</span>Wasted Time {f'<span style="font-size:13px;color:var(--red);font-weight:400">({fmt_duration(total_wasted)}, {wasted_pct}%)</span>' if total_wasted else ''}</h2>
        {wasted_html}
    </div>

    {f'''<!-- 7. Technical Decisions -->
    <div class="card">
        <h2><span class="section-num">7</span>Technical Decisions</h2>
        {tech_html}
    </div>''' if tech else ''}

    <!-- 8. Session Scorecard -->
    <div class="card">
        <h2><span class="section-num">8</span>Session Scorecard</h2>
        {scorecard_table}
    </div>

    <!-- 9. Recommendations -->
    <div class="card">
        <h2><span class="section-num">9</span>Recommendations for Next Session</h2>
        {recs_html}
    </div>

    <!-- 10. Client Summary -->
    <div class="card">
        <h2><span class="section-num">10</span>Client Summary &mdash; Ready to Share</h2>
        {client_html}
    </div>

    <div class="privacy-note">Screenshots were analyzed then deleted for privacy. Report is text-only.</div>
</div>
</body>
</html>"""


def main():
    parser = argparse.ArgumentParser(description="Generate WorkWise HTML report")
    parser.add_argument("--session-dir", required=True, help="Session directory containing report.json")
    args = parser.parse_args()

    session_dir = Path(args.session_dir)
    report_path = session_dir / "report.json"

    if not report_path.exists():
        print(f"Error: {report_path} not found", file=sys.stderr)
        sys.exit(1)

    report = json.loads(report_path.read_text())
    html_content = generate_html(report, session_dir)

    out_path = session_dir / "report.html"
    out_path.write_text(html_content)
    print(f"Report generated: {out_path}")


if __name__ == "__main__":
    main()