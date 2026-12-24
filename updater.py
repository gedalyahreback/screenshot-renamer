"""Find, verify and install new Screenshot Renamer releases from GitHub."""
import hashlib
import json
import os
import platform
import plistlib
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import NamedTuple, Optional

import settings_app as prefs
from version import VERSION

REPO = "gedalyahreback/screenshot-renamer"
LATEST = f"https://api.github.com/repos/{REPO}/releases/latest"
RELEASES_PAGE = f"https://github.com/{REPO}/releases"
BUNDLE_ID = "com.technoscribe.screenshot-renamer"
APP_NAME = "Screenshot Renamer.app"
CHECK_SECONDS = 24 * 60 * 60
MAX_BYTES = 500 * 1024 * 1024
STATE_FILE = prefs.ROOT / "update.json"

# Runs after the app quits: swap the bundles, put the old one back on failure.
SWAP = r'''
pid=$1 app=$2 new=$3 stage=$4
tries=0
while kill -0 "$pid" 2>/dev/null; do
    tries=$((tries + 1))
    if [ "$tries" -gt 150 ]; then echo "Update canceled: app still running"; rm -rf "$stage"; exit 1; fi
    sleep 0.2
done
if mv "$app" "$stage/previous.app"; then
    if mv "$new" "$app"; then
        echo "Update installed"
    else
        echo "Update failed, restoring the previous version"
        mv "$stage/previous.app" "$app" || { echo "Previous version is in $stage"; exit 1; }
    fi
else
    echo "Update failed, macOS refused to replace $app"
fi
/usr/bin/open -g "$app"
rm -rf "$stage"
'''


class UpdateError(Exception):
    """A problem to show the user."""


class Release(NamedTuple):
    version: str
    url: str
    sha256: str


def parse_version(text: str) -> tuple:
    match = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)", text.strip())
    if not match:
        raise UpdateError(f"Unexpected version number: {text!r}")
    return tuple(int(part) for part in match.groups())


def _clean_env() -> dict:
    # PyInstaller's variables would point the new app at the old one's files.
    return {k: v for k, v in os.environ.items() if not k.startswith(("_PYI", "_MEI", "DYLD_"))}


def _run(*args, timeout=60) -> str:
    try:
        result = subprocess.run([str(a) for a in args], capture_output=True, text=True,
                                timeout=timeout, env=_clean_env())
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise UpdateError(f"{Path(str(args[0])).name} did not finish: {exc}") from exc
    if result.returncode:
        detail = (result.stderr or result.stdout).strip()[-300:]
        raise UpdateError(f"{Path(str(args[0])).name} failed: {detail}")
    return result.stdout


def _curl(url: str, *extra, timeout: int) -> str:
    # The system curl uses the Mac's own certificates.
    return _run("/usr/bin/curl", "--fail", "--silent", "--show-error", "--location",
                "--proto", "=https", "--proto-redir", "=https", "--max-time", timeout,
                *extra, url, timeout=timeout + 5)


def pick_release(data: dict, current: str = VERSION, machine: Optional[str] = None) -> Optional[Release]:
    """Return the release in GitHub's answer if it is newer than `current`."""
    if data.get("draft") or data.get("prerelease"):
        return None
    tag = str(data.get("tag_name", ""))
    if parse_version(tag) <= parse_version(current):
        return None
    name = f"Screenshot-Renamer-{machine or platform.machine()}.dmg"
    asset = next((a for a in data.get("assets", []) if a.get("name") == name), None)
    if asset is None:
        raise UpdateError(f"Version {tag} has no download for this Mac.")
    url = str(asset.get("browser_download_url", ""))
    digest = re.fullmatch(r"sha256:([0-9a-f]{64})", str(asset.get("digest", "")))
    if not url.startswith(f"{RELEASES_PAGE}/download/") or not digest:
        raise UpdateError(f"Version {tag} could not be verified.")
    return Release(tag.lstrip("v"), url, digest.group(1))


def check() -> Optional[Release]:
    try:
        data = json.loads(_curl(LATEST, "--header", "Accept: application/vnd.github+json", timeout=20))
    except json.JSONDecodeError as exc:
        raise UpdateError("GitHub returned an unreadable answer.") from exc
    return pick_release(data)


def installed_app() -> Path:
    """The bundle to replace, or an error when this copy can't be updated."""
    app = prefs.app_path()
    if not prefs.INSTALLED or not app.is_dir():
        raise UpdateError("This copy runs from the project folder. Update it with git pull.")
    if app.parent not in (Path("/Applications"), Path.home() / "Applications"):
        raise UpdateError("Move Screenshot Renamer to Applications before updating.")
    if not os.access(app.parent, os.W_OK):
        raise UpdateError(f"You don't have permission to change {app.parent}.")
    return app


def verify(app: Path, version: str) -> None:
    try:
        info = plistlib.loads((app / "Contents/Info.plist").read_bytes())
    except (OSError, plistlib.InvalidFileException) as exc:
        raise UpdateError("The download is not a valid app.") from exc
    if info.get("CFBundleIdentifier") != BUNDLE_ID or info.get("CFBundleShortVersionString") != version:
        raise UpdateError("The download is not the expected app version.")
    _run("/usr/bin/codesign", "--verify", "--strict", "--deep", app, timeout=120)
    # Prove that it starts on this Mac before replacing a working copy.
    _run(app / "Contents/MacOS" / info["CFBundleExecutable"], "--bundle-test", timeout=180)


def download(release: Release) -> Path:
    """Return a verified copy of the new app, staged beside the installed one."""
    target = installed_app()
    stage = Path(tempfile.mkdtemp(prefix=".screenshot-renamer-update-", dir=target.parent))
    try:
        dmg, mount, new = stage / "update.dmg", stage / "mount", stage / APP_NAME
        _curl(release.url, "--max-filesize", MAX_BYTES, "--output", dmg, timeout=1800)
        with open(dmg, "rb") as f:
            digest = hashlib.sha256()
            for block in iter(lambda: f.read(1 << 20), b""):
                digest.update(block)
        if digest.hexdigest() != release.sha256:
            raise UpdateError("The download is damaged. Try again later.")
        mount.mkdir()
        _run("/usr/bin/hdiutil", "attach", "-nobrowse", "-readonly", "-mountpoint", mount, dmg, timeout=180)
        try:
            _run("/usr/bin/ditto", mount / APP_NAME, new, timeout=300)
        finally:
            _run("/usr/bin/hdiutil", "detach", "-force", mount)
        dmg.unlink()
        verify(new, release.version)
        return new
    except BaseException:
        shutil.rmtree(stage, ignore_errors=True)
        raise


def install_after_exit(new: Path) -> None:
    """Start the helper that swaps the app. The caller must quit right after."""
    app = installed_app()
    with open(prefs.ROOT / "update.log", "a") as output:
        subprocess.Popen(["/bin/sh", "-c", SWAP, "update", str(os.getpid()), str(app), str(new), str(new.parent)],
                         stdin=subprocess.DEVNULL, stdout=output, stderr=output,
                         env=_clean_env(), start_new_session=True)


def load_state() -> dict:
    try:
        data = json.loads(STATE_FILE.read_text())
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_state(**changes) -> None:
    STATE_FILE.write_text(json.dumps({**load_state(), **changes}))


def check_due(now: float) -> bool:
    last = load_state().get("checked", 0)
    return not isinstance(last, (int, float)) or not 0 <= now - last < CHECK_SECONDS
