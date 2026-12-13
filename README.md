![Screenshot Renamer](assets/logo.png)

Name new screenshots and screen recordings in a Finder dialog. The watcher works locally without an API key. It recognizes English macOS Screenshot and Screen Recording names beginning with a YYYY-MM-DD date (PNG, JPG, JPEG, MOV and MP4).

## Install or update on macOS

Quit any running copy first. From the project folder run `bash install.sh`. Requires Python 3 with Tk and a local folder supporting hard links. For Homebrew Python 3.13, install missing Tk with `brew install python-tk@3.13`.

The installer opens **~/Applications/Screenshot Renamer.app** and Settings. You can close Terminal. Click the SR menu bar icon or the Dock icon for Settings. Quit from the SR menu. Start at Login opens the app at the next login and can be disabled in Settings.

On first GUI installation both icons are enabled. An existing `~/.screenshot-renamer/settings.json` takes priority over the project’s settings.json, then the example. Check the watch folder and deletion option before recording. Select the same folder in macOS Screenshot → Options → Save to.

## Settings

Save applies changes to the running GUI. The standalone `python3 rename_screenshot.py` watcher requires a restart and should never run alongside the GUI.

- `presence` selects Dock, menu bar, or both.
- `watch_dir` selects the folder.
- `dialog_mode` can be `block` (wait for input) or `auto` (accept the default after `dialog_timeout` seconds). Cancel leaves the file alone.
- `append_timestamp` adds the date and time to your chosen name.
- `convert_to_gif` optionally converts MOV and MP4 recordings with FFmpeg (`brew install ffmpeg`). GIFs are 800 pixels wide at 15 fps and have no audio. Existing filenames get a numbered alternative.
- `delete_original` permanently removes the renamed video after successful GIF conversion and decoding. Leave this off to retain full quality and audio.

Run `python3 -m unittest test_safety` with watchdog and FFmpeg installed to check file handling.
