# ui/settings_dialog.py
import os
import json
import customtkinter as ctk
from tkinter import messagebox
from typing import Callable, Optional, Any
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

AUDIO_SETTINGS_PATH = os.path.join("config", "audio_settings.json")


class SettingsDialog(ctk.CTkToplevel):
    """
    Central Studio Settings Dialog with dedicated tabs for:
      - Audio (Input Mic / Interface Auto-Detect or Manual Override, Output Speakers, Sample Rate)
      - Controls (Mouse Gestures & Global Studio Hotkeys)
    """

    def __init__(
        self,
        master,
        bindings_engine: Optional[InputBindingsEngine] = None,
        audio_engine: Optional[Any] = None,
        on_bindings_saved: Optional[Callable[[], None]] = None,
    ):
        super().__init__(master)
        self.title("Aurras Studio — Settings")
        self.geometry("640x590")
        self.resizable(False, False)
        self.transient(master.winfo_toplevel())
        self.grab_set()

        self.engine = bindings_engine if bindings_engine else InputBindingsEngine()
        self.audio_engine = audio_engine
        self.on_bindings_saved = on_bindings_saved

        self._mouse_menus: dict[tuple[str, str], ctk.CTkOptionMenu] = {}
        self._key_entries: dict[str, ctk.CTkEntry] = {}

        self._build_ui()

    def _load_saved_audio_prefs(self) -> dict:
        if os.path.isfile(AUDIO_SETTINGS_PATH):
            try:
                with open(AUDIO_SETTINGS_PATH, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                pass
        return {"input_device": "Auto-Detect", "output_device": "Auto-Detect", "sample_rate": "44100"}

    def _build_ui(self):
        ctk.CTkLabel(
            self,
            text="⚙ Aurras Studio Settings",
            font=("Arial", 16, "bold"),
            text_color="#00ffcc",
        ).pack(pady=(14, 6))

        self.tabview = ctk.CTkTabview(self, width=600, height=455, fg_color="#181818")
        self.tabview.pack(fill="both", expand=True, padx=16, pady=(0, 10))

        self.tab_audio = self.tabview.add("🔊 Audio")
        self.tab_controls = self.tabview.add("🎛 Controls")

        self._build_audio_tab(self.tab_audio)
        self._build_controls_tab(self.tab_controls)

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
            text="✔ Save & Apply Settings",
            width=175,
            fg_color="teal",
            hover_color="#006666",
            font=("Arial", 11, "bold"),
            command=self._handle_save,
        ).pack(side="right")

    # =========================================================================
    # TAB 1: AUDIO I/O DEVICES & AUTO-DETECTION
    # =========================================================================

    def _build_audio_tab(self, parent):
        prefs = self._load_saved_audio_prefs()
        in_list, out_list = (
            self.audio_engine.list_audio_devices()
            if self.audio_engine and hasattr(self.audio_engine, "list_audio_devices")
            else (["Auto-Detect"], ["Auto-Detect"])
        )

        ctk.CTkLabel(
            parent,
            text="🎙 Hardware Input & Output Routing",
            font=("Arial", 13, "bold"),
            text_color="cyan",
        ).pack(anchor="w", padx=12, pady=(12, 4))

        ctk.CTkLabel(
            parent,
            text="Auto-Detect automatically adapts to 1-ch mono USB mics, 2-ch interfaces, and 44.1/48kHz rates.",
            font=("Arial", 11),
            text_color="gray",
        ).pack(anchor="w", padx=12, pady=(0, 10))

        # Input Microphone Row
        in_row = ctk.CTkFrame(parent, fg_color="#222222", corner_radius=6)
        in_row.pack(fill="x", padx=12, pady=5)
        ctk.CTkLabel(in_row, text="Input Microphone:", font=("Arial", 11, "bold")).pack(side="left", padx=12, pady=10)

        self.input_dev_menu = ctk.CTkOptionMenu(in_row, values=in_list, width=330, height=28, fg_color="#2b4c7e")
        cur_in = prefs.get("input_device", "Auto-Detect")
        self.input_dev_menu.set(cur_in if cur_in in in_list else "Auto-Detect")
        self.input_dev_menu.pack(side="right", padx=12, pady=10)

        # Output Speakers / Headphones Row
        out_row = ctk.CTkFrame(parent, fg_color="#222222", corner_radius=6)
        out_row.pack(fill="x", padx=12, pady=5)
        ctk.CTkLabel(out_row, text="Output Speakers:", font=("Arial", 11, "bold")).pack(side="left", padx=12, pady=10)

        self.output_dev_menu = ctk.CTkOptionMenu(out_row, values=out_list, width=330, height=28, fg_color="#2b4c7e")
        cur_out = prefs.get("output_device", "Auto-Detect")
        self.output_dev_menu.set(cur_out if cur_out in out_list else "Auto-Detect")
        self.output_dev_menu.pack(side="right", padx=12, pady=10)

        # Sample Rate Row
        sr_row = ctk.CTkFrame(parent, fg_color="#222222", corner_radius=6)
        sr_row.pack(fill="x", padx=12, pady=5)
        ctk.CTkLabel(sr_row, text="Engine Sample Rate:", font=("Arial", 11, "bold")).pack(side="left", padx=12, pady=10)

        self.sr_menu = ctk.CTkOptionMenu(sr_row, values=["44100", "48000"], width=140, height=28, fg_color="#2b4c7e")
        cur_sr = str(prefs.get("sample_rate", "44100"))
        self.sr_menu.set(cur_sr if cur_sr in ("44100", "48000") else "44100")
        self.sr_menu.pack(side="right", padx=12, pady=10)

        # Rescan & Active Status Box
        scan_row = ctk.CTkFrame(parent, fg_color="transparent")
        scan_row.pack(fill="x", padx=12, pady=(10, 4))

        self.audio_status_lbl = ctk.CTkLabel(
            scan_row,
            text=self._format_detected_summary(),
            font=("Consolas", 11),
            text_color="#00ffcc",
            justify="left",
        )
        self.audio_status_lbl.pack(side="left")

        ctk.CTkButton(
            scan_row,
            text="🔄 Rescan Devices",
            width=140,
            height=28,
            fg_color="#1f538d",
            hover_color="#2968b0",
            font=("Arial", 11, "bold"),
            command=self._handle_rescan_devices,
        ).pack(side="right")

    def _format_detected_summary(self) -> str:
        if not self.audio_engine or not hasattr(self.audio_engine, "resolve_duplex_devices"):
            return "Audio engine ready."
        in_idx, out_idx, in_ch, out_ch, sr = self.audio_engine.resolve_duplex_devices()
        return f"Resolved Route: In #{in_idx} ({in_ch}ch) -> Out #{out_idx} ({out_ch}ch) @ {sr} Hz"

    def _handle_rescan_devices(self):
        if not self.audio_engine or not hasattr(self.audio_engine, "list_audio_devices"):
            return
        in_list, out_list = self.audio_engine.list_audio_devices()
        self.input_dev_menu.configure(values=in_list)
        self.output_dev_menu.configure(values=out_list)
        if self.input_dev_menu.get() not in in_list:
            self.input_dev_menu.set("Auto-Detect")
        if self.output_dev_menu.get() not in out_list:
            self.output_dev_menu.set("Auto-Detect")
        self.audio_status_lbl.configure(text=self._format_detected_summary())

    # =========================================================================
    # TAB 2: MOUSE GESTURES & GLOBAL SHORTCUTS
    # =========================================================================

    def _build_controls_tab(self, parent):
        scroll = ctk.CTkScrollableFrame(parent, width=565, height=390, fg_color="#181818")
        scroll.pack(fill="both", expand=True, padx=4, pady=4)

        self._add_section_header(scroll, "🎚 Sequencer Timeline Mouse Controls")
        for action_id, spec in self.engine.bindings.get("timeline_mouse", {}).items():
            self._add_mouse_row(scroll, "timeline_mouse", action_id, spec)

        self._add_section_header(scroll, "🎹 Beat Pad Matrix Mouse Controls")
        for action_id, spec in self.engine.bindings.get("soundboard_mouse", {}).items():
            self._add_mouse_row(scroll, "soundboard_mouse", action_id, spec)

        self._add_section_header(scroll, "⌨ Global Studio Shortcuts")
        for action_id, spec in self.engine.bindings.get("global_shortcuts", {}).items():
            self._add_key_row(scroll, action_id, spec)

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
        if self.audio_engine:
            self.audio_engine.preferred_input_device = "Auto-Detect"
            self.audio_engine.preferred_output_device = "Auto-Detect"
            self.audio_engine.sample_rate = 44100
        os.makedirs("config", exist_ok=True)
        with open(AUDIO_SETTINGS_PATH, "w", encoding="utf-8") as f:
            json.dump({"input_device": "Auto-Detect", "output_device": "Auto-Detect", "sample_rate": "44100"}, f, indent=4)

        if self.on_bindings_saved:
            self.on_bindings_saved()
        messagebox.showinfo("Defaults Restored", "Audio routing, mouse gestures, and hotkeys reset to defaults.", parent=self)
        self.destroy()

    def _handle_save(self):
        # 1. Save & apply Audio preferences
        sel_in = self.input_dev_menu.get()
        sel_out = self.output_dev_menu.get()
        sel_sr = int(self.sr_menu.get())

        os.makedirs("config", exist_ok=True)
        with open(AUDIO_SETTINGS_PATH, "w", encoding="utf-8") as f:
            json.dump({"input_device": sel_in, "output_device": sel_out, "sample_rate": sel_sr}, f, indent=4)

        if self.audio_engine:
            self.audio_engine.preferred_input_device = sel_in
            self.audio_engine.preferred_output_device = sel_out
            self.audio_engine.sample_rate = sel_sr

        # 2. Save & apply Controls preferences
        for (section, action_id), menu in self._mouse_menus.items():
            self.engine.update_mouse_binding(section, action_id, menu.get())
        for action_id, entry in self._key_entries.items():
            if entry.get().strip():
                self.engine.update_shortcut(action_id, entry.get().strip())

        if self.on_bindings_saved:
            self.on_bindings_saved()
        self.destroy()


ControlsSettingsDialog = SettingsDialog