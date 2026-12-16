# ui/main_window.py
import os
import json
from tkinter import filedialog, messagebox
import customtkinter as ctk

from core.audio_engine import AudioEngine
from core.beat_engine import BeatEngine
from core.config_loader import ConfigLoader
from core.auth_manager import AuthManager
from core.input_bindings import InputBindingsEngine
from ui.timeline_view import TimelineViewFrame
from ui.hotkey_board import HotkeyBoard
from ui.settings_dialog import SettingsDialog, AUDIO_SETTINGS_PATH


class MainWindow(ctk.CTk):
    """
    Main Studio Window orchestrating the Sequencer Timeline, MPC Beat Pad Matrix,
    Project Save/Load persistence, editable Mouse/Keybind Settings, and clean exit
    temp-beat save/purge handling.
    """

    def __init__(self):
        super().__init__()
        self.title("Aurras Studio — Modular DAW & Beat Workstation")
        self.geometry("1440x880")
        self.after(0, lambda: self.state("zoomed")) # Full-Screen mode
        self._is_window_moving: bool = False
        self._window_move_timer: str | None = None
        self.bind("<Configure>", self._on_root_window_move)

        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("blue")

        # Shared standalone engines
        self.config_loader = ConfigLoader("config/num_mapping.json")
        self.auth_manager = AuthManager()
        self.bindings_engine = InputBindingsEngine("config/input_bindings.json")
        
        from core.system_profiler import SystemProfiler
        self.system_profiler = SystemProfiler()
        print(f"[Aurras Self-ID]\n{self.system_profiler.summary_text()}")
        
        self.audio_engine = AudioEngine(sample_rate=self.system_profiler.profile.recommended_sample_rate)
        if os.path.isfile(AUDIO_SETTINGS_PATH):
            try:
                with open(AUDIO_SETTINGS_PATH, "r", encoding="utf-8") as f:
                    _ap = json.load(f)
                self.audio_engine.preferred_input_device = _ap.get("input_device", "Auto-Detect")
                self.audio_engine.preferred_output_device = _ap.get("output_device", "Auto-Detect")
                self.audio_engine.sample_rate = int(_ap.get("sample_rate", self.system_profiler.profile.recommended_sample_rate))
            except Exception:
                pass
        self.beat_engine = BeatEngine(sample_rate=self.system_profiler.profile.recommended_sample_rate)

        self.current_project_path: str | None = None

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(0, weight=0)
        self.grid_rowconfigure(1, weight=1)

        self._build_top_header_bar()
        self._build_workspace_tabs()

        self.protocol("WM_DELETE_WINDOW", self._on_app_close)


    # =========================================================================
    # 0. WINDOW MOVE TRACKING (FOR DRAGGED DOCKS)
    # =========================================================================

    def _on_root_window_move(self, event):
        if event.widget is not self:
            return
        self._is_window_moving = True
        if self._window_move_timer is not None:
            try:
                self.after_cancel(self._window_move_timer)
            except Exception:
                pass
        self._window_move_timer = self.after(180, self._finish_root_window_move)

    def _finish_root_window_move(self):
        self._window_move_timer = None
        self._is_window_moving = False

    # =========================================================================
    # 1. TOP STUDIO MENU & HEADER BAR
    # =========================================================================

    def _build_top_header_bar(self):
        self.header_bar = ctk.CTkFrame(self, height=44, fg_color="#121622", corner_radius=0)
        self.header_bar.grid(row=0, column=0, sticky="ew")

        ctk.CTkLabel(
            self.header_bar,
            text="⚡ AURRAS STUDIO",
            font=("Consolas", 16, "bold"),
            text_color="#00ffcc",
        ).pack(side="left", padx=(14, 16), pady=8)

        # Workspace Mode Switcher Buttons
        self.btn_tab_sequencer = ctk.CTkButton(
            self.header_bar,
            text="🎚 Multi-Track Sequencer",
            width=170,
            height=28,
            fg_color="#1f538d",
            hover_color="#2968b0",
            font=("Arial", 11, "bold"),
            command=lambda: self.switch_workspace("Sequencer"),
        )
        self.btn_tab_sequencer.pack(side="left", padx=4)

        self.btn_tab_soundboard = ctk.CTkButton(
            self.header_bar,
            text="🎹 Beat Pad Matrix",
            width=155,
            height=28,
            fg_color="#262b38",
            hover_color="#343b4d",
            font=("Arial", 11, "bold"),
            command=lambda: self.switch_workspace("Soundboard"),
        )
        self.btn_tab_soundboard.pack(side="left", padx=4)

        # Project & Export Actions
        ctk.CTkButton(
            self.header_bar,
            text="📂 Open Project",
            width=115,
            height=28,
            fg_color="#2b4c7e",
            hover_color="#3b69ad",
            font=("Arial", 11),
            command=self.action_open_project_dialog,
        ).pack(side="left", padx=(18, 4))

        ctk.CTkButton(
            self.header_bar,
            text="💾 Save Project",
            width=115,
            height=28,
            fg_color="#006655",
            hover_color="#008870",
            font=("Arial", 11),
            command=self.action_save_project,
        ).pack(side="left", padx=4)

        ctk.CTkButton(
            self.header_bar,
            text="🎧 Export Master WAV",
            width=145,
            height=28,
            fg_color="#3b3b58",
            hover_color="#52527a",
            font=("Arial", 11, "bold"),
            command=self.action_export_master_mix,
        ).pack(side="left", padx=4)

        # Right-side Editable Studio Settings (Audio + Controls) Button
        self.settings_btn = ctk.CTkButton(
            self.header_bar,
            text="⚙ Settings",
            width=105,
            height=28,
            fg_color="#3b3b58",
            hover_color="#52527a",
            font=("Arial", 11, "bold"),
            command=self.action_open_controls_settings,
        )
        self.settings_btn.pack(side="right", padx=(4, 14))

        self.project_status_lbl = ctk.CTkLabel(
            self.header_bar,
            text="Project: Unsaved Session",
            font=("Arial", 11),
            text_color="gray",
        )
        self.project_status_lbl.pack(side="right", padx=12)

    # =========================================================================
    # 2. WORKSPACE VIEWS (SEQUENCER + BEAT PAD MATRIX)
    # =========================================================================

    def _build_workspace_tabs(self):
        self.workspace_container = ctk.CTkFrame(self, fg_color="transparent")
        self.workspace_container.grid(row=1, column=0, sticky="nsew")
        self.workspace_container.grid_columnconfigure(0, weight=1)
        self.workspace_container.grid_rowconfigure(0, weight=1)

        self.timeline_view = TimelineViewFrame(
            self.workspace_container,
            audio_engine=self.audio_engine,
            open_project_callback=self.load_project_from_path,
            bindings_engine=self.bindings_engine,
        )
        self.timeline_view.grid(row=0, column=0, sticky="nsew")

        self.hotkey_board = HotkeyBoard(
            self.workspace_container,
            beat_engine=self.beat_engine,
            on_export_to_sequencer=self._import_loop_to_sequencer,
            config_loader=self.config_loader,
            auth_manager=self.auth_manager,
            bindings_engine=self.bindings_engine,
        )
        self.hotkey_board.grid(row=0, column=0, sticky="nsew")

        # Default to Sequencer view on startup
        self.switch_workspace("Sequencer")

    def switch_workspace(self, view_name: str):
        if view_name == "Soundboard":
            self.hotkey_board.tkraise()
            self.btn_tab_soundboard.configure(fg_color="#1f538d")
            self.btn_tab_sequencer.configure(fg_color="#262b38")
        else:
            self.timeline_view.tkraise()
            self.btn_tab_sequencer.configure(fg_color="#1f538d")
            self.btn_tab_soundboard.configure(fg_color="#262b38")

    def _import_loop_to_sequencer(self, wav_path: str, track_title: str):
        """Receives an exported BeatEngine loop WAV and loads it onto a timeline track."""
        self.timeline_view.controller_add_track(track_title)
        self.timeline_view.controller_load_audio_file(wav_path)
        self.switch_workspace("Sequencer")

    # =========================================================================
    # 3. SETTINGS DIALOG & LIVE REBINDING
    # =========================================================================

    def action_open_controls_settings(self):
        def _apply_all():
            if hasattr(self.timeline_view, "rebind_controls"):
                self.timeline_view.rebind_controls()
            if hasattr(self.hotkey_board, "rebind_controls"):
                self.hotkey_board.rebind_controls()

        SettingsDialog(
            self,
            bindings_engine=self.bindings_engine,
            audio_engine=self.audio_engine,
            on_bindings_saved=_apply_all,
        )

    # =========================================================================
    # 4. PROJECT SAVE / LOAD & MASTER EXPORT
    # =========================================================================

    def action_save_project(self):
        projects_dir = os.path.join(os.getcwd(), "Vault", "Projects")
        os.makedirs(projects_dir, exist_ok=True)

        save_path = self.current_project_path or filedialog.asksaveasfilename(
            title="Save Aurras Project",
            initialdir=projects_dir,
            initialfile="Aurras_Session.json",
            defaultextension=".json",
            filetypes=[("Aurras Project (*.json)", "*.json")],
        )
        if not save_path:
            return

        tracks_payload = []
        for tr in self.timeline_view.tracks:
            tracks_payload.append({
                "track_id": tr.track_id,
                "name": tr.name,
                "volume": tr.volume,
                "muted": tr.muted,
                "soloed": tr.soloed,
                "clips": tr.clips,
            })

        project_data = {
            "project_name": os.path.splitext(os.path.basename(save_path))[0],
            "zoom_scale": self.timeline_view.zoom_scale,
            "tracks": tracks_payload,
            "console_params": (
                self.timeline_view.sound_board.get_current_parameters()
                if hasattr(self.timeline_view, "sound_board")
                else {}
            ),
        }

        try:
            with open(save_path, "w", encoding="utf-8") as f:
                json.dump(project_data, f, indent=4)
            self.current_project_path = save_path
            self.project_status_lbl.configure(
                text=f"Project: {os.path.basename(save_path)}", text_color="#00ffcc"
            )
            messagebox.showinfo("Project Saved", f"Saved session to:\n{save_path}", parent=self)
        except Exception as e:
            messagebox.showerror("Save Error", f"Could not save project:\n{e}", parent=self)

    def action_open_project_dialog(self):
        projects_dir = os.path.join(os.getcwd(), "Vault", "Projects")
        os.makedirs(projects_dir, exist_ok=True)
        path = filedialog.askopenfilename(
            title="Open Aurras Project",
            initialdir=projects_dir,
            filetypes=[("Aurras Project (*.json)", "*.json")],
        )
        if path:
            self.load_project_from_path(path)

    def load_project_from_path(self, path: str):
        if not path or not os.path.isfile(path):
            return
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)

            from ui.track_sidebar import TimelineTrack

            loaded_tracks = []
            for t_dict in data.get("tracks", []):
                tr = TimelineTrack(int(t_dict.get("track_id", len(loaded_tracks))), t_dict.get("name", "Audio"))
                tr.volume = float(t_dict.get("volume", 1.0))
                tr.muted = bool(t_dict.get("muted", False))
                tr.soloed = bool(t_dict.get("soloed", False))
                tr.clips = t_dict.get("clips", [])
                loaded_tracks.append(tr)

            if loaded_tracks:
                self.timeline_view.tracks = loaded_tracks
                self.timeline_view.track_sidebar.tracks = loaded_tracks
                self.timeline_view.track_sidebar.refresh_tracks()
                self.timeline_view.track_sidebar.select_track(0)

            self.timeline_view.zoom_scale = float(data.get("zoom_scale", 1.0))
            self.timeline_view._redraw_all_clips()

            self.current_project_path = path
            self.project_status_lbl.configure(
                text=f"Project: {os.path.basename(path)}", text_color="#00ffcc"
            )
            self.switch_workspace("Sequencer")
        except Exception as e:
            messagebox.showerror("Open Project Error", f"Failed to load project:\n{e}", parent=self)

    def action_export_master_mix(self):
        exports_dir = os.path.join(os.getcwd(), "Vault", "Exports")
        os.makedirs(exports_dir, exist_ok=True)
        out_path = filedialog.asksaveasfilename(
            title="Export Master Stereo Mix",
            initialdir=exports_dir,
            initialfile="Aurras_Master_Mix.wav",
            defaultextension=".wav",
            filetypes=[("WAV Audio (*.wav)", "*.wav")],
        )
        if not out_path:
            return

        console_params = (
            self.timeline_view.sound_board.get_current_parameters()
            if hasattr(self.timeline_view, "sound_board")
            else {}
        )
        exported = self.audio_engine.mix_and_export_timeline(
            self.timeline_view.tracks,
            output_path=out_path,
            sample_rate=44100,
            zoom_scale=self.timeline_view.zoom_scale,
            console_params=console_params,
        )
        if exported:
            messagebox.showinfo("Master Exported", f"Stereo master WAV exported to:\n{exported}", parent=self)
        else:
            messagebox.showwarning("Nothing to Export", "Add or record at least one audio clip first.", parent=self)

    # =========================================================================
    # 5. CLEAN SHUTDOWN & TEMP BEAT SAVE / PURGE PROMPT
    # =========================================================================

    def _on_app_close(self):
        try:
            self.audio_engine.stop_playback()
            self.beat_engine.stop_loop()
        except Exception:
            pass

        temp_beats_dir = os.path.join(os.getcwd(), "assets", "temp", "beats")
        has_temp_beats = (
            os.path.isdir(temp_beats_dir)
            and any(f.lower().endswith(".wav") for f in os.listdir(temp_beats_dir))
        )

        if has_temp_beats:
            choice = messagebox.askyesnocancel(
                "Save Tweaked Pad Audio?",
                "You have unsaved tweaked pad audio in temp storage.\n\n"
                "• Yes: Save tweaked pads permanently to Vault/Presets/Beats/\n"
                "• No: Discard temp tweaks and clean temp files\n"
                "• Cancel: Return to Aurras Studio",
                parent=self,
            )
            if choice is None:
                return
            if choice is True:
                self.hotkey_board.controller_promote_all_temp_tweaks()

        self.audio_engine.clean_temp_directory()
        self.destroy()