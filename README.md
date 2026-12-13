![Screenshot Renamer](assets/logo.png)

Name new screenshots and screen recordings in a Finder dialog. The watcher works locally without an API key. It recognizes English macOS Screenshot and Screen Recording names beginning with a YYYY-MM-DD date (PNG, JPG, JPEG, MOV and MP4).

## Install or update on macOS

Download the latest main branch, extract it, open Terminal in that folder and run `bash install.sh`. Requires Python 3 and a watch folder that already exists (by default `~/Screenshots`). The installer registers a login agent and preserves existing settings. Use a local filesystem supporting hard links.

**Upgrading from an older version?** Keep GIF conversion off until you update. Check `~/.screenshot-renamer/settings.json` before restarting. Older settings may still have `delete_original` set to true. Set it to false to keep recordings.

## Settings

Restart the watcher after editing settings. See [the template](settings.json.example).

- `watch_dir` selects the folder.
- `dialog_mode` can be `block` (wait for input) or `auto` (accept the default after `dialog_timeout` seconds). Cancel leaves the file alone.
- `append_timestamp` adds the date and time to your chosen name.
- `convert_to_gif` optionally converts MOV and MP4 recordings with FFmpeg (`brew install ffmpeg`). GIFs are 800 pixels wide at 15 fps and have no audio. Existing filenames get a numbered alternative.
- `delete_original` permanently removes the renamed video after successful GIF conversion and decoding. Leave this off to retain full quality and audio.

Run `python3 -m unittest test_safety` with watchdog and FFmpeg installed to check file handling.

## Stop the watcher

```bash
launchctl unload ~/Library/LaunchAgents/com.user.screenshot-renamer.plist
```
