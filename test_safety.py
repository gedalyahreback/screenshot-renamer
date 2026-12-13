import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import rename_screenshot as app


class Safety(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.src = Path(folder.name) / "demo.mov"
        self.png = self.src.with_suffix(".png")
        self.gif = self.src.with_suffix(".gif")
        self.png.write_bytes(b"photo")
        self.gif.write_bytes(b"animation")

    def tearDown(self):
        self.assertEqual(self.png.read_bytes(), b"photo")
        self.assertEqual(self.gif.read_bytes(), b"animation")

    def video(self):
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                        "color=blue:size=160x120:duration=1", "-c:v", "mpeg4", str(self.src)], check=True)

    def test_collision(self):
        self.video()
        app.convert_to_gif(self.src)
        self.assertTrue(self.src.exists())
        self.assertTrue(self.src.with_name("demo_2.gif").read_bytes().startswith(b"GIF"))

    def test_opt_in(self):
        self.video()
        app.convert_to_gif(self.src, True)
        self.assertTrue(self.src.with_name("demo_2.gif").exists())
        self.assertFalse(self.src.exists())

    def test_invalid(self):
        self.src.write_bytes(b"invalid")
        app.convert_to_gif(self.src, True)
        self.assertEqual(self.src.read_bytes(), b"invalid")
        self.assertEqual(len(list(self.src.parent.iterdir())), 3)

    @patch.object(app.shutil, "which", return_value=None)
    def test_missing(self, _):
        self.src.touch()
        app.convert_to_gif(self.src, True)
        self.assertTrue(self.src.exists())

    def test_rename(self):
        src = self.src.with_name("Screenshot 2026-12-13.png")
        src.write_bytes(b"new")
        with patch.object(app, "prompt_for_name", return_value="demo"):
            app.rename_screenshot(src, append_timestamp=False)
        self.assertEqual(src.with_name("demo_2.png").read_bytes(), b"new")
        self.assertEqual(app.slugify("שלום עולם"), "שלום-עולם")

    def test_recording_prompt_then_conversion(self):
        self.video()
        recording = self.src.with_name("Screen Recording 2026-12-13 at 16.18.00.mov")
        self.src.rename(recording)
        with patch.object(app, "prompt_for_name", return_value="screen-test") as prompt:
            app.rename_screenshot(recording, do_gif_convert=True, append_timestamp=False)
            prompt.assert_called_once()
        self.assertTrue((recording.parent / "screen-test.mov").exists())
        self.assertTrue((recording.parent / "screen-test.gif").read_bytes().startswith(b"GIF"))

    def test_no_conversion_when_prompt_fails(self):
        recording = self.src.with_name("Screen Recording 2026-12-13.mov")
        recording.write_bytes(b"original")
        with patch.object(app, "prompt_for_name", return_value=None), patch.object(app, "convert_to_gif") as convert:
            app.rename_screenshot(recording, do_gif_convert=True, delete_original=True)
            convert.assert_not_called()
            self.assertEqual(recording.read_bytes(), b"original")
