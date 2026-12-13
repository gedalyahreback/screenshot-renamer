#!/bin/bash
set -euo pipefail
umask 077
cd "$(dirname "$0")"
dest="$HOME/.screenshot-renamer"
app="$HOME/Applications/Screenshot Renamer.app"
agent="$HOME/Library/LaunchAgents/com.user.screenshot-renamer.plist"
python=""
for candidate in "$PWD/.venv/bin/python3" "$dest/.venv/bin/python3" \
    python3.13 /usr/local/opt/python@3.13/bin/python3.13 \
    /opt/homebrew/opt/python@3.13/bin/python3.13 python3; do
    if version=$("$candidate" -c 'import tkinter, sys, venv; print("%d.%d" % sys.version_info[:2])' 2>/dev/null); then
        python="$candidate"
        break
    fi
done
if [[ -z "$python" ]]; then
    echo "No Python with Tk found. With Homebrew run: brew install python-tk@3.13 && bash install.sh" >&2
    exit 1
fi
echo "Using Python $version with Tk ($python)"
envdir="$dest/.venv-$version"
if [[ -e "$app" && ! -f "$app/Contents/MacOS/sr-launch" ]]; then
    echo "Another app exists at $app. Move it aside before installing."
    exit 1
fi
mkdir -p "$dest/assets" "$app/Contents/MacOS" "$app/Contents/Resources"
"$python" -m venv "$envdir"
"$envdir/bin/python3" -m pip install -q -r requirements.txt
"$envdir/bin/python3" -c 'import AppKit, watchdog, tkinter'
if [[ -f "$agent" ]]; then
    launchctl unload "$agent" 2>/dev/null || true
fi
cp rename_screenshot.py menubar.py settings_app.py com.user.screenshot-renamer.plist "$dest/"
cp assets/logo.png "$dest/assets/"
if [[ ! -f "$dest/settings.json" ]]; then
    if [[ -f settings.json ]]; then
        cp settings.json "$dest/settings.json"
    else
        cp settings.json.example "$dest/settings.json"
    fi
fi
if [[ -f "$agent" || ! -f "$dest/.gui-installed" ]]; then
    mkdir -p "$(dirname "$agent")"
    cp com.user.screenshot-renamer.plist "$agent"
fi
if [[ ! -f "$dest/.gui-installed" ]]; then
    "$envdir/bin/python3" - "$dest/settings.json" <<'PYTHON'
import json, pathlib, sys, tempfile
path = pathlib.Path(sys.argv[1])
data = json.loads(path.read_text())
data["presence"] = "both"
with tempfile.NamedTemporaryFile("w", dir=path.parent, delete=False) as f:
    json.dump(data, f, indent=2)
pathlib.Path(f.name).replace(path)
PYTHON
fi
touch "$dest/.gui-installed"
cat > "$app/Contents/MacOS/sr-launch" <<'SCRIPT'
#!/bin/bash
cd "$HOME/.screenshot-renamer" || exit 1
exec "$PWD/.venv-VERSION/bin/python3" menubar.py "$@" >>app.log 2>&1
SCRIPT
sed -i '' "s/venv-VERSION/venv-$version/" "$app/Contents/MacOS/sr-launch"
chmod 755 "$app/Contents/MacOS/sr-launch"
cat > "$app/Contents/Info.plist" <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<plist version="1.0"><dict>
<key>CFBundleIdentifier</key><string>com.technoscribe.screenshot-renamer</string>
<key>CFBundleName</key><string>Screenshot Renamer</string>
<key>CFBundleExecutable</key><string>sr-launch</string>
<key>CFBundlePackageType</key><string>APPL</string>
<key>CFBundleIconFile</key><string>AppIcon.icns</string>
</dict></plist>
PLIST
icons="$(mktemp -d)"
trap 'rm -rf "$icons"' EXIT
mkdir "$icons/AppIcon.iconset"
for size in 16 32 128 256 512; do
    for scale in 1 2; do
        suffix=""
        if [[ $scale == 2 ]]; then suffix="@2x"; fi
        px=$((size * scale))
        sips -z "$px" "$px" assets/logo.png --out "$icons/AppIcon.iconset/icon_${size}x${size}${suffix}.png" >/dev/null
    done
done
iconutil -c icns "$icons/AppIcon.iconset" -o "$app/Contents/Resources/AppIcon.icns"
touch "$app"
open "$app" --args --settings
echo "Installed $app. Choose Both in Settings for Dock and menu bar access."
