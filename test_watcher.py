import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import rename_screenshot as app

CONFIG = {"dialog_mode": "block", "dialog_timeout": 15, "convert_to_gif": False,
          "delete_original": False, "append_timestamp": False}


def wait_for(condition, seconds=10):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if condition():
            return True
        time.sleep(0.05)
    return False


class FakeObserver:
    """Like FSEvents, allows one live watch per folder."""
    watched = set()

    def __init__(self):
        self.alive = False
        self.emitters = [SimpleNamespace(is_alive=lambda: self.alive)]

    def schedule(self, handler, path, recursive):
        self.path = path

    def start(self):
        self.running = True
        if self.path not in self.watched:
            self.watched.add(self.path)
            self.alive = True

    def is_alive(self):
        return self.running

    def stop(self):
        self.watched.discard(self.path)
        self.alive = self.running = False

    def join(self, timeout=None):
        pass


class Watching(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name).resolve()
        FakeObserver.watched.clear()

    def config(self, **changes):
        return {**CONFIG, "watch_dir": self.folder, **changes}

    def test_still_watching_after_a_setting_changes(self):
        watch = app.FolderWatcher(FakeObserver)
        watch.update(self.config())
        watch.update(self.config(dialog_mode="auto"))
        self.assertTrue(watch.healthy)
        self.assertEqual(watch.captures.options["dialog_mode"], "auto")

    def test_dead_watcher_is_replaced(self):
        watch = app.FolderWatcher(FakeObserver)
        watch.RETRY_SECONDS = 0
        watch.update(self.config())
        watch._observer.alive = False
        self.assertFalse(watch.healthy)
        watch.update(self.config())
        self.assertTrue(watch.healthy)

    def test_folder_change(self):
        other = self.folder / "other"
        other.mkdir()
        watch = app.FolderWatcher(FakeObserver)
        watch.update(self.config())
        watch.update(self.config(watch_dir=other))
        self.assertTrue(watch.healthy)
        self.assertEqual(FakeObserver.watched, {str(other)})

    def test_error_does_not_stop_later_captures(self):
        seen = []

        def rename(path, **options):
            seen.append(path.name)
            if len(seen) == 1:
                raise PermissionError("denied")
        with patch.object(app, "rename_screenshot", rename):
            captures = app.CaptureQueue()
            captures.add(self.folder / "Screenshot 2026-12-24 at 1.png")
            captures.add(self.folder / "Screenshot 2026-12-24 at 2.png")
            self.assertTrue(wait_for(lambda: len(seen) == 2 and not captures.busy))

    def test_open_prompt_queues_captures_once_without_blocking(self):
        seen, answer = [], threading.Event()

        def rename(path, **options):
            seen.append(path.name)
            answer.wait(10)
        with patch.object(app, "rename_screenshot", rename):
            captures = app.CaptureQueue()
            first, second = (self.folder / f"Screenshot 2026-12-24 at {n}.png" for n in (1, 2))
            started = time.monotonic()
            for path in (first, first, second):
                captures.add(path)
            self.assertLess(time.monotonic() - started, 1)
            self.assertTrue(captures.busy)
            answer.set()
            self.assertTrue(wait_for(lambda: not captures.busy))
        self.assertEqual(seen, [first.name, second.name])

    def test_prompt_is_not_sent_to_another_app(self):
        with patch.object(app.subprocess, "run") as run:
            run.return_value.returncode = 0
            run.return_value.stdout = "My Name\n"
            for mode in ("block", "auto"):
                self.assertEqual(app.prompt_for_name("screenshot", mode), "my-name")
                self.assertNotIn("tell application", run.call_args.args[0][2])


@unittest.skipUnless(sys.platform == "darwin", "needs macOS")
class RealMac(unittest.TestCase):
    def test_renames_before_and_after_a_setting_changes(self):
        from watchdog.observers.fsevents import FSEventsObserver
        with tempfile.TemporaryDirectory() as name, \
                patch.object(app, "prompt_for_name", side_effect=lambda *a, **k: "named"):
            folder = Path(name).resolve()
            watch = app.FolderWatcher(FSEventsObserver)
            self.addCleanup(watch.stop)
            for number, mode in enumerate(("block", "auto", "block"), 1):
                watch.update({**CONFIG, "watch_dir": folder, "dialog_mode": mode})
                time.sleep(1)
                (folder / f"Screenshot 2026-12-24 at {number}.png").write_bytes(b"x")
                self.assertTrue(wait_for(lambda: len(list(folder.glob("named*.png"))) == number),
                                f"not renamed after change {number}")

    def test_real_prompt(self):
        self.assertEqual(app.prompt_for_name("screenshot", "auto", 2), "screenshot")

    def test_real_prompt_outlives_two_minutes(self):
        started = time.monotonic()
        self.assertEqual(app.prompt_for_name("screenshot", "auto", 130), "screenshot")
        self.assertGreater(time.monotonic() - started, 125)


if __name__ == "__main__":
    unittest.main()
