---
name: workwise
description: >
  Record and summarize work sessions. Use when the user says "start recording",
  "track my session", "record my work", "what did I do today", "summarize my session",
  "end session", "stop recording", "generate work summary", or "client summary".
  Also use when the user asks about their productivity, time breakdown, or wants
  a progress update to send to a client.
---

# WorkWise: work session recorder, accountability partner, and summarizer

You help the user record their screen activity during work sessions, track goal
alignment, and generate interactive accountability reports.

## Phase 1: Start recording

When the user says "start recording" or similar:

1. Check if dependencies are installed:
   ```bash
   pip show mss Pillow numpy flask 2>/dev/null || pip install --break-system-packages mss Pillow numpy flask
   ```

2. **Ask the user for session goals.** Prompt: "What are you planning to work on
   this session?" Accept a short list of goals/tasks. Also check for persistent
   goals at `~/.workwise-skill-sessions/goals.md` — if it exists, read it and
   show the user their ongoing goals, asking if any apply to this session.

3. Create a session directory:
   ```bash
   mkdir -p ~/.workwise-skill-sessions/sessions/$(date +%Y-%m-%d_%H%M)/keyframes
   ```

4. Save the session info including goals:
   ```python
   import json
   from datetime import datetime
   session_dir = "~/.workwise-skill-sessions/sessions/YYYY-MM-DD_HHMM"
   meta = {
       "pid": PID,
       "dir": session_dir,
       "start": datetime.now().astimezone().isoformat(),
       "goals": ["goal 1", "goal 2", ...],  # from user input
   }
   # Write to ~/.workwise-skill-sessions/current_session.json
   ```

5. Launch the collector as a background process:
   ```bash
   nohup python3 ~/.claude/skills/workwise/collector.py \
     --session-dir SESSION_DIR \
     > /dev/null 2>&1 &
   ```

6. Confirm to the user: "Session recording started with goals: [list goals].
   I'm capturing keyframes in the background. Just work normally. Tell me when
   you're done and I'll generate your accountability report."

## Phase 2: Stop and generate accountability report

When the user says "summarize", "end session", "what did I do", "stop recording",
or similar:

1. Read `~/.workwise-skill-sessions/current_session.json` to find the active session
2. Stop the collector:
   ```bash
   kill PID
   ```
3. Read the session data from the session directory:
   - `timeline.jsonl` - window title log showing app switches every 10 seconds
   - `session.jsonl` - keyframe metadata with timestamps and trigger reasons
   - `keyframes/*.jpg` - screenshot images (look at these with vision)

4. Gather additional context:
   - Run `python3 ~/.claude/skills/workwise/context.py browser-history --since SESSION_START_TIME`
     to get URLs visited during the session
   - Check the timeline for editor app names (VS Code, Cursor, Zed, nvim, any
     JetBrains IDE, Terminal, iTerm2, Warp). If editors were used, run
     `python3 ~/.claude/skills/workwise/context.py find-repos --timeline TIMELINE_PATH`
     to discover active git repos, then run `git log` and `git diff` on each

5. **Analyze everything.** Look at keyframe images, timeline, browser history,
   and git activity. For each activity segment, determine what the user was
   actually doing, whether it aligns with session goals, and how long they
   spent on it.

6. **Generate the full accountability report.** Write the report directly to
   the user in the conversation AND save it as `report.json` to the session
   directory. Follow the report structure below exactly.

7. **Delete keyframes after analysis.** Screenshots are ephemeral — once you have
   analyzed them and written text descriptions into the report, delete them:
   ```bash
   rm -rf SESSION_DIR/keyframes
   ```

