"""
WorkWise Collector - Background keyframe capture.
Runs silently, captures screenshots only on meaningful transitions.
Supports macOS, native Linux (X11), WSL2 (via PowerShell), and Windows.

Usage:
    python collector.py --session-dir ~/.workwise-skill-sessions/sessions/2026-03-23_0915
"""

import argparse
import io
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

import numpy as np
from PIL import Image

# Import PII redaction (same directory)
sys.path.insert(0, str(Path(__file__).parent))
from redact import redact_text

# ---------------------------------------------------------------------------
# Platform detection
# ---------------------------------------------------------------------------

_IS_WSL = False
if platform.system() == "Linux":
    try:
        with open("/proc/version", "r") as f:
            _IS_WSL = "microsoft" in f.read().lower()
    except OSError:
        pass

# ---------------------------------------------------------------------------
# PowerShell helper scripts (written once to temp dir for WSL2)
# ---------------------------------------------------------------------------

_GET_WINDOW_PS1 = r'''
Add-Type @"
using System;
using System.Runtime.InteropServices;
using System.Text;
public class Win32 {
    [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
    [DllImport("user32.dll")] public static extern int GetWindowText(IntPtr hWnd, StringBuilder text, int count);
    [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr hWnd, out uint processId);
}
"@
$h = [Win32]::GetForegroundWindow()
$sb = New-Object Text.StringBuilder 256
[Win32]::GetWindowText($h, $sb, 256) | Out-Null
$pid2 = 0
[Win32]::GetWindowThreadProcessId($h, [ref]$pid2) | Out-Null
$proc = Get-Process -Id $pid2 -ErrorAction SilentlyContinue
Write-Output (ConvertTo-Json @{title=$sb.ToString(); app=$proc.ProcessName} -Compress)
'''

_TAKE_SCREENSHOT_PS1 = r'''
param([string]$OutPath)
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
$screen = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds
$bmp = New-Object System.Drawing.Bitmap($screen.Width, $screen.Height)
$gfx = [System.Drawing.Graphics]::FromImage($bmp)
$gfx.CopyFromScreen($screen.Location, [System.Drawing.Point]::Empty, $screen.Size)
$gfx.Dispose()
$bmp.Save($OutPath, [System.Drawing.Imaging.ImageFormat]::Jpeg)
$bmp.Dispose()
'''

_ps_scripts_dir = None


def _ensure_ps_scripts() -> Path:
    """Write PowerShell helper scripts to a temp directory (once per run)."""
    global _ps_scripts_dir
    if _ps_scripts_dir is not None:
        return _ps_scripts_dir
    d = Path(tempfile.mkdtemp(prefix="workwise_"))
    (d / "get_window.ps1").write_text(_GET_WINDOW_PS1)
    (d / "take_screenshot.ps1").write_text(_TAKE_SCREENSHOT_PS1)
    _ps_scripts_dir = d
    return d


def _run_ps(script_name: str, extra_args: list[str] | None = None, timeout: int = 10) -> str:
    """Run a PowerShell helper script and return stdout."""
    scripts = _ensure_ps_scripts()
    cmd = ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass",
           "-File", str(scripts / script_name)]
    if extra_args:
        cmd.extend(extra_args)
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    return r.stdout.strip()


# ---------------------------------------------------------------------------
# Active window detection
# ---------------------------------------------------------------------------

