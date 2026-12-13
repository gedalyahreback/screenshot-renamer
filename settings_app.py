#!/usr/bin/env python3
"""
settings_app.py — Tkinter settings window for screenshot-renamer.
"""

import json
import tempfile
import shutil
from pathlib import Path

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
SETTINGS_FILE = Path(__file__).parent / "settings.json"
PLIST_PATH = Path.home() / "Library" / "LaunchAgents" / "com.user.screenshot-renamer.plist"
ROOT = Path(__file__).resolve().parent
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
) -> None:
    data = {
        "dialog_mode": dialog_mode,
        "dialog_timeout": dialog_timeout,
        "watch_dir": watch_dir,
        "convert_to_gif": convert_to_gif,
        "delete_original": delete_original,
        "presence": presence,
        "append_timestamp": append_timestamp,
    }
    with tempfile.NamedTemporaryFile("w", dir=SETTINGS_FILE.parent, delete=False) as tmp:
        json.dump(data, tmp, indent=2)
    Path(tmp.name).replace(SETTINGS_FILE)


def set_login(enabled):
    if not INSTALLED or enabled == PLIST_PATH.exists():
        return
    if enabled:
        PLIST_PATH.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / PLIST_PATH.name, PLIST_PATH)
    else:
        PLIST_PATH.unlink()


