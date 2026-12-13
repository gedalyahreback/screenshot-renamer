#!/usr/bin/env python3
"""
settings_app.py — Tkinter settings window for screenshot-renamer.
"""

import json
import tempfile
import shutil
import sys
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
SETTINGS_FILE = Path(__file__).parent / "settings.json"
PLIST_PATH = Path.home() / "Library" / "LaunchAgents" / "com.user.screenshot-renamer.plist"
ROOT = Path(__file__).resolve().parent
INSTALLED = ROOT == (Path.home() / ".screenshot-renamer").resolve()
# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def load_settings() -> dict:
    defaults = {
        "dialog_mode": "block",
        "dialog_timeout": 15,
        "watch_dir": str(Path.home() / "Screenshots"),
        "convert_to_gif": False,
        "delete_original": False,
        "presence": "both",
        "append_timestamp": True,
    }
    try:
        with open(SETTINGS_FILE, "r") as f:
            data = json.load(f)
        presence = str(data.get("presence", defaults["presence"]))
        if presence not in ("dock", "menubar", "both"):
            presence = "both"
        return {
            "dialog_mode": str(data.get("dialog_mode", defaults["dialog_mode"])),
            "dialog_timeout": int(data.get("dialog_timeout", defaults["dialog_timeout"])),
            "watch_dir": str(Path(data.get("watch_dir", defaults["watch_dir"])).expanduser()),
            "convert_to_gif": bool(data.get("convert_to_gif", False)),
            "delete_original": data.get("delete_original") is True,
            "presence": presence,
            "append_timestamp": bool(data.get("append_timestamp", True)),
        }
    except (FileNotFoundError, json.JSONDecodeError, ValueError):
        return defaults


def save_settings(
    dialog_mode: str,
    dialog_timeout: int,
    watch_dir: str,
    convert_to_gif: bool = False,
    delete_original: bool = False,
    presence: str = "both",
    append_timestamp: bool = True,
) -> None:
    data = {
        "dialog_mode": dialog_mode,
        "dialog_timeout": dialog_timeout,
        "watch_dir": watch_dir,
        "convert_to_gif": convert_to_gif,
        "delete_original": delete_original,
        "presence": presence,
        "append_timestamp": append_timestamp,
    }
    with tempfile.NamedTemporaryFile("w", dir=SETTINGS_FILE.parent, delete=False) as tmp:
        json.dump(data, tmp, indent=2)
    Path(tmp.name).replace(SETTINGS_FILE)


def set_login(enabled):
    if not INSTALLED or enabled == PLIST_PATH.exists():
        return
    if enabled:
        PLIST_PATH.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / PLIST_PATH.name, PLIST_PATH)
    else:
        PLIST_PATH.unlink()


