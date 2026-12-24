#!/usr/bin/env python3
"""
settings_app.py — Preferences and login item storage for screenshot-renamer.
"""

import json
import tempfile
import plistlib
import subprocess
import sys
from pathlib import Path

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
FROZEN = bool(getattr(sys, "frozen", False))
ROOT = Path.home() / ".screenshot-renamer" if FROZEN else Path(__file__).resolve().parent
if FROZEN:
    ROOT.mkdir(mode=0o700, exist_ok=True)
SETTINGS_FILE = ROOT / "settings.json"
PLIST_PATH = Path.home() / "Library" / "LaunchAgents" / "com.user.screenshot-renamer.plist"
INSTALLED = ROOT == (Path.home() / ".screenshot-renamer").resolve()
# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def load_settings() -> dict:
    defaults = {
        "dialog_mode": "block",
        "dialog_timeout": 15,
        "watch_dir": str(Path.home() / "Screenshots"),
        "convert_to_gif": False,
        "delete_original": False,
        "presence": "both",
        "append_timestamp": True,
        "auto_update": True,
    }
    try:
        with open(SETTINGS_FILE, "r") as f:
            data = json.load(f)
        presence = str(data.get("presence", defaults["presence"]))
        if presence not in ("dock", "menubar", "both"):
            presence = "both"
        return {
            "dialog_mode": str(data.get("dialog_mode", defaults["dialog_mode"])),
            "dialog_timeout": int(data.get("dialog_timeout", defaults["dialog_timeout"])),
            "watch_dir": str(Path(data.get("watch_dir", defaults["watch_dir"])).expanduser()),
            "convert_to_gif": bool(data.get("convert_to_gif", False)),
            "delete_original": data.get("delete_original") is True,
            "presence": presence,
            "append_timestamp": bool(data.get("append_timestamp", True)),
            "auto_update": bool(data.get("auto_update", True)),
        }
    except (FileNotFoundError, json.JSONDecodeError, ValueError):
        return defaults


def save_settings(
    dialog_mode: str,
    dialog_timeout: int,
    watch_dir: str,
    convert_to_gif: bool = False,
    delete_original: bool = False,
    presence: str = "both",
    append_timestamp: bool = True,
    auto_update: bool = True,
) -> None:
    data = {
        "dialog_mode": dialog_mode,
        "dialog_timeout": dialog_timeout,
        "watch_dir": watch_dir,
        "convert_to_gif": convert_to_gif,
        "delete_original": delete_original,
        "presence": presence,
        "append_timestamp": append_timestamp,
        "auto_update": auto_update,
    }
    with tempfile.NamedTemporaryFile("w", dir=SETTINGS_FILE.parent, delete=False) as tmp:
        json.dump(data, tmp, indent=2)
    Path(tmp.name).replace(SETTINGS_FILE)


def app_path():
    if FROZEN:
        return Path(sys.executable).resolve().parents[2]
    return Path.home() / "Applications" / "Screenshot Renamer.app"


def set_login(enabled):
    if not INSTALLED:
        return
    if not enabled:
        PLIST_PATH.unlink(missing_ok=True)
        return
    app = app_path()
    if app.parent not in (Path("/Applications"), Path.home() / "Applications"):
        raise OSError("Move Screenshot Renamer to Applications before enabling login.")
    PLIST_PATH.parent.mkdir(parents=True, exist_ok=True)
    data = {"Label": PLIST_PATH.stem, "RunAtLoad": True,
            "ProgramArguments": ["/usr/bin/open", "-g", str(app)]}
    with tempfile.NamedTemporaryFile(dir=PLIST_PATH.parent, delete=False) as tmp:
        plistlib.dump(data, tmp)
    Path(tmp.name).replace(PLIST_PATH)

def capture_location():
    """Read the macOS capture folder preference without changing it."""
    try:
        result = subprocess.run(["/usr/bin/defaults", "read", "com.apple.screencapture", "location"],
                                capture_output=True, text=True, timeout=2)
        if not result.returncode and result.stdout.strip():
            path = Path(result.stdout.strip()).expanduser()
            return path if path.is_absolute() else None
    except (OSError, subprocess.TimeoutExpired, RuntimeError):
        pass
    return None
