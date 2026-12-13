![Screenshot Renamer](assets/logo.png)

Name new screenshots and screen recordings in a Finder dialog. The watcher works locally without an API key. It recognizes English macOS Screenshot and Screen Recording names beginning with a YYYY-MM-DD date (PNG, JPG, JPEG, MOV and MP4).

## Standalone macOS test builds

Open the [DMG build runs](https://github.com/gedalyahreback/screenshot-renamer/actions/workflows/dmg.yml) and choose a successful run. Download **X64** for Intel or **ARM64** for Apple silicon. Extract the ZIP, open the DMG and drag Screenshot Renamer into Applications. Quit any previous copy first. The app includes Python and FFmpeg. These are locally signed test builds without Apple notarization. macOS may block opening a downloaded build.

Open the installed copy, then Settings. Compare **Watch folder** with **⇧⌘5 → Options → Save to**. Use Folder copies the macOS folder preference into the form. Save applies the change to the watcher only. If the destination is unknown, choose the folder manually. Save once after moving the app so Start at Login points to the installed copy. Existing settings and logs remain in `~/.screenshot-renamer`.

For a recording test, enable GIF conversion and leave deletion off. Make a short recording, accept a name and check the GIF beside the renamed movie. Canceling or failing the dialog skips conversion. If no prompt appears, check the destination, the filename pattern above and `~/.screenshot-renamer/renamer.log` for Finder automation errors.

## Install or update from source

Quit any running copy first. From the project folder run `bash install.sh`. Requires Python 3 with venv and a local folder supporting hard links. Settings runs in the main app using AppKit.

The installer opens **~/Applications/Screenshot Renamer.app** and Settings. You can close Terminal. Click the SR menu bar icon or the Dock icon for Settings. Quit from the SR menu. Start at Login opens the app at the next login and can be disabled in Settings.

On first GUI installation both icons are enabled. An existing `~/.screenshot-renamer/settings.json` takes priority over the project’s settings.json, then the example. Check the watch folder and deletion option before recording. Select the same folder in macOS Screenshot → Options → Save to.

## Settings

Save applies changes to the running GUI. The standalone `python3 rename_screenshot.py` watcher requires a restart and should never run alongside the GUI.

- `presence` selects Dock, menu bar, or both.
- `watch_dir` selects the folder.
- `dialog_mode` can be `block` (wait for input) or `auto` (accept the default after `dialog_timeout` seconds). Cancel leaves the file alone.
- `append_timestamp` adds the date and time to your chosen name.
- `convert_to_gif` optionally converts MOV and MP4 recordings with FFmpeg (source installs use `brew install ffmpeg`). GIFs are 800 pixels wide at 15 fps and have no audio. Existing filenames get a numbered alternative.
- `delete_original` permanently removes the renamed video after successful GIF conversion and decoding. Leave this off to retain full quality and audio.

Run `python3 -m unittest test_safety` with watchdog and FFmpeg installed to check file handling.
