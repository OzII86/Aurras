# ui/settings_dialog.py
import customtkinter as ctk
from tkinter import messagebox
from typing import Callable, Optional
from core.input_bindings import InputBindingsEngine


MOUSE_PRESET_OPTIONS = [
    "Unassigned",
    "Left-Click",
    "Left-Click + Drag",
    "Ctrl + Left-Drag",
    "Shift + Left-Drag",
    "Right-Click",
    "Right-Click + Drag",
    "Right-Hold + Drag",
    "Middle-Click + Drag",
    "MouseWheel",
]


class ControlsSettingsDialog(ctk.CTkToplevel):
    """
    Central Settings Menu for editing Mouse Gestures (Left/Right Hold+Drag, Clicks)
    and Global Keyboard Shortcuts across TimelineViewFrame and HotkeyBoard.
    """

    def __init__(
        self,
        master,
        bindings_engine: Optional[InputBindingsEngine] = None,
        on_bindings_saved: Optional[Callable[[], None]] = None,
    ):
        super().__init__(master)
        self.title("Aurras Studio — Mouse & Keybind Settings")
        self.geometry("620x560")
        self.resizable(False, False)
        self.transient(master.winfo_toplevel())
        self.grab_set()

        self.engine = bindings_engine if bindings_engine else InputBindingsEngine()
        self.on_bindings_saved = on_bindings_saved

        self._mouse_menus: dict[tuple[str, str], ctk.CTkOptionMenu] = {}
        self._key_entries: dict[str, ctk.CTkEntry] = {}

        self._build_ui()

    def _build_ui(self):
        ctk.CTkLabel(
            self,
            text="⚙ Controls, Mouse Gestures & Keybind Settings",
            font=("Arial", 16, "bold"),
            text_color="#00ffcc",
        ).pack(pady=(14, 4))

        ctk.CTkLabel(
            self,
            text="Customize Left/Right Hold+Drag gestures, clicks, and studio hotkeys",
            font=("Arial", 11),
            text_color="gray",
        ).pack(pady=(0, 10))

        scroll = ctk.CTkScrollableFrame(self, width=575, height=415, fg_color="#181818")
        scroll.pack(fill="both", expand=True, padx=16, pady=(0, 10))

        # 1. Timeline Mouse Gestures
        self._add_section_header(scroll, "🎚 Sequencer Timeline Mouse Controls")
        for action_id, spec in self.engine.bindings.get("timeline_mouse", {}).items():
            self._add_mouse_row(scroll, "timeline_mouse", action_id, spec)

        # 2. Soundboard Pad Mouse Gestures
        self._add_section_header(scroll, "🎹 Beat Pad Matrix Mouse Controls")
        for action_id, spec in self.engine.bindings.get("soundboard_mouse", {}).items():
            self._add_mouse_row(scroll, "soundboard_mouse", action_id, spec)

        # 3. Global Keyboard Shortcuts
        self._add_section_header(scroll, "⌨ Global Studio Shortcuts")
        for action_id, spec in self.engine.bindings.get("global_shortcuts", {}).items():
            self._add_key_row(scroll, action_id, spec)

        # Footer Buttons
        footer = ctk.CTkFrame(self, fg_color="transparent")
        footer.pack(fill="x", padx=16, pady=(4, 14))

        ctk.CTkButton(
            footer,
            text="↺ Reset Defaults",
            width=130,
            fg_color="#4a2c2c",
            hover_color="#6e3b3b",
            command=self._handle_reset,
        ).pack(side="left")

        ctk.CTkButton(
            footer,
            text="Cancel",
            width=95,
            fg_color="#333333",
            hover_color="#444444",
            command=self.destroy,
        ).pack(side="right", padx=(6, 0))

        ctk.CTkButton(
            footer,
            text="✔ Save & Apply Controls",
            width=170,
            fg_color="teal",
            hover_color="#006666",
            font=("Arial", 11, "bold"),
            command=self._handle_save,
        ).pack(side="right")

    def _add_section_header(self, parent, title: str):
        ctk.CTkLabel(
            parent, text=title, font=("Arial", 13, "bold"), text_color="cyan"
        ).pack(anchor="w", padx=8, pady=(12, 6))

    def _add_mouse_row(self, parent, section: str, action_id: str, spec: dict):
        row = ctk.CTkFrame(parent, fg_color="#222222", corner_radius=6)
        row.pack(fill="x", padx=8, pady=3)

        ctk.CTkLabel(
            row, text=spec.get("label", action_id), font=("Arial", 11, "bold"), anchor="w"
        ).pack(side="left", padx=10, pady=6)

        menu = ctk.CTkOptionMenu(
            row, values=MOUSE_PRESET_OPTIONS, width=185, height=26, fg_color="#2b4c7e"
        )
        cur = spec.get("binding", "Left-Click")
        menu.set(cur if cur in MOUSE_PRESET_OPTIONS else MOUSE_PRESET_OPTIONS[0])
        menu.pack(side="right", padx=10, pady=6)
        self._mouse_menus[(section, action_id)] = menu

    def _add_key_row(self, parent, action_id: str, spec: dict):
        row = ctk.CTkFrame(parent, fg_color="#222222", corner_radius=6)
        row.pack(fill="x", padx=8, pady=3)

        ctk.CTkLabel(
            row, text=spec.get("label", action_id), font=("Arial", 11, "bold"), anchor="w"
        ).pack(side="left", padx=10, pady=6)

        entry = ctk.CTkEntry(row, width=140, height=26, justify="center", font=("Consolas", 11, "bold"))
        entry.insert(0, spec.get("key", ""))
        entry.pack(side="right", padx=10, pady=6)
        entry.bind("<KeyPress>", lambda e, ent=entry: self._capture_key(e, ent))
        self._key_entries[action_id] = entry

    def _capture_key(self, event, entry: ctk.CTkEntry):
        key_name = event.keysym
        if key_name in ("Shift_L", "Shift_R", "Control_L", "Control_R", "Alt_L", "Alt_R"):
            return "break"
        prefix = "Control-" if (event.state & 0x4) else ""
        entry.delete(0, "end")
        entry.insert(0, f"{prefix}{key_name}")
        return "break"

    def _handle_reset(self):
        self.engine.reset_to_defaults()
        if self.on_bindings_saved:
            self.on_bindings_saved()
        messagebox.showinfo("Defaults Restored", "All mouse gestures and hotkeys have been reset.", parent=self)
        self.destroy()

    def _handle_save(self):
        for (section, action_id), menu in self._mouse_menus.items():
            self.engine.update_mouse_binding(section, action_id, menu.get())
        for action_id, entry in self._key_entries.items():
            if entry.get().strip():
                self.engine.update_shortcut(action_id, entry.get().strip())
        if self.on_bindings_saved:
            self.on_bindings_saved()
        self.destroy()