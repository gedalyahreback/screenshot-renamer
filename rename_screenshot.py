#!/usr/bin/env python3
"""
screenshot-renamer: watches ~/Screenshots for new macOS screenshots,
prompts you to enter a name via a native dialog, and renames the file as:
  {your-name}-{YYYYMMDD}-{HHMMSS}.png
"""

import os
import queue
import shutil
import tempfile
import unicodedata
import json
import logging
import re
import subprocess
import sys
import threading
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

    # Shown by osascript itself, not inside a "tell application" block. A command
    # sent to another app expires after two minutes and needs Automation permission.
    message = "Name this screenshot:"
    options = ""
    if mode in ("auto", "timeout"):
        message += f"\\nAuto-accepting in {timeout}s if no response."
        options = f" giving up after {timeout}"
    lines = [
        "activate",
        f'set dlg to display dialog "{message}" default answer "{safe_prefill}" '
        f'with title "Screenshot Renamer" '
        f'buttons {{"Cancel", "Save"}} default button "Save" cancel button "Cancel"{options}',
    ]
    if options:
        lines.append(f'if gave up of dlg then return "{safe_prefill}"')
    lines.append("return text returned of dlg")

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
class CaptureQueue:
    """Name captures one at a time, away from the thread that watches the folder."""

    def __init__(self) -> None:
        self.options: dict = {}
        self._queue: queue.Queue = queue.Queue()
        self._pending: set = set()
        self._lock = threading.Lock()
        threading.Thread(target=self._work, name="captures", daemon=True).start()

    @property
    def busy(self) -> bool:
        with self._lock:
            return bool(self._pending)

    def add(self, path: Path) -> None:
        if not SCREENSHOT_PATTERN.match(path.name):
            return
        with self._lock:
            if path in self._pending:
                return
            self._pending.add(path)
        self._queue.put(path)

    def _work(self) -> None:
        while True:
            path = self._queue.get()
            try:
                rename_screenshot(path, **self.options)
            except Exception:
                # One bad capture must never stop later ones.
                log.exception("Could not process %s", path.name)
            finally:
                with self._lock:
                    self._pending.discard(path)


class ScreenshotHandler(FileSystemEventHandler):
    def __init__(self, add) -> None:
        super().__init__()
        self.add = add

    def on_created(self, event):
        if not event.is_directory:
            self.add(Path(os.fsdecode(event.src_path)))

    def on_moved(self, event):
        # macOS writes screenshots via the markup editor using a move/rename,
        # so we must also handle on_moved and treat the destination as the new file.
        if not event.is_directory:
            self.add(Path(os.fsdecode(event.dest_path)))


class FolderWatcher:
    """Keep exactly one live observer on the chosen folder."""

    RETRY_SECONDS = 10

    def __init__(self, observer_factory) -> None:
        self.captures = CaptureQueue()
        self.directory: Optional[Path] = None
        self._factory = observer_factory
        self._observer = None
        self._retry_at = 0.0

    @property
    def healthy(self) -> bool:
        # The observer can outlive the emitter that actually receives file events.
        observer = self._observer
        return bool(observer and observer.is_alive() and observer.emitters
                    and all(emitter.is_alive() for emitter in observer.emitters))

    def update(self, config: dict) -> None:
        """Apply settings. Call regularly so that a dead observer is replaced."""
        self.captures.options = {
            "dialog_mode": config["dialog_mode"],
            "dialog_timeout": config["dialog_timeout"],
            "do_gif_convert": config["convert_to_gif"],
            "delete_original": config["delete_original"],
            "append_timestamp": config["append_timestamp"],
        }
        directory = config["watch_dir"]
        changed = directory != self.directory
        if self.healthy and not changed:
            return
        if not changed and time.monotonic() < self._retry_at:
            return
        if not directory.is_dir():
            return
        if self._observer is not None and not changed:
            log.warning("Watcher stopped unexpectedly, restarting")
        # Stop first: FSEvents refuses a second watch on the same folder.
        self.stop()
        self.directory = directory
        self._retry_at = time.monotonic() + self.RETRY_SECONDS
        observer = self._factory()
        try:
            observer.schedule(ScreenshotHandler(self.captures.add), str(directory), recursive=False)
            observer.start()
        except Exception:
            log.exception("Cannot watch %s", directory)
            return
        self._observer = observer
        log.info("Watching %s", directory)

    def stop(self) -> None:
        observer, self._observer = self._observer, None
        if observer:
            observer.stop()
            observer.join(5)


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------
def main():
    from watchdog.observers.fsevents import FSEventsObserver as Observer
    settings = load_settings()
    if not settings["watch_dir"].exists():
        log.error("Watch directory does not exist: %s", settings["watch_dir"])
        sys.exit(1)

    folder = FolderWatcher(Observer)
    try:
        while True:
            folder.update(settings)
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        folder.stop()
        log.info("screenshot-renamer stopped.")


if __name__ == "__main__":
    main()
