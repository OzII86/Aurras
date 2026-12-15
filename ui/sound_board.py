import os
import json
import tkinter as tk
import customtkinter as ctk
from typing import Callable, Optional, Dict, Any, List
from tkinter import simpledialog, messagebox
from ui.track_sidebar import TimelineTrack
from ui.controllers.hardware_io import HardwareIOBlock
from ui.controllers.channel_strip import ChannelStrip
from ui.controllers.fx_insert_rack import (
    FXInsertRack,
    AVAILABLE_FX_MODULES,
    VOICE_SOUND_MODIFIERS,
    build_default_track_fx_modules,
)


def _fmt_mmss(sec: float) -> str:
    total = max(0, int(round(sec)))
    return f"{total // 60}:{total % 60:02d}"


class TrackTabCard(ctk.CTkFrame):
    """
    Audio Tab containing the Audio Card:
      - Selected: Highlighted (#1d4e36) & Enlarged (235x62)
      - Unselected: Dimmed (#232323) & Compact (175x50)
      - Contains: Track Label (editable), Mute ('M'), Time Length ('0:00/0:00'), and 'Save'
    """

    def __init__(
        self,
        master,
        track_idx: int,
        track_name: str,
        is_muted: bool,
        elapsed_sec: float,
        total_sec: float,
        is_selected: bool,
        on_select: Callable[[int], None],
        on_rename: Callable[[int, str], None],
        on_toggle_mute: Callable[[int], None],
        on_save_track: Callable[[int], None],
        **kwargs
    ):
        w = 240 if is_selected else 178
        h = 62 if is_selected else 50
        bg = "#1f4d36" if is_selected else "#222222"
        border = "#00ffcc" if is_selected else "#3a3a3a"

        super().__init__(
            master, fg_color=bg, corner_radius=7,
            border_width=2 if is_selected else 1, border_color=border,
            width=w, height=h, **kwargs
        )
        self.pack_propagate(False)
        self.track_idx = track_idx
        self.on_select = on_select
        self.on_rename = on_rename

        top_row = ctk.CTkFrame(self, fg_color="transparent")
        top_row.pack(fill="x", padx=6, pady=(4, 2))

        self.name_entry = ctk.CTkEntry(
            top_row,
            height=22 if is_selected else 19,
            width=125 if is_selected else 95,
            font=("Arial", 11 if is_selected else 9, "bold"),
            fg_color="#122b1f" if is_selected else "#181818",
            text_color="white" if is_selected else "#999999",
            border_width=1,
        )
        self.name_entry.insert(0, track_name)
        self.name_entry.pack(side="left", padx=(0, 4))
        self.name_entry.bind("<FocusIn>", lambda e: self.on_select(self.track_idx))
        self.name_entry.bind("<Return>", self._commit_name)
        self.name_entry.bind("<FocusOut>", self._commit_name)

        self.mute_btn = ctk.CTkButton(
            top_row, text="M", width=24, height=20, font=("Arial", 9, "bold"),
            fg_color="#a80000" if is_muted else ("#2f6f4e" if is_selected else "#333333"),
            hover_color="#cc0000",
            command=lambda: on_toggle_mute(self.track_idx),
        )
        self.mute_btn.pack(side="right")

        bot_row = ctk.CTkFrame(self, fg_color="transparent")
        bot_row.pack(fill="x", padx=6, pady=(0, 3))

        time_txt = f"{_fmt_mmss(elapsed_sec)}/{_fmt_mmss(total_sec)}"
        self.time_lbl = ctk.CTkLabel(
            bot_row,
            text=time_txt,
            font=("Consolas", 10 if is_selected else 9, "bold"),
            text_color="#00ffcc" if is_selected else "#777777",
        )
        self.time_lbl.pack(side="left")

        self.save_btn = ctk.CTkButton(
            bot_row,
            text="Save",
            width=46 if is_selected else 38,
            height=19,
            font=("Arial", 9, "bold"),
            fg_color="#1f538d" if is_selected else "#2e2e2e",
            hover_color="#2968b0",
            command=lambda: on_save_track(self.track_idx),
        )
        self.save_btn.pack(side="right")

        for w_bind in (self, top_row, bot_row, self.time_lbl):
            w_bind.bind("<Button-1>", lambda e: self.on_select(self.track_idx))

    def _commit_name(self, event=None):
        new_name = self.name_entry.get().strip()
        if new_name:
            self.on_rename(self.track_idx, new_name)


