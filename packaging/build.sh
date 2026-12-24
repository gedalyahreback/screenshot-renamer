#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
name="Screenshot Renamer"
arch=$(uname -m)
export MACOSX_DEPLOYMENT_TARGET=13.0
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
mkdir -p "$work/Notices" "$work/AppIcon.iconset" "$work/disk" output
src=38b88335f99e76ed89ff3c93f877fdefce736c13
git init -q "$work/ff"
git -C "$work/ff" fetch -q --depth=1 https://github.com/FFmpeg/FFmpeg.git "$src"
git -C "$work/ff" checkout -q --detach FETCH_HEAD
test "$(git -C "$work/ff" rev-parse HEAD)" = "$src"
git -C "$work/ff" archive --prefix=ffmpeg-8.1.2/ --format=tar.gz HEAD > "$work/disk/ffmpeg-source.tar.gz"
cp "$work/ff/COPYING.LGPLv2.1" "$work/Notices/FFmpeg-LGPL.txt"
cp "$work/ff/LICENSE.md" "$work/Notices/FFmpeg.txt"
cp packaging/build.sh "$work/Notices/"
cp LICENSE "$work/Notices/Screenshot-Renamer.txt"
(
  cd "$work/ff"
  ./configure --disable-autodetect --disable-network --disable-doc --disable-debug \
    --disable-x86asm --disable-everything --enable-ffmpeg --disable-ffprobe \
    --enable-zlib --enable-protocol=file,pipe --enable-indev=lavfi \
    --enable-filter=color,format,scale,fps,palettegen,paletteuse,buffer,buffersink,null,trim,transpose,hflip,vflip,rotate \
    --enable-muxer=mov,image2,gif,null --enable-demuxer=mov,image2,png_pipe,gif \
    --enable-parser=h264,hevc,png,gif,mpeg4video --enable-decoder=h264,hevc,png,gif,mpeg4,prores,rawvideo,wrapped_avframe \
    --enable-encoder=png,gif,mpeg4,wrapped_avframe --enable-static --disable-shared
  make -j3 ffmpeg
)
python3 -m venv "$work/env"
source "$work/env/bin/activate"
python -m pip install 'pyinstaller>=6.14,<7' 'watchdog>=6,<7' 'pyobjc-framework-Cocoa>=11,<13'
PATH="$work/ff:$PATH" python - "$work/ff/ffmpeg" <<'PY'
import sys, unittest
from unittest.mock import patch
import rename_screenshot
tests=unittest.defaultTestLoader.loadTestsFromNames(["test_settings", "test_safety", "test_watcher", "test_updater"])
with patch.object(rename_screenshot.shutil, "which", return_value=sys.argv[1]):
    sys.exit(not unittest.TextTestRunner(verbosity=2).run(tests).wasSuccessful())
PY
python -m pip freeze > "$work/Notices/versions.txt"
python - "$work/Notices" <<'PY'
from pathlib import Path
import sys,shutil,importlib.metadata as md
root=Path(sys.argv[1])
shutil.copyfile(Path(sys.base_prefix)/"lib"/("python%d.%d"%sys.version_info[:2])/"LICENSE.txt",root/"Python.txt")
for dist in md.distributions():
    for f in dist.files or []:
        if f.name.lower().startswith(("license","copying","notice")) and dist.locate_file(f).is_file():
            shutil.copyfile(dist.locate_file(f), root/(dist.name+"-"+f.name+".txt"))
PY
for n in 16 32 128 256 512; do
  sips -z "$n" "$n" assets/logo.png --out "$work/AppIcon.iconset/icon_${n}x${n}.png" >/dev/null
  sips -z "$((2*n))" "$((2*n))" assets/logo.png --out "$work/AppIcon.iconset/icon_${n}x${n}@2x.png" >/dev/null
done
iconutil -c icns "$work/AppIcon.iconset" -o "$work/AppIcon.icns"
python -m PyInstaller --noconfirm --clean --onedir --windowed --name "$name" \
  --osx-bundle-identifier com.technoscribe.screenshot-renamer --icon "$work/AppIcon.icns" \
  --add-data "$PWD/assets/logo.png:assets" --add-data "$work/Notices:Notices" \
  --add-binary "$work/ff/ffmpeg:tools" --hidden-import _watchdog_fsevents \
  --workpath "$work/build" --distpath "$work/dist" --specpath "$work" "$PWD/menubar.py"
app="$work/disk/$name.app"
ditto "$work/dist/$name.app" "$app"
version=$(python -c 'from version import VERSION; print(VERSION)')
/usr/libexec/PlistBuddy -c "Set :CFBundleShortVersionString $version" "$app/Contents/Info.plist"
codesign --force --sign - "$app"
codesign --verify --strict --deep "$app"
mkdir "$work/test-home"
env -i HOME="$work/test-home" PATH=/usr/bin:/bin TMPDIR="$work/" "$app/Contents/MacOS/$name" --bundle-test
codesign --verify --strict --deep "$app"
ln -s /Applications "$work/disk/Applications"
out="Screenshot-Renamer-$arch.dmg"
hdiutil create -ov -format UDZO -volname "$name" -srcfolder "$work/disk" "output/$out"
hdiutil verify "output/$out"
# Update an installed copy from the finished DMG, exactly as the app does.
mkdir "$work/installed"
ditto "$app" "$work/installed/$name.app"
touch "$work/installed/$name.app/old-copy"
HOME="$work/test-home" python - "output/$out" "$work/installed/$name.app" "$version" <<'PY'
import hashlib, shutil, subprocess, sys
from pathlib import Path
from unittest.mock import patch
import updater
dmg, target, version = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]
release = updater.Release(version, "local", hashlib.sha256(dmg.read_bytes()).hexdigest())
with patch.object(updater, "installed_app", return_value=target), \
        patch.object(updater, "_curl", lambda url, *extra, timeout: shutil.copyfile(dmg, extra[-1])):
    new = updater.download(release)
gone = subprocess.Popen(["/usr/bin/true"]); gone.wait()
subprocess.run(["/bin/sh", "-c", updater.SWAP.replace("/usr/bin/open -g", "echo would open"),
                "update", str(gone.pid), str(target), str(new), str(new.parent)], check=True)
assert not (target / "old-copy").exists(), "old app still installed"
assert [p.name for p in target.parent.iterdir()] == [target.name], "leftover files"
updater.verify(target, version)
print("Update from DMG works")
PY
(cd output && shasum -a 256 "$out" > "$out.sha256")
