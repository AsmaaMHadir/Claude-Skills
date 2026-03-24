"""
WorkWise Dashboard - Local web interface for session recording.
Run: python3 dashboard.py [--port 5050]
"""

import argparse
import json
import os
import signal
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

from flask import Flask, jsonify, render_template_string, send_from_directory

app = Flask(__name__)

SESSIONS_ROOT = Path.home() / ".workwise-skill-sessions"
COLLECTOR_SCRIPT = Path(__file__).parent / "collector.py"

# ---------------------------------------------------------------------------
# App colors for timeline visualization
# ---------------------------------------------------------------------------

APP_COLORS = {
    "code": "#519aba",
    "cursor": "#19b5fe",
    "zed": "#9b59b6",
    "brave": "#fb542b",
    "chrome": "#e8a634",
    "firefox": "#e66000",
    "explorer": "#dcb67a",
    "terminal": "#4ec9b0",
    "iterm2": "#4ec9b0",
    "warp": "#4ec9b0",
    "slack": "#611f69",
    "discord": "#5865f2",
    "figma": "#a259ff",
    "notion": "#e0e0e0",
    "error": "#666",
    "unknown": "#888",
}

COLOR_PALETTE = [
    "#58a6ff", "#f78166", "#d2a8ff", "#7ee787", "#ffa657",
    "#79c0ff", "#ff7b72", "#bb9af7", "#56d364", "#e3b341",
    "#a5d6ff", "#ffa198", "#cabcff", "#aff5b4",
]


def app_color(name: str) -> str:
    key = name.lower().split(".")[0]
    if key in APP_COLORS:
        return APP_COLORS[key]
    return COLOR_PALETTE[hash(key) % len(COLOR_PALETTE)]


# ---------------------------------------------------------------------------
# Utility functions
# ---------------------------------------------------------------------------

def get_current_session() -> dict | None:
    path = SESSIONS_ROOT / "current_session.json"
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text())
        pid = data.get("pid")
        if pid:
            os.kill(pid, 0)
        return data
    except (ProcessLookupError, OSError, json.JSONDecodeError):
        return None


def list_sessions() -> list[dict]:
    sessions_dir = SESSIONS_ROOT / "sessions"
    if not sessions_dir.exists():
        return []
    results = []
    for d in sorted(sessions_dir.iterdir(), reverse=True):
        if not d.is_dir():
            continue
        timeline = read_timeline(d)
        kf_dir = d / "keyframes"
        kf_count = len(list(kf_dir.glob("*.jpg"))) if kf_dir.exists() else 0
        duration = 0
        if len(timeline) >= 2:
            try:
                t0 = datetime.fromisoformat(timeline[0]["ts"])
                t1 = datetime.fromisoformat(timeline[-1]["ts"])
                duration = int((t1 - t0).total_seconds())
            except (ValueError, KeyError):
                pass
        has_report = (d / "report.html").exists()
        results.append({
            "name": d.name,
            "date": d.name.replace("_", " "),
            "duration": duration,
            "keyframes": kf_count,
            "entries": len(timeline),
            "has_report": has_report,
        })
    return results


def read_timeline(session_dir: Path) -> list[dict]:
    path = session_dir / "timeline.jsonl"
    if not path.exists():
        return []
    entries = []
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            entries.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return entries


def read_session_events(session_dir: Path) -> list[dict]:
    path = session_dir / "session.jsonl"
    if not path.exists():
        return []
    entries = []
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            entries.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return entries


def compute_app_breakdown(timeline: list[dict]) -> list[dict]:
    counts: dict[str, int] = {}
    for entry in timeline:
        app_name = entry.get("app", "unknown")
        counts[app_name] = counts.get(app_name, 0) + 1
    total = sum(counts.values()) or 1
    result = []
    for app_name, count in sorted(counts.items(), key=lambda x: -x[1]):
        result.append({
            "app": app_name,
            "seconds": count * 10,
            "percent": round(count / total * 100, 1),
            "color": app_color(app_name),
        })
    return result


