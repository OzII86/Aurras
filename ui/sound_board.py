import os
import json
import numpy as np
import tkinter as tk
import customtkinter as ctk
from typing import Callable, Optional, Dict, Any, List
from tkinter import simpledialog, messagebox
from ui.track_sidebar import TimelineTrack
from ui.controllers.resizable_dock import ConsoleDockManager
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
    Fixed-footprint Audio Tab containing the Audio Card (210x56) so selection
    swaps colors in-place without triggering geometry reflow:
      - Selected: Highlighted (#1f4d36) with #00ffcc border
      - Unselected: Dimmed (#222222) with #3a3a3a border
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
        on_scroll: Optional[Callable[[Any], None]] = None,
        **kwargs
    ):
        bg = "#1f4d36" if is_selected else "#222222"
        border = "#00ffcc" if is_selected else "#3a3a3a"

        super().__init__(
            master,
            fg_color=bg,
            corner_radius=7,
            border_width=2 if is_selected else 1,
            border_color=border,
            width=210,
            height=56,
            **kwargs
        )
        self.pack_propagate(False)
        self.track_idx = track_idx
        self.on_select = on_select
        self.on_rename = on_rename

        top_row = ctk.CTkFrame(self, fg_color="transparent")
        top_row.pack(fill="x", padx=6, pady=(4, 2))

        self.name_entry = ctk.CTkEntry(
            top_row,
            height=20,
            width=115,
            font=("Arial", 10, "bold"),
            fg_color="#122b1f" if is_selected else "#181818",
            text_color="white" if is_selected else "#999999",
            border_width=1,
        )
        self.name_entry.insert(0, track_name)
        self.name_entry.pack(side="left", padx=(0, 4))
        self.name_entry.bind("<Return>", self._commit_name)
        self.name_entry.bind("<FocusOut>", self._commit_name)

        self.mute_btn = ctk.CTkButton(
            top_row,
            text="M",
            width=24,
            height=20,
            font=("Arial", 9, "bold"),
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
            font=("Consolas", 10, "bold"),
            text_color="#00ffcc" if is_selected else "#777777",
        )
        self.time_lbl.pack(side="left")

        self.save_btn = ctk.CTkButton(
            bot_row,
            text="Save",
            width=42,
            height=19,
            font=("Arial", 9, "bold"),
            fg_color="#1f538d" if is_selected else "#2e2e2e",
            hover_color="#2968b0",
            command=lambda: on_save_track(self.track_idx),
        )
        self.save_btn.pack(side="right")

        for w_bind in (self, top_row, bot_row, self.time_lbl):
            w_bind.bind("<Button-1>", lambda e: self.on_select(self.track_idx))

        if on_scroll is not None:
            for w_scroll in (self, top_row, bot_row, self.time_lbl, self.name_entry, self.mute_btn, self.save_btn):
                w_scroll.bind("<MouseWheel>", on_scroll)

    def _commit_name(self, event=None):
        new_name = self.name_entry.get().strip()
        if new_name:
            self.on_rename(self.track_idx, new_name)

    def set_selected(self, is_selected: bool, is_muted: bool = False):
        """Updates tab highlight colors in-place without triggering geometry reflow."""
        bg = "#1f4d36" if is_selected else "#222222"
        border = "#00ffcc" if is_selected else "#3a3a3a"
        self.configure(
            fg_color=bg,
            border_width=2 if is_selected else 1,
            border_color=border,
        )
        self.name_entry.configure(
            fg_color="#122b1f" if is_selected else "#181818",
            text_color="white" if is_selected else "#999999",
        )
        self.mute_btn.configure(
            fg_color="#a80000" if is_muted else ("#2f6f4e" if is_selected else "#333333")
        )
        self.time_lbl.configure(text_color="#00ffcc" if is_selected else "#777777")
        self.save_btn.configure(
            fg_color="#1f538d" if is_selected else "#2e2e2e",
        )


class SoundBoardPanel(ctk.CTkFrame):
    """
    Tabbed Broadcast Mixing Console:
      - Top: Scrollable Audio Tabs with embedded Audio Cards
      - Dock: Draggable & Edge-Resizable Hardware I/O, 2x4 DSP Grid + 3-Way Pan, and FX Modifiers
      - Right: Active Track's Channel Strip
    """

    def __init__(self, master, on_parameter_change: Optional[Callable[[Dict[str, Any]], None]] = None, **kwargs):
        super().__init__(master, fg_color="#141414", corner_radius=8, **kwargs)

        self.on_parameter_change = on_parameter_change
        self.on_channel_meta_change: Optional[Callable[[int, str, bool], None]] = None
        self.on_select_track_tab: Optional[Callable[[int], None]] = None
        self.on_master_loop_change: Optional[Callable[[bool], None]] = None
        self.on_live_param_write: Optional[Callable[[int, str, Any], None]] = None
        self._suppress_reverse_sync: bool = False
        self._slider_sync_pending: bool = False
        self._visible_strip_idx: Optional[int] = None

        self.active_track: Optional[TimelineTrack] = None
        self.tracks_ref: List[TimelineTrack] = []
        self.playback_elapsed_sec: float = 0.0

        self.track_fx_slots: Dict[int, List[Dict[str, Any]]] = {}
        self.track_modifiers: Dict[int, List[Dict[str, Any]]] = {}
        self._track_pitch_overrides: Dict[int, Dict[str, float]] = {}
        self.track_tab_cards: List[TrackTabCard] = []

        self._init_presets_directory()
        self._load_saved_custom_voice_mods()

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        self._build_header_bar()

        self.console_container = ctk.CTkFrame(self, fg_color="#1a1a1a", height=360)
        self.console_container.grid(row=1, column=0, sticky="nsew", padx=6, pady=(2, 4))

        self._build_vertical_modules()

    def _init_presets_directory(self):
        base_presets = os.path.join(os.getcwd(), "Vault", "Presets")
        for sub in ["Genres", "Voices", "Customs", "Beats"]:
            os.makedirs(os.path.join(base_presets, sub), exist_ok=True)

    def _load_saved_custom_voice_mods(self):
        """Hydrates user-created Voice Modifiers saved in Vault/Presets/Voices/."""
        voices_dir = os.path.join(os.getcwd(), "Vault", "Presets", "Voices")
        if not os.path.isdir(voices_dir):
            return
        collection_path = os.path.join(voices_dir, "voice_sound_modifiers.json")
        if os.path.isfile(collection_path):
            try:
                with open(collection_path, "r", encoding="utf-8") as f:
                    collected = json.load(f)
                if isinstance(collected, dict):
                    for m_name, m_spec in collected.items():
                        if isinstance(m_spec, dict) and "overrides" in m_spec and m_name not in VOICE_SOUND_MODIFIERS:
                            VOICE_SOUND_MODIFIERS[m_name] = m_spec
            except Exception as e:
                print(f"Custom voice collection load warning: {e}")

        for fname in sorted(os.listdir(voices_dir)):
            if not fname.endswith(".json") or fname == "voice_sound_modifiers.json":
                continue
            fpath = os.path.join(voices_dir, fname)
            try:
                with open(fpath, "r", encoding="utf-8") as f:
                    data = json.load(f)
                mod_name = str(data.get("name", "")).strip()
                overrides = data.get("overrides")
                if mod_name and isinstance(overrides, dict) and mod_name not in VOICE_SOUND_MODIFIERS:
                    VOICE_SOUND_MODIFIERS[mod_name] = {
                        "tier": "custom",
                        "docstring": data.get("docstring", f"Custom saved voice modifier ({mod_name})."),
                        "overrides": overrides,
                    }
            except Exception as e:
                print(f"Custom voice mod load warning ({fname}): {e}")

    def _build_header_bar(self):
        header_frame = ctk.CTkFrame(self, fg_color="#1f1f1f", height=78)
        header_frame.grid(row=0, column=0, sticky="ew", padx=6, pady=(6, 2))

        tabs_outer = ctk.CTkFrame(header_frame, fg_color="transparent")
        tabs_outer.pack(side="left", fill="both", expand=True, padx=6, pady=(4, 2))

        self.tabs_canvas = tk.Canvas(
            tabs_outer,
            bg="#1f1f1f",
            height=62,
            highlightthickness=0,
            bd=0,
        )
        self.tabs_canvas.pack(side="top", fill="x", expand=True)

        self.tabs_h_scroll = ctk.CTkScrollbar(
            tabs_outer,
            orientation="horizontal",
            height=10,
            command=self.tabs_canvas.xview,
        )
        self.tabs_h_scroll.pack(side="bottom", fill="x", pady=(2, 0))
        self.tabs_canvas.configure(xscrollcommand=self.tabs_h_scroll.set)

        self.tabs_bar = ctk.CTkFrame(self.tabs_canvas, fg_color="transparent")
        self._tabs_window_id = self.tabs_canvas.create_window((0, 0), window=self.tabs_bar, anchor="nw")

        self.tabs_bar.bind("<Configure>", self._on_tabs_bar_configure)
        self.tabs_canvas.bind("<MouseWheel>", self._on_tabs_mouse_wheel)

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

    def _on_tabs_bar_configure(self, event=None):
        self.tabs_canvas.configure(scrollregion=self.tabs_canvas.bbox("all"))

    def _on_tabs_mouse_wheel(self, event):
        delta = -1 if event.delta > 0 else 1
        self.tabs_canvas.xview_scroll(delta * 2, "units")

    def _scroll_tab_into_view(self, track_idx: int):
        if not (0 <= track_idx < len(self.track_tab_cards)):
            return
        card = self.track_tab_cards[track_idx]
        total_w = max(1, self.tabs_bar.winfo_reqwidth())
        view_w = max(1, self.tabs_canvas.winfo_width())
        if total_w <= view_w:
            self.tabs_canvas.xview_moveto(0.0)
            return
        card_x = card.winfo_x()
        card_w = card.winfo_width()
        cur_left = self.tabs_canvas.canvasx(0)
        cur_right = cur_left + view_w
        if card_x < cur_left:
            self.tabs_canvas.xview_moveto(max(0.0, card_x / float(total_w)))
        elif (card_x + card_w) > cur_right:
            self.tabs_canvas.xview_moveto(min(1.0, (card_x + card_w - view_w) / float(total_w)))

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
                on_scroll=self._on_tabs_mouse_wheel,
            )
            card.pack(side="left", padx=4, pady=2)
            self.track_tab_cards.append(card)

    def update_tab_timecodes(self, elapsed_sec: float):
        self.playback_elapsed_sec = elapsed_sec
        for idx, card in enumerate(self.track_tab_cards):
            total_sec = self._get_track_total_duration(idx)
            cur_sec = min(elapsed_sec, total_sec) if total_sec > 0 else 0.0
            new_txt = f"{_fmt_mmss(cur_sec)}/{_fmt_mmss(total_sec)}"
            if card.time_lbl.cget("text") != new_txt:
                card.time_lbl.configure(text=new_txt)

    def _on_tab_clicked(self, track_idx: int):
        if self.on_select_track_tab:
            self.on_select_track_tab(track_idx)

    def _on_tab_renamed(self, track_idx: int, new_name: str):
        if 0 <= track_idx < len(self.channels):
            cur_name = self.channels[track_idx].name_entry.get().strip()
            if cur_name != new_name:
                self.channels[track_idx].name_entry.delete(0, "end")
                self.channels[track_idx].name_entry.insert(0, new_name)
                self._on_slider_changed(None)

    def _on_tab_mute_toggled(self, track_idx: int):
        if 0 <= track_idx < len(self.channels):
            self.channels[track_idx]._toggle_mute()
            is_muted = bool(self.channels[track_idx].is_muted)
            if track_idx < len(self.track_tab_cards):
                self.track_tab_cards[track_idx].mute_btn.configure(
                    fg_color="#a80000" if is_muted else "#2f6f4e"
                )

    def _on_tab_save_clicked(self, track_idx: int):
        if self.on_select_track_tab:
            self.on_select_track_tab(track_idx)
        self._save_current_preset()

    def _show_active_channel_strip(self):
        active_id = self.active_track.track_id if self.active_track else 0
        if self._visible_strip_idx == active_id:
            return
        self._visible_strip_idx = active_id
        for idx, ch in enumerate(self.channels):
            if idx == active_id:
                if not ch.winfo_ismapped():
                    ch.pack(side="left", fill="y", padx=6, pady=4)
            else:
                if ch.winfo_ismapped():
                    ch.pack_forget()

    def set_active_track(self, track: Optional[TimelineTrack]):
        target_id = track.track_id if track else 0
        if self.active_track is track and self._visible_strip_idx == target_id:
            return
        self.active_track = track
        if track:
            mods = self.track_fx_slots.setdefault(track.track_id, build_default_track_fx_modules())
            modifiers = self.track_modifiers.setdefault(track.track_id, [])
            if hasattr(self, "fx_rack"):
                self.fx_rack.set_track_state(mods, modifiers)
                if hasattr(self.fx_rack, "set_pan_from_value") and 0 <= track.track_id < len(self.channels):
                    self.fx_rack.set_pan_from_value(float(self.channels[track.track_id].pan.get()))
        else:
            if hasattr(self, "fx_rack"):
                self.fx_rack.set_track_state([], [])

        active_id = track.track_id if track else 0
        if len(self.track_tab_cards) != len(self.channels):
            self._rebuild_track_tabs()
        else:
            for idx, card in enumerate(self.track_tab_cards):
                is_muted = bool(self.channels[idx].is_muted) if idx < len(self.channels) else False
                card.set_selected(idx == active_id, is_muted=is_muted)
        self._show_active_channel_strip()
        self.after_idle(lambda idx=active_id: self._scroll_tab_into_view(idx))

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
        active_id = self.active_track.track_id if self.active_track else 0
        t_name = strip.name_entry.get().strip() or f"Audio {ch_id}"
        total_sec = self._get_track_total_duration(idx)
        card = TrackTabCard(
            self.tabs_bar,
            track_idx=idx,
            track_name=t_name,
            is_muted=bool(strip.is_muted),
            elapsed_sec=0.0,
            total_sec=total_sec,
            is_selected=(idx == active_id),
            on_select=self._on_tab_clicked,
            on_rename=self._on_tab_renamed,
            on_toggle_mute=self._on_tab_mute_toggled,
            on_save_track=self._on_tab_save_clicked,
            on_scroll=self._on_tabs_mouse_wheel,
        )
        card.pack(side="left", padx=4, pady=2)
        self.track_tab_cards.append(card)
        self._show_active_channel_strip()
        self._on_slider_changed(None)
        self.after_idle(lambda new_i=idx: self._scroll_tab_into_view(new_i))

    def clear_channels(self):
        for ch in self.channels:
            ch.destroy()
        self.channels.clear()
        self._visible_strip_idx = None
        self._rebuild_track_tabs()

    def _build_vertical_modules(self):
        self.dock_manager = ConsoleDockManager(self.console_container, default_height=356)
        self.dock_manager.pack(side="left", fill="y", padx=(4, 4), pady=2)

        # 1. Hardware I/O Section (Draggable & Edge-Resizable)
        sec_hw = self.dock_manager.create_section("Hardware I/O", default_width=228, default_height=356, min_width=195)
        self.hardware_io = HardwareIOBlock(
            sec_hw.body_container,
            self._on_slider_changed,
            on_add_fx_callback=self._open_add_fx_popup,
            on_master_loop_toggle=lambda state: self.on_master_loop_change(state) if self.on_master_loop_change else None,
        )
        sec_hw.mount(self.hardware_io)

        # 2. 2x4 Default DSP Grid Section & 3. Scrollable FX Modifiers Section
        sec_eq = self.dock_manager.create_section("2x4 DSP Grid", default_width=372, default_height=356, min_width=300)
        sec_mod = self.dock_manager.create_section("FX Modifiers", default_width=205, default_height=356, min_width=165)

        self.fx_rack = FXInsertRack(
            sec_eq.body_container,
            on_fx_updated=self._on_fx_rack_module_changed,
            on_modifier_updated=self._on_fx_modifier_changed,
            mod_master=sec_mod.body_container,
        )
        sec_eq.mount(self.fx_rack)
        sec_mod.mount(self.fx_rack.mod_wrapper)

        # 4. Active Track Master Channel Strip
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
        menu.add_separator()
        menu.add_command(
            label="🎛 + Create Custom Voice Mod...",
            command=self._open_custom_voice_mod_dialog,
        )
        try:
            bx = self.hardware_io.add_fx_btn.winfo_rootx()
            by = self.hardware_io.add_fx_btn.winfo_rooty() + self.hardware_io.add_fx_btn.winfo_height()
            menu.tk_popup(bx, by)
        finally:
            menu.grab_release()

    def _open_custom_voice_mod_dialog(self):
        """Interactive builder to craft, audition live, and save custom Voice/Sound Modifiers."""
        win = ctk.CTkToplevel(self)
        win.title("Create Custom Voice / Sound Modifier")
        win.geometry("420x475")
        win.resizable(False, False)
        win.transient(self.winfo_toplevel())
        win.grab_set()

        ctk.CTkLabel(
            win,
            text="🎛 Custom Voice & Sound Mod Builder",
            font=("Arial", 15, "bold"),
            text_color="#00ffcc",
        ).pack(pady=(12, 4))

        name_entry = ctk.CTkEntry(
            win,
            placeholder_text="Modifier Name (e.g. Hellfire Lord -9 st)",
            width=360,
            height=30,
        )
        name_entry.pack(pady=(4, 10))

        sliders_cfg: List[tuple[str, str, int, int, int, float, str]] = [
            ("Pitch Shift (st)",     "fx_pitch",   -12,   12, 0, 1.0,  "{:+.1f} st"),
            ("Sub-Octave Rumble",    "fx_sub",       0,  100, 0, 0.01, "{:.2f}"),
            ("Formant Throat (Hz)",  "fx_formant",   0, 3600, 0, 1.0,  "{:.0f} Hz"),
            ("Growl / Tube Drive",   "fx_growl",     0,  100, 0, 0.01, "{:.2f}"),
            ("Bass Boost (dB)",      "eq_bass",    -24,   24, 0, 1.0,  "{:+.1f} dB"),
            ("Mid Scoop/Boost (dB)", "eq_mid",     -24,   24, 0, 1.0,  "{:+.1f} dB"),
            ("High Air/Cut (dB)",    "eq_high",    -24,   24, 0, 1.0,  "{:+.1f} dB"),
        ]
        controls: Dict[str, tuple[ctk.CTkSlider, float]] = {}

        def _preview_live(_=None):
            if not self.active_track:
                return
            t_idx = self.active_track.track_id
            vals = {k: float(s.get()) * mult for k, (s, mult) in controls.items()}
            dsp_meta = {
                "fx_pitch": vals["fx_pitch"],
                "fx_sub": vals["fx_sub"],
                "fx_formant": vals["fx_formant"],
                "fx_growl": vals["fx_growl"],
            }
            eq_vals = {
                "eq_bass": vals["eq_bass"],
                "eq_mid": vals["eq_mid"],
                "eq_high": vals["eq_high"],
            }
            self._track_pitch_overrides[t_idx] = dsp_meta
            if self.on_live_param_write:
                for k, v in vals.items():
                    self.on_live_param_write(t_idx, k, v)
            grid_vals = dict(eq_vals)
            grid_vals["fx_pitch"] = vals["fx_pitch"]
            self.fx_rack.update_slot_values_in_place(grid_vals)

        for label_txt, key, vmin, vmax, vdef, mult, fmt in sliders_cfg:
            row = ctk.CTkFrame(win, fg_color="transparent")
            row.pack(fill="x", padx=24, pady=3)
            val_lbl = ctk.CTkLabel(
                row,
                text=fmt.format(vdef * mult),
                width=75,
                anchor="e",
                font=("Consolas", 11, "bold"),
                text_color="#00ffcc",
            )
            val_lbl.pack(side="right")
            ctk.CTkLabel(row, text=label_txt, anchor="w", font=("Arial", 11)).pack(side="left")

            sl = ctk.CTkSlider(
                win,
                from_=vmin,
                to=vmax,
                height=14,
                command=lambda v, l=val_lbl, f=fmt, m=mult: (l.configure(text=f.format(float(v) * m)), _preview_live()),
            )
            sl.set(vdef)
            sl.pack(fill="x", padx=24, pady=(0, 4))
            controls[key] = (sl, mult)

        def _save_and_apply():
            overrides = {k: round(float(s.get()) * mult, 2) for k, (s, mult) in controls.items()}
            mod_title = name_entry.get().strip() or f"Custom Mod ({overrides['fx_pitch']:+.0f} st)"
            doc = (
                f"Custom voice mod: Pitch {overrides['fx_pitch']:+.1f} st, "
                f"Sub {overrides['fx_sub']:.2f}, Formant {overrides['fx_formant']:.0f}Hz."
            )
            VOICE_SOUND_MODIFIERS[mod_title] = {
                "tier": "custom",
                "docstring": doc,
                "overrides": overrides,
            }
            voices_dir = os.path.join(os.getcwd(), "Vault", "Presets", "Voices")
            os.makedirs(voices_dir, exist_ok=True)
            collection_path = os.path.join(voices_dir, "voice_sound_modifiers.json")
            with open(collection_path, "w", encoding="utf-8") as f:
                json.dump(VOICE_SOUND_MODIFIERS, f, indent=4)
            os.makedirs(voices_dir, exist_ok=True)
            safe_fn = "".join(c if c.isalnum() or c in ("_", "-") else "_" for c in mod_title)
            with open(os.path.join(voices_dir, f"{safe_fn}.json"), "w", encoding="utf-8") as f:
                json.dump({"name": mod_title, "docstring": doc, "overrides": overrides}, f, indent=4)

            if self.active_track:
                self.fx_rack.add_modifier(mod_title)
            win.destroy()

        ctk.CTkButton(
            win,
            text="✔ Save & Apply to Active Track",
            height=32,
            fg_color="#006655",
            hover_color="#008870",
            font=("Arial", 12, "bold"),
            command=_save_and_apply,
        ).pack(fill="x", padx=24, pady=(12, 10))

    def _on_fx_rack_module_changed(self, fx_name: str, val: float, is_hpf: bool, is_muted: bool):
        if not self.active_track:
            return
        t_idx = self.active_track.track_id

        if fx_name == "__PAN__":
            if self.on_live_param_write:
                self.on_live_param_write(t_idx, "pan", float(val))
            if 0 <= t_idx < len(self.channels):
                self.channels[t_idx].set_values({"pan": float(val)})
            return

        spec = AVAILABLE_FX_MODULES.get(fx_name)
        if not spec:
            return
        effective_val = float(spec["default"]) if is_muted else float(val)

        if spec["param"] == "fx_pitch":
            meta = self._track_pitch_overrides.setdefault(
                t_idx, {"fx_pitch": 0.0, "fx_growl": 0.0, "fx_sub": 0.0, "fx_formant": 0.0}
            )
            meta["fx_pitch"] = effective_val

        # 1. Instant O(1) push to AudioEngine's live parameter bus (no UI scrape, no lock)
        if self.on_live_param_write:
            self.on_live_param_write(t_idx, spec["param"], effective_val)
            self.on_live_param_write(t_idx, "hpf", bool(is_hpf))

        # 2. Mirror on the active ChannelStrip without re-triggering callbacks
        if 0 <= t_idx < len(self.channels):
            self.channels[t_idx].set_values({spec["param"]: effective_val, "hpf": is_hpf})

    def _on_fx_modifier_changed(self, mod_name: str, enabled: bool, scrubber_pct: float):
        if not self.active_track:
            return
        t_idx = self.active_track.track_id
        if not (0 <= t_idx < len(self.channels)):
            return

        # Aggregate all enabled modifiers on this track so multiple mods stack cleanly
        updates: Dict[str, Any] = {
            "eq_bass": 0.0,
            "eq_low": 0.0,
            "eq_mid": 0.0,
            "eq_high": 0.0,
            "gain": 0.0,
            "pan": 0.0,
            "fx_echo": 0.0,
            "fx_speed": 1.0,
        }
        dsp_meta = {"fx_pitch": 0.0, "fx_growl": 0.0, "fx_sub": 0.0, "fx_formant": 0.0}

        for mod_entry in self.track_modifiers.get(t_idx, []):
            m_name = mod_entry["name"]
            if m_name == mod_name:
                m_enabled = enabled
                m_pct = scrubber_pct
            else:
                m_enabled = bool(mod_entry.get("enabled", True))
                m_pct = float(mod_entry.get("scrubber", 100.0))

            if not m_enabled or m_pct <= 0.0:
                continue
            spec = VOICE_SOUND_MODIFIERS.get(m_name)
            if not spec:
                continue

            scale = m_pct / 100.0
            for param_key, target_val in spec.get("overrides", {}).items():
                base = 1.0 if param_key == "fx_speed" else 0.0
                delta = (target_val - base) * scale
                if param_key in dsp_meta:
                    hi = 12.0 if param_key == "fx_pitch" else (6000.0 if param_key == "fx_formant" else 1.0)
                    lo = -12.0 if param_key == "fx_pitch" else 0.0
                    dsp_meta[param_key] = float(np.clip(dsp_meta[param_key] + delta, lo, hi))
                elif param_key in updates:
                    updates[param_key] += delta

        self._track_pitch_overrides[t_idx] = dsp_meta
        self.channels[t_idx].set_values(updates)

        grid_updates = dict(updates)
        grid_updates["fx_pitch"] = dsp_meta["fx_pitch"]

        if self.on_live_param_write:
            for k, v in dsp_meta.items():
                self.on_live_param_write(t_idx, k, v)
            for k, v in updates.items():
                self.on_live_param_write(t_idx, k, v)

        # In-place slider update (zero widget destruction during scrubbing)
        self.fx_rack.update_slot_values_in_place(grid_updates)
        self._on_slider_changed(None)

    def get_current_parameters(self) -> dict:
        params = {}
        if hasattr(self, 'hardware_io'):
            params.update(self.hardware_io.get_values())
        if hasattr(self, 'channels'):
            ch_list = []
            for idx, ch in enumerate(self.channels):
                vals = ch.get_values()
                vals.update(
                    self._track_pitch_overrides.get(
                        idx, {"fx_pitch": 0.0, "fx_growl": 0.0, "fx_sub": 0.0, "fx_formant": 0.0}
                    )
                )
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
        if self._slider_sync_pending:
            return
        self._slider_sync_pending = True
        self.after(30, self._flush_slider_parameters)

    def _flush_slider_parameters(self):
        self._slider_sync_pending = False
        params = self.get_current_parameters()
        if self.on_parameter_change:
            self.on_parameter_change(params)
        if not self._suppress_reverse_sync and self.on_channel_meta_change:
            for idx, ch_data in enumerate(params.get("channels", [])):
                self.on_channel_meta_change(idx, ch_data.get("name", ""), bool(ch_data.get("mute", False)))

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
                    if hasattr(self.fx_rack, "set_pan_from_value") and 0 <= target_idx < len(self.channels):
                        self.fx_rack.set_pan_from_value(float(self.channels[target_idx].pan.get()))

            self._rebuild_track_tabs()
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