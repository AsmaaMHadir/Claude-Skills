"""
WorkWise Context Gatherer - Browser history and git repo detection.
Called by Claude Code to enrich session summaries with additional context.

Usage:
    python context.py browser-history --since 2026-03-23T09:15:00
    python context.py find-repos --timeline ~/.workwise-skill-sessions/sessions/.../timeline.jsonl
"""

import argparse
import json
import os
import platform
import shutil
import sqlite3
import subprocess
import tempfile
from datetime import datetime
from pathlib import Path


# ── Browser history ──

def get_chrome_history_path() -> Path | None:
    """Find Chrome history database path per OS."""
    system = platform.system()
    home = Path.home()

    paths = {
        "Darwin": home / "Library/Application Support/Google/Chrome/Default/History",
        "Linux": home / ".config/google-chrome/Default/History",
        "Windows": Path(os.environ.get("LOCALAPPDATA", "")) / "Google/Chrome/User Data/Default/History",
    }

    path = paths.get(system)
    if path and path.exists():
        return path
    return None


def get_firefox_history_path() -> Path | None:
    """Find Firefox history database path."""
    system = platform.system()
    home = Path.home()

    if system == "Darwin":
        base = home / "Library/Application Support/Firefox/Profiles"
    elif system == "Linux":
        base = home / ".mozilla/firefox"
    elif system == "Windows":
        base = Path(os.environ.get("APPDATA", "")) / "Mozilla/Firefox/Profiles"
    else:
        return None

    if not base.exists():
        return None

    # Find default profile
    for profile_dir in base.iterdir():
        places = profile_dir / "places.sqlite"
        if places.exists():
            return places
    return None


def read_browser_history(since: str) -> list[dict]:
    """
    Read browser URLs visited since a given timestamp.
    Copies the DB to a temp file first because browsers lock it.
    """
    results = []

    # Try Chrome first
    db_path = get_chrome_history_path()
    if db_path:
        results.extend(_query_chrome_history(db_path, since))

    # Try Firefox
    db_path = get_firefox_history_path()
    if db_path:
        results.extend(_query_firefox_history(db_path, since))

    # Sort by time and deduplicate
    results.sort(key=lambda x: x["time"])
    seen = set()
    deduped = []
    for r in results:
        if r["url"] not in seen:
            seen.add(r["url"])
            deduped.append(r)

    return deduped


def _query_chrome_history(db_path: Path, since: str) -> list[dict]:
    """Query Chrome's History SQLite database."""
    try:
        # Copy to temp (browser locks the file)
        tmp = Path(tempfile.mktemp(suffix=".db"))
        shutil.copy2(str(db_path), str(tmp))

        # Chrome stores time as microseconds since 1601-01-01
        since_dt = datetime.fromisoformat(since)
        # Convert to Chrome epoch
        chrome_epoch = datetime(1601, 1, 1)
        chrome_ts = int((since_dt - chrome_epoch).total_seconds() * 1_000_000)

        conn = sqlite3.connect(str(tmp))
        rows = conn.execute("""
            SELECT url, title,
                   datetime(last_visit_time/1000000-11644473600, 'unixepoch', 'localtime') as visit_time
            FROM urls
            WHERE last_visit_time > ?
            ORDER BY last_visit_time
        """, (chrome_ts,)).fetchall()
        conn.close()
        tmp.unlink(missing_ok=True)

        return [
            {"url": r[0], "title": r[1] or "", "time": r[2], "browser": "chrome"}
            for r in rows
            if not any(skip in r[0] for skip in ["chrome://", "chrome-extension://", "about:"])
        ]
    except Exception as e:
        print(f"[context] Chrome history error: {e}")
        return []