def compute_timeline_segments(timeline: list[dict]) -> list[dict]:
    if not timeline:
        return []
    segments = []
    current_app = timeline[0].get("app", "unknown")
    current_title = timeline[0].get("title", "")
    start_ts = timeline[0].get("ts", "")
    count = 1
    for entry in timeline[1:]:
        a = entry.get("app", "unknown")
        t = entry.get("title", "")
        if a == current_app and t == current_title:
            count += 1
        else:
            segments.append({
                "app": current_app,
                "title": current_title,
                "start": start_ts,
                "end": entry.get("ts", ""),
                "seconds": count * 10,
                "color": app_color(current_app),
            })
            current_app = a
            current_title = t
            start_ts = entry.get("ts", "")
            count = 1
    segments.append({
        "app": current_app,
        "title": current_title,
        "start": start_ts,
        "end": timeline[-1].get("ts", ""),
        "seconds": count * 10,
        "color": app_color(current_app),
    })
    return segments


def fmt_duration(seconds: int) -> str:
    if seconds < 60:
        return f"{seconds}s"
    m, s = divmod(seconds, 60)
    if m < 60:
        return f"{m}m {s}s"
    h, m = divmod(m, 60)
    return f"{h}h {m}m"


# ---------------------------------------------------------------------------
# API routes
# ---------------------------------------------------------------------------

@app.route("/api/status")
def api_status():
    session = get_current_session()
    if not session:
        return jsonify({"recording": False})
    session_dir = Path(session["dir"])
    timeline = read_timeline(session_dir)
    kf_dir = session_dir / "keyframes"
    kf_count = len(list(kf_dir.glob("*.jpg"))) if kf_dir.exists() else 0
    elapsed = 0
    try:
        start = datetime.fromisoformat(session["start"])
        elapsed = int((datetime.now(start.tzinfo) - start).total_seconds())
    except (ValueError, KeyError):
        pass
    recent = []
    seen = set()
    for e in reversed(timeline[-20:]):
        title = e.get("title", "")
        if title and title not in seen:
            seen.add(title)
            recent.append({"app": e.get("app", ""), "title": title})
        if len(recent) >= 5:
            break
    return jsonify({
        "recording": True,
        "session_name": session_dir.name,
        "elapsed": elapsed,
        "elapsed_fmt": fmt_duration(elapsed),
        "keyframes": kf_count,
        "timeline_entries": len(timeline),
        "recent": recent,
    })