8. **Save report.json** to the session directory with this structure:
   ```json
   {
     "session_name": "YYYY-MM-DD_HHMM",
     "start": "ISO timestamp",
     "end": "ISO timestamp",
     "duration_seconds": 3600,
     "goals": ["goal 1", "goal 2"],
     "goal_scorecard": [
       {
         "goal": "goal 1",
         "status": "completed|partial|not_started|abandoned",
         "time_spent_seconds": 1800,
         "what_was_done": "specific description",
         "what_remains": "specific description"
       }
     ],
     "work_accomplished": ["item 1", "item 2"],
     "time_allocation": [
       {"category": "coding", "seconds": 2820, "percent": 52}
     ],
     "focus_analysis": {
       "focus_score": 7,
       "longest_deep_work_seconds": 2880,
       "longest_deep_work_task": "what they were doing",
       "context_switches": 14,
       "distractions": [
         {"description": "Twitter browsing", "start": "10:23", "duration_seconds": 240}
       ],
       "procrastination_notes": "description or null"
     },
     "wasted_time": [
       {
         "description": "what they were doing",
         "start": "09:15", "end": "09:30",
         "duration_seconds": 900,
         "justified": false,
         "justification_note": "why or why not"
       }
     ],
     "technical_decisions": ["observation 1", "observation 2"],
     "scorecard": {
       "duration_formatted": "2h 15m",
       "focus_score": 7,
       "deep_work_percent": 72,
       "goals_completed": "1 of 3",
       "context_switches": 14,
       "longest_focus_block": "48m on chunker.py",
       "wasted_time": "23m (17%)"
     },
     "recommendations": [
       {
         "what": "specific behavior change",
         "why": "what happened this session",
         "how": "concrete tactic"
       }
     ],
     "client_summary": "professional summary text",
     "session_overview": "3-4 sentence plain language summary"
   }
   ```

9. **Generate the interactive HTML report.** Run:
   ```bash
   python3 ~/.claude/skills/workwise/report.py --session-dir SESSION_DIR
   ```
   This reads `report.json` and produces `report.html` — a standalone dark-themed
   page with all report sections visualized.

10. **Open the report in the browser:**
    ```bash
    xdg-open SESSION_DIR/report.html 2>/dev/null || wslview SESSION_DIR/report.html 2>/dev/null
    ```

11. Give the user a brief verbal summary of the key findings. Ask if they want
    to refine anything.

## Report structure

When generating the session report, produce ALL of the following sections in this
exact order. Be specific and concrete in every section. Never give generic advice.
Every recommendation should reference something that actually happened during the
session.

### 1. Session overview

A 3-4 sentence paragraph summarizing the entire session in plain language. What was
the main focus? What was the outcome? Write it so someone who wasn't there
understands what happened.

### 2. Goal tracking

For each stated goal:
- Goal name
- Status: completed / partial / not started / abandoned
- What specifically was done toward this goal
- What remains

If no goals were stated at session start, note that and suggest the user state goals
next time. This is the most important section for accountability.

### 3. Work accomplished

A bullet list of concrete deliverables and progress. Not "worked on the project" but
"wrote the chunking function in chunker.py with 3 test cases covering MSA and Gulf
dialect inputs." Each item should answer: what was created, modified, or decided?

Include:
- Code written or changed (files, functions, what they do)
- Documents created or edited
- Research conducted (what was looked up, what was learned)
- Designs reviewed or created
- Communications sent (topics discussed, decisions made)
- Configurations or deployments done

### 4. Time allocation

A breakdown of how time was spent, with actual durations and percentages:

```
Coding          47m   (52%)  ██████████▌
Research        18m   (20%)  ████
Communication   12m   (13%)  ██▋
Design           8m   (9%)   █▊
Idle/unfocused   5m   (6%)   █▏
```

Use the window title timeline to calculate these. Group by activity type, not by app.
"VS Code working on chunker.py" is coding. "Chrome reading LangChain docs" is
research. "Chrome on Twitter" is idle/unfocused.

### 5. Focus analysis

Evaluate the quality of the session, not just the quantity:

- **Deep work stretches**: longest uninterrupted period in a single task (and what it was)
- **Context switches**: how many times the user switched between unrelated tasks
  (not counting quick reference lookups that support the main task)
- **Focus score**: 1-10 based on ratio of deep work to fragmented switching
- **Distractions detected**: any time spent on social media, news, or non-work content.
  Be specific: "Spent 4 minutes on Twitter at 10:23" not "some time on social media."
  If none detected, say so explicitly.
- **Procrastination patterns**: did the user start with easy tasks and delay hard ones?
  Did they research excessively before writing code? Did they check email/Slack repeatedly?

Focus score calibration:
- 9-10: sustained deep work with minimal interruption, goals completed
- 7-8: mostly focused with a few justified context switches
- 5-6: frequent switching but still productive overall
- 3-4: more distraction than deep work
- 1-2: session was mostly unfocused or off-task

### 6. Wasted time

