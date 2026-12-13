"""Screenshot Renamer's Cocoa application and live folder watcher."""
import fcntl
import subprocess
import sys
from pathlib import Path

import AppKit as A
import objc
from watchdog.observers.fsevents import FSEventsObserver
import rename_screenshot as watcher

ROOT = Path(__file__).resolve().parent


class Controller(A.NSObject):
    def applicationDidFinishLaunching_(self, notification):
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
        if "--settings" in sys.argv or not self.observer:
            self.settings_(None)

    @objc.python_method
    def menu(self):
        menu = A.NSMenu.alloc().initWithTitle_("Screenshot Renamer")
        for title, action, key in [
            ("Settings…", "settings:", ","),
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
        A.NSApplication.sharedApplication().setActivationPolicy_(policy)
        watcher.log.info("Display mode: %s", mode)
        bar = A.NSStatusBar.systemStatusBar()
        if self.status is not None:
            bar.removeStatusItem_(self.status)
            self.status = None
        if mode != "dock":
            self.status = bar.statusItemWithLength_(A.NSVariableStatusItemLength)
            button = self.status.button()
            button.setTitle_("SR")
            if self.logo:
                try:
                    icon = self.logo.copy()
                    icon.setSize_((18, 18))
                    button.setImageScaling_(A.NSImageScaleProportionallyUpOrDown)
                    button.setImage_(icon)
                    button.setTitle_("")
                except Exception:
                    watcher.log.exception("Using SR text because icon setup failed")
            button.setToolTip_("Screenshot Renamer")
            self.status.setMenu_(self.menu())
            self.status.setVisible_(True)
            watcher.log.info("Menu bar item created: visible=%s image=%s",
                             self.status.isVisible(), button.image() is not None)
        self.presence = mode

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
        if self.editor is None or self.editor.poll() is not None:
            self.editor = subprocess.Popen([sys.executable, str(ROOT / "settings_app.py")])
        else:
            app = A.NSRunningApplication.runningApplicationWithProcessIdentifier_(self.editor.pid)
            if app:
                app.activateWithOptions_(A.NSApplicationActivateIgnoringOtherApps)

    @objc.IBAction
    def folder_(self, sender):
        if self.current:
            A.NSWorkspace.sharedWorkspace().openFile_(str(self.current["watch_dir"]))
        else:
            self.settings_(None)

    def applicationDockMenu_(self, app):
        return self.menu()

    def applicationShouldHandleReopen_hasVisibleWindows_(self, app, visible):
        self.settings_(None)
        return True

    def applicationWillTerminate_(self, notification):
        self.timer.invalidate()
        if self.observer:
            self.observer.stop()
            self.observer.join()


if __name__ == "__main__":
    lock = (ROOT / ".app.lock").open("a+")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        sys.exit(0)
    A.NSProcessInfo.processInfo().setProcessName_("Screenshot Renamer")
    app = A.NSApplication.sharedApplication()
    delegate = Controller.alloc().init()
    app.setDelegate_(delegate)
    app.run()
