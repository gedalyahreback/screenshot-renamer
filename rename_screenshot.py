#!/usr/bin/env python3
"""
screenshot-renamer: watches ~/Screenshots for new macOS screenshots,
prompts you to enter a name via a native dialog, and renames the file as:
  {your-name}-{YYYYMMDD}-{HHMMSS}.png
"""

import os
import shutil
import tempfile
import unicodedata
import json
import logging
import re
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Optional

from watchdog.events import FileSystemEventHandler

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
from settings_app import ROOT, SETTINGS_FILE
LOG_FILE = ROOT / "renamer.log"

# Matches macOS default screenshot and screen recording filenames
SCREENSHOT_PATTERN = re.compile(
    r"^(Screenshot|Screen Recording)\s+\d{4}-\d{2}-\d{2}.*\.(png|jpg|jpeg|mov|mp4)$",
    re.IGNORECASE,
)

# Characters that are safe in filenames
SAFE_CHAR = re.compile(r"[\W_]+")

# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(message)s",
    handlers=[
        logging.FileHandler(LOG_FILE),
        logging.StreamHandler(sys.stdout),
    ],
)
log = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------
def load_settings() -> dict:
    """
    Read settings.json and return a dict with keys:
      dialog_mode (str), dialog_timeout (int), watch_dir (Path).
    Falls back to safe defaults if the file is missing or corrupt.
    """
    defaults = {
        "dialog_mode": "block",
        "dialog_timeout": 15,
        "watch_dir": Path.home() / "Screenshots",
        "convert_to_gif": False,
        "delete_original": False,
        "append_timestamp": True,
    }
    try:
        with open(SETTINGS_FILE, "r") as f:
            data = json.load(f)
        return {
            "presence": data.get("presence", "both"),
            "dialog_mode": str(data.get("dialog_mode", defaults["dialog_mode"])),
            "dialog_timeout": int(data.get("dialog_timeout", defaults["dialog_timeout"])),
            "watch_dir": Path(data.get("watch_dir", str(defaults["watch_dir"]))).expanduser(),
            "convert_to_gif": bool(data.get("convert_to_gif", False)),
            "delete_original": data.get("delete_original") is True,
            "append_timestamp": bool(data.get("append_timestamp", True)),
        }
    except (FileNotFoundError, json.JSONDecodeError, ValueError):
        log.warning("Could not read %s — using defaults.", SETTINGS_FILE)
        return defaults


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def slugify(text: str) -> str:
    """Lowercase, replace runs of non-alphanumeric chars with a single hyphen."""
    return SAFE_CHAR.sub("-", unicodedata.normalize("NFC", text.lower())).strip("-")


def default_stem() -> str:
    """Timestamp-based pre-fill shown in the dialog (e.g. 'screenshot-20260414-120000')."""
    return datetime.now().strftime("screenshot-%Y%m%d-%H%M%S")


# ---------------------------------------------------------------------------
# Dialog
# ---------------------------------------------------------------------------
def prompt_for_name(
    prefill: str,
    mode: str = "block",
    timeout: int = 15,
) -> Optional[str]:
    """
    Show a native macOS dialog pre-filled with `prefill`.

    mode="block"  — waits indefinitely; Cancel leaves file as-is.
    mode="auto"   — auto-accepts the pre-filled name after `timeout` seconds.

    Returns the confirmed (possibly edited) stem, or None if cancelled.
    """
    safe_prefill = prefill.replace("\\", "\\\\").replace('"', '\\"')

    if mode in ("auto", "timeout"):
        subtitle = f"Auto-accepting in {timeout}s if no response."
        lines = [
            'tell application "Finder"',
            '    activate',
            f'    set dlg to display dialog "Name this screenshot:\\n{subtitle}" '
            f'default answer "{safe_prefill}" '
            f'with title "Screenshot Renamer" '
            f'buttons {{"Cancel", "Save"}} default button "Save" '
            f'giving up after {timeout}',
            '    if gave up of dlg then',
            f'        return "{safe_prefill}"',
            '    else if button returned of dlg is "Cancel" then',
            '        return ""',
            '    else',
            '        return text returned of dlg',
            '    end if',
            'end tell',
        ]
    else:
        lines = [
            'tell application "Finder"',
            '    activate',
            f'    set dlg to display dialog "Name this screenshot:" '
            f'default answer "{safe_prefill}" '
            f'with title "Screenshot Renamer" '
            f'buttons {{"Cancel", "Save"}} default button "Save"',
            '    if button returned of dlg is "Cancel" then',
            '        return ""',
            '    else',
            '        return text returned of dlg',
            '    end if',
            'end tell',
        ]

    script = "\n".join(lines)

    proc = subprocess.run(
        ["/usr/bin/osascript", "-e", script],
        capture_output=True,
        text=True,
    )

    if proc.returncode != 0:
        if "-128" not in proc.stderr:
            log.error("Rename dialog failed: %s", proc.stderr.strip()[:350])
        return None

    result = proc.stdout.strip()
    if result == "":
        return None

    return slugify(result) or prefill


