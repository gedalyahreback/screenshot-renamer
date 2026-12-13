import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import settings_app as ui


class Settings(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        folder = Path(temp.name)
        override = patch.multiple(ui, SETTINGS_FILE=folder / "settings.json",
                                  PLIST_PATH=folder / "agent.plist", INSTALLED=False)
        override.start()
        self.addCleanup(override.stop)

    def test_defaults(self):
        config = ui.load_settings()
        self.assertEqual(config["presence"], "both")
        self.assertFalse(config["delete_original"])

    def test_round_trip(self):
        for mode in ("both", "menubar", "dock"):
            ui.save_settings("auto", 23, "/tmp", True, True, mode, False)
            self.assertEqual(ui.load_settings(), dict(
                dialog_mode="auto", dialog_timeout=23, watch_dir="/tmp",
                convert_to_gif=True, delete_original=True, presence=mode,
                append_timestamp=False))

    def test_login_isolation(self):
        ui.PLIST_PATH.touch()
        ui.set_login(False)
        self.assertTrue(ui.PLIST_PATH.exists())
        with patch.object(ui, "INSTALLED", True):
            ui.set_login(False)
            self.assertFalse(ui.PLIST_PATH.exists())
