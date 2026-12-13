"""Screenshot Renamer's Cocoa application and live folder watcher."""
import fcntl
import settings_app as prefs
import sys
from pathlib import Path

import AppKit as A
from Foundation import NSBundle
import objc
from watchdog.observers.fsevents import FSEventsObserver
import rename_screenshot as watcher

MODES = ("dock", "menubar", "both")
ROOT = Path(__file__).resolve().parent


class Controller(A.NSObject):
    def applicationDidFinishLaunching_(self, notification):
        self.fromStatus = False
        watcher.log.info("Running bundle=%s", NSBundle.mainBundle().bundleIdentifier())
        self.textIcon = False
        self.editor = None
        self.observer = None
        self.current = None
        self.status = None
        self.presence = None
        self.logo = A.NSImage.alloc().initWithContentsOfFile_(str(ROOT / "assets/logo.png"))
        if self.logo:
            A.NSApplication.sharedApplication().setApplicationIconImage_(self.logo)
        main = A.NSMenu.alloc().init()
        top = main.addItemWithTitle_action_keyEquivalent_("Screenshot Renamer", None, "")
        top.setSubmenu_(self.menu())
        A.NSApplication.sharedApplication().setMainMenu_(main)
        self.refresh_(None)
        self.timer = A.NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(
            1.0, self, "refresh:", None, True)
        if "--settings" in sys.argv or not self.observer or not prefs.SETTINGS_FILE.exists():
            self.settings_(None)

    @objc.python_method
    def menu(self, status=False):
        menu = A.NSMenu.alloc().initWithTitle_("Screenshot Renamer")
        for title, action, key in [
            ("Settings…", "statusSettings:" if status else "settings:", "" if status else ","),
            ("Show Watch Folder", "folder:", "f"),
            ("Quit Screenshot Renamer", "terminate:", "q"),
        ]:
            item = menu.addItemWithTitle_action_keyEquivalent_(title, action, key)
            item.setTarget_(A.NSApplication.sharedApplication() if action == "terminate:" else self)
        return menu

    @objc.python_method
    def display(self, mode):
        if mode == self.presence:
            return
        policy = (A.NSApplicationActivationPolicyAccessory if mode == "menubar"
                  else A.NSApplicationActivationPolicyRegular)
        app = A.NSApplication.sharedApplication()
        if app.activationPolicy() != policy and not app.setActivationPolicy_(policy):
            watcher.log.warning("Could not switch activation policy for %s", mode)
        if mode != "menubar":
            self.restoreIcon_(None)
            self.performSelector_withObject_afterDelay_("restoreIcon:", None, 0.75)
        watcher.log.info("Display mode: %s", mode)
        bar = A.NSStatusBar.systemStatusBar()
        if self.status is not None and mode == "dock":
            bar.removeStatusItem_(self.status)
            self.status = None
        if mode != "dock" and self.status is None:
            self.status = bar.statusItemWithLength_(24.0)
            button = self.status.button()
            button.setTitle_("SR")
            if self.logo and not self.textIcon:
                try:
                    icon = self.logo.copy()
                    icon.setSize_((18, 18))
                    button.setImageScaling_(A.NSImageScaleProportionallyUpOrDown)
                    button.setImagePosition_(A.NSImageOnly)
                    button.setImage_(icon)
                    button.setTitle_("")
                except Exception:
                    button.setImagePosition_(A.NSNoImage)
                    watcher.log.exception("Using SR text because icon setup failed")
            button.setToolTip_("Screenshot Renamer")
            self.status.setMenu_(self.menu(status=True))
            self.status.setVisible_(True)
            watcher.log.info("Menu bar item created: visible=%s image=%s",
                             self.status.isVisible(), button.image() is not None)
            self.performSelector_withObject_afterDelay_("checkStatus:", None, 1.5)
        self.presence = mode

    @objc.IBAction
    def restoreIcon_(self, sender):
        app = A.NSApplication.sharedApplication()
        if app.activationPolicy() != A.NSApplicationActivationPolicyRegular:
            return
        if self.logo is None or not self.logo.isValid():
            watcher.log.error("Invalid Dock logo in %s", ROOT / "assets")
            return
        app.setApplicationIconImage_(self.logo)
        watcher.log.info("Applied SR Dock image after activation")

    @objc.IBAction
    def checkStatus_(self, sender):
        if self.status is None:
            return
        win = self.status.button().window()
        if win is None:
            watcher.log.warning("Menu item has no window")
            return
        watcher.log.info("Status frame=%s", win.frame())
        watcher.log.info("Menu item width=%.1f onScreen=%s unobscured=%s",
                         win.frame().size.width, win.screen() is not None,
                         bool(win.occlusionState() & A.NSWindowOcclusionStateVisible))

    @objc.IBAction
    def refresh_(self, timer):
        config = watcher.load_settings()
        mode = config.pop("presence", "both")
        try:
            self.display(mode)
        except Exception:
            watcher.log.exception("Menu bar setup failed for %s", mode)
            self.presence = mode
        if config == self.current:
            return
        directory = config["watch_dir"]
        if not directory.is_dir():
            return
        handler = watcher.ScreenshotHandler(**{k: v for k, v in config.items() if k != "watch_dir"})
        new = FSEventsObserver()
        try:
            new.schedule(handler, str(directory), recursive=False)
            new.start()
        except OSError:
            new.stop()
            watcher.log.exception("Cannot watch %s", directory)
            return
        old, self.observer = self.observer, new
        self.current = config
        if old:
            old.stop()
            old.join()
        watcher.log.info("Watching %s", directory)

    @objc.IBAction
    def settings_(self, sender):
        self.fromStatus = False
        self.showEditor()

    @objc.IBAction
    def statusSettings_(self, sender):
        self.fromStatus = True
        self.showEditor()

    @objc.python_method
    def showEditor(self):
        if self.editor is None or not self.editor.isVisible():
            self.buildEditor()
        A.NSApplication.sharedApplication().activateIgnoringOtherApps_(True)
        self.editor.makeKeyAndOrderFront_(None)

    @objc.python_method
    def buildEditor(self):
        cfg = prefs.load_settings()
        win = A.NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
            ((0, 0), (510, 450)), A.NSWindowStyleMaskTitled | A.NSWindowStyleMaskClosable,
            A.NSBackingStoreBuffered, False)
        win.setReleasedWhenClosed_(False)
        win.setTitle_("Screenshot Renamer Settings")
        win.center()
        self.editor = win

        def add(view, x, y, w, h=26):
            view.setFrame_(((x, y), (w, h)))
            win.contentView().addSubview_(view)
            return view

        def label(text, y):
            return add(A.NSTextField.labelWithString_(text), 22, y, 160, 20)

        def button(title, action, x, y):
            return add(A.NSButton.buttonWithTitle_target_action_(title, self, action),
                       x, y, 100, 32)

        def choice(items, selected, y):
            pop = add(A.NSPopUpButton.alloc().initWithFrame_pullsDown_(
                ((0, 0), (200, 26)), False), 187, y, 215)
            pop.addItemsWithTitles_(items)
            pop.selectItemAtIndex_(selected)
            return pop

        def check(title, enabled, y):
            control = add(A.NSButton.checkboxWithTitle_target_action_(
                title, None, None), 22, y, 465)
            control.setState_(int(enabled))
            return control

        self.capture = prefs.capture_location()
        self.folderHint = add(A.NSTextField.labelWithString_(""), 22, 414, 465, 22)
        location = str(self.capture) if self.capture else "Check ⇧⌘5 → Options → Save to (usually Desktop)"
        detail = add(A.NSTextField.labelWithString_(location), 22, 383, 350, 24)
        detail.setToolTip_(location)
        use = button("Use Folder", "useCapture:", 388, 379)
        use.setEnabled_(bool(self.capture and self.capture.is_dir()))
        label("Watch folder", 340)
        self.path = add(A.NSTextField.textFieldWithString_(cfg["watch_dir"]), 145, 338, 240)
        self.path.setEditable_(False)
        self.path.setToolTip_(cfg["watch_dir"])
        self.updateHint()
        button("Choose…", "chooseFolder:", 388, 335)
        label("Dialog mode", 300)
        self.mode = choice(["Wait for input", "Auto-accept"], int(cfg["dialog_mode"] == "auto"), 298)
        label("Timeout (seconds)", 264)
        self.timeout = add(A.NSTextField.textFieldWithString_(str(cfg["dialog_timeout"])), 190, 262, 70)
        self.stamp = check("Append timestamp to filename", cfg["append_timestamp"], 223)
        self.gif = check("Convert screen recordings to GIF", cfg["convert_to_gif"], 193)
        self.delete = check("Delete original video after successful conversion", cfg["delete_original"], 163)
        self.gif.setTarget_(self)
        self.gif.setAction_("toggleGIF:")
        self.toggleGIF_(None)
        self.login = check("Start at login", prefs.INSTALLED and prefs.PLIST_PATH.exists(), 133)
        self.login.setEnabled_(prefs.INSTALLED)
        label("Show app in", 94)
        self.location = choice(["Dock", "Menu Bar", "Both"],
                               MODES.index(cfg["presence"]), 92)
        button("Cancel", "cancelPrefs:", 280, 20).setKeyEquivalent_("\x1b")
        button("Save", "savePrefs:", 388, 20).setKeyEquivalent_("\r")

    @objc.IBAction
    def toggleGIF_(self, sender):
        self.delete.setEnabled_(bool(self.gif.state()))

    @objc.python_method
    def updateHint(self):
        if not self.capture:
            message = "macOS save folder unknown"
        elif self.capture == Path(str(self.path.stringValue())):
            message = "macOS save folder matches the watch folder"
        else:
            message = "macOS saves captures elsewhere. Choose Use Folder and Save."
        self.folderHint.setStringValue_(message)

    @objc.IBAction
    def useCapture_(self, sender):
        if self.capture and self.capture.is_dir():
            self.path.setStringValue_(str(self.capture))
            self.path.setToolTip_(str(self.capture))
            self.updateHint()

    @objc.IBAction
    def chooseFolder_(self, sender):
        panel = A.NSOpenPanel.openPanel()
        panel.setCanChooseFiles_(False)
        panel.setCanChooseDirectories_(True)
        panel.setAllowsMultipleSelection_(False)
        if panel.runModal() == A.NSModalResponseOK:
            path = panel.URL().path()
            self.path.setStringValue_(path)
            self.path.setToolTip_(path)
            self.updateHint()

    @objc.IBAction
    def cancelPrefs_(self, sender):
        self.editor.close()

    @objc.python_method
    def alert(self, message, confirm=False):
        alert = A.NSAlert.alloc().init()
        alert.setMessageText_(message)
        alert.addButtonWithTitle_("Cancel" if confirm else "OK")
        if confirm:
            alert.addButtonWithTitle_("Delete after conversion")
        return alert.runModal() == A.NSAlertSecondButtonReturn

    @objc.IBAction
    def savePrefs_(self, sender):
        if (MODES[self.location.indexOfSelectedItem()] == "menubar"
                and self.presence != "menubar" and not self.fromStatus):
            self.alert("Keep Both selected until you can see the SR menu bar icon. "
                       "To hide the Dock icon, open Settings from that menu bar icon.")
            return
        folder = str(self.path.stringValue())
        if not Path(folder).is_dir():
            self.alert("Choose an existing watch folder.")
            return
        try:
            timeout = int(self.timeout.stringValue())
            if not 1 <= timeout <= 120:
                raise ValueError
        except ValueError:
            self.alert("Enter a timeout from 1 to 120 seconds.")
            return
        convert = bool(self.gif.state())
        delete = convert and bool(self.delete.state())
        if delete and not self.alert("Permanently delete original videos and their audio after successful GIF conversion?", True):
            return
        try:
            prefs.save_settings("auto" if self.mode.indexOfSelectedItem() else "block",
                                timeout, folder, convert, delete,
                                MODES[self.location.indexOfSelectedItem()], bool(self.stamp.state()))
            prefs.set_login(bool(self.login.state()))
        except OSError as exc:
            self.alert(str(exc))
            return
        self.editor.close()
        self.refresh_(None)

    @objc.IBAction
    def folder_(self, sender):
        if self.current:
            A.NSWorkspace.sharedWorkspace().openFile_(str(self.current["watch_dir"]))
        else:
            self.settings_(None)

    def applicationDockMenu_(self, app):
        menu = self.menu()
        title = "Use Menu Bar Logo" if self.textIcon else "Test SR Text in Menu Bar"
        item = menu.insertItemWithTitle_action_keyEquivalent_atIndex_(title, "switchIcon:", "", 1)
        item.setTarget_(self)
        return menu

    @objc.IBAction
    def switchIcon_(self, sender):
        if self.status is None:
            self.alert("Select Both in Settings first.")
            return
        self.textIcon = not self.textIcon
        button = self.status.button()
        if self.textIcon or not self.logo:
            button.setImage_(None)
            button.setImagePosition_(A.NSNoImage)
            button.setTitle_("SR")
        else:
            icon = self.logo.copy()
            icon.setSize_((18, 18))
            button.setImage_(icon)
            button.setImagePosition_(A.NSImageOnly)
            button.setTitle_("")
        watcher.log.info("Menu bar text test=%s", self.textIcon)
        self.performSelector_withObject_afterDelay_("checkStatus:", None, 1.5)

    def applicationShouldHandleReopen_hasVisibleWindows_(self, app, visible):
        self.settings_(None)
        return True

    def applicationWillTerminate_(self, notification):
        self.timer.invalidate()
        if self.observer:
            self.observer.stop()
            self.observer.join()