# ---------------------------------------------------------------------------
# Rename logic
# ---------------------------------------------------------------------------
def rename_screenshot(
    src: Path,
    dialog_mode: str = "block",
    dialog_timeout: int = 15,
    do_gif_convert: bool = False,
    delete_original: bool = False,
    append_timestamp: bool = True,
) -> None:
    """Full pipeline: validate -> wait -> prompt -> rename -> (optional GIF conversion)."""
    if not SCREENSHOT_PATTERN.match(src.name):
        return

    log.info("New screenshot detected: %s", src.name)

    # Brief pause to let macOS finish any final file operations
    time.sleep(0.3)

    if not src.exists():
        log.warning("File disappeared before we could rename it: %s", src)
        return

    if src.is_symlink() or not src.is_file():
        return
    original = src.stat()
    prefill = "screenshot" if append_timestamp else default_stem()
    chosen_stem = prompt_for_name(prefill, mode=dialog_mode, timeout=dialog_timeout)

    if chosen_stem is None:
        log.info("No name returned for %s -- leaving as-is", src.name)
        return

    now = datetime.now()
    if append_timestamp:
        stem = f"{chosen_stem}-{now.strftime('%Y%m%d')}-{now.strftime('%H%M%S')}"
    else:
        stem = chosen_stem
    ext = src.suffix.lower()
    try:
        if src.is_symlink() or not os.path.samestat(original, src.stat()):
            return
        target = publish(src, src.parent / f"{stem}{ext}")
        if not src.is_symlink() and os.path.samestat(original, src.stat()):
            src.unlink()
    except OSError:
        log.exception("Could not rename capture")
        return
    log.info("Renamed  %s  ->  %s", src.name, target.name)

    if do_gif_convert and ext in (".mov", ".mp4"):
        convert_to_gif(target, delete_original)


# ---------------------------------------------------------------------------
# GIF conversion
# ---------------------------------------------------------------------------
def publish(source: Path, destination: Path) -> Path:
    """Create a new directory entry atomically, never replacing another file."""
    candidate = destination
    counter = 2
    while True:
        try:
            os.link(source, candidate, follow_symlinks=False)
            return candidate
        except FileExistsError:
            candidate = destination.with_name(
                f"{destination.stem}_{counter}{destination.suffix}"
            )
            counter += 1