def _query_firefox_history(db_path: Path, since: str) -> list[dict]:
    """Query Firefox's places.sqlite database."""
    try:
        tmp = Path(tempfile.mktemp(suffix=".db"))
        shutil.copy2(str(db_path), str(tmp))

        since_dt = datetime.fromisoformat(since)
        # Firefox stores time as microseconds since Unix epoch
        ff_ts = int(since_dt.timestamp() * 1_000_000)

        conn = sqlite3.connect(str(tmp))
        rows = conn.execute("""
            SELECT p.url, p.title,
                   datetime(h.visit_date/1000000, 'unixepoch', 'localtime') as visit_time
            FROM moz_places p
            JOIN moz_historyvisits h ON p.id = h.place_id
            WHERE h.visit_date > ?
            ORDER BY h.visit_date
        """, (ff_ts,)).fetchall()
        conn.close()
        tmp.unlink(missing_ok=True)

        return [
            {"url": r[0], "title": r[1] or "", "time": r[2], "browser": "firefox"}
            for r in rows
            if not any(skip in r[0] for skip in ["about:", "moz-extension://"])
        ]
    except Exception as e:
        print(f"[context] Firefox history error: {e}")
        return []


# ── Git repo detection ──

EDITOR_APPS = {
    "code", "cursor", "zed", "nvim", "vim", "emacs",
    "idea", "pycharm", "webstorm", "goland", "rubymine",
    "terminal", "iterm2", "alacritty", "kitty", "wezterm", "warp",
    "gnome-terminal", "konsole", "xterm",
}


def find_active_repos(timeline_path: str) -> list[str]:
    """
    Detect git repos the user worked on by analyzing the window title timeline.
    Looks for editor app names, then scans common project directories for
    recently modified git repos.
    """
    timeline = Path(timeline_path)
    if not timeline.exists():
        return []

    # Check if any editor was used
    editor_used = False
    editor_titles = set()

    with open(timeline) as f:
        for line in f:
            try:
                entry = json.loads(line.strip())
                app = entry.get("app", "").lower()
                title = entry.get("title", "")

                if any(ed in app for ed in EDITOR_APPS):
                    editor_used = True
                    editor_titles.add(title)
            except json.JSONDecodeError:
                continue

    if not editor_used:
        return []

    # Scan common project roots for recently modified git repos
    home = Path.home()
    scan_dirs = [
        home / "projects",
        home / "work",
        home / "code",
        home / "dev",
        home / "repos",
        home / "Documents",
        home / "Desktop",
    ]

    repos = set()

    for scan_dir in scan_dirs:
        if not scan_dir.exists():
            continue

        # Look 2 levels deep for .git directories
        for depth1 in scan_dir.iterdir():
            if depth1.is_dir() and not depth1.name.startswith("."):
                if (depth1 / ".git").exists():
                    # Check if repo was recently modified (last 12 hours)
                    if _repo_recently_modified(depth1, hours=12):
                        repos.add(str(depth1))
                else:
                    # Check one level deeper
                    try:
                        for depth2 in depth1.iterdir():
                            if depth2.is_dir() and (depth2 / ".git").exists():
                                if _repo_recently_modified(depth2, hours=12):
                                    repos.add(str(depth2))
                    except PermissionError:
                        continue

    return sorted(repos)


def _repo_recently_modified(repo_path: Path, hours: int = 12) -> bool:
    """Check if a git repo has recent commits or modified files."""
    try:
        result = subprocess.run(
            ["git", "log", "-1", f"--since={hours} hours ago", "--format=%H"],
            cwd=str(repo_path),
            capture_output=True, text=True, timeout=5,
        )
        if result.stdout.strip():
            return True

        # Also check for uncommitted changes
        result = subprocess.run(
            ["git", "status", "--porcelain"],
            cwd=str(repo_path),
            capture_output=True, text=True, timeout=5,
        )
        return bool(result.stdout.strip())

    except Exception:
        return False


# ── CLI ──

def main():
    parser = argparse.ArgumentParser(description="WorkWise context gatherer")
    sub = parser.add_subparsers(dest="command")

    bh = sub.add_parser("browser-history", help="Get browser URLs since timestamp")
    bh.add_argument("--since", required=True, help="ISO timestamp")

    fr = sub.add_parser("find-repos", help="Find active git repos from timeline")
    fr.add_argument("--timeline", required=True, help="Path to timeline.jsonl")

    args = parser.parse_args()

    if args.command == "browser-history":
        results = read_browser_history(args.since)
        for r in results:
            print(json.dumps(r))

    elif args.command == "find-repos":
        repos = find_active_repos(args.timeline)
        for r in repos:
            print(r)

    else:
        parser.print_help()


if __name__ == "__main__":
    main()