class SoundBoardPanel(ctk.CTkFrame):
    """
    Tabbed Broadcast Mixing Console:
      - Top: Highlighted/Enlarged Audio Tabs with embedded Audio Cards
      - Left: Locked Hardware I/O (Mic | Speakers | FX + Fade/Pan + '+' Modifier + Master Loop)
      - Middle: Active Track's 2x4 Default DSP Matrix + Scrollable FX Modifiers List
      - Right: Active Track's Channel Strip
    """

    def __init__(self, master, on_parameter_change: Optional[Callable[[Dict[str, Any]], None]] = None, **kwargs):
        super().__init__(master, fg_color="#141414", corner_radius=8, **kwargs)

        self.on_parameter_change = on_parameter_change
        self.on_channel_meta_change: Optional[Callable[[int, str, bool], None]] = None
        self.on_select_track_tab: Optional[Callable[[int], None]] = None
        self.on_master_loop_change: Optional[Callable[[bool], None]] = None
        self._suppress_reverse_sync: bool = False

        self.active_track: Optional[TimelineTrack] = None
        self.tracks_ref: List[TimelineTrack] = []
        self.playback_elapsed_sec: float = 0.0

        self.track_fx_slots: Dict[int, List[Dict[str, Any]]] = {}
        self.track_modifiers: Dict[int, List[Dict[str, Any]]] = {}
        self.track_tab_cards: List[TrackTabCard] = []

        self._init_presets_directory()

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        self._build_header_bar()

        self.console_container = ctk.CTkFrame(self, fg_color="#1a1a1a", height=372)
        self.console_container.grid(row=1, column=0, sticky="nsew", padx=6, pady=(2, 6))

        self._build_vertical_modules()

    def _init_presets_directory(self):
        base_presets = os.path.join(os.getcwd(), "Vault", "Presets")
        for sub in ["Genres", "Voices", "Customs", "Beats"]:
            os.makedirs(os.path.join(base_presets, sub), exist_ok=True)

    def _build_header_bar(self):
        header_frame = ctk.CTkFrame(self, fg_color="#1f1f1f", height=70)
        header_frame.grid(row=0, column=0, sticky="ew", padx=6, pady=(6, 2))

        # Audio Tabs Strip (Selected tab enlarged & highlighted; non-selected dimmed)
        self.tabs_bar = ctk.CTkFrame(header_frame, fg_color="transparent")
        self.tabs_bar.pack(side="left", fill="x", expand=True, padx=6, pady=4)

        right_box = ctk.CTkFrame(header_frame, fg_color="transparent")
        right_box.pack(side="right", padx=8, pady=6)

        self.preset_optionmenu = ctk.CTkOptionMenu(
            right_box, values=["Load Preset..."], width=155, height=26,
            command=self._load_preset_callback
        )
        self.preset_optionmenu.pack(side="left", padx=4)

        save_preset_btn = ctk.CTkButton(
            right_box, text="Save Preset...", width=98, height=26, fg_color="#1f538d",
            command=self._save_current_preset
        )
        save_preset_btn.pack(side="left", padx=4)
        self._refresh_preset_dropdown()

    def _get_track_total_duration(self, track_idx: int) -> float:
        if 0 <= track_idx < len(self.tracks_ref):
            max_end = 0.0
            for c in self.tracks_ref[track_idx].clips:
                s = float(c.get("start_sec", 0.0))
                d = float(c.get("duration", 0.0))
                max_end = max(max_end, s + d)
            return max_end
        return 0.0

    def _rebuild_track_tabs(self):
        for card in self.track_tab_cards:
            card.destroy()
        self.track_tab_cards.clear()

        active_id = self.active_track.track_id if self.active_track else 0
        for idx, ch in enumerate(self.channels):
            t_name = ch.name_entry.get().strip() or f"Audio {idx + 1}"
            is_muted = bool(ch.is_muted)
            total_sec = self._get_track_total_duration(idx)
            elapsed_sec = min(self.playback_elapsed_sec, total_sec) if total_sec > 0 else 0.0

            card = TrackTabCard(
                self.tabs_bar,
                track_idx=idx,
                track_name=t_name,
                is_muted=is_muted,
                elapsed_sec=elapsed_sec,
                total_sec=total_sec,
                is_selected=(idx == active_id),
                on_select=self._on_tab_clicked,
                on_rename=self._on_tab_renamed,
                on_toggle_mute=self._on_tab_mute_toggled,
                on_save_track=self._on_tab_save_clicked,
            )
            card.pack(side="left", padx=4, pady=2)
            self.track_tab_cards.append(card)

    def update_tab_timecodes(self, elapsed_sec: float):
        self.playback_elapsed_sec = elapsed_sec
        for idx, card in enumerate(self.track_tab_cards):
            total_sec = self._get_track_total_duration(idx)
            cur_sec = min(elapsed_sec, total_sec) if total_sec > 0 else 0.0
            card.time_lbl.configure(text=f"{_fmt_mmss(cur_sec)}/{_fmt_mmss(total_sec)}")

    def _on_tab_clicked(self, track_idx: int):
        if self.on_select_track_tab:
            self.on_select_track_tab(track_idx)

    def _on_tab_renamed(self, track_idx: int, new_name: str):
        if 0 <= track_idx < len(self.channels):
            self.channels[track_idx].name_entry.delete(0, "end")
            self.channels[track_idx].name_entry.insert(0, new_name)
            self._on_slider_changed(None)

    def _on_tab_mute_toggled(self, track_idx: int):
        if 0 <= track_idx < len(self.channels):
            self.channels[track_idx]._toggle_mute()

    def _on_tab_save_clicked(self, track_idx: int):
        if self.on_select_track_tab:
            self.on_select_track_tab(track_idx)
        self._save_current_preset()

    def _show_active_channel_strip(self):
        active_id = self.active_track.track_id if self.active_track else 0
        for idx, ch in enumerate(self.channels):
            if idx == active_id:
                ch.pack(side="left", fill="y", padx=6, pady=4)
            else:
                ch.pack_forget()

    def set_active_track(self, track: Optional[TimelineTrack]):
        self.active_track = track
        if track:
            mods = self.track_fx_slots.setdefault(track.track_id, build_default_track_fx_modules())
            modifiers = self.track_modifiers.setdefault(track.track_id, [])
            if hasattr(self, "fx_rack"):
                self.fx_rack.set_track_state(mods, modifiers)
        else:
            if hasattr(self, "fx_rack"):
                self.fx_rack.set_track_state([], [])

        self._rebuild_track_tabs()
        self._show_active_channel_strip()

    def add_channel(self, track_name: Optional[str] = None):
        ch_id = len(self.channels) + 1
        idx = len(self.channels)
        strip = ChannelStrip(self.channels_container, ch_id, self._on_slider_changed)

        if track_name:
            strip.name_entry.delete(0, "end")
            strip.name_entry.insert(0, track_name)

        self.channels.append(strip)
        self.track_fx_slots.setdefault(idx, build_default_track_fx_modules())
        self.track_modifiers.setdefault(idx, [])
        self._rebuild_track_tabs()
        self._show_active_channel_strip()
        self._on_slider_changed(None)

    def clear_channels(self):
        for ch in self.channels:
            ch.destroy()
        self.channels.clear()
        self._rebuild_track_tabs()

    def _build_vertical_modules(self):
        # 1. Permanent Locked Hardware I/O Column
        self.hardware_io = HardwareIOBlock(
            self.console_container,
            self._on_slider_changed,
            on_add_fx_callback=self._open_add_fx_popup,
            on_master_loop_toggle=lambda state: self.on_master_loop_change(state) if self.on_master_loop_change else None,
        )
        self.hardware_io.pack(side="left", fill="y", padx=(8, 4), pady=4)

        # 2. 2x4 Default DSP Grid + Scrollable FX Modifiers List
        self.fx_rack = FXInsertRack(
            self.console_container,
            on_fx_updated=self._on_fx_rack_module_changed,
            on_modifier_updated=self._on_fx_modifier_changed,
        )
        self.fx_rack.pack(side="left", fill="y", padx=4, pady=4)

        # 3. Active Track Channel Strip Container
        self.channels_container = ctk.CTkFrame(self.console_container, fg_color="transparent")
        self.channels_container.pack(side="left", fill="both", expand=True)

        self.channels: List[ChannelStrip] = []

    def _open_add_fx_popup(self):
        if not self.active_track:
            messagebox.showinfo("Select Track", "Select an Audio Tab first before adding an FX Modifier.", parent=self)
            return
        menu = tk.Menu(self, tearoff=0, bg="#1e2430", fg="white", activebackground="#1f538d")
        loaded = {m["name"] for m in self.track_modifiers.get(self.active_track.track_id, [])}
        for mod_name, spec in VOICE_SOUND_MODIFIERS.items():
            tier_tag = f" [{spec.get('tier', 'free').upper()}]"
            menu.add_command(
                label=f"+ {mod_name}{tier_tag}",
                state="disabled" if mod_name in loaded else "normal",
                command=lambda n=mod_name: self.fx_rack.add_modifier(n),
            )
        try:
            bx = self.hardware_io.add_fx_btn.winfo_rootx()
            by = self.hardware_io.add_fx_btn.winfo_rooty() + self.hardware_io.add_fx_btn.winfo_height()
            menu.tk_popup(bx, by)
        finally:
            menu.grab_release()

    def _on_fx_rack_module_changed(self, fx_name: str, val: float, is_hpf: bool, is_muted: bool):
        if not self.active_track:
            return
        t_idx = self.active_track.track_id
        if 0 <= t_idx < len(self.channels):
            spec = AVAILABLE_FX_MODULES.get(fx_name)
            if spec:
                effective_val = spec["default"] if is_muted else val
                self.channels[t_idx].set_values({spec["param"]: effective_val, "hpf": is_hpf})
                self._on_slider_changed(None)

    def _on_fx_modifier_changed(self, mod_name: str, enabled: bool, scrubber_pct: float):
        """Morphs/overwrites the active track's DSP parameters according to the Modifier scrubber (0..100%)."""
        if not self.active_track:
            return
        t_idx = self.active_track.track_id
        if not (0 <= t_idx < len(self.channels)):
            return

        spec = VOICE_SOUND_MODIFIERS.get(mod_name)
        if not spec:
            return

        scale = (scrubber_pct / 100.0) if enabled else 0.0
        updates: Dict[str, Any] = {}
        for param_key, target_val in spec.get("overrides", {}).items():
            base = 1.0 if param_key == "fx_speed" else 0.0
            updates[param_key] = base + ((target_val - base) * scale)

        self.channels[t_idx].set_values(updates)

        # Mirror updated DSP values onto the 2x4 Default Grid cards
        for mod in self.track_fx_slots.get(t_idx, []):
            p = mod["param"]
            if p in updates:
                mod["value"] = updates[p]
        self.fx_rack.render_slots()
        self._on_slider_changed(None)

    def get_current_parameters(self) -> dict:
        params = {}
        if hasattr(self, 'hardware_io'):
            params.update(self.hardware_io.get_values())
        if hasattr(self, 'channels'):
            ch_list = []
            for idx, ch in enumerate(self.channels):
                vals = ch.get_values()
                vals["modifiers"] = self.track_modifiers.get(idx, [])
                ch_list.append(vals)
            params["channels"] = ch_list
        return params

    def update_all_meters(self, peaks: dict):
        if hasattr(self, 'hardware_io'):
            self.hardware_io.update_meters(peaks)
        if hasattr(self, 'channels'):
            for i, ch in enumerate(self.channels):
                ch.update_meter(peaks.get(f"channel_{i}", 0.0))
        if hasattr(self, 'fx_rack') and self.active_track:
            active_peak = peaks.get(f"channel_{self.active_track.track_id}", peaks.get("mic", 0.0))
            self.fx_rack.update_meters(active_peak)

    def _on_slider_changed(self, value):
        params = self.get_current_parameters()
        if self.on_parameter_change:
            self.on_parameter_change(params)
        if not self._suppress_reverse_sync and self.on_channel_meta_change:
            for idx, ch_data in enumerate(params.get("channels", [])):
                self.on_channel_meta_change(idx, ch_data.get("name", ""), bool(ch_data.get("mute", False)))
        self._rebuild_track_tabs()

    def sync_track_to_channel(self, track_idx: int, name: str, muted: bool):
        if 0 <= track_idx < len(self.channels):
            self._suppress_reverse_sync = True
            try:
                self.channels[track_idx].set_values({"name": name, "mute": muted})
            finally:
                self._suppress_reverse_sync = False
            self._rebuild_track_tabs()
            if self.on_parameter_change:
                self.on_parameter_change(self.get_current_parameters())

    def _refresh_preset_dropdown(self):
        presets = ["Load Preset..."]
        base_presets = os.path.join(os.getcwd(), "Vault", "Presets")
        for root, dirs, files in os.walk(base_presets):
            dirs[:] = [d for d in dirs if d not in ("3x3", "3x6", "3x9", "Full_36", "Packs", "Beats")]
            for file in sorted(files):
                if file.endswith(".json") and file != "pack_manifest.json":
                    rel = os.path.relpath(os.path.join(root, file), base_presets)
                    presets.append(rel)
        self.preset_optionmenu.configure(values=presets)

    def _load_preset_callback(self, choice: str):
        if not choice or choice == "Load Preset...":
            return
        preset_path = os.path.join(os.getcwd(), "Vault", "Presets", choice)
        if not os.path.isfile(preset_path):
            messagebox.showerror("Preset Missing", f"Could not find preset file:\n{preset_path}", parent=self)
            return

        try:
            with open(preset_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            params = data.get("parameters", data)

            target_idx = self.active_track.track_id if self.active_track else 0
            saved_channels = params.get("channels", [])
            track_strip_data = params.get("track_strip") or (saved_channels[0] if saved_channels else None)

            if track_strip_data and 0 <= target_idx < len(self.channels):
                hydrated = dict(track_strip_data)
                hydrated["name"] = self.channels[target_idx].name_entry.get()
                self.channels[target_idx].set_values(hydrated)

            if self.active_track:
                mods = list(params.get("fx_modules", build_default_track_fx_modules()))
                modifiers = list(params.get("fx_modifiers", []))
                self.track_fx_slots[target_idx] = mods
                self.track_modifiers[target_idx] = modifiers
                if hasattr(self, "fx_rack"):
                    self.fx_rack.set_track_state(mods, modifiers)

            self._on_slider_changed(None)
        except Exception as e:
            messagebox.showerror("Preset Load Error", f"Failed to load preset '{choice}':\n{e}", parent=self)

    def _save_current_preset(self):
        preset_name = simpledialog.askstring("Save Track Preset", "Enter preset name for selected track:", parent=self)
        if preset_name:
            path = os.path.join(os.getcwd(), "Vault", "Presets", "Customs", f"{preset_name}.json")
            target_idx = self.active_track.track_id if self.active_track else 0
            strip_vals = self.channels[target_idx].get_values() if 0 <= target_idx < len(self.channels) else {}
            fx_mods = self.track_fx_slots.get(target_idx, build_default_track_fx_modules())
            modifiers = self.track_modifiers.get(target_idx, [])

            data = {
                "preset_name": preset_name,
                "parameters": {
                    "track_strip": strip_vals,
                    "fx_modules": fx_mods,
                    "fx_modifiers": modifiers,
                    "channels": [strip_vals],
                },
            }
            with open(path, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=4)
            self._refresh_preset_dropdown()
            messagebox.showinfo("Preset Saved", f"Saved selected track preset to Customs/{preset_name}.json", parent=self)