def get_active_window() -> dict:
    """Get active window title and app name. Cross-platform + WSL2."""
    system = platform.system()
    try:
        if system == "Darwin":
            app = subprocess.run(
                ["osascript", "-e", 'tell application "System Events" to get name of first application process whose frontmost is true'],
                capture_output=True, text=True, timeout=5
            ).stdout.strip()
            try:
                title = subprocess.run(
                    ["osascript", "-e", 'tell application "System Events" to get title of front window of first application process whose frontmost is true'],
                    capture_output=True, text=True, timeout=5
                ).stdout.strip()
            except Exception:
                title = app
            return {"app": app, "title": title}

        elif system == "Linux" and _IS_WSL:
            raw = _run_ps("get_window.ps1")
            data = json.loads(raw)
            return {"app": data.get("app", "unknown"), "title": data.get("title", "unknown")}

        elif system == "Linux":
            title = subprocess.run(
                ["xdotool", "getactivewindow", "getwindowname"],
                capture_output=True, text=True, timeout=5
            ).stdout.strip()
            try:
                pid = subprocess.run(
                    ["xdotool", "getactivewindow", "getwindowpid"],
                    capture_output=True, text=True, timeout=5
                ).stdout.strip()
                app = subprocess.run(
                    ["ps", "-p", pid, "-o", "comm="],
                    capture_output=True, text=True, timeout=5
                ).stdout.strip() if pid else "unknown"
            except Exception:
                app = title.split(" - ")[-1] if " - " in title else "unknown"
            return {"app": app, "title": title}

        elif system == "Windows":
            import ctypes
            user32 = ctypes.windll.user32
            hwnd = user32.GetForegroundWindow()
            length = user32.GetWindowTextLengthW(hwnd) + 1
            buf = ctypes.create_unicode_buffer(length)
            user32.GetWindowTextW(hwnd, buf, length)
            return {"app": "unknown", "title": buf.value}

    except Exception as e:
        return {"app": "error", "title": str(e)}

    return {"app": "unknown", "title": "unknown"}


# ---------------------------------------------------------------------------
# Screenshot capture
# ---------------------------------------------------------------------------

def _screenshot_native() -> Image.Image:
    """Capture screenshot using mss (macOS / native Linux / Windows)."""
    import mss
    with mss.mss() as sct:
        raw = sct.grab(sct.monitors[1])
        return Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")


def _screenshot_wsl() -> Image.Image:
    """Capture screenshot via PowerShell on WSL2."""
    tmp = Path(tempfile.gettempdir()) / "workwise_screen.jpg"
    _run_ps("take_screenshot.ps1", ["-OutPath", str(tmp)], timeout=15)
    img = Image.open(tmp).convert("RGB")
    tmp.unlink(missing_ok=True)
    return img


def _take_screenshot() -> Image.Image:
    """Take a screenshot using the best available method."""
    if _IS_WSL:
        return _screenshot_wsl()
    return _screenshot_native()


def take_screenshot_array(scale: float = 0.25) -> np.ndarray:
    """Take a low-res screenshot for pixel diffing."""
    img = _take_screenshot()
    w, h = int(img.width * scale), int(img.height * scale)
    img = img.resize((w, h), Image.LANCZOS)
    return np.array(img, dtype=np.float32)


def save_keyframe(session_dir: Path, kf_count: int, scale: float = 0.5, quality: int = 70) -> str:
    """Save a full-quality keyframe screenshot. Returns filename."""
    img = _take_screenshot()
    w, h = int(img.width * scale), int(img.height * scale)
    img = img.resize((w, h), Image.LANCZOS)

    kf_dir = session_dir / "keyframes"
    kf_dir.mkdir(exist_ok=True)
    filename = f"kf_{kf_count:04d}.jpg"
    img.save(str(kf_dir / filename), "JPEG", quality=quality)
    return filename


def frames_differ(a: np.ndarray, b: np.ndarray, threshold: float = 0.15) -> bool:
    """Check if two frames differ significantly."""
    if a.shape != b.shape:
        return True
    diff = np.abs(a - b).mean() / 255.0
    return diff > threshold


# ---------------------------------------------------------------------------
# App exclusion list
# ---------------------------------------------------------------------------

_EXCLUDED_APPS_DEFAULT = {
    # Password managers
    "1password", "bitwarden", "keepass", "keepassxc", "lastpass", "dashlane",
    "enpass", "roboform",
    # Common banking/finance app process names
    "banking", "paypal",
}

_EXCLUDED_TITLE_KEYWORDS = [
    # Private browsing windows
    "incognito", "inprivate", "private browsing", "private window",
    # Banking / finance in browser
    "bank", "banking", "credit card", "payment",
    # Password manager browser extensions
    "1password", "bitwarden", "lastpass", "dashlane",
]


