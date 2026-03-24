# WorkWise - Session Recorder & Accountability Partner

A Claude Code skill that records your screen activity during work sessions and generates honest accountability reports.

## What it does

1. Runs in the background capturing screenshots and tracking which apps/windows you use
2. When you stop, Claude analyzes everything and generates a detailed report with goal tracking, focus analysis, wasted time breakdown, and actionable recommendations
3. Screenshots are deleted after analysis — only text descriptions are kept

## Setup

### Prerequisites

- [Claude Code](https://docs.anthropic.com/en/docs/claude-code) installed
- Python 3.10+
- WSL2 (Windows), macOS, or Linux with X11

### Install

1. Copy this folder to `~/.claude/skills/workwise/`

2. Create the sessions directory:
   ```bash
   mkdir -p ~/.workwise-skill-sessions
   ```

3. Dependencies are installed automatically on first run, or manually:
   ```bash
   pip install mss Pillow numpy flask
   ```

## Usage

All interaction happens through Claude Code (terminal or VS Code extension).

### Start a session

Tell Claude:
```
start recording
```

Claude will:
- Ask what you plan to work on (your session goals)
- Launch the background recorder
- Confirm recording has started

Then just work normally.

### Stop and get your report

Tell Claude:
```
stop recording
```

Claude will:
- Stop the recorder
- Analyze your screenshots, window history, browser history, and git activity
- Generate a full accountability report (10 sections)
- Delete the screenshots
- Open the report in your browser

### The report includes

1. **Session overview** — what happened in plain language
2. **Goal tracking** — did you achieve what you set out to do?
3. **Work accomplished** — concrete deliverables, not vague summaries
4. **Time allocation** — how you actually spent your time (with bar charts)
5. **Focus analysis** — deep work stretches, context switches, distractions
6. **Wasted time** — every unproductive period, timestamped, no sugarcoating
7. **Technical decisions** — observations about your coding/architecture choices
8. **Session scorecard** — quick-reference metrics table
9. **Recommendations** — specific actions for your next session
10. **Client summary** — copy-paste ready update for Slack/email

### Manage your goals

```
set my goals
```

Claude reads/updates `~/.workwise-skill-sessions/goals.md` — your persistent priorities that carry across sessions.

### Refine the report

After generating, you can ask Claude to:
- Adjust assessments ("that YouTube time was actually research for goal 2")
- Reformat as a Slack message or standup update
- Answer questions ("how much time did I spend in Figma?")

## Privacy

- **App exclusion** — password managers, banking apps, and incognito windows are never captured. Edit `~/.workwise-skill-sessions/excluded_apps.json` to customize.
- **Ephemeral screenshots** — captured during recording, deleted after report generation. Only text descriptions are stored.
- **PII redaction** — credit cards, SSNs, API keys, and other sensitive patterns are automatically redacted from all stored text.
- **Local only** — no cloud, no external APIs. Everything stays on your machine.

## Files

```
~/.claude/skills/workwise/
  SKILL.md        # Skill definition (how Claude uses WorkWise)
  collector.py    # Background screenshot & window capture daemon
  context.py      # Browser history & git repo detection
  report.py       # HTML report generator
  redact.py       # PII detection & redaction
  dashboard.py    # Optional web dashboard (python3 dashboard.py)

~/.workwise-skill-sessions/
  current_session.json    # Active session metadata
  goals.md                # Your persistent goals
  excluded_apps.json      # Apps to never screenshot
  sessions/
    2026-03-23_1500/
      timeline.jsonl      # Window title log (every 10s)
      session.jsonl       # Keyframe metadata
      report.json         # Structured report data
      report.html         # Interactive HTML report
```

## Optional: Web Dashboard

A browser-based UI for starting/stopping sessions and viewing history:

```bash
python3 ~/.claude/skills/workwise/dashboard.py
# Opens at http://localhost:5050
```