@app.route("/api/start", methods=["POST"])
def api_start():
    existing = get_current_session()
    if existing:
        return jsonify({"error": "Session already recording", "session": existing["dir"]}), 409
    SESSIONS_ROOT.mkdir(parents=True, exist_ok=True)
    session_name = datetime.now().strftime("%Y-%m-%d_%H%M")
    session_dir = SESSIONS_ROOT / "sessions" / session_name
    session_dir.mkdir(parents=True, exist_ok=True)
    (session_dir / "keyframes").mkdir(exist_ok=True)
    proc = subprocess.Popen(
        [sys.executable, str(COLLECTOR_SCRIPT), "--session-dir", str(session_dir)],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    meta = {
        "pid": proc.pid,
        "dir": str(session_dir),
        "start": datetime.now().astimezone().isoformat(),
    }
    (SESSIONS_ROOT / "current_session.json").write_text(json.dumps(meta))
    return jsonify({"status": "recording", "session": session_name, "pid": proc.pid})


@app.route("/api/stop", methods=["POST"])
def api_stop():
    session = get_current_session()
    if not session:
        return jsonify({"error": "No active session"}), 404
    pid = session["pid"]
    try:
        os.kill(pid, signal.SIGTERM)
        for _ in range(30):
            time.sleep(0.1)
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                break
        else:
            os.kill(pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    meta_path = SESSIONS_ROOT / "current_session.json"
    meta_path.unlink(missing_ok=True)
    session_name = Path(session["dir"]).name
    return jsonify({"status": "stopped", "session": session_name})


@app.route("/api/sessions")
def api_sessions():
    return jsonify(list_sessions())


@app.route("/api/session/<name>")
def api_session(name: str):
    session_dir = SESSIONS_ROOT / "sessions" / name
    if not session_dir.exists():
        return jsonify({"error": "Session not found"}), 404
    timeline = read_timeline(session_dir)
    events = read_session_events(session_dir)
    breakdown = compute_app_breakdown(timeline)
    segments = compute_timeline_segments(timeline)
    duration = 0
    if len(timeline) >= 2:
        try:
            t0 = datetime.fromisoformat(timeline[0]["ts"])
            t1 = datetime.fromisoformat(timeline[-1]["ts"])
            duration = int((t1 - t0).total_seconds())
        except (ValueError, KeyError):
            pass
    return jsonify({
        "name": name,
        "duration": duration,
        "duration_fmt": fmt_duration(duration),
        "breakdown": breakdown,
        "segments": segments,
        "events": events,
        "timeline_count": len(timeline),
        "keyframe_count": len(events),
    })


@app.route("/session/<name>/keyframes/<filename>")
def serve_keyframe(name: str, filename: str):
    kf_dir = SESSIONS_ROOT / "sessions" / name / "keyframes"
    return send_from_directory(str(kf_dir), filename, mimetype="image/jpeg")


@app.route("/session/<name>/report")
def serve_report(name: str):
    session_dir = SESSIONS_ROOT / "sessions" / name
    report_path = session_dir / "report.html"
    if not report_path.exists():
        return "Report not found", 404
    # Inject <base> tag so relative keyframe paths resolve correctly
    content = report_path.read_text()
    base_tag = f'<base href="/session/{name}/">'
    content = content.replace("<head>", f"<head>{base_tag}", 1)
    return content


# ---------------------------------------------------------------------------
# HTML templates
# ---------------------------------------------------------------------------

DARK_CSS = """
:root {
    --bg: #0d1117; --card: #161b22; --border: #30363d;
    --text: #c9d1d9; --text-muted: #8b949e; --accent: #58a6ff;
    --green: #238636; --green-bright: #2ea043; --red: #da3633;
}
* { margin: 0; padding: 0; box-sizing: border-box; }
body { font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif;
       background: var(--bg); color: var(--text); line-height: 1.5; }
a { color: var(--accent); text-decoration: none; }
a:hover { text-decoration: underline; }
.container { max-width: 1100px; margin: 0 auto; padding: 24px; }
.nav { background: var(--card); border-bottom: 1px solid var(--border); padding: 12px 24px;
       display: flex; align-items: center; gap: 16px; }
.nav h1 { font-size: 18px; font-weight: 600; }
.nav a { color: var(--text-muted); font-size: 14px; }
.card { background: var(--card); border: 1px solid var(--border); border-radius: 8px;
        padding: 20px; margin-bottom: 20px; }
.card h2 { font-size: 16px; font-weight: 600; margin-bottom: 12px; color: var(--text); }
.status-badge { display: inline-flex; align-items: center; gap: 8px; padding: 4px 12px;
                border-radius: 20px; font-size: 13px; font-weight: 500; }
.status-badge.recording { background: rgba(35,134,54,0.2); color: #3fb950; }
.status-badge.idle { background: rgba(139,148,158,0.15); color: var(--text-muted); }
.pulse { width: 8px; height: 8px; border-radius: 50%; background: #3fb950;
         animation: pulse 1.5s infinite; }
@keyframes pulse { 0%,100% { opacity: 1; } 50% { opacity: 0.3; } }
.btn { display: inline-flex; align-items: center; gap: 6px; padding: 8px 18px;
       border-radius: 6px; border: 1px solid var(--border); font-size: 14px;
       font-weight: 500; cursor: pointer; transition: 0.15s; }
.btn-green { background: var(--green); color: #fff; border-color: var(--green-bright); }
.btn-green:hover { background: var(--green-bright); }
.btn-red { background: var(--red); color: #fff; border-color: #f85149; }
.btn-red:hover { background: #f85149; }
.btn:disabled { opacity: 0.5; cursor: not-allowed; }
.stats { display: flex; gap: 24px; margin: 16px 0; flex-wrap: wrap; }
.stat { text-align: center; }
.stat-value { font-size: 28px; font-weight: 700; color: var(--accent); }
.stat-label { font-size: 12px; color: var(--text-muted); text-transform: uppercase; }
table { width: 100%; border-collapse: collapse; font-size: 14px; }
th { text-align: left; padding: 8px 12px; border-bottom: 2px solid var(--border);
     color: var(--text-muted); font-weight: 500; font-size: 12px; text-transform: uppercase; }
td { padding: 8px 12px; border-bottom: 1px solid var(--border); }
tr:hover { background: rgba(88,166,255,0.04); }
.timeline-bar { display: flex; height: 32px; border-radius: 6px; overflow: hidden;
                margin: 8px 0; }
.timeline-segment { position: relative; min-width: 2px; transition: 0.2s; }
.timeline-segment:hover { opacity: 0.8; }
.timeline-segment .tooltip { display: none; position: absolute; bottom: 110%; left: 50%;
    transform: translateX(-50%); background: #1c2128; border: 1px solid var(--border);
    padding: 6px 10px; border-radius: 6px; font-size: 12px; white-space: nowrap; z-index: 10; }
.timeline-segment:hover .tooltip { display: block; }
.breakdown-bar { display: flex; align-items: center; gap: 10px; margin: 6px 0; }
.breakdown-bar .bar-fill { height: 20px; border-radius: 4px; min-width: 3px; transition: 0.3s; }
.breakdown-bar .bar-label { font-size: 13px; min-width: 100px; }
.breakdown-bar .bar-pct { font-size: 13px; color: var(--text-muted); min-width: 60px; text-align: right; }
.gallery { display: grid; grid-template-columns: repeat(auto-fill, minmax(260px, 1fr));
           gap: 12px; margin-top: 12px; }
.gallery-item { position: relative; border-radius: 6px; overflow: hidden;
                border: 1px solid var(--border); cursor: pointer; transition: 0.2s; }
.gallery-item:hover { border-color: var(--accent); transform: translateY(-2px); }
.gallery-item img { width: 100%; height: 160px; object-fit: cover; display: block; }
.gallery-item .caption { padding: 6px 10px; font-size: 11px; color: var(--text-muted);
                         background: var(--card); }
.recent-list { list-style: none; }
.recent-list li { padding: 6px 0; border-bottom: 1px solid var(--border); font-size: 13px;
                  display: flex; gap: 8px; }
.recent-list .app-tag { background: rgba(88,166,255,0.15); color: var(--accent);
                        padding: 1px 8px; border-radius: 10px; font-size: 11px; font-weight: 500; }
.modal-overlay { display: none; position: fixed; inset: 0; background: rgba(0,0,0,0.85);
                 z-index: 100; justify-content: center; align-items: center; cursor: pointer; }
.modal-overlay.active { display: flex; }
.modal-overlay img { max-width: 95vw; max-height: 95vh; border-radius: 8px; }
.empty { text-align: center; padding: 40px; color: var(--text-muted); }
"""

DASHBOARD_HTML = """
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8"><meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>WorkWise Dashboard</title>
    <style>""" + DARK_CSS + """</style>
</head>
<body>
<div class="nav">
    <h1>WorkWise</h1>
    <a href="/">Dashboard</a>
</div>
<div class="container">
    <div class="card">
        <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:12px;">
            <div>
                <div id="status-badge" class="status-badge idle">
                    <span id="status-dot"></span>
                    <span id="status-text">Idle</span>
                </div>
            </div>
            <div>
                <button id="start-btn" class="btn btn-green" onclick="startSession()">Start Recording</button>
                <button id="stop-btn" class="btn btn-red" style="display:none" onclick="stopSession()">Stop Recording</button>
            </div>
        </div>
        <div id="stats" class="stats" style="display:none">
            <div class="stat"><div class="stat-value" id="elapsed">0:00</div><div class="stat-label">Elapsed</div></div>
            <div class="stat"><div class="stat-value" id="kf-count">0</div><div class="stat-label">Keyframes</div></div>
            <div class="stat"><div class="stat-value" id="tl-count">0</div><div class="stat-label">Timeline Entries</div></div>
        </div>
        <div id="recent-section" style="display:none; margin-top:16px;">
            <h2>Recent Activity</h2>
            <ul id="recent-list" class="recent-list"></ul>
        </div>
    </div>
    <div class="card">
        <h2>Session History</h2>
        <div id="sessions-container"></div>
    </div>
</div>
<script>
let polling = null;

async function fetchStatus() {
    const r = await fetch('/api/status');
    const d = await r.json();
    const badge = document.getElementById('status-badge');
    const dot = document.getElementById('status-dot');
    const text = document.getElementById('status-text');
    const stats = document.getElementById('stats');
    const startBtn = document.getElementById('start-btn');
    const stopBtn = document.getElementById('stop-btn');
    const recentSection = document.getElementById('recent-section');
    if (d.recording) {
        badge.className = 'status-badge recording';
        dot.className = 'pulse';
        text.textContent = 'Recording';
        stats.style.display = 'flex';
        startBtn.style.display = 'none';
        stopBtn.style.display = 'inline-flex';
        document.getElementById('elapsed').textContent = d.elapsed_fmt;
        document.getElementById('kf-count').textContent = d.keyframes;
        document.getElementById('tl-count').textContent = d.timeline_entries;
        if (d.recent && d.recent.length > 0) {
            recentSection.style.display = 'block';
            const list = document.getElementById('recent-list');
            list.innerHTML = d.recent.map(r =>
                `<li><span class="app-tag">${esc(r.app)}</span> ${esc(r.title)}</li>`
            ).join('');
        }
        if (!polling) polling = setInterval(fetchStatus, 3000);
    } else {
        badge.className = 'status-badge idle';
        dot.className = '';
        dot.innerHTML = '';
        text.textContent = 'Idle';
        stats.style.display = 'none';
        startBtn.style.display = 'inline-flex';
        stopBtn.style.display = 'none';
        recentSection.style.display = 'none';
        if (polling) { clearInterval(polling); polling = null; }
    }
}

async function startSession() {
    const btn = document.getElementById('start-btn');
    btn.disabled = true;
    await fetch('/api/start', { method: 'POST' });
    btn.disabled = false;
    fetchStatus();
    polling = setInterval(fetchStatus, 3000);
}

async function stopSession() {
    const btn = document.getElementById('stop-btn');
    btn.disabled = true;
    const r = await fetch('/api/stop', { method: 'POST' });
    const d = await r.json();
    btn.disabled = false;
    fetchStatus();
    loadSessions();
    if (d.session) {
        setTimeout(() => window.location.href = '/session/' + d.session, 500);
    }
}

async function loadSessions() {
    const r = await fetch('/api/sessions');
    const sessions = await r.json();
    const container = document.getElementById('sessions-container');
    if (sessions.length === 0) {
        container.innerHTML = '<div class="empty">No sessions recorded yet.</div>';
        return;
    }
    container.innerHTML = `<table>
        <thead><tr><th>Date</th><th>Duration</th><th>Keyframes</th><th></th><th></th></tr></thead>
        <tbody>${sessions.map(s => `<tr>
            <td>${esc(s.date)}</td>
            <td>${fmtDur(s.duration)}</td>
            <td>${s.keyframes}</td>
            <td><a href="/session/${esc(s.name)}">Data</a></td>
            <td>${s.has_report ? `<a href="/session/${esc(s.name)}/report" style="color:#3fb950;font-weight:500">Report</a>` : '<span style="color:var(--text-muted)">No report</span>'}</td>
        </tr>`).join('')}</tbody>
    </table>`;
}

function fmtDur(s) {
    if (s < 60) return s + 's';
    let m = Math.floor(s / 60), sec = s % 60;
    if (m < 60) return m + 'm ' + sec + 's';
    let h = Math.floor(m / 60); m = m % 60;
    return h + 'h ' + m + 'm';
}

function esc(s) {
    const d = document.createElement('div');
    d.textContent = s;
    return d.innerHTML;
}

fetchStatus();
loadSessions();
</script>
</body>
</html>
"""

SESSION_HTML = """
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8"><meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Session {{ name }} - WorkWise</title>
    <style>""" + DARK_CSS + """</style>
</head>
<body>
<div class="nav">
    <h1>WorkWise</h1>
    <a href="/">Dashboard</a>
    <span style="color:var(--text-muted)">/</span>
    <span style="color:var(--text-muted)">{{ name }}</span>
</div>
<div class="container">
    <div class="card">
        <h2>Session Overview</h2>
        <div class="stats" id="overview-stats"></div>
    </div>
    <div class="card">
        <h2>Timeline</h2>
        <div id="timeline-bar" class="timeline-bar"></div>
    </div>
    <div class="card">
        <h2>Activity Breakdown</h2>
        <div id="breakdown"></div>
    </div>
    <div class="card">
        <h2>Keyframes</h2>
        <div id="gallery" class="gallery"></div>
    </div>
    <div class="card">
        <h2>Events</h2>
        <div id="events-table"></div>
    </div>
</div>
<div class="modal-overlay" id="modal" onclick="this.classList.remove('active')">
    <img id="modal-img" src="" alt="keyframe">
</div>
<script>
const SESSION_NAME = "{{ name }}";

async function load() {
    const r = await fetch('/api/session/' + SESSION_NAME);
    const d = await r.json();
    if (d.error) { document.querySelector('.container').innerHTML = '<div class="empty">' + d.error + '</div>'; return; }

    // Overview
    document.getElementById('overview-stats').innerHTML = `
        <div class="stat"><div class="stat-value">${esc(d.duration_fmt)}</div><div class="stat-label">Duration</div></div>
        <div class="stat"><div class="stat-value">${d.keyframe_count}</div><div class="stat-label">Keyframes</div></div>
        <div class="stat"><div class="stat-value">${d.timeline_count}</div><div class="stat-label">Timeline Entries</div></div>
        <div class="stat"><div class="stat-value">${d.breakdown.length}</div><div class="stat-label">Apps Used</div></div>
    `;

    // Timeline bar
    const totalSec = d.segments.reduce((a, s) => a + s.seconds, 0) || 1;
    document.getElementById('timeline-bar').innerHTML = d.segments.map(s => {
        const pct = (s.seconds / totalSec * 100);
        return `<div class="timeline-segment" style="width:${pct}%;background:${s.color}">
            <div class="tooltip"><strong>${esc(s.app)}</strong><br>${esc(s.title)}<br>${Math.round(s.seconds)}s</div>
        </div>`;
    }).join('');

    // Breakdown
    document.getElementById('breakdown').innerHTML = d.breakdown.map(b =>
        `<div class="breakdown-bar">
            <div class="bar-label" style="color:${b.color}">${esc(b.app)}</div>
            <div style="flex:1"><div class="bar-fill" style="width:${b.percent}%;background:${b.color}"></div></div>
            <div class="bar-pct">${b.percent}% (${fmtDur(b.seconds)})</div>
        </div>`
    ).join('');

    // Gallery
    const gallery = document.getElementById('gallery');
    if (d.events.length === 0) {
        gallery.innerHTML = '<div class="empty">No keyframes captured.</div>';
    } else {
        gallery.innerHTML = d.events.map(e => {
            const src = '/session/' + SESSION_NAME + '/keyframes/' + e.file;
            const ts = e.ts ? e.ts.split('T')[1].split('.')[0] : '';
            return `<div class="gallery-item" onclick="openModal('${src}')">
                <img src="${src}" loading="lazy" alt="${esc(e.title)}">
                <div class="caption">${ts} &middot; ${esc(e.app)} &middot; ${e.trigger}</div>
            </div>`;
        }).join('');
    }

    // Events table
    document.getElementById('events-table').innerHTML = `<table>
        <thead><tr><th>Time</th><th>App</th><th>Title</th><th>Trigger</th></tr></thead>
        <tbody>${d.events.map(e => {
            const ts = e.ts ? e.ts.split('T')[1].split('.')[0] : '';
            return `<tr>
                <td>${ts}</td>
                <td>${esc(e.app)}</td>
                <td style="max-width:400px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${esc(e.title)}</td>
                <td>${e.trigger}</td>
            </tr>`;
        }).join('')}</tbody>
    </table>`;
}

function openModal(src) {
    document.getElementById('modal-img').src = src;
    document.getElementById('modal').classList.add('active');
}

function fmtDur(s) {
    if (s < 60) return s + 's';
    let m = Math.floor(s / 60), sec = s % 60;
    if (m < 60) return m + 'm ' + sec + 's';
    let h = Math.floor(m / 60); m = m % 60;
    return h + 'h ' + m + 'm';
}

function esc(s) {
    if (!s) return '';
    const d = document.createElement('div');
    d.textContent = s;
    return d.innerHTML;
}

load();
</script>
</body>
</html>
"""


# ---------------------------------------------------------------------------
# HTML routes
# ---------------------------------------------------------------------------

@app.route("/")
def dashboard():
    return render_template_string(DASHBOARD_HTML)


@app.route("/session/<name>")
def session_view(name: str):
    session_dir = SESSIONS_ROOT / "sessions" / name
    if not session_dir.exists():
        return "Session not found", 404
    return render_template_string(SESSION_HTML, name=name)


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="WorkWise Dashboard")
    parser.add_argument("--port", type=int, default=5050)
    parser.add_argument("--host", default="127.0.0.1")
    args = parser.parse_args()
    print(f"WorkWise Dashboard running at http://{args.host}:{args.port}")
    app.run(host=args.host, port=args.port, debug=False)
