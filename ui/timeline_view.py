import os
import time
import copy
import wave
import threading
import numpy as np
import tkinter as tk
import customtkinter as ctk
from typing import List, Dict, Optional
from core.audio_engine import AudioEngine
from core.input_bindings import InputBindingsEngine
from datetime import datetime
from ui.track_sidebar import TrackSidebar, TimelineTrack, sec_to_timecode, timecode_to_sec
from ui.sound_board import SoundBoardPanel


class TimelineViewFrame(ctk.CTkFrame):
    """
    Multi-Track DAW Sequencer interface featuring a high-contrast time ruler,
    1:1 time-locked clip positioning (start_sec), RAM waveform peak caching,
    configurable mouse gestures (InputBindingsEngine), region selection, and undo support.
    """

    def __init__(self, master, audio_engine: Optional[AudioEngine] = None, open_project_callback=None, **kwargs):
        bindings_engine = kwargs.pop("bindings_engine", None)
        super().__init__(master, **kwargs)

        self.bindings_engine: InputBindingsEngine = bindings_engine if bindings_engine else InputBindingsEngine()

        # Single source of truth for timeline geometry & time scaling
        self.RULER_HEIGHT = 34
        self.TIMELINE_ORIGIN_X = 20.0
        self.BASE_PIXELS_PER_SEC = 20.0
        self.TRACK_ROW_HEIGHT = 80

        self.audio_engine = audio_engine if audio_engine else AudioEngine()
        self.open_project_callback = open_project_callback

        # Timeline State Variables
        self.tracks: List[TimelineTrack] = []
        self.is_recording = False
        self.is_playing_timeline: bool = False
        self._latest_playback_sec: float = 0.0
        self._playback_finished_flag: bool = False
        self.recording_start_time: Optional[float] = None
        self.zoom_scale = 1.0  # Timeline Zoom Scaling Factor

        # Undo History Stack
        self.undo_stack: List[List[TimelineTrack]] = []

        # Drag-and-Drop & Secondary Gesture State tracking variables
        self._dragging_clip_id: Optional[str] = None
        self._dragging_clip: Optional[Dict] = None
        self._drag_start_x: int = 0
        self._left_drag_moved: bool = False

        # Region Selection, Right-Click Popup & Clipboard State variables
        self._selection_start_x: Optional[int] = None
        self._selection_end_x: Optional[int] = None
        self._selected_region_track_idx: Optional[int] = None
        self._right_drag_moved: bool = False
        self._right_press_x: int = 0
        self._clipboard_clip: Optional[Dict] = None
        self._context_track_idx: int = -1
        self._context_clip: Optional[Dict] = None
        self._context_click_sec: float = 0.0

        # Track Selection State
        self.selected_track_idx: Optional[int] = 0

        # Downsampled Waveform Peak Cache (path -> normalized peak envelope array)
        self._waveform_cache: Dict[str, np.ndarray] = {}

        # Dynamic canvas event tracking
        self._bound_canvas_sequences: List[str] = []
        self._resize_redraw_after_id: Optional[str] = None

        # Canvas Size Tracking for Debounced Redraws
        self._last_canvas_w: int = 0
        self._last_canvas_h: int = 0

        # Configure primary layout grid
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        self._build_transport_bar()
        self._build_workspace_layout()

        self._start_meter_polling()

        # Project Metadata Attributes
        self.project_name: Optional[str] = None
        self.project_vault_dir: Optional[str] = None

        # Create default initial track
        self.controller_add_track("Audio 1")

    def _pixels_per_sec(self) -> float:
        return self.BASE_PIXELS_PER_SEC * self.zoom_scale

    def _sec_to_x(self, sec: float) -> float:
        return self.TIMELINE_ORIGIN_X + (max(0.0, sec) * self._pixels_per_sec())

    def _x_to_sec(self, x: float) -> float:
        return max(0.0, (x - self.TIMELINE_ORIGIN_X) / self._pixels_per_sec())

    def _sync_clip_engine_coords(self, clip: Dict):
        """Keeps start_sec authoritative while updating canvas and AudioEngine coordinates."""
        if "start_sec" not in clip:
            clip["start_sec"] = self._x_to_sec(float(clip.get("start_x", self.TIMELINE_ORIGIN_X)))
        start_sec = max(0.0, float(clip["start_sec"]))
        duration = max(0.05, float(clip.get("duration", 3.0)))
        clip["start_sec"] = start_sec
        # AudioEngine expects 50.0px origin at (10.0 * zoom_scale) pixels/sec
        clip["start_x"] = 50.0 + (start_sec * 10.0 * self.zoom_scale)
        clip["end_x"] = clip["start_x"] + (duration * 10.0 * self.zoom_scale)

    def get_recent_mic_peak(self):
        if hasattr(self.audio_engine, "get_recent_mic_peak"):
            return self.audio_engine.get_recent_mic_peak()
        return []

    def _build_transport_bar(self):
        self.transport_frame = ctk.CTkFrame(self, height=50, fg_color="#181818", corner_radius=6)
        self.transport_frame.grid(row=0, column=0, sticky="ew", padx=10, pady=(10, 5))

        btn_config = {"width": 35, "height": 30, "fg_color": "#333333", "hover_color": "#444444"}

        ctk.CTkButton(self.transport_frame, text="▶", **btn_config, command=self.controller_play).pack(side="left", padx=3)
        ctk.CTkButton(self.transport_frame, text="⏹", **btn_config, command=self.controller_stop).pack(side="left", padx=3)

        rec_config = btn_config.copy()
        rec_config.update({"fg_color": "darkred", "hover_color": "red"})
        self.record_btn = ctk.CTkButton(self.transport_frame, text="⏺", **rec_config, command=self.controller_toggle_record)
        self.record_btn.pack(side="left", padx=3)

        def on_mute_rec_toggle():
            mute_val = self.mute_rec_switch.get() == 1
            if hasattr(self.audio_engine, "set_mute_output"):
                self.audio_engine.set_mute_output(mute_val)

        self.mute_rec_switch = ctk.CTkSwitch(
            self.transport_frame, text="Mute on Rec", font=("Arial", 10),
            text_color="gray", progress_color="darkred",
            command=on_mute_rec_toggle
        )
        self.mute_rec_switch.select()
        self.mute_rec_switch.pack(side="left", padx=10)

        ctk.CTkButton(
            self.transport_frame, text="↶ Undo", fg_color="#444444", hover_color="#555555",
            command=self.controller_undo, width=65, height=30
        ).pack(side="left", padx=10)

        ctk.CTkButton(
            self.transport_frame, text="📋 Copy Region", fg_color="#b85c00", hover_color="#d97736",
            command=self.controller_copy_selection_to_next_track, height=30
        ).pack(side="left", padx=5)

        ctk.CTkButton(
            self.transport_frame, text="✂ Delete Region", fg_color="#8b0000", hover_color="#a80000",
            command=self.controller_delete_selected_region, height=30
        ).pack(side="left", padx=5)

        self.timecode_label = ctk.CTkLabel(
            self.transport_frame, text="0:00.00", font=("Consolas", 13, "bold"), text_color="cyan"
        )
        self.timecode_label.pack(side="left", padx=10)

        self.add_track_btn = ctk.CTkButton(
            self.transport_frame, text="+ Add Track", fg_color="#1f538d",
            command=lambda: self.controller_add_track(f"Audio {len(self.tracks) + 1}")
        )
        self.add_track_btn.pack(side="right", padx=10)

    def _on_canvas_mouse_motion(self, event):
        self.timeline_canvas.delete("playhead")
        canvas_x = self.timeline_canvas.canvasx(event.x)
        mouse_x = max(self.TIMELINE_ORIGIN_X, canvas_x)
        canvas_h = max(
            self.timeline_canvas.winfo_height() or 500,
            self.RULER_HEIGHT + (len(self.tracks) * self.TRACK_ROW_HEIGHT)
        )

        self.timeline_canvas.create_line(
            mouse_x, 0, mouse_x, canvas_h, fill="white", width=1.5, tags="playhead"
        )
        self.timeline_canvas.create_polygon(
            mouse_x - 6, 0, mouse_x + 6, 0, mouse_x + 6, 10, mouse_x, 16, mouse_x - 6, 10,
            fill="white", outline="#cccccc", tags="playhead"
        )

    def _on_mouse_wheel(self, event):
        if event.delta > 0:
            self.zoom_scale = min(6.0, self.zoom_scale * 1.2)
        else:
            self.zoom_scale = max(0.25, self.zoom_scale / 1.2)

        self._redraw_all_clips()

    def _on_timeline_canvas_configure(self, event):
        """Only redraws when width/height actually changes — ignores pure window moves."""
        new_w = int(getattr(event, "width", 0))
        new_h = int(getattr(event, "height", 0))
        if new_w == self._last_canvas_w and new_h == self._last_canvas_h:
            return
        self._last_canvas_w = new_w
        self._last_canvas_h = new_h

        if self._resize_redraw_after_id is not None:
            try:
                self.after_cancel(self._resize_redraw_after_id)
            except Exception:
                pass
        self._resize_redraw_after_id = self.after(150, self._execute_debounced_redraw)

    def _execute_debounced_redraw(self):
        self._resize_redraw_after_id = None
        if self.winfo_exists():
            self._redraw_all_clips()

    def _build_workspace_layout(self):
        self.workspace_frame = ctk.CTkFrame(self, fg_color="transparent")
        self.workspace_frame.grid(row=1, column=0, sticky="nsew", padx=10, pady=(0, 10))

        self.workspace_frame.grid_columnconfigure(0, minsize=210, weight=0)
        self.workspace_frame.grid_columnconfigure(1, weight=1)
        self.workspace_frame.grid_columnconfigure(2, minsize=85, weight=0)

        self.workspace_frame.grid_rowconfigure(0, weight=1)
        self.workspace_frame.grid_rowconfigure(1, weight=0)

        # --- LEFT COLUMN: VAULT EXPLORER ONLY (Track Cards live in Console Audio Tabs) ---
        from ui.vault_explorer import VaultExplorerSidebar
        self.vault_explorer = VaultExplorerSidebar(
            self.workspace_frame,
            on_project_open_callback=lambda path: self.open_project_callback(path) if self.open_project_callback else None,
            on_audio_load_callback=lambda path: self.controller_load_audio_file(path)
        )
        self.vault_explorer.grid(row=0, column=0, sticky="nsew", padx=(0, 5))

        # Hidden lightweight TrackSidebar state helper so existing callers stay compatible
        self._hidden_sidebar_host = ctk.CTkFrame(self.workspace_frame)
        self.track_sidebar = TrackSidebar(
            self._hidden_sidebar_host,
            tracks=self.tracks,
            on_select_track=self._on_track_selected_from_sidebar,
            on_redraw=self._on_sidebar_track_updated
        )

        # --- CENTER TIMELINE PANE (With Scrollbars) ---
        self.center_pane_frame = ctk.CTkFrame(self.workspace_frame, fg_color="#1a1a1a")
        self.center_pane_frame.grid(row=0, column=1, sticky="nsew", padx=5)

        self.center_pane_frame.grid_rowconfigure(0, weight=1)
        self.center_pane_frame.grid_columnconfigure(0, weight=1)

        self.timeline_canvas = ctk.CTkCanvas(self.center_pane_frame, bg="#1a1a1a", highlightthickness=0)

        # Build Scrollbars
        self.v_scroll = ctk.CTkScrollbar(self.center_pane_frame, orientation="vertical", command=self.timeline_canvas.yview)
        self.h_scroll = ctk.CTkScrollbar(self.center_pane_frame, orientation="horizontal", command=self.timeline_canvas.xview)

        self.timeline_canvas.configure(yscrollcommand=self.v_scroll.set, xscrollcommand=self.h_scroll.set)

        # Grid placement
        self.timeline_canvas.grid(row=0, column=0, sticky="nsew")
        self.v_scroll.grid(row=0, column=1, sticky="ns")
        self.h_scroll.grid(row=1, column=0, sticky="ew")

        self.timeline_canvas.bind("<Motion>", self._on_canvas_mouse_motion)
        self.timeline_canvas.bind("<Configure>", self._on_timeline_canvas_configure)
        self._draw_timeline_grid()

        # --- DYNAMIC MOUSE & GLOBAL SHORTCUT BINDINGS ---
        self.rebind_controls()
        self.after(250, self._bind_global_shortcuts)

        # --- BOTTOM SOUND BOARD / EFFECTS RACK ---
        self.sound_board = SoundBoardPanel(
            self.workspace_frame,
            on_parameter_change=lambda params: self.audio_engine.update_live_stream_parameters(params)
        )
        self.sound_board.on_live_param_write = self.audio_engine.set_track_param
        self.sound_board.grid(row=1, column=0, columnspan=3, sticky="ew", pady=(8, 0))
        self.sound_board.tracks_ref = self.tracks
        self.sound_board.on_channel_meta_change = self._on_channel_meta_changed_from_console
        self.sound_board.on_select_track_tab = self.track_sidebar.select_track
        self.sound_board.on_master_loop_change = self._on_master_loop_toggled
        self.master_loop_active: bool = False

    def rebind_controls(self):
        """Dynamically binds timeline mouse gestures from InputBindingsEngine."""
        for seq in getattr(self, "_bound_canvas_sequences", []):
            try:
                self.timeline_canvas.unbind(seq)
            except Exception:
                pass
        self._bound_canvas_sequences = []

        def _bind_seq(seq: str, func):
            if seq:
                self.timeline_canvas.bind(seq, func)
                self._bound_canvas_sequences.append(seq)

        # 1. Left-Click = Select Track | Left-Hold+Drag = Move Clip on Grid
        drag_spec = self.bindings_engine.get_mouse_spec("timeline_mouse", "select_or_drag_clip")
        _bind_seq(drag_spec.get("event") or "<Button-1>", self._on_canvas_click)
        _bind_seq(drag_spec.get("motion") or "<B1-Motion>", self._on_canvas_drag)
        _bind_seq(drag_spec.get("release") or "<ButtonRelease-1>", self._on_canvas_release)

        # 2. Right-Click = Option Popup | Right-Hold+Drag = Highlight Region
        sel_spec = self.bindings_engine.get_mouse_spec("timeline_mouse", "select_region")
        r_ev = sel_spec.get("event") or "<Button-3>"
        r_mot = sel_spec.get("motion") or "<B3-Motion>"
        r_rel = sel_spec.get("release") or "<ButtonRelease-3>"
        if r_ev == "<Control-Button-1>":
            r_ev, r_mot, r_rel = "<Button-3>", "<B3-Motion>", "<ButtonRelease-3>"

        _bind_seq(r_ev, self._on_right_press)
        _bind_seq(r_mot, self._on_right_drag)
        _bind_seq(r_rel, self._on_right_release)

        # 3. Horizontal Timeline Zoom
        zoom_spec = self.bindings_engine.get_mouse_spec("timeline_mouse", "zoom_timeline")
        _bind_seq(zoom_spec.get("event") or "<MouseWheel>", self._on_mouse_wheel)

    def _on_right_press(self, event):
        self.timeline_canvas.focus_set()
        canvas_x = int(self.timeline_canvas.canvasx(event.x))
        canvas_y = int(self.timeline_canvas.canvasy(event.y))
        self._right_drag_moved = False
        self._right_press_x = canvas_x
        self._context_click_sec = self._x_to_sec(canvas_x)

        track_idx = max(0, int((canvas_y - self.RULER_HEIGHT) // self.TRACK_ROW_HEIGHT))
        self._context_track_idx = track_idx
        self._context_clip = None

        if 0 <= track_idx < len(self.tracks):
            if self.selected_track_idx != track_idx:
                self.track_sidebar.select_track(track_idx)
            for clip in self.tracks[track_idx].clips:
                s_sec = float(clip.get("start_sec", 0.0))
                x1 = self._sec_to_x(s_sec)
                x2 = self._sec_to_x(s_sec + float(clip.get("duration", 3.0)))
                if x1 <= canvas_x <= x2:
                    self._context_clip = clip
                    break

    def _on_right_drag(self, event):
        canvas_x = max(int(self.TIMELINE_ORIGIN_X), int(self.timeline_canvas.canvasx(event.x)))
        if not self._right_drag_moved:
            if abs(canvas_x - self._right_press_x) < 5:
                return
            self._right_drag_moved = True
            self._selection_start_x = self._right_press_x
            self._selected_region_track_idx = max(0, self._context_track_idx)

        self._selection_end_x = canvas_x
        track_idx = self._selected_region_track_idx or 0
        y_top = self.RULER_HEIGHT + (track_idx * self.TRACK_ROW_HEIGHT) + 5
        y_bottom = y_top + (self.TRACK_ROW_HEIGHT - 10)

        x1 = min(self._selection_start_x or canvas_x, self._selection_end_x)
        x2 = max(self._selection_start_x or canvas_x, self._selection_end_x)

        self.timeline_canvas.delete("selection_box")
        self.timeline_canvas.create_rectangle(
            x1, y_top, x2, y_bottom,
            fill="#1f538d", stipple="gray50", outline="#00ffff", width=1.5,
            tags="selection_box"
        )

    def _on_right_release(self, event):
        if self._right_drag_moved:
            self._selection_end_x = max(int(self.TIMELINE_ORIGIN_X), int(self.timeline_canvas.canvasx(event.x)))
            self._right_drag_moved = False
            return

        self._show_timeline_context_menu(event)

    def _show_timeline_context_menu(self, event):
        menu = tk.Menu(self, tearoff=0, bg="#1e2430", fg="white", activebackground="#1f538d", activeforeground="white")

        has_region = (
            self._selection_start_x is not None
            and self._selection_end_x is not None
            and abs(self._selection_end_x - self._selection_start_x) >= 6
        )
        has_track = 0 <= self._context_track_idx < len(self.tracks)

        menu.add_command(
            label="🗑 Delete Track",
            state="normal" if has_track else "disabled",
            command=lambda idx=self._context_track_idx: self.controller_delete_track(idx),
        )
        menu.add_command(
            label="✂ Delete Highlighted Region",
            state="normal" if has_region else "disabled",
            command=self.controller_delete_selected_region,
        )
        menu.add_separator()
        menu.add_command(
            label="📄 Copy",
            state="normal" if self._context_clip is not None else "disabled",
            command=self.controller_copy_context_clip,
        )
        menu.add_command(
            label="📋 Copy Highlighted Region",
            state="normal" if has_region else "disabled",
            command=self.controller_copy_selection_to_next_track,
        )
        menu.add_command(
            label="📌 Paste",
            state="normal" if (self._clipboard_clip is not None and has_track) else "disabled",
            command=self.controller_paste_clipboard_clip,
        )

        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()

    def controller_delete_track(self, track_idx: int):
        if not (0 <= track_idx < len(self.tracks)):
            return
        self._push_undo_state()
        removed_track = self.tracks.pop(track_idx)

        # Close the gap: shift all higher tracks down by 1 (e.g. [8, 9, 10] -> [7, 8, 9])
        for idx, tr in enumerate(self.tracks):
            old_default = f"Audio {tr.track_id + 1}"
            tr.track_id = idx
            if tr.name == old_default:
                tr.name = f"Audio {idx + 1}"

        # Rebuild mixing console channel strips & shift track_fx_slots down cleanly
        if hasattr(self, "sound_board"):
            sb = self.sound_board
            saved_vals = [ch.get_values() for i, ch in enumerate(sb.channels) if i != track_idx]
            new_fx_slots = {}
            for old_id, mods in sb.track_fx_slots.items():
                if old_id < track_idx:
                    new_fx_slots[old_id] = mods
                elif old_id > track_idx:
                    new_fx_slots[old_id - 1] = mods
            sb.track_fx_slots = new_fx_slots

            sb.clear_channels()
            for idx, tr in enumerate(self.tracks):
                sb.add_channel(tr.name)
                if idx < len(saved_vals):
                    hydrated = dict(saved_vals[idx])
                    hydrated["name"] = tr.name
                    sb.channels[idx].set_values(hydrated)
            sb._on_slider_changed(None)

        self.timeline_canvas.delete("selection_box")
        self._selection_start_x = None
        self._selection_end_x = None

        self.track_sidebar.tracks = self.tracks
        self.track_sidebar.refresh_tracks()
        if self.tracks:
            self.selected_track_idx = min(track_idx, len(self.tracks) - 1)
            self.track_sidebar.select_track(self.selected_track_idx)
        else:
            self.selected_track_idx = None
            if hasattr(self, "sound_board"):
                self.sound_board.set_active_track(None)
        self._redraw_all_clips()

    def controller_copy_context_clip(self):
        if self._context_clip is not None:
            self._clipboard_clip = copy.deepcopy(self._context_clip)

    def controller_paste_clipboard_clip(self):
        if self._clipboard_clip is None or not (0 <= self._context_track_idx < len(self.tracks)):
            return
        self._push_undo_state()
        pasted = copy.deepcopy(self._clipboard_clip)
        pasted["uid"] = f"clip_uid_{int(time.time()*1000)}_paste"
        pasted["start_sec"] = max(0.0, self._context_click_sec)
        self._sync_clip_engine_coords(pasted)

        self.tracks[self._context_track_idx].clips.append(pasted)
        self._redraw_all_clips()

    def _bind_global_shortcuts(self):
        root = self.winfo_toplevel()
        root.bind("<KeyPress>", self._on_timeline_global_shortcut, add="+")

    def _on_timeline_global_shortcut(self, event):
        if not self.winfo_ismapped():
            return
        focused = self.focus_get()
        if isinstance(focused, (ctk.CTkEntry, ctk.CTkTextbox)) or str(type(focused)).endswith("Entry'>"):
            return

        prefix = "Control-" if (event.state & 0x4) else ""
        pressed = f"{prefix}{event.keysym}"

        if pressed.lower() == self.bindings_engine.get_shortcut_key("play_stop").lower():
            if getattr(self, "is_playing_timeline", False):
                self.controller_stop()
            else:
                self.controller_play()
        elif pressed.lower() == self.bindings_engine.get_shortcut_key("toggle_record").lower():
            self.controller_toggle_record()
        elif pressed.lower() == self.bindings_engine.get_shortcut_key("undo_action").lower():
            self.controller_undo()
        elif pressed.lower() == self.bindings_engine.get_shortcut_key("delete_region").lower():
            self.controller_delete_selected_region()

    def _on_channel_meta_changed_from_console(self, track_idx: int, name: str, muted: bool):
        """Syncs ChannelStrip Mute/Name edits back to TimelineTrack and TrackSidebar."""
        if 0 <= track_idx < len(self.tracks):
            track = self.tracks[track_idx]
            changed = (track.name != name) or (track.muted != muted)
            if changed:
                track.name = name
                track.muted = muted
                self.track_sidebar.refresh_tracks()
                if self.selected_track_idx is not None:
                    self.track_sidebar.select_track(self.selected_track_idx)
                self._redraw_all_clips()

    def _start_meter_polling(self):
        """Single main-thread 30Hz UI loop for meters, playhead, and playback completion."""
        if not self.winfo_exists():
            return

        # Pause UI repaints while the window is hidden, resizing, or being dragged across screens
        if (
            not self.winfo_ismapped()
            or getattr(self, "_resize_redraw_after_id", None) is not None
            or getattr(self.winfo_toplevel(), "_is_window_moving", False)
        ):
            self.after(120, self._start_meter_polling)
            return

        # 1. Update live LED meters
        if hasattr(self.audio_engine, "stage_peaks"):
            self.sound_board.update_all_meters(self.audio_engine.stage_peaks)
            for key in self.audio_engine.stage_peaks:
                self.audio_engine.stage_peaks[key] *= 0.85

        # 2. Update playback playhead & timecode from main thread (thread-safe)
        if getattr(self, "is_playing_timeline", False):
            if getattr(self, "_playback_finished_flag", False):
                self._playback_finished_flag = False
                if getattr(self, "master_loop_active", False):
                    self.controller_play()
                else:
                    self.controller_stop()
            else:
                elapsed = getattr(self, "_latest_playback_sec", 0.0)
                current_x = int(self._sec_to_x(elapsed))
                time_str = sec_to_timecode(elapsed)
                self._render_playback_playhead(current_x, time_str, elapsed)

        self.after(35, self._start_meter_polling)

    def _on_track_selected_from_sidebar(self, track_idx: int):
        """Handles track selection events from the sidebar and updates the active track in the audio engine."""
        self.selected_track_idx = track_idx
        if 0 <= track_idx < len(self.tracks):
            self.sound_board.set_active_track(self.tracks[track_idx])
        else:
            self.sound_board.set_active_track(None)

    def _on_sidebar_track_updated(self):
        """Syncs TrackSidebar Name/Mute edits into SoundBoardPanel channel strips and redraws clips."""
        if hasattr(self, "sound_board"):
            for idx, track in enumerate(self.tracks):
                self.sound_board.sync_track_to_channel(idx, track.name, track.muted)
        self._redraw_all_clips()

    def _push_undo_state(self):
        state_snapshot = []
        for track in self.tracks:
            track_copy = TimelineTrack(track.track_id, track.name)
            track_copy.volume = track.volume
            track_copy.muted = track.muted
            track_copy.soloed = track.soloed
            track_copy.clips = copy.deepcopy(track.clips)
            state_snapshot.append(track_copy)
        self.undo_stack.append(state_snapshot)
        if len(self.undo_stack) > 20:
            self.undo_stack.pop(0)

    def _on_canvas_click(self, event):
        canvas_x = self.timeline_canvas.canvasx(event.x)
        canvas_y = self.timeline_canvas.canvasy(event.y)
        self._left_drag_moved = False
        self._dragging_clip = None
        self._dragging_clip_id = None

        if canvas_y < self.RULER_HEIGHT:
            return

        track_idx = max(0, int((canvas_y - self.RULER_HEIGHT) // self.TRACK_ROW_HEIGHT))

        if track_idx < len(self.tracks):
            self.track_sidebar.select_track(track_idx)
            track = self.tracks[track_idx]
            y_top = self.RULER_HEIGHT + (track_idx * self.TRACK_ROW_HEIGHT) + 5
            y_bottom = y_top + (self.TRACK_ROW_HEIGHT - 10)

            if y_top <= canvas_y <= y_bottom:
                for clip in track.clips:
                    start_sec = float(clip.get("start_sec", self._x_to_sec(float(clip.get("start_x", self.TIMELINE_ORIGIN_X)))))
                    clip["start_sec"] = start_sec
                    x_start = self._sec_to_x(start_sec)
                    x_end = self._sec_to_x(start_sec + float(clip.get("duration", 3.0)))

                    if x_start <= canvas_x <= x_end:
                        self._dragging_clip = clip
                        self._dragging_clip_id = clip.get("uid")
                        self._drag_start_x = int(canvas_x)
                        return

    def _on_canvas_drag(self, event):
        if self._dragging_clip is None:
            return

        canvas_x = int(self.timeline_canvas.canvasx(event.x))
        dx = canvas_x - self._drag_start_x
        if not self._left_drag_moved and abs(dx) < 4:
            return

        self._left_drag_moved = True
        self._drag_start_x = canvas_x

        pps = self._pixels_per_sec()
        cur_sec = float(self._dragging_clip.get("start_sec", 0.0))
        new_sec = max(0.0, cur_sec + (dx / pps))

        self._dragging_clip["start_sec"] = new_sec
        self._sync_clip_engine_coords(self._dragging_clip)
        self._redraw_all_clips()

    def _on_canvas_release(self, event):
        if self._dragging_clip is not None and self._left_drag_moved:
            self._push_undo_state()
            self._redraw_all_clips()
            self.track_sidebar.refresh_tracks()
            if self.selected_track_idx is not None:
                self.track_sidebar.select_track(self.selected_track_idx)

        self._dragging_clip = None
        self._dragging_clip_id = None
        self._left_drag_moved = False

    def controller_undo(self):
        if not self.undo_stack:
            return

        previous_state = self.undo_stack.pop()
        self.tracks = previous_state
        self.track_sidebar.tracks = self.tracks
        self.track_sidebar.refresh_tracks()

        if self.tracks:
            self.track_sidebar.select_track(min(self.selected_track_idx or 0, len(self.tracks) - 1))

        self.timeline_canvas.delete("selection_box")
        self._redraw_all_clips()

    def _draw_timeline_grid(self):
        view_w = self.timeline_canvas.winfo_width() or 1200
        view_h = self.timeline_canvas.winfo_height() or 500

        self.timeline_canvas.delete("grid")

        pps = self._pixels_per_sec()
        max_clip_sec = 0.0
        for tr in self.tracks:
            for c in tr.clips:
                s_sec = float(c.get("start_sec", self._x_to_sec(float(c.get("start_x", self.TIMELINE_ORIGIN_X)))))
                max_clip_sec = max(max_clip_sec, s_sec + float(c.get("duration", 3.0)))

        total_timeline_sec = max(120.0, max_clip_sec + 30.0, (view_w / max(1.0, pps)) + 10.0)
        total_width_px = int(self._sec_to_x(total_timeline_sec))
        total_height_px = max(view_h, self.RULER_HEIGHT + (max(len(self.tracks), 6) * self.TRACK_ROW_HEIGHT) + 20)

        # Choose clean, human-readable time intervals based on active zoom scale
        if pps >= 80.0:
            major_sec, subdivisions = 1.0, 4       # 0.25s ticks, 1s labels
        elif pps >= 35.0:
            major_sec, subdivisions = 2.0, 4       # 0.5s ticks, 2s labels
        elif pps >= 15.0:
            major_sec, subdivisions = 5.0, 5       # 1.0s ticks, 5s labels
        elif pps >= 7.0:
            major_sec, subdivisions = 10.0, 5      # 2.0s ticks, 10s labels
        else:
            major_sec, subdivisions = 30.0, 6      # 5.0s ticks, 30s labels

        step_sec = major_sec / subdivisions

        # 1. Vertical time grid lines across track lanes
        i = 0
        while True:
            current_sec = i * step_sec
            if current_sec > total_timeline_sec:
                break
            x = self._sec_to_x(current_sec)
            is_major = (i % subdivisions == 0)

            lane_color = "#2f3542" if is_major else "#20242c"
            self.timeline_canvas.create_line(
                x, self.RULER_HEIGHT, x, total_height_px,
                fill=lane_color, width=1.0, tags="grid"
            )
            i += 1

        # 2. Horizontal track lane dividers aligned strictly with TRACK_ROW_HEIGHT
        num_rows = max(len(self.tracks) + 2, 8)
        for j in range(num_rows):
            y = self.RULER_HEIGHT + (j * self.TRACK_ROW_HEIGHT)
            self.timeline_canvas.create_line(
                0, y, total_width_px, y, fill="#282c34", width=1.0, tags="grid"
            )

        # 3. High-contrast Ruler Header Bar (y = 0..RULER_HEIGHT)
        self.timeline_canvas.create_rectangle(
            0, 0, total_width_px, self.RULER_HEIGHT,
            fill="#111622", outline="#3a445c", width=1, tags=("grid", "ruler_top")
        )

        i = 0
        last_label_x = -200.0
        while True:
            current_sec = i * step_sec
            if current_sec > total_timeline_sec:
                break
            x = self._sec_to_x(current_sec)
            is_major = (i % subdivisions == 0)

            if is_major:
                self.timeline_canvas.create_line(
                    x, self.RULER_HEIGHT - 14, x, self.RULER_HEIGHT,
                    fill="#00ffcc", width=1.5, tags=("grid", "ruler_top")
                )
                if (x - last_label_x) >= 68:
                    time_str = sec_to_timecode(current_sec)
                    self.timeline_canvas.create_text(
                        x + 4, 7, text=time_str, anchor="nw",
                        fill="#ffffff", font=("Consolas", 10, "bold"), tags=("grid", "ruler_top")
                    )
                    last_label_x = x
            else:
                self.timeline_canvas.create_line(
                    x, self.RULER_HEIGHT - 7, x, self.RULER_HEIGHT,
                    fill="#6c7a96", width=1.0, tags=("grid", "ruler_top")
                )
            i += 1

        # 4. Bright 0:00.00 Start Anchor Line
        self.timeline_canvas.create_line(
            self.TIMELINE_ORIGIN_X, 0, self.TIMELINE_ORIGIN_X, total_height_px,
            fill="#00ffcc", width=1.5, tags=("grid", "ruler_top")
        )
        self.timeline_canvas.configure(scrollregion=(0, 0, total_width_px, total_height_px))

    def controller_delete_selected_region(self):
        if self._selection_start_x is None or self._selection_end_x is None or self._selected_region_track_idx is None:
            return

        self._push_undo_state()

        x1 = min(self._selection_start_x, self._selection_end_x)
        x2 = max(self._selection_start_x, self._selection_end_x)
        sel_start_sec = self._x_to_sec(x1)
        sel_end_sec = self._x_to_sec(x2)
        track_idx = self._selected_region_track_idx

        if track_idx >= len(self.tracks):
            return

        track = self.tracks[track_idx]
        new_clips = []

        os.makedirs(os.path.join(os.getcwd(), "assets", "temp", "trimmed"), exist_ok=True)

        for clip in track.clips:
            c_start_sec = float(clip.get("start_sec", self._x_to_sec(float(clip.get("start_x", self.TIMELINE_ORIGIN_X)))))
            c_dur = float(clip.get("duration", 3.0))
            c_end_sec = c_start_sec + c_dur
            c_path = clip.get("path", "")

            if not c_path or not os.path.exists(c_path):
                new_clips.append(clip)
                continue

            # Case 1: Clip is entirely inside the deletion zone -> DESTROY
            if c_start_sec >= sel_start_sec and c_end_sec <= sel_end_sec:
                continue

            # Case 2: Deletion zone is entirely inside the clip -> SPLIT AND TRIM BOTH
            elif c_start_sec < sel_start_sec and c_end_sec > sel_end_sec:
                left_dur = sel_start_sec - c_start_sec
                left_path = os.path.join(os.getcwd(), "assets", "temp", "trimmed", f"trim_L_{int(time.time()*1000)}.wav")
                try:
                    self.audio_engine.trim_audio(c_path, left_path, 0.0, left_dur)
                    left_clip = copy.deepcopy(clip)
                    left_clip["start_sec"] = c_start_sec
                    left_clip["duration"] = left_dur
                    left_clip["path"] = left_path
                    self._sync_clip_engine_coords(left_clip)
                    new_clips.append(left_clip)
                except Exception as e:
                    print(f"Error trimming left: {e}")

                time.sleep(0.02)

                right_start_rel = sel_end_sec - c_start_sec
                right_dur = c_dur - right_start_rel
                right_path = os.path.join(os.getcwd(), "assets", "temp", "trimmed", f"trim_R_{int(time.time()*1000)}.wav")
                try:
                    self.audio_engine.trim_audio(c_path, right_path, right_start_rel, c_dur)
                    right_clip = copy.deepcopy(clip)
                    right_clip["uid"] = f"clip_uid_{int(time.time()*1000)}_r"
                    right_clip["start_sec"] = sel_end_sec
                    right_clip["duration"] = right_dur
                    right_clip["path"] = right_path
                    self._sync_clip_engine_coords(right_clip)
                    new_clips.append(right_clip)
                except Exception as e:
                    print(f"Error trimming right: {e}")

            # Case 3: Deletion zone overlaps the right tail -> TRIM TAIL
            elif c_start_sec < sel_start_sec < c_end_sec:
                left_dur = sel_start_sec - c_start_sec
                left_path = os.path.join(os.getcwd(), "assets", "temp", "trimmed", f"trim_tail_{int(time.time()*1000)}.wav")
                try:
                    self.audio_engine.trim_audio(c_path, left_path, 0.0, left_dur)
                    clip["start_sec"] = c_start_sec
                    clip["duration"] = left_dur
                    clip["path"] = left_path
                    self._sync_clip_engine_coords(clip)
                    new_clips.append(clip)
                except Exception:
                    pass

            # Case 4: Deletion zone overlaps the left head -> TRIM HEAD
            elif c_start_sec < sel_end_sec < c_end_sec:
                right_start_rel = sel_end_sec - c_start_sec
                right_dur = c_dur - right_start_rel
                right_path = os.path.join(os.getcwd(), "assets", "temp", "trimmed", f"trim_head_{int(time.time()*1000)}.wav")
                try:
                    self.audio_engine.trim_audio(c_path, right_path, right_start_rel, c_dur)
                    clip["start_sec"] = sel_end_sec
                    clip["duration"] = right_dur
                    clip["path"] = right_path
                    self._sync_clip_engine_coords(clip)
                    new_clips.append(clip)
                except Exception:
                    pass

            # Case 5: Clip is completely outside the deletion zone -> KEEP INTACT
            else:
                new_clips.append(clip)

        track.clips = new_clips

        self.timeline_canvas.delete("selection_box")
        self._selection_start_x = None
        self._selection_end_x = None

        self._redraw_all_clips()

    def controller_copy_selection_to_next_track(self):
        if self._selection_start_x is None or self._selection_end_x is None or self._selected_region_track_idx is None:
            return

        self._push_undo_state()
        x1 = min(self._selection_start_x, self._selection_end_x)
        x2 = max(self._selection_start_x, self._selection_end_x)

        if (x2 - x1) < 6:
            return

        sel_start_sec = self._x_to_sec(x1)
        sel_end_sec = self._x_to_sec(x2)

        source_track_idx = self._selected_region_track_idx
        if source_track_idx >= len(self.tracks):
            return

        source_track = self.tracks[source_track_idx]
        target_clip = None
        for clip in source_track.clips:
            c_start = float(clip.get("start_sec", self._x_to_sec(float(clip.get("start_x", self.TIMELINE_ORIGIN_X)))))
            c_end = c_start + float(clip.get("duration", 3.0))
            if not (sel_end_sec < c_start or sel_start_sec > c_end):
                target_clip = clip
                break

        if not target_clip or not target_clip.get("path") or not os.path.exists(target_clip.get("path", "")):
            return

        base_name = source_track.name.split(" (Copy")[0]
        new_track_name = f"{base_name} (Copy)"

        self.controller_add_track(new_track_name)
        target_track = self.tracks[-1]

        clip_start_sec = float(target_clip.get("start_sec", 0.0))
        relative_start_sec = max(0.0, sel_start_sec - clip_start_sec)
        clip_duration = max(0.05, sel_end_sec - sel_start_sec)
        relative_end_sec = relative_start_sec + clip_duration

        os.makedirs(os.path.join(os.getcwd(), "assets", "temp", "trimmed"), exist_ok=True)
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        trimmed_path = os.path.join(os.getcwd(), "assets", "temp", "trimmed", f"region_{timestamp}.wav")

        try:
            self.audio_engine.trim_audio(target_clip["path"], trimmed_path, relative_start_sec, relative_end_sec)
        except Exception:
            trimmed_path = target_clip["path"]

        clip_uid = f"clip_uid_{int(time.time()*1000)}"
        new_clip = {
            "uid": clip_uid,
            "name": new_track_name,
            "path": trimmed_path,
            "duration": clip_duration,
            "start_sec": sel_start_sec,
        }
        self._sync_clip_engine_coords(new_clip)

        target_track.clips = [new_clip]
        self.timeline_canvas.delete("selection_box")
        self._selection_start_x = None
        self._selection_end_x = None
        self._redraw_all_clips()

    def controller_add_track(self, name: str):
        track_id = len(self.tracks)
        existing_names = {tr.name for tr in self.tracks}
        final_name = name
        if final_name in existing_names:
            n = track_id + 1
            while f"Audio {n}" in existing_names:
                n += 1
            final_name = f"Audio {n}"

        track = TimelineTrack(track_id, final_name)
        self.tracks.append(track)

        if hasattr(self, 'sound_board'):
            self.sound_board.add_channel(final_name)

        self._push_undo_state()

        self.track_sidebar.tracks = self.tracks
        self.track_sidebar.refresh_tracks()
        self.track_sidebar.select_track(track_id)
        self._redraw_all_clips()

    def controller_load_audio_file(self, file_path: str):
        if file_path and os.path.exists(file_path):
            if not self.tracks:
                self.controller_add_track("Audio 1")
            target_idx = self.selected_track_idx or 0
            track = self.tracks[target_idx]

            duration = 3.0
            try:
                with wave.open(file_path, 'rb') as wf:
                    duration = wf.getnframes() / float(wf.getframerate())
            except Exception:
                try:
                    import soundfile as sf
                    info = sf.info(file_path)
                    duration = float(info.duration)
                except Exception:
                    pass

            clip_uid = f"clip_uid_{int(time.time()*1000)}"
            new_clip = {
                "uid": clip_uid,
                "name": os.path.basename(file_path),
                "path": file_path,
                "duration": duration,
                "start_sec": 0.0,
            }
            self._sync_clip_engine_coords(new_clip)
            track.clips = [new_clip]
            self._redraw_all_clips()
            print(f"Controller Action: Loaded audio file to track '{track.name}' -> {file_path}")

    def _on_master_loop_toggled(self, enabled: bool):
        self.master_loop_active = enabled

    def controller_play(self):
        print("Controller Action: Starting Live DSP Playback...")

        has_clips = any(len(track.clips) > 0 for track in self.tracks)
        if not has_clips:
            print("Controller Warning: No audio clips found on timeline to play.")
            return

        if hasattr(self, 'sound_board'):
            self.audio_engine.update_live_stream_parameters(self.sound_board.get_current_parameters())

        for tr in self.tracks:
            for c in tr.clips:
                self._sync_clip_engine_coords(c)

        self._latest_playback_sec = 0.0
        self._playback_finished_flag = False
        self.is_playing_timeline = True

        def progress_cb(elapsed):
            self._latest_playback_sec = float(elapsed)

        def stop_cb():
            self._playback_finished_flag = True

        self.audio_engine.start_live_playback(
            self.tracks,
            zoom_scale=self.zoom_scale,
            on_progress=progress_cb,
            on_stop=stop_cb
        )

    def controller_stop(self):
        self.is_playing_timeline = False
        self._latest_playback_sec = 0.0
        self._playback_finished_flag = False
        self.audio_engine.stop_playback()
        self.timeline_canvas.delete("playback_playhead")
        self.timecode_label.configure(text="0:00.00")

    def _render_playback_playhead(self, x_pos: int, timecode_str: str, elapsed_sec: float = 0.0):
        self.timeline_canvas.delete("playback_playhead")
        canvas_height = max(
            self.timeline_canvas.winfo_height() or 500,
            self.RULER_HEIGHT + (len(self.tracks) * self.TRACK_ROW_HEIGHT)
        )

        self.timeline_canvas.create_line(
            x_pos, 0, x_pos, canvas_height, fill="#00ffcc", width=2, tags="playback_playhead"
        )
        self.timeline_canvas.create_polygon(
            x_pos - 6, 0, x_pos + 6, 0, x_pos + 6, 10, x_pos, 16, x_pos - 6, 10,
            fill="#00ffcc", outline="white", tags="playback_playhead"
        )
        self.timecode_label.configure(text=timecode_str)
        if hasattr(self, "sound_board"):
            self.sound_board.update_tab_timecodes(elapsed_sec)

    def controller_toggle_record(self):
        if not self.is_recording:
            self._push_undo_state()
            self.is_recording = True
            self.recording_start_time = time.time()

            is_new_track = False
            if hasattr(self, 'sound_board') and hasattr(self.sound_board, 'hardware_io'):
                is_new_track = self.sound_board.hardware_io.rec_to_new_track

            if is_new_track:
                new_track_name = f"Audio {len(self.tracks) + 1}"
                self.controller_add_track(new_track_name)
                target_idx = len(self.tracks) - 1
            else:
                target_idx = (
                    self.selected_track_idx
                    if self.selected_track_idx is not None and self.selected_track_idx < len(self.tracks)
                    else 0
                )

            target_track = self.tracks[target_idx]

            if hasattr(self, 'sound_board'):
                current_params = self.sound_board.get_current_parameters()
                self.audio_engine.update_live_stream_parameters(current_params)

            mute_output = self.mute_rec_switch.get() == 1
            self.audio_engine.start_recording(mute_output=mute_output, target_track_idx=target_idx)
            self.record_btn.configure(fg_color="red")

            clip_uid = f"clip_uid_{int(time.time()*1000)}"
            self.active_recording_clip_uid = clip_uid

            clip_data = {
                "uid": clip_uid,
                "name": f"{target_track.name} (Recording...)",
                "path": "",
                "duration": 0.1,
                "start_sec": 0.0,
                "is_recording": True
            }
            self._sync_clip_engine_coords(clip_data)
            target_track.clips = [clip_data]

            self._redraw_all_clips()

            threading.Thread(target=self._run_live_recording_render_loop, daemon=True).start()
        else:
            self.is_recording = False
            os.makedirs(os.path.join(os.getcwd(), "assets", "temp", "mic"), exist_ok=True)
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            final_path = os.path.join(os.getcwd(), "assets", "temp", "mic", f"{timestamp}_timeline_track.wav")

            saved_path = self.audio_engine.stop_recording(final_path)
            self.record_btn.configure(fg_color="darkred")

            elapsed_time = (time.time() - self.recording_start_time) if self.recording_start_time else 1.0

            for track in self.tracks:
                for clip in track.clips:
                    if clip.get("uid") == getattr(self, "active_recording_clip_uid", None):
                        actual_duration = elapsed_time
                        if saved_path and os.path.exists(saved_path):
                            try:
                                with wave.open(saved_path, 'rb') as wf:
                                    actual_duration = wf.getnframes() / float(wf.getframerate())
                            except Exception:
                                pass

                        clip["path"] = saved_path if saved_path else final_path
                        clip["duration"] = actual_duration
                        clip["name"] = f"{track.name} #{len(track.clips)}"
                        clip.pop("is_recording", None)
                        self._sync_clip_engine_coords(clip)
                        break

            self.active_recording_clip_uid = None
            self._redraw_all_clips()
            self.track_sidebar.refresh_tracks()
            if self.selected_track_idx is not None:
                self.track_sidebar.select_track(self.selected_track_idx)

    def _run_live_recording_render_loop(self):
        while self.is_recording:
            elapsed = 0.0
            if self.recording_start_time is not None:
                elapsed = time.time() - self.recording_start_time
                timecode_str = sec_to_timecode(elapsed)
                self.after(0, lambda t=timecode_str: self.timecode_label.configure(text=t))

            self.after(0, self._update_active_recording_visuals, elapsed)
            time.sleep(0.05)

    def _update_active_recording_visuals(self, elapsed_sec: float):
        for track in self.tracks:
            for clip in track.clips:
                if clip.get("is_recording", False):
                    uid = clip["uid"]
                    track_idx = track.track_id
                    y_top = self.RULER_HEIGHT + (track_idx * self.TRACK_ROW_HEIGHT) + 5
                    y_bottom = y_top + (self.TRACK_ROW_HEIGHT - 10)

                    start_sec = float(clip.get("start_sec", 0.0))
                    x_start = int(self._sec_to_x(start_sec))
                    x_end = max(x_start + 2, int(self._sec_to_x(start_sec + elapsed_sec)))
                    clip["duration"] = elapsed_sec
                    clip["end_x"] = x_end

                    self.timeline_canvas.delete(f"live_{uid}")
                    self.timeline_canvas.create_rectangle(
                        x_start, y_top, x_end, y_bottom,
                        fill="#d97736", outline="#f39c12", width=1,
                        tags=("clip_block", uid, f"live_{uid}")
                    )
                    self.timeline_canvas.create_text(
                        x_start + 8, y_top + 6, text=clip['name'],
                        anchor="nw", fill="white", font=("Arial", 9, "bold"),
                        tags=("clip_block", uid, f"live_{uid}")
                    )

    def _get_cached_waveform_envelope(self, path: str, target_buckets: int = 2000) -> np.ndarray:
        """Decodes an audio file once and caches a fixed-resolution peak envelope in RAM."""
        if path in self._waveform_cache:
            return self._waveform_cache[path]

        try:
            import soundfile as sf
            data, _ = sf.read(path, dtype="float32", always_2d=False)
            y = data.mean(axis=1) if data.ndim > 1 else data
        except Exception:
            try:
                with wave.open(path, "rb") as wf:
                    raw = np.frombuffer(wf.readframes(wf.getnframes()), dtype=np.int16).astype(np.float32) / 32767.0
                    n_ch = wf.getnchannels()
                    y = raw.reshape(-1, n_ch).mean(axis=1) if n_ch > 1 else raw
            except Exception:
                y = np.zeros(0, dtype=np.float32)

        if len(y) == 0:
            env = np.zeros(0, dtype=np.float32)
        else:
            step = max(1, len(y) // target_buckets)
            trimmed_len = (len(y) // step) * step
            if trimmed_len > 0:
                env = np.abs(y[:trimmed_len]).reshape(-1, step).max(axis=1).astype(np.float32)
            else:
                env = np.abs(y).astype(np.float32)

        self._waveform_cache[path] = env
        return env

    def _redraw_all_clips(self):
        self._draw_timeline_grid()
        self.timeline_canvas.delete("clip_block")

        for track_idx, track in enumerate(self.tracks):
            y_top = self.RULER_HEIGHT + (track_idx * self.TRACK_ROW_HEIGHT) + 5
            y_bottom = y_top + (self.TRACK_ROW_HEIGHT - 10)
            mid_y = (y_top + y_bottom) // 2

            for clip in track.clips:
                path = clip.get("path", "")
                uid = clip["uid"]
                if clip.get("is_recording", False):
                    continue

                self._sync_clip_engine_coords(clip)
                start_sec = float(clip["start_sec"])
                duration = float(clip.get("duration", 3.0))

                int_x_start = int(self._sec_to_x(start_sec))
                int_x_end = max(int_x_start + 2, int(self._sec_to_x(start_sec + duration)))

                self.timeline_canvas.create_rectangle(
                    int_x_start, y_top, int_x_end, y_bottom,
                    fill="#2b4c7e", outline="#3498db", width=1, tags=("clip_block", uid)
                )

                waveform_peaks = []
                if path and os.path.exists(path):
                    env = self._get_cached_waveform_envelope(path)
                    if len(env) > 0:
                        width_pixels = max(10, int((int_x_end - int_x_start) // 2))
                        indices = np.linspace(0, len(env) - 1, width_pixels).astype(int)
                        waveform_peaks = env[indices].tolist()

                step = 2
                draw_x_start = int_x_start + 2
                draw_x_end = int_x_end - 2
                for idx, x in enumerate(range(draw_x_start, draw_x_end, step)):
                    h_offset = 2
                    if idx < len(waveform_peaks):
                        h_offset = max(2, int(min(1.0, waveform_peaks[idx] * 5.0) * 26))

                    self.timeline_canvas.create_line(
                        x, mid_y - h_offset, x, mid_y + h_offset,
                        fill="#00ffff", width=1.5, tags=("clip_block", uid)
                    )

                self.timeline_canvas.create_text(
                    int_x_start + 8, y_top + 6, text=f"{clip['name']} ({duration:.2f}s)",
                    anchor="nw", fill="white", font=("Arial", 9, "bold"), tags=("clip_block", uid)
                )


        self.timeline_canvas.tag_raise("ruler_top")