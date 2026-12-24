import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import updater


def release(tag="v9.0.0", **changes):
    asset = {"name": "Screenshot-Renamer-arm64.dmg", "digest": "sha256:" + "a" * 64,
             "browser_download_url": f"{updater.RELEASES_PAGE}/download/{tag}/Screenshot-Renamer-arm64.dmg"}
    asset.update(changes)
    return {"tag_name": tag, "assets": [asset]}


class Picking(unittest.TestCase):
    def pick(self, data, current="0.2.0"):
        return updater.pick_release(data, current, "arm64")

    def test_versions(self):
        self.assertEqual(self.pick(release("v0.10.0")).version, "0.10.0")
        for tag in ("v0.2.0", "v0.1.9"):
            self.assertIsNone(self.pick(release(tag)))
        self.assertIsNone(self.pick({**release(), "prerelease": True}))

    def test_rejects_unverifiable_downloads(self):
        for change in ({"digest": None}, {"name": "other.dmg"},
                       {"browser_download_url": "https://example.com/Screenshot-Renamer-arm64.dmg"}):
            with self.assertRaises(updater.UpdateError):
                self.pick(release(**change))


class Files(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.app = self.root / updater.APP_NAME
        self.app.mkdir()
        (self.app / "old").touch()

    def test_damaged_download_leaves_the_app_alone(self):
        def curl(url, *extra, timeout):
            Path(extra[-1]).write_bytes(b"damaged")
        with patch.object(updater, "installed_app", return_value=self.app), \
                patch.object(updater, "_curl", curl):
            with self.assertRaisesRegex(updater.UpdateError, "damaged"):
                updater.download(updater.Release("9.0.0", "https://x", "a" * 64))
        self.assertEqual([p.name for p in self.root.iterdir()], [updater.APP_NAME])

    def swap(self, with_new):
        stage = self.root / "stage"
        stage.mkdir()
        new = stage / updater.APP_NAME
        if with_new:
            new.mkdir()
            (new / "new").touch()
        script = updater.SWAP.replace("/usr/bin/open -g", "echo opened")
        gone = subprocess.Popen(["true"])
        gone.wait()
        out = subprocess.run(["/bin/sh", "-c", script, "update", str(gone.pid), str(self.app), str(new), str(stage)],
                             capture_output=True, text=True).stdout
        self.assertIn("opened", out)
        self.assertFalse(stage.exists())
        return [p.name for p in self.app.iterdir()]

    def test_swap(self):
        self.assertEqual(self.swap(True), ["new"])

    def test_failed_swap_restores_the_old_app(self):
        self.assertEqual(self.swap(False), ["old"])

    def test_daily_check(self):
        with patch.object(updater, "STATE_FILE", self.root / "update.json"):
            self.assertTrue(updater.check_due(1e9))
            updater.save_state(checked=1e9)
            updater.save_state(attempted="9.0.0")
            self.assertFalse(updater.check_due(1e9 + 60))
            self.assertTrue(updater.check_due(1e9 + updater.CHECK_SECONDS))

    def test_new_process_does_not_inherit_packaging_variables(self):
        with patch.dict(os.environ, {"_PYI_ARCHIVE_FILE": "old", "KEEP": "1"}):
            env = updater._clean_env()
        self.assertNotIn("_PYI_ARCHIVE_FILE", env)
        self.assertEqual(env["KEEP"], "1")


if __name__ == "__main__":
    unittest.main()