def convert_to_gif(src: Path, delete_original: bool = False) -> None:
    if getattr(sys, "frozen", False):
        binary = Path(sys._MEIPASS) / "tools" / "ffmpeg"
        ffmpeg = str(binary) if binary.is_file() and os.access(binary, os.X_OK) else None
    else:
        ffmpeg = shutil.which("ffmpeg", path="/opt/homebrew/bin:/usr/local/bin:/usr/bin")
    if not ffmpeg or src.is_symlink() or src.suffix.lower() not in (".mov", ".mp4"):
        log.warning("Missing ffmpeg or unsupported recording")
        return
    try:
        before = src.stat()
        if not src.is_file():
            return
        with tempfile.TemporaryDirectory(dir=src.parent) as folder:
            palette = Path(folder) / "palette.png"
            output = Path(folder) / "output.gif"
            base = [ffmpeg, "-nostdin", "-v", "error", "-xerror", "-n", "-i", str(src)]
            filters = "fps=15,scale=800:-1:flags=lanczos"
            subprocess.run(base + ["-vf", filters + ",palettegen", "-frames:v", "1",
                                   "-threads", "1", str(palette)], check=True)
            subprocess.run(base + ["-i", str(palette), "-filter_complex",
                                   filters + "[x];[x][1:v]paletteuse", str(output)], check=True)
            # Decode the complete first animation cycle before publishing.
            subprocess.run([ffmpeg, "-nostdin", "-v", "error", "-xerror",
                            "-ignore_loop", "1", "-i", str(output), "-abort_on",
                            "empty_output", "-f", "null", "-"], check=True)
            result = publish(output, src.with_suffix(".gif"))
            log.info("Created %s", result.name)
            if delete_original is True and not src.is_symlink():
                after = src.stat()
                if (os.path.samestat(before, after) and before.st_size == after.st_size
                        and before.st_mtime_ns == after.st_mtime_ns):
                    src.unlink()
    except (OSError, subprocess.CalledProcessError):
        log.exception("Conversion failed, keeping recording")


# ---------------------------------------------------------------------------
# Watchdog handler
# ---------------------------------------------------------------------------
class ScreenshotHandler(FileSystemEventHandler):
    def __init__(
        self,
        dialog_mode: str,
        dialog_timeout: int,
        convert_to_gif: bool = False,
        delete_original: bool = False,
        append_timestamp: bool = True,
    ) -> None:
        super().__init__()
        self.dialog_mode = dialog_mode
        self.dialog_timeout = dialog_timeout
        self.convert_to_gif = convert_to_gif
        self.delete_original = delete_original
        self.append_timestamp = append_timestamp

    def on_created(self, event):
        if not event.is_directory:
            rename_screenshot(
                Path(event.src_path),
                dialog_mode=self.dialog_mode,
                dialog_timeout=self.dialog_timeout,
                do_gif_convert=self.convert_to_gif,
                delete_original=self.delete_original,
                append_timestamp=self.append_timestamp,
            )

    def on_moved(self, event):
        # macOS writes screenshots via the markup editor using a move/rename,
        # so we must also handle on_moved and treat the destination as the new file.
        if not event.is_directory:
            rename_screenshot(
                Path(event.dest_path),
                dialog_mode=self.dialog_mode,
                dialog_timeout=self.dialog_timeout,
                do_gif_convert=self.convert_to_gif,
                delete_original=self.delete_original,
                append_timestamp=self.append_timestamp,
            )


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------
def main():
    from watchdog.observers.fsevents import FSEventsObserver as Observer
    settings = load_settings()
    watch_dir: Path = settings["watch_dir"]
    dialog_mode: str = settings["dialog_mode"]
    dialog_timeout: int = settings["dialog_timeout"]
    do_convert_to_gif: bool = settings["convert_to_gif"]
    do_delete_original: bool = settings["delete_original"]
    do_append_timestamp: bool = settings["append_timestamp"]

    if not watch_dir.exists():
        log.error("Watch directory does not exist: %s", watch_dir)
        sys.exit(1)

    log.info("screenshot-renamer starting -- watching %s", watch_dir)

    observer = Observer()
    observer.schedule(
        ScreenshotHandler(
            dialog_mode,
            dialog_timeout,
            convert_to_gif=do_convert_to_gif,
            delete_original=do_delete_original,
            append_timestamp=do_append_timestamp,
        ),
        str(watch_dir),
        recursive=False,
    )
    observer.start()

    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        observer.stop()
        observer.join()
        log.info("screenshot-renamer stopped.")


if __name__ == "__main__":
    main()