def _load_excluded_apps() -> set[str]:
    """Load user-defined excluded apps, falling back to defaults."""
    config_path = Path.home() / ".workwise-skill-sessions" / "excluded_apps.json"
    apps = set(_EXCLUDED_APPS_DEFAULT)
    if config_path.exists():
        try:
            user_list = json.loads(config_path.read_text())
            apps.update(a.lower() for a in user_list)
        except (json.JSONDecodeError, TypeError):
            pass
    return apps


def _is_excluded(window: dict, excluded_apps: set[str]) -> bool:
    """Check if the current window should be excluded from capture."""
    app = window.get("app", "").lower()
    title = window.get("title", "").lower()

    if app in excluded_apps:
        return True

    for keyword in _EXCLUDED_TITLE_KEYWORDS:
        if keyword in title:
            return True

    return False


# ---------------------------------------------------------------------------
# Main capture loop
# ---------------------------------------------------------------------------

def run(session_dir: Path):
    """Main capture loop."""
    session_dir.mkdir(parents=True, exist_ok=True)
    (session_dir / "keyframes").mkdir(exist_ok=True)

    timeline_path = session_dir / "timeline.jsonl"
    session_path = session_dir / "session.jsonl"

    excluded_apps = _load_excluded_apps()
    print(f"[workwise] Excluded apps: {sorted(excluded_apps)}", flush=True)

    prev_window = {"app": "", "title": ""}
    prev_frame = None
    kf_count = 0
    last_keyframe_time = time.time()
    last_timeline_time = 0
    last_diff_time = 0
    skipped_count = 0

    print(f"[workwise] Recording to {session_dir}", flush=True)

    while True:
        try:
            now = time.time()
            current_window = get_active_window()

            # Check if current window is excluded
            excluded = _is_excluded(current_window, excluded_apps)

            trigger = None

            # Timeline log every 10 seconds (redact PII in titles)
            if now - last_timeline_time >= 10:
                entry = {
                    "ts": datetime.now().isoformat(),
                    "app": current_window["app"],
                    "title": "[EXCLUDED]" if excluded else redact_text(current_window["title"]),
                }
                with open(timeline_path, "a") as f:
                    f.write(json.dumps(entry) + "\n")
                last_timeline_time = now

            # Skip all capture logic if excluded
            if excluded:
                if not _is_excluded(prev_window, excluded_apps):
                    skipped_count += 1
                prev_window = current_window
                time.sleep(2)
                continue

            # Trigger 1: window title changed
            if (current_window["app"] != prev_window["app"] or
                    current_window["title"] != prev_window["title"]):
                trigger = "window_change"

            # Trigger 2: pixel diff (check every 5 seconds)
            if trigger is None and now - last_diff_time >= 5:
                last_diff_time = now
                try:
                    current_frame = take_screenshot_array()
                    if prev_frame is not None and frames_differ(prev_frame, current_frame):
                        trigger = "pixel_diff"
                    prev_frame = current_frame
                except Exception:
                    pass

            # Trigger 3: steady state fallback (5 minutes)
            if trigger is None and now - last_keyframe_time >= 300:
                trigger = "steady_state"

            # Save keyframe if triggered
            if trigger:
                kf_count += 1
                filename = save_keyframe(session_dir, kf_count)
                last_keyframe_time = now

                entry = {
                    "ts": datetime.now().isoformat(),
                    "app": current_window["app"],
                    "title": redact_text(current_window["title"]),
                    "prev_app": prev_window["app"],
                    "prev_title": redact_text(prev_window["title"]),
                    "file": filename,
                    "trigger": trigger,
                }
                with open(session_path, "a") as f:
                    f.write(json.dumps(entry) + "\n")

                if trigger == "window_change":
                    prev_frame = None  # Reset diff baseline on app switch

            prev_window = current_window
            time.sleep(2)  # Poll window title every 2 seconds

        except KeyboardInterrupt:
            print(f"\n[workwise] Stopped. {kf_count} keyframes captured, "
                  f"{skipped_count} excluded windows skipped.", flush=True)
            break
        except Exception as e:
            print(f"[workwise] Error: {e}", flush=True)
            time.sleep(5)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="WorkWise keyframe collector")
    parser.add_argument("--session-dir", required=True, help="Directory to store session data")
    args = parser.parse_args()
    run(Path(args.session_dir))