if __name__ == "__main__":
    if "--bundle-test" in sys.argv and prefs.FROZEN:
        import subprocess
        import tempfile
        binary = str(Path(sys._MEIPASS) / "tools" / "ffmpeg")
        if NSBundle.mainBundle().bundleIdentifier() != "com.technoscribe.screenshot-renamer":
            raise RuntimeError("Wrong application identity")
        if not (ROOT / "assets/logo.png").is_file():
            raise RuntimeError("Missing icon")
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "demo.mov"
            subprocess.run([binary, "-v", "error", "-f", "lavfi", "-i",
                            "color=blue:size=160x120:duration=1", "-c:v", "mpeg4", str(src)], check=True)
            watcher.convert_to_gif(src)
            if not src.exists() or not src.with_suffix(".gif").read_bytes().startswith(b"GIF"):
                raise RuntimeError("Bundled conversion failed")
            obs = FSEventsObserver()
            obs.schedule(watcher.ScreenshotHandler("block", 15), tmp, recursive=False)
            obs.start()
            obs.stop()
            obs.join()
        sys.exit(0)
    lock = (prefs.ROOT / ".app.lock").open("a+")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        sys.exit(0)
    A.NSProcessInfo.processInfo().setProcessName_("Screenshot Renamer")
    app = A.NSApplication.sharedApplication()
    delegate = Controller.alloc().init()
    app.setDelegate_(delegate)
    app.run()