class SettingsApp:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        root.title("Screenshot Renamer Settings")
        root.resizable(False, False)

        settings = load_settings()

        # ------------------------------------------------------------------ #
        # Variables
        # ------------------------------------------------------------------ #
        self.dialog_mode_var = tk.StringVar(value=settings["dialog_mode"])
        self.timeout_var = tk.IntVar(value=settings["dialog_timeout"])
        self.watch_dir_var = tk.StringVar(value=settings["watch_dir"])
        self.login_item_var = tk.BooleanVar(value=INSTALLED and PLIST_PATH.exists())
        self.convert_gif_var = tk.BooleanVar(value=settings["convert_to_gif"])
        self.delete_original_var = tk.BooleanVar(value=settings["delete_original"])
        self.append_timestamp_var = tk.BooleanVar(value=settings["append_timestamp"])
        self.presence_var = tk.StringVar(value=settings["presence"])

        pad = {"padx": 12, "pady": 6}

        # ------------------------------------------------------------------ #
        # Dialog Mode row
        # ------------------------------------------------------------------ #
        mode_frame = tk.Frame(root)
        mode_frame.pack(fill="x", **pad)

        tk.Label(mode_frame, text="Dialog Mode:", width=18, anchor="w").pack(side="left")
        mode_menu = tk.OptionMenu(
            mode_frame,
            self.dialog_mode_var,
            "block",
            "auto",
            command=self._on_mode_change,
        )
        mode_menu.pack(side="left")

        # ------------------------------------------------------------------ #
        # Auto-accept Timeout row
        # ------------------------------------------------------------------ #
        timeout_frame = tk.Frame(root)
        timeout_frame.pack(fill="x", **pad)

        tk.Label(timeout_frame, text="Auto-accept Timeout:", width=18, anchor="w").pack(side="left")
        self.timeout_spinbox = tk.Spinbox(
            timeout_frame,
            from_=1,
            to=120,
            width=5,
            textvariable=self.timeout_var,
        )
        self.timeout_spinbox.pack(side="left")
        self.timeout_label = tk.Label(timeout_frame, text=" seconds")
        self.timeout_label.pack(side="left")

        # Set initial enabled/disabled state
        self._set_timeout_state(settings["dialog_mode"])

        # ------------------------------------------------------------------ #
        # Watch Folder row
        # ------------------------------------------------------------------ #
        folder_frame = tk.Frame(root)
        folder_frame.pack(fill="x", **pad)

        tk.Label(folder_frame, text="Watch Folder:", width=18, anchor="w").pack(side="left")
        self.folder_entry = tk.Entry(
            folder_frame,
            textvariable=self.watch_dir_var,
            state="readonly",
            width=32,
        )
        self.folder_entry.pack(side="left", padx=(0, 6))
        tk.Button(folder_frame, text="Change\u2026", command=self._choose_folder).pack(side="left")

        # ------------------------------------------------------------------ #
        # Start at Login row
        # ------------------------------------------------------------------ #
        login_frame = tk.Frame(root)
        login_frame.pack(fill="x", **pad)

        self.login_cb = tk.Checkbutton(
            login_frame,
            text="Start at Login",
            variable=self.login_item_var,
            state="normal" if INSTALLED else "disabled",
        )
        self.login_cb.pack(side="left")

        # ------------------------------------------------------------------ #
        # Convert to GIF row
        # ------------------------------------------------------------------ #
        gif_frame = tk.Frame(root)
        gif_frame.pack(fill="x", **pad)

        self.convert_gif_cb = tk.Checkbutton(
            gif_frame,
            text="Convert recordings to GIF",
            variable=self.convert_gif_var,
            command=self._on_convert_gif_toggle,
        )
        self.convert_gif_cb.pack(side="left")

        # Sub-row: Delete original
        delete_frame = tk.Frame(root)
        delete_frame.pack(fill="x", padx=(36, 12), pady=(0, 6))

        self.delete_original_cb = tk.Checkbutton(
            delete_frame,
            text="Delete original after conversion",
            variable=self.delete_original_var,
        )
        self.delete_original_cb.pack(side="left")

        # Set initial state of delete_original_cb based on convert_gif_var
        self._on_convert_gif_toggle()

        # ------------------------------------------------------------------ #
        # Append Timestamp row
        # ------------------------------------------------------------------ #
        timestamp_frame = tk.Frame(root)
        timestamp_frame.pack(fill="x", **pad)

        self.append_timestamp_cb = tk.Checkbutton(
            timestamp_frame,
            text="Append timestamp to filename",
            variable=self.append_timestamp_var,
        )
        self.append_timestamp_cb.pack(side="left")

        # ------------------------------------------------------------------ #
        # App Presence row
        # ------------------------------------------------------------------ #
        presence_frame = tk.Frame(root)
        presence_frame.pack(fill="x", **pad)

        tk.Label(presence_frame, text="Show App In:", width=18, anchor="w").pack(side="left")
        for value, label in [("dock", "Dock"), ("menubar", "Menu Bar"), ("both", "Both")]:
            tk.Radiobutton(
                presence_frame,
                text=label,
                variable=self.presence_var,
                value=value,
            ).pack(side="left", padx=(0, 8))

        # ------------------------------------------------------------------ #
        # Separator
        # ------------------------------------------------------------------ #
        tk.Frame(root, height=1, bg="#cccccc").pack(fill="x", padx=12, pady=4)

        # ------------------------------------------------------------------ #
        # Bottom buttons
        # ------------------------------------------------------------------ #
        btn_frame = tk.Frame(root)
        btn_frame.pack(fill="x", padx=12, pady=(4, 12))

        tk.Button(btn_frame, text="Cancel", width=10, command=self._cancel).pack(
            side="right", padx=(6, 0)
        )
        tk.Button(btn_frame, text="Save", width=10, command=self._save, default="active").pack(
            side="right"
        )

        # ------------------------------------------------------------------ #
        # Center window on screen
        # ------------------------------------------------------------------ #
        root.update_idletasks()
        w = root.winfo_width()
        h = root.winfo_height()
        sw = root.winfo_screenwidth()
        sh = root.winfo_screenheight()
        x = (sw - w) // 2
        y = (sh - h) // 2
        root.geometry(f"+{x}+{y}")

    # ---------------------------------------------------------------------- #
    # Callbacks
    # ---------------------------------------------------------------------- #

    def _on_mode_change(self, value: str) -> None:
        self._set_timeout_state(value)

    def _set_timeout_state(self, mode: str) -> None:
        state = "normal" if mode == "auto" else "disabled"
        self.timeout_spinbox.config(state=state)
        self.timeout_label.config(state=state)

    def _on_convert_gif_toggle(self) -> None:
        state = "normal" if self.convert_gif_var.get() else "disabled"
        self.delete_original_cb.config(state=state)

    def _choose_folder(self) -> None:
        current = self.watch_dir_var.get()
        chosen = filedialog.askdirectory(
            title="Choose Watch Folder",
            initialdir=current if Path(current).exists() else str(Path.home()),
        )
        if chosen:
            self.watch_dir_var.set(chosen)

    def _save(self) -> None:
        try:
            timeout_val = int(self.timeout_spinbox.get())
            if not 1 <= timeout_val <= 120:
                raise ValueError
        except ValueError:
            messagebox.showerror(
                "Invalid Input",
                "Timeout must be a whole number between 1 and 120.",
            )
            return

        if not Path(self.watch_dir_var.get()).is_dir():
            messagebox.showerror("Watch Folder", "Choose an existing folder.")
            return
        delete = self.convert_gif_var.get() and self.delete_original_var.get()
        if delete and not messagebox.askyesno(
            "Delete original recordings?",
            "After successful conversion, the full-quality video and its audio "
            "will be permanently deleted. Continue?", default="no"
        ):
            return
        try:
            save_settings(
                dialog_mode=self.dialog_mode_var.get(),
                dialog_timeout=timeout_val,
                watch_dir=self.watch_dir_var.get(),
                convert_to_gif=self.convert_gif_var.get(),
                delete_original=delete,
                presence=self.presence_var.get(),
                append_timestamp=self.append_timestamp_var.get(),
            )
            set_login(self.login_item_var.get())
        except OSError as exc:
            messagebox.showerror("Settings error", str(exc))
            return
        self.root.destroy()

    def _cancel(self) -> None:
        self.root.destroy()


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------
def present_settings(root):
    """Let Tk initialize its own NSApplication before changing its Dock policy."""
    if sys.platform == "darwin":
        import AppKit
        helper = AppKit.NSApplication.sharedApplication()
        if not helper.setActivationPolicy_(AppKit.NSApplicationActivationPolicyAccessory):
            print("Settings helper could not hide its Dock icon", file=sys.stderr)
        helper.activateIgnoringOtherApps_(True)
    root.lift()
    root.after(150, root.focus_force)


if __name__ == "__main__":
    root = tk.Tk()
    if sys.platform == "darwin":
        import AppKit
        AppKit.NSApplication.sharedApplication().setActivationPolicy_(
            AppKit.NSApplicationActivationPolicyAccessory)
    app = SettingsApp(root)
    root.after_idle(present_settings, root)
    root.mainloop()