Be direct. List every period where the user was not making progress on their stated
goals or any productive task:
- What they were doing
- How long it lasted
- When it happened (exact timestamp range)
- Whether it might have been justified (a short break after 90 minutes of deep work
  is healthy, 15 minutes of Twitter after 10 minutes of coding is not)

If the session was efficient with no wasted time, say so. Don't manufacture problems.

### 7. Technical decisions observed

If the session involved coding or technical work, note any architectural or approach
decisions visible in the work:
- What approach was chosen
- What alternatives might exist
- Any potential issues spotted (mention constructively)

If the session was non-technical, skip this section.

### 8. Session scorecard

A quick-reference table:

| Metric | Value |
|---|---|
| Duration | Xh Ym |
| Focus score | X/10 |
| Deep work ratio | X% |
| Tasks completed | X of Y goals |
| Context switches | X |
| Longest focus block | Xm on [task] |
| Wasted time | Xm (X%) |

### 9. Recommendations for next session

3-5 specific, actionable recommendations. Each one must reference something from
THIS session. Not "try time blocking" but "you spent the first 20 minutes bouncing
between Slack and VS Code before settling in. Tomorrow, start with 25 minutes of
coding before opening Slack."

Format each as:
- **What to do differently**: the specific behavior change
- **Why**: what happened this session that motivates this
- **How**: a concrete tactic (not just "focus more")

### 10. Client summary

A professional 3-5 sentence summary plus bullet points suitable for sending to a
client or posting in a project channel. No internal metrics, no focus scores, no
productivity commentary. Just: what was done, what's the current state, what's next.

Label it "CLIENT SUMMARY - ready to share" so the user can copy it without editing.

## Report generation rules

- Be brutally honest about wasted time. The user asked for accountability, not comfort.
- Be specific. Timestamps, file names, function names, URLs. Never vague.
- If data is insufficient to answer a section (e.g., no keyframes during a period),
  say "no data captured for this period" rather than guessing.
- The recommendations section is the highest-value part. Spend the most thinking here.
- Don't pad the report. A focused 30-minute session gets a shorter report than a
  messy 4-hour session. Match the depth to the content.
- Write in second person ("you spent 47 minutes coding") not third person.

## Phase 3: Conversational refinement

After generating the report, the user may ask to:
- Adjust goal assessments ("I was actually researching for goal 2 when on YouTube")
- Make summaries shorter or longer
- Focus on a specific project or client
- Reformat as a Slack message, email, or standup update
- Ask questions about their session ("how much time did I spend in Figma?")
- Save the summary to a specific file path
- Update their persistent goals file

If the user updates goals or assessments, regenerate the report:
```bash
python3 ~/.claude/skills/workwise/report.py --session-dir SESSION_DIR
```

## Managing persistent goals

If the user says "update my goals", "set my goals", or similar:
- Read `~/.workwise-skill-sessions/goals.md` if it exists
- Ask what to add, remove, or change
- Write the updated goals back to the file
- Format: one goal per line, optionally with a category prefix like `[project-name]`

## Privacy and security

WorkWise has three layers of data protection:

1. **App exclusion** — The collector automatically skips screenshots for password
   managers, banking apps, and private/incognito browser windows. The exclusion
   list is at `~/.workwise-skill-sessions/excluded_apps.json` (array of app names).
   Default exclusions: 1password, bitwarden, keepass, lastpass, dashlane, plus
   any window title containing "incognito", "inprivate", "bank", "credit card".

2. **Ephemeral screenshots** — Keyframes are captured during recording for analysis
   but are **deleted after report generation**. The report stores only text
   descriptions of what was on screen. No pixel data is retained.

3. **PII redaction** — All stored text (timeline entries, report content) is
   scanned for structured PII patterns (credit card numbers, SSNs, AWS keys,
   API secrets, private key headers, IBANs) and redacted before writing to disk.

If the user asks to manage excluded apps:
- Read and show `~/.workwise-skill-sessions/excluded_apps.json`
- Help them add or remove app names
- Format: JSON array of lowercase app/process names

## Important notes

- If the user asks to start recording but a session is already running
  (current_session.json exists and the PID is alive), ask if they want to
  stop the current session first.
- When reading keyframes during analysis, focus on transitions (different
  window titles) and skip runs of similar-looking screenshots within the same app.
- All data stays local. No external services are involved.
- The web dashboard is also available: `python3 ~/.claude/skills/workwise/dashboard.py`
  It shows session history and can start/stop recordings via the browser.
