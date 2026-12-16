import os, json, re, shutil, ctypes
from datetime import datetime
from tkinter import filedialog, messagebox, simpledialog
import customtkinter as ctk
from typing import Callable, Optional
from core.config_loader import ConfigLoader, NUMPAD_3X3_KEYS
from core.keyboard_layout import KeyboardLayoutEngine, PHYSICAL_40_KEYS
from core.beat_engine import BeatEngine
from core.auth_manager import AuthManager
from core.input_bindings import InputBindingsEngine


class HotkeyBoard(ctk.CTkFrame):
    """
    MPC-style Beat Pad Matrix powered by the standalone BeatEngine.
    Separates the 3x3 Dual-Bank Numpad Controller (NumLock ON/OFF) from the
    40-Key Staggered Physical QWERTY Matrix & Text-to-Song Sequencer Controller.
    """

    def __init__(
        self,
        master,
        beat_engine: Optional[BeatEngine] = None,
        on_export_to_sequencer: Optional[Callable[[str, str], None]] = None,
        config_loader: Optional[ConfigLoader] = None,
        auth_manager: Optional[AuthManager] = None,
        **kwargs
    ):
        bindings_engine = kwargs.pop("bindings_engine", None)
        super().__init__(master, **kwargs)
        self.bindings_engine = bindings_engine if bindings_engine else InputBindingsEngine()
        self.beat_engine = beat_engine if beat_engine else BeatEngine()
        self.on_export_to_sequencer = on_export_to_sequencer
        self.config_loader = config_loader if config_loader else ConfigLoader("config/num_mapping.json")
        self.auth_manager = auth_manager if auth_manager else AuthManager()
        self.keyboard_engine = KeyboardLayoutEngine()

        self.selected_button_index: int = 0
        self.board_config = self.config_loader.get_hotkey_board_config()
        self.slots_data = self.board_config.get("slots", {})

        saved_mode = self.board_config.get("grid_mode", "3x3")
        self.grid_mode: str = saved_mode if saved_mode in ("3x3", "Full (36)") else "3x3"
        self.numlock_bank_b: bool = False
        self.numlock_badge_btn: Optional[ctk.CTkButton] = None
        self.beat_pos_lbl: Optional[ctk.CTkLabel] = None

        # Configure layout: Row 0 = Transport, Row 1 = Pads + Inspector, Row 2 = Text Song Sequencer
        self.grid_columnconfigure(0, weight=3)
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=0)
        self.grid_rowconfigure(1, weight=1)
        self.grid_rowconfigure(2, weight=0)

        self._build_transport_bar()
        self._build_soundboard_grid()
        self._build_editor_panel()
        self._build_song_composer_bar()

        # Sync initial transport settings with BeatEngine and pre-load samples
        self._sync_transport_to_engine()
        self._preload_all_slot_samples()
        self.controller_select_slot(0)

        slot0_sample = self._get_slot_dict(0).get("sample", "")
        if not slot0_sample or not os.path.exists(slot0_sample):
            self.pack_menu.set("Starter_Pack")
            self.controller_load_sound_pack("Starter_Pack")

        # Bind keyboard listener on root window and start transport UI polling
        self.after(200, self._bind_keyboard_triggers)
        self._poll_looper_transport()

    # =========================================================================
    # 1. TOP TEMPO, TIMING & LOOP RECORDING TRANSPORT BAR
    # =========================================================================

    def _build_transport_bar(self):
        self.transport_frame = ctk.CTkFrame(self, fg_color="#181818", corner_radius=8)
        self.transport_frame.grid(row=0, column=0, columnspan=2, sticky="ew", padx=10, pady=(10, 4))

        # --- Row A: Loop Controls, Beat Counter & Export ---
        top_row = ctk.CTkFrame(self.transport_frame, fg_color="transparent")
        top_row.pack(fill="x", padx=10, pady=(8, 4))

        self.loop_play_btn = ctk.CTkButton(
            top_row, text="▶ Start Loop", width=105, height=30,
            fg_color="#1f538d", hover_color="#2968b0", font=("Arial", 11, "bold"),
            command=self.controller_toggle_loop_play
        )
        self.loop_play_btn.pack(side="left", padx=4)

        self.loop_rec_btn = ctk.CTkButton(
            top_row, text="⏺ Overdub Rec", width=115, height=30,
            fg_color="#661111", hover_color="#991111", font=("Arial", 11, "bold"),
            command=self.controller_toggle_loop_record
        )
        self.loop_rec_btn.pack(side="left", padx=4)

        self.undo_loop_btn = ctk.CTkButton(
            top_row, text="↶ Undo Hit", width=85, height=30,
            fg_color="#333333", hover_color="#444444", font=("Arial", 11),
            command=self.controller_undo_overdub
        )
        self.undo_loop_btn.pack(side="left", padx=4)

        self.clear_loop_btn = ctk.CTkButton(
            top_row, text="🗑 Clear Loop", width=95, height=30,
            fg_color="#4a1c1c", hover_color="#6e2929", font=("Arial", 11),
            command=self.controller_clear_loop
        )
        self.clear_loop_btn.pack(side="left", padx=4)

        self.repeat_loop_btn = ctk.CTkButton(
            top_row, text="🔁 Repeat Loop (2x)", width=130, height=30,
            fg_color="#2b4c7e", hover_color="#3b69ad", font=("Arial", 11, "bold"),
            command=self.controller_repeat_loop
        )
        self.repeat_loop_btn.pack(side="left", padx=4)

        # Beat / Bar Readout Display
        self.beat_counter_lbl = ctk.CTkLabel(
            top_row, text="BAR 1 : BEAT 1", width=130,
            font=("Consolas", 14, "bold"), text_color="#00ffcc"
        )
        self.beat_counter_lbl.pack(side="left", padx=14)

        self.loop_progress = ctk.CTkProgressBar(top_row, width=180, height=12, progress_color="#00ffcc")
        self.loop_progress.set(0.0)
        self.loop_progress.pack(side="left", padx=6)

        # Export Buttons (Right Side)
        self.send_seq_btn = ctk.CTkButton(
            top_row, text="↪ Send Loop to Sequencer", width=175, height=30,
            fg_color="#006655", hover_color="#008870", font=("Arial", 11, "bold"),
            command=self.controller_send_loop_to_sequencer
        )
        self.send_seq_btn.pack(side="right", padx=4)

        self.export_wav_btn = ctk.CTkButton(
            top_row, text="💾 Save Loop WAV", width=130, height=30,
            fg_color="#2b4c7e", hover_color="#3b69ad", font=("Arial", 11, "bold"),
            command=self.controller_export_loop_wav
        )
        self.export_wav_btn.pack(side="right", padx=4)

        # --- Row B: Tempo (BPM), Bars, Timing Quantize & Metronome ---
        bottom_row = ctk.CTkFrame(self.transport_frame, fg_color="transparent")
        bottom_row.pack(fill="x", padx=10, pady=(2, 8))

        ctk.CTkLabel(bottom_row, text="Tempo (BPM):", font=("Arial", 11, "bold")).pack(side="left", padx=(4, 4))

        init_bpm = float(self.board_config.get("bpm", 120.0))
        self.bpm_var = ctk.StringVar(value=f"{int(init_bpm)}")
        self.bpm_entry = ctk.CTkEntry(bottom_row, textvariable=self.bpm_var, width=50, height=24, justify="center")
        self.bpm_entry.pack(side="left", padx=2)
        self.bpm_entry.bind("<Return>", self._on_bpm_entry_submit)
        self.bpm_entry.bind("<FocusOut>", self._on_bpm_entry_submit)

        self.bpm_slider = ctk.CTkSlider(
            bottom_row, from_=60, to=200, number_of_steps=140, width=140,
            command=self._on_bpm_slider_move
        )
        self.bpm_slider.set(init_bpm)
        self.bpm_slider.pack(side="left", padx=(4, 14))

        # Loop Length (Bars)
        ctk.CTkLabel(bottom_row, text="Loop Bars:", font=("Arial", 11, "bold")).pack(side="left", padx=(4, 4))
        init_bars = f"{self.board_config.get('bars', 2)} Bars"
        self.bars_menu = ctk.CTkOptionMenu(
            bottom_row, values=["1 Bar", "2 Bars", "4 Bars", "8 Bars", "16 Bars"],
            width=90, height=24, command=lambda _: self._sync_transport_to_engine()
        )
        self.bars_menu.set(init_bars if init_bars in ["1 Bar", "2 Bars", "4 Bars", "8 Bars", "16 Bars"] else "2 Bars")
        self.bars_menu.pack(side="left", padx=(2, 14))

        # Quantize Grid
        ctk.CTkLabel(bottom_row, text="Quantize:", font=("Arial", 11, "bold")).pack(side="left", padx=(4, 4))
        init_q = self.board_config.get("quantize", "1/16")
        self.quantize_menu = ctk.CTkOptionMenu(
            bottom_row, values=["Off", "1/4", "1/8", "1/16", "1/32"],
            width=80, height=24, command=lambda _: self._sync_transport_to_engine()
        )
        self.quantize_menu.set(init_q if init_q in ["Off", "1/4", "1/8", "1/16", "1/32"] else "1/16")
        self.quantize_menu.pack(side="left", padx=(2, 14))

        # Metronome Click Switch
        self.metro_switch = ctk.CTkSwitch(
            bottom_row, text="Metronome Click", font=("Arial", 11),
            progress_color="#00ffcc", command=self._sync_transport_to_engine
        )
        if self.board_config.get("metronome", True):
            self.metro_switch.select()
        self.metro_switch.pack(side="left", padx=8)

        ctk.CTkLabel(bottom_row, text="Sound Pack:", font=("Arial", 11, "bold"), text_color="cyan").pack(side="left", padx=(12, 4))
        self.pack_menu = ctk.CTkOptionMenu(
            bottom_row, values=self._discover_installed_packs(),
            width=145, height=24, fg_color="#1f538d", command=self.controller_load_sound_pack
        )
        self.pack_menu.set("Select Pack...")
        self.pack_menu.pack(side="left", padx=4)

        self.refresh_packs_btn = ctk.CTkButton(
            bottom_row, text="🔄", width=28, height=24,
            fg_color="#333333", hover_color="#444444", font=("Arial", 11),
            command=self.controller_refresh_packs
        )
        self.refresh_packs_btn.pack(side="left", padx=2)

        self.load_pack_btn = ctk.CTkButton(
            bottom_row, text="📂 Load Pack", width=95, height=24,
            fg_color="#2b4c7e", hover_color="#3b69ad", font=("Arial", 11, "bold"),
            command=self.controller_browse_and_load_pack_folder
        )
        self.load_pack_btn.pack(side="left", padx=(2, 2))

        self.save_pack_btn = ctk.CTkButton(
            bottom_row, text="📦 Save Pack", width=95, height=24,
            fg_color="#006655", hover_color="#008870", font=("Arial", 11, "bold"),
            command=self.controller_save_sound_pack
        )
        self.save_pack_btn.pack(side="left", padx=(2, 8))

        self.account_btn = ctk.CTkButton(
            bottom_row, text="👤 Sign In", width=95, height=24,
            fg_color="#3b3b58", hover_color="#4f4f75", font=("Arial", 11, "bold"),
            command=self.controller_open_account_dialog
        )
        self.account_btn.pack(side="left", padx=(2, 2))

        self.redeem_key_btn = ctk.CTkButton(
            bottom_row, text="🔑 Key", width=65, height=24,
            fg_color="#6b4c1e", hover_color="#8f6628", font=("Arial", 11, "bold"),
            command=self.controller_redeem_product_key
        )
        self.redeem_key_btn.pack(side="left", padx=(2, 8))

        ctk.CTkLabel(bottom_row, text="Grid:", font=("Arial", 11, "bold"), text_color="cyan").pack(side="left", padx=(6, 4))
        self.grid_mode_menu = ctk.CTkOptionMenu(
            bottom_row, values=["3x3", "Full (36)"],
            width=95, height=24, fg_color="#2b4c7e", command=self.controller_change_grid_mode
        )
        self.grid_mode_menu.set(self.grid_mode)
        self.grid_mode_menu.pack(side="left", padx=4)

        self.numlock_badge_btn = ctk.CTkButton(
            bottom_row, text="🔢 NumLock: ON (Bank A)", width=155, height=24,
            fg_color="#1f538d", hover_color="#2968b0", font=("Arial", 10, "bold"),
            command=self.controller_toggle_numlock_bank
        )
        self.numlock_badge_btn.pack(side="left", padx=4)

        self.beat_pos_lbl = ctk.CTkLabel(
            bottom_row, text="Beat: Stopped", font=("Consolas", 11, "bold"), text_color="#00ffcc"
        )
        self.beat_pos_lbl.pack(side="right", padx=(6, 8))

        ctk.CTkLabel(
            bottom_row,
            text="Tip: Left-Click or press Hotkey to Play/Record Pad  •  Right-Click Pad to Configure",
            font=("Arial", 10), text_color="gray"
        ).pack(side="right", padx=6)

    # ================================================================================================================
    # 2. DYNAMIC PAD MATRIX (3x3 NUMPAD & STAGGERED FULL-40 KEYBOARD), INSPECTOR & COMPOSER, MOUSE GESTURE BINDINGS
    # ================================================================================================================
    
    def rebind_controls(self):
        """Applies user-configured Soundboard mouse gestures from InputBindingsEngine."""
        inspect_spec = self.bindings_engine.get_mouse_spec("soundboard_mouse", "inspect_pad")
        bend_spec = self.bindings_engine.get_mouse_spec("soundboard_mouse", "quick_pitch_drag")

        slot_offset = 9 if (self.grid_mode == "3x3" and self.numlock_bank_b) else 0
        for btn_i, btn in enumerate(self.buttons):
            actual_slot = btn_i if self.grid_mode == "Full (36)" else (btn_i + slot_offset)

            if inspect_spec.get("event"):
                btn.bind(inspect_spec["event"], lambda e, idx=actual_slot: self._on_pad_secondary_press(e, idx))
            if bend_spec.get("motion"):
                btn.bind(bend_spec["motion"], lambda e, idx=actual_slot: self._on_pad_pitch_drag(e, idx))
            if bend_spec.get("release"):
                btn.bind(bend_spec["release"], lambda e, idx=actual_slot: self._on_pad_pitch_release(e, idx))

    def _on_pad_secondary_press(self, event, slot_idx: int):
        self._pitch_drag_start_y = event.y
        self._pitch_drag_moved = False
        self.controller_select_slot(slot_idx)

    def _on_pad_pitch_drag(self, event, slot_idx: int):
        dy = getattr(self, "_pitch_drag_start_y", event.y) - event.y
        if abs(dy) < 6:
            return
        self._pitch_drag_moved = True
        new_pitch = max(-12.0, min(12.0, round(dy / 8.0)))
        self.pitch_slider.set(new_pitch)
        self.pitch_lbl.configure(text=f"Pitch Shift: {new_pitch:+.1f} st")

    def _on_pad_pitch_release(self, event, slot_idx: int):
        if getattr(self, "_pitch_drag_moved", False):
            self._pitch_drag_moved = False
            self.controller_save_slot_config()

    def _get_grid_dimensions(self) -> tuple[int, int, int]:
        """Returns (rows, cols, total_pads) for the active grid_mode."""
        if self.grid_mode == "Full (36)":
            return 4, 10, len(PHYSICAL_40_KEYS)
        return 3, 3, 9

    def _build_soundboard_grid(self):
        if hasattr(self, "grid_frame") and self.grid_frame.winfo_exists():
            self.grid_frame.destroy()

        self.grid_frame = ctk.CTkFrame(self, fg_color="transparent")
        self.grid_frame.grid(row=1, column=0, sticky="nsew", padx=10, pady=(4, 4))

        self.buttons = []

        if self.grid_mode == "Full (36)":
            # Staggered 4-row x 10-col physical QWERTY layout with left/right hand split & finger-zone borders
            stagger_px = [0, 16, 30, 46]
            for r_idx, row_specs in enumerate(self.keyboard_engine.get_rows()):
                row_frame = ctk.CTkFrame(self.grid_frame, fg_color="transparent")
                row_frame.pack(fill="both", expand=True, padx=(stagger_px[r_idx], 0), pady=3)

                for spec in row_specs:
                    actual_slot = spec.slot_idx
                    right_pad = 16 if spec.split_after else 2
                    btn = ctk.CTkButton(
                        row_frame,
                        text="",
                        font=("Arial", 10, "bold"),
                        height=72,
                        corner_radius=8,
                        border_width=3 if spec.is_home_bump else 2,
                        border_color=spec.finger_color,
                        fg_color="#222222",
                        hover_color="#2d4a77",
                        command=lambda idx=actual_slot: self.controller_trigger_slot(idx)
                    )
                    btn.pack(side="left", fill="both", expand=True, padx=(2, right_pad))
                    btn.bind("<Button-3>", lambda e, idx=actual_slot: self.controller_select_slot(idx))
                    self.buttons.append(btn)
                    self._refresh_pad_button_text(actual_slot)
            return

        # Standard 3x3 Numpad Matrix (Bank A = 0..8, Bank B = 9..17)
        rows, cols, total_pads = self._get_grid_dimensions()
        slot_offset = 9 if self.numlock_bank_b else 0

        for i in range(total_pads):
            actual_slot = i + slot_offset
            row = i // cols
            col = i % cols

            btn = ctk.CTkButton(
                self.grid_frame,
                text="",
                font=("Arial", 13, "bold"),
                height=100,
                corner_radius=8,
                border_width=2,
                border_color="#333333",
                fg_color="#222222",
                hover_color="#2d4a77",
                command=lambda idx=actual_slot: self.controller_trigger_slot(idx)
            )
            btn.grid(row=row, column=col, sticky="nsew", padx=4, pady=4)
            btn.bind("<Button-3>", lambda e, idx=actual_slot: self.controller_select_slot(idx))

            self.grid_frame.rowconfigure(row, weight=1)
            self.grid_frame.columnconfigure(col, weight=1)
            self.buttons.append(btn)
            self._refresh_pad_button_text(actual_slot)

    def _is_os_numlock_on(self) -> bool:
        """Reads hardware Num Lock toggle state on Windows (VK_NUMLOCK = 0x90)."""
        try:
            return bool(ctypes.windll.user32.GetKeyState(0x90) & 1)
        except Exception:
            return not self.numlock_bank_b

    def controller_toggle_numlock_bank(self):
        """Manually toggles between Bank A (Slots 0-8) and Bank B (Slots 9-17) in 3x3 mode."""
        if self.grid_mode != "3x3":
            return
        self.numlock_bank_b = not self.numlock_bank_b
        self._apply_numlock_bank_ui()

    def _apply_numlock_bank_ui(self):
        if self.numlock_badge_btn is not None:
            if self.grid_mode != "3x3":
                self.numlock_badge_btn.configure(text="⌨ Physical 40 Keyboard", fg_color="#2b4c7e")
            elif self.numlock_bank_b:
                self.numlock_badge_btn.configure(text="🔢 NumLock: OFF (Bank B)", fg_color="#6b4c1e")
            else:
                self.numlock_badge_btn.configure(text="🔢 NumLock: ON (Bank A)", fg_color="#1f538d")
        if self.grid_mode == "3x3":
            self._build_soundboard_grid()
            slot_offset = 9 if self.numlock_bank_b else 0
            self.controller_select_slot(slot_offset)

    def controller_change_grid_mode(self, new_mode: str):
        """Switches cleanly between 3x3 Numpad mode and Staggered Full (40-key) Keyboard mode."""
        if new_mode not in ("3x3", "Full (36)"):
            new_mode = "3x3"
        self.grid_mode = new_mode
        self.config_loader.data["hotkey_board"]["grid_mode"] = new_mode
        self.config_loader.save_config()

        if new_mode != "3x3":
            self.numlock_bank_b = False
        if self.numlock_badge_btn is not None:
            if new_mode != "3x3":
                self.numlock_badge_btn.configure(text="⌨ Physical 40 Keyboard", fg_color="#2b4c7e")
            else:
                self.numlock_bank_b = not self._is_os_numlock_on()
                self.numlock_badge_btn.configure(
                    text="🔢 NumLock: OFF (Bank B)" if self.numlock_bank_b else "🔢 NumLock: ON (Bank A)",
                    fg_color="#6b4c1e" if self.numlock_bank_b else "#1f538d"
                )

        current_pack = self.pack_menu.get() if hasattr(self, "pack_menu") else "Starter_Pack"
        updated_packs = self._discover_installed_packs()
        if hasattr(self, "pack_menu"):
            self.pack_menu.configure(values=updated_packs)

        self._build_soundboard_grid()
        _, _, total_pads = self._get_grid_dimensions()
        if hasattr(self, "slot_selector"):
            self.slot_selector.configure(values=[f"Pad {i + 1}" for i in range(total_pads)])

        target_pack = current_pack if current_pack in updated_packs and current_pack != "Select Pack..." else "Starter_Pack"
        if target_pack in updated_packs:
            self.pack_menu.set(target_pack)
            self.controller_load_sound_pack(target_pack)
        else:
            slot_offset = 9 if (self.grid_mode == "3x3" and self.numlock_bank_b) else 0
            self.controller_select_slot(slot_offset)

    def _build_editor_panel(self):
        self.editor_frame = ctk.CTkFrame(self, corner_radius=10, fg_color="#181818")
        self.editor_frame.grid(row=1, column=1, sticky="nsew", padx=(0, 10), pady=(4, 10))

        self.editor_title = ctk.CTkLabel(
            self.editor_frame, text="Pad 1 Inspector", font=("Arial", 16, "bold"), text_color="cyan"
        )
        self.editor_title.pack(pady=(10, 4))

        _, _, init_total_pads = self._get_grid_dimensions()
        self.slot_selector = ctk.CTkOptionMenu(
            self.editor_frame,
            values=[f"Pad {i + 1}" for i in range(init_total_pads)],
            command=lambda val: self.controller_select_slot(int(val.split(" ")[1]) - 1),
            height=24
        )
        self.slot_selector.pack(fill="x", padx=15, pady=(0, 6))

        # 1. Audio Sample File Browser
        ctk.CTkLabel(self.editor_frame, text="Instrument / Sample File:", font=("Arial", 11, "bold")).pack(anchor="w", padx=15)
        sample_row = ctk.CTkFrame(self.editor_frame, fg_color="transparent")
        sample_row.pack(fill="x", padx=15, pady=(2, 4))

        self.sample_entry = ctk.CTkEntry(sample_row, placeholder_text="No audio sample loaded...", height=24)
        self.sample_entry.pack(side="left", fill="x", expand=True, padx=(0, 6))

        ctk.CTkButton(
            sample_row, text="📂 Browse", width=75, height=24, fg_color="#2b4c7e",
            command=self.controller_browse_sample
        ).pack(side="right")

        # 2. Button Label & Hotkey Keybind
        meta_row = ctk.CTkFrame(self.editor_frame, fg_color="transparent")
        meta_row.pack(fill="x", padx=15, pady=(2, 4))

        lbl_col = ctk.CTkFrame(meta_row, fg_color="transparent")
        lbl_col.pack(side="left", fill="x", expand=True, padx=(0, 4))
        ctk.CTkLabel(lbl_col, text="Pad Label:", font=("Arial", 10)).pack(anchor="w")
        self.label_entry = ctk.CTkEntry(lbl_col, placeholder_text="808 Kick", height=24)
        self.label_entry.pack(fill="x")

        key_col = ctk.CTkFrame(meta_row, fg_color="transparent", width=95)
        key_col.pack(side="right")
        ctk.CTkLabel(key_col, text="Hotkey:", font=("Arial", 10)).pack(anchor="w")
        self.hotkey_entry = ctk.CTkEntry(key_col, placeholder_text="kp_7 / q", width=95, height=24)
        self.hotkey_entry.pack(fill="x")

        # 3. Pitch Shift Slider (-12 to +12 Semitones)
        self.pitch_lbl = ctk.CTkLabel(self.editor_frame, text="Pitch Shift: 0.0 st", font=("Arial", 11))
        self.pitch_lbl.pack(anchor="w", padx=15)
        self.pitch_slider = ctk.CTkSlider(
            self.editor_frame, from_=-12, to=12, number_of_steps=24,
            command=lambda val: self.pitch_lbl.configure(text=f"Pitch Shift: {float(val):+.1f} st")
        )
        self.pitch_slider.set(0)
        self.pitch_slider.pack(fill="x", padx=15, pady=(1, 4))

        # 4. Bass & Treble Tone Sliders + Dedicated Reset EQ Button
        eq_hdr = ctk.CTkFrame(self.editor_frame, fg_color="transparent")
        eq_hdr.pack(fill="x", padx=15, pady=(2, 0))
        self.bass_lbl = ctk.CTkLabel(eq_hdr, text="Bass EQ: +0 dB", font=("Arial", 11))
        self.bass_lbl.pack(side="left")

        ctk.CTkButton(
            eq_hdr, text="↺ Reset EQ", width=78, height=20,
            fg_color="#3b3b58", hover_color="#52527a", font=("Arial", 10, "bold"),
            command=self.controller_reset_slot_eq
        ).pack(side="right")

        self.bass_slider = ctk.CTkSlider(
            self.editor_frame, from_=-12, to=12, number_of_steps=24,
            command=lambda val: self.bass_lbl.configure(text=f"Bass EQ: {int(val):+d} dB")
        )
        self.bass_slider.set(0)
        self.bass_slider.pack(fill="x", padx=15, pady=(1, 4))

        self.treble_lbl = ctk.CTkLabel(self.editor_frame, text="Treble EQ: +0 dB", font=("Arial", 11))
        self.treble_lbl.pack(anchor="w", padx=15)
        self.treble_slider = ctk.CTkSlider(
            self.editor_frame, from_=-12, to=12, number_of_steps=24,
            command=lambda val: self.treble_lbl.configure(text=f"Treble EQ: {int(val):+d} dB")
        )
        self.treble_slider.set(0)
        self.treble_slider.pack(fill="x", padx=15, pady=(1, 4))

        # 5. Pad Level / Volume Slider (0% to 150%)
        self.vol_lbl = ctk.CTkLabel(self.editor_frame, text="Pad Volume: 100%", font=("Arial", 11))
        self.vol_lbl.pack(anchor="w", padx=15)
        self.vol_slider = ctk.CTkSlider(
            self.editor_frame, from_=0, to=150, number_of_steps=30,
            command=lambda val: self.vol_lbl.configure(text=f"Pad Volume: {int(val)}%")
        )
        self.vol_slider.set(100)
        self.vol_slider.pack(fill="x", padx=15, pady=(1, 4))

        # 6. Choke / Cut Self Switch
        self.choke_switch = ctk.CTkSwitch(
            self.editor_frame, text="Cut Self on Retrigger (808 / Hi-Hat)", font=("Arial", 11)
        )
        self.choke_switch.pack(anchor="w", padx=15, pady=(2, 4))

        # 7. Action Buttons + Scoped Riff Stretch Slider
        btn_row = ctk.CTkFrame(self.editor_frame, fg_color="transparent")
        btn_row.pack(side="bottom", fill="x", padx=15, pady=8)

        top_btn_row = ctk.CTkFrame(btn_row, fg_color="transparent")
        top_btn_row.pack(fill="x", pady=(0, 4))

        ctk.CTkButton(
            top_btn_row, text="🔊 Test Pad", fg_color="#333333", hover_color="#444444", height=26,
            command=lambda: self.controller_trigger_slot(self.selected_button_index)
        ).pack(side="left", fill="x", expand=True, padx=(0, 4))

        ctk.CTkButton(
            top_btn_row, text="↺ Reset All", fg_color="#4a2c2c", hover_color="#6e3b3b", height=26,
            command=self.controller_reset_slot_tweaks
        ).pack(side="right", fill="x", expand=True, padx=(4, 0))

        self.save_config_btn = ctk.CTkButton(
            btn_row, text="✔ Apply & Bake Temp Audio",
            command=self.controller_save_slot_config,
            fg_color="teal", hover_color="#006666", height=28, font=("Arial", 11, "bold")
        )
        self.save_config_btn.pack(fill="x", pady=(0, 4))

        self.promote_vault_btn = ctk.CTkButton(
            btn_row, text="💾 Save Audio to Vault",
            command=self.controller_promote_selected_temp_tweak,
            fg_color="#2b4c7e", hover_color="#3b69ad", height=26, font=("Arial", 11, "bold")
        )
        self.promote_vault_btn.pack(fill="x", pady=(0, 6))

        # Riff Stretch Slider + Scope Toggle (1 Key vs All Loop Keys)
        stretch_hdr = ctk.CTkFrame(btn_row, fg_color="transparent")
        stretch_hdr.pack(fill="x")
        self.dur_lbl = ctk.CTkLabel(
            stretch_hdr, text="Riff Stretch: Original", font=("Arial", 10, "bold"), text_color="#00ffcc"
        )
        self.dur_lbl.pack(side="left")

        self.stretch_scope_switch = ctk.CTkSwitch(
            stretch_hdr, text="All Keys", font=("Arial", 10), progress_color="#00ffcc", width=70
        )
        self.stretch_scope_switch.pack(side="right")

        self.dur_slider = ctk.CTkSlider(
            btn_row, from_=0, to=50, number_of_steps=50,
            command=self._on_duration_slider_move
        )
        self.dur_slider.set(0)
        self.dur_slider.pack(fill="x", pady=(2, 0))

    def _build_song_composer_bar(self):
        """Constructs the bottom Text-to-Beat Song Composer bar."""
        self.composer_frame = ctk.CTkFrame(self, fg_color="#181818", corner_radius=8)
        self.composer_frame.grid(row=2, column=0, columnspan=2, sticky="ew", padx=10, pady=(2, 10))

        header_row = ctk.CTkFrame(self.composer_frame, fg_color="transparent")
        header_row.pack(fill="x", padx=12, pady=(6, 2))

        ctk.CTkLabel(
            header_row,
            text="🎼 Text-to-Song Sequencer  (Grouped keys = Play Together [Chord/Stack]  •  Space / '-' = Timing Step Gap)",
            font=("Arial", 11, "bold"), text_color="#00ffcc"
        ).pack(side="left")

        self.append_keys_switch = ctk.CTkSwitch(
            header_row, text="✍ Capture Pad Hits to Text", font=("Arial", 10), progress_color="orange"
        )
        self.append_keys_switch.pack(side="right", padx=6)

        input_row = ctk.CTkFrame(self.composer_frame, fg_color="transparent")
        input_row.pack(fill="x", padx=12, pady=(2, 8))

        self.song_script_entry = ctk.CTkEntry(
            input_row,
            font=("Consolas", 13, "bold"),
            height=32,
            placeholder_text="Type keys here: e.g.  7[home] 8 [up] 9[pgdn]   (grouped keys play together, space steps forward)"
        )
        self.song_script_entry.pack(side="left", fill="x", expand=True, padx=(0, 8))
        init_script = self.board_config.get("song_script", "qez e we e qez qez we e")
        if init_script:
            self.song_script_entry.insert(0, init_script)

        # Persist text edits without overwriting a live 3x3 overdub loop
        self.song_script_entry.bind("<FocusOut>", lambda e: self._save_song_script_only())

        ctk.CTkButton(
            input_row, text="▶ Play Written Song", width=150, height=32,
            fg_color="#1f538d", hover_color="#2968b0", font=("Arial", 11, "bold"),
            command=lambda: self.controller_play_song_script(clear_existing=True)
        ).pack(side="left", padx=4)

        ctk.CTkButton(
            input_row, text="➕ Layer Text to Loop", width=150, height=32,
            fg_color="#006655", hover_color="#008870", font=("Arial", 11, "bold"),
            command=lambda: self.controller_play_song_script(clear_existing=False)
        ).pack(side="left", padx=4)

        ctk.CTkButton(
            input_row, text="✖ Clear Text", width=90, height=32,
            fg_color="#4a1c1c", hover_color="#6e2929", font=("Arial", 11),
            command=self._clear_song_script_and_refresh
        ).pack(side="left", padx=(4, 0))

    def _save_song_script_only(self):
        """Persists the song script text without overwriting active loop audio."""
        self.config_loader.data["hotkey_board"]["song_script"] = self.song_script_entry.get()
        self.config_loader.save_config()

    def _clear_song_script_and_refresh(self):
        """Clears the song script entry without wiping a live 3x3 overdub loop."""
        if self.append_keys_switch.get() == 0:
            self.song_script_entry.delete(0, "end")
            self._save_song_script_only()
        else:
            self.beat_engine.clear_loop()
        

    def _build_text_to_song_keymap(self) -> dict:
        """Maps Bank A/B tokens in 3x3 mode and all 40 QWERTY keys in Full keyboard mode."""
        key_map = {}
        if self.grid_mode == "3x3":
            bank_a_tokens = ["7", "8", "9", "4", "5", "6", "1", "2", "3"]
            bank_b_tokens = ["home", "up", "pgup", "left", "clear", "right", "end", "down", "pgdn"]
            for i in range(9):
                key_map[bank_a_tokens[i]] = self._get_slot_dict(i)
                key_map[bank_b_tokens[i]] = self._get_slot_dict(9 + i)
            return key_map

        for i in range(len(PHYSICAL_40_KEYS)):
            info = self._get_slot_dict(i)
            k = self._get_qwerty_36_key(i)
            if k:
                key_map[k] = info
        return key_map

    def _refresh_live_script_loop(self):
        """
        If a playback loop is currently running, recompiles the updated song_script_entry
        directly into the active loop buffer so new manual text edits play on the next pass.
        """
        if not self.beat_engine.is_running:
            return

        script = self.song_script_entry.get()
        self.config_loader.data["hotkey_board"]["song_script"] = script
        self.config_loader.save_config()

        if not script.strip():
            self.beat_engine.clear_loop()
            return

        self.beat_engine.compile_text_sequence_to_loop(
            script_text=script,
            key_to_slot_map=self._build_text_to_song_keymap(),
            clear_existing=True,
            record_undo=False
        )

    def controller_play_song_script(self, clear_existing: bool = True):
        """Compiles the text box string into the BeatEngine loop buffer and starts playback."""
        script = self.song_script_entry.get()
        self.config_loader.data["hotkey_board"]["song_script"] = script
        self.config_loader.save_config()

        self._sync_transport_to_engine()

        notes_count = self.beat_engine.compile_text_sequence_to_loop(
            script_text=script,
            key_to_slot_map=self._build_text_to_song_keymap(),
            clear_existing=clear_existing
        )

        if notes_count > 0:
            self.beat_engine.start_loop(record_overdub=False)
            self.loop_play_btn.configure(text="⏹ Stop Loop", fg_color="#d97736", hover_color="#e68a00")
        else:
            messagebox.showwarning(
                "No Matching Keys",
                "None of the characters in your song text matched an active pad with a loaded audio sample.",
                parent=self
            )

    # =========================================================================
    # 3. DUAL-CONTROLLER KEYBIND RESOLVERS & BEAT ENGINE WIRING
    # =========================================================================

    def _get_numpad_3x3_key(self, slot_idx: int) -> str:
        """Controller 1: Dedicated 18-key Numpad binding (Bank A: NumLock ON, Bank B: NumLock OFF)."""
        if 0 <= slot_idx < len(NUMPAD_3X3_KEYS):
            return NUMPAD_3X3_KEYS[slot_idx]
        return ""

    def _get_qwerty_36_key(self, slot_idx: int) -> str:
        """Controller 2: Dedicated 40-key QWERTY binding for Full keyboard & Text-to-Song."""
        info = self.slots_data.get(f"slot_{slot_idx}", {})
        custom = info.get("hotkey", "").strip().lower()
        if custom and custom not in NUMPAD_3X3_KEYS:
            return custom
        return PHYSICAL_40_KEYS[slot_idx] if 0 <= slot_idx < len(PHYSICAL_40_KEYS) else ""

    def _get_effective_hotkey(self, slot_idx: int) -> str:
        """Pulls from the 3x3 Numpad controller when in 3x3 mode, or the QWERTY controller otherwise."""
        if self.grid_mode == "3x3":
            return self._get_numpad_3x3_key(slot_idx)
        return self._get_qwerty_36_key(slot_idx)

    def _on_duration_slider_move(self, val):
        """Stretches sample duration ('riff' elongation) for 1 selected pad or all loop pads."""
        sec = int(val) / 10.0
        idx = self.selected_button_index
        scope_all = bool(self.stretch_scope_switch.get() == 1)

        if sec <= 0.05:
            self.dur_lbl.configure(text="Riff Stretch: Original")
        else:
            scope_tag = "All Keys" if scope_all else f"Pad {idx + 1}"
            self.dur_lbl.configure(text=f"Riff Stretch: {sec:.1f}s ({scope_tag})")

        self.beat_engine.apply_riff_stretch_to_loop(
            target_duration=sec,
            scope_all_pads=scope_all,
            selected_slot_idx=idx,
            slot_configs=self.slots_data
        )

        target_indices = range(len(PHYSICAL_40_KEYS)) if scope_all else [idx]
        slots_cfg = self.config_loader.data["hotkey_board"].setdefault("slots", {})
        for s_idx in target_indices:
            if f"slot_{s_idx}" in slots_cfg:
                slots_cfg[f"slot_{s_idx}"]["duration"] = float(sec)
        self.config_loader.save_config()
        self.slots_data = self.config_loader.get_hotkey_board_config().get("slots", {})

        for s_idx in target_indices:
            self._refresh_pad_button_text(s_idx)

    def _get_slot_dict(self, index: int) -> dict:
        default_key = PHYSICAL_40_KEYS[index] if index < len(PHYSICAL_40_KEYS) else ""
        return self.slots_data.get(f"slot_{index}", {
            "label": f"Pad {index + 1}",
            "hotkey": default_key,
            "sample": "",
            "base_sample": "",
            "pitch": 0.0,
            "bass": 0.0,
            "treble": 0.0,
            "duration": 0.0,
            "volume": 1.0,
            "choke": False
        })

    def _refresh_pad_button_text(self, index: int):
        info = self._get_slot_dict(index)
        label = info.get("label", f"Pad {index + 1}")
        sample = info.get("sample", "")
        pitch = float(info.get("pitch", 0.0))
        bass = float(info.get("bass", 0.0))
        treble = float(info.get("treble", 0.0))

        sample_name = os.path.basename(sample) if sample else "Unassigned"
        if len(sample_name) > 20:
            sample_name = sample_name[:17] + "..."

        mods = []
        if abs(pitch) >= 0.5:
            mods.append(f"P{pitch:+.0f}")
        if abs(bass) >= 0.5:
            mods.append(f"B{bass:+.0f}")
        if abs(treble) >= 0.5:
            mods.append(f"T{treble:+.0f}")
        dur = float(info.get("duration", 0.0))
        if dur > 0.05:
            mods.append(f"{dur:.1f}s")
        mod_str = f" [{' '.join(mods)}]" if mods else ""

        slot_offset = 9 if (self.grid_mode == "3x3" and self.numlock_bank_b) else 0
        btn_idx = index - slot_offset

        if self.grid_mode == "3x3" and 0 <= btn_idx < 9:
            np_on_labels = ["NP7", "NP8", "NP9", "NP4", "NP5", "NP6", "NP1", "NP2", "NP3"]
            np_off_labels = ["Home", "Up", "PgUp", "Left", "Clear(5)", "Right", "End", "Down", "PgDn"]
            if self.numlock_bank_b:
                key_badge = f"[{np_off_labels[btn_idx]} • B]"
            else:
                key_badge = f"[{np_on_labels[btn_idx]} • A]"
        else:
            q_key = self._get_qwerty_36_key(index).upper()
            key_badge = f"[{q_key}]" if q_key else "[No Key]"

        display_text = f"{label}  {key_badge}\n{sample_name}{mod_str}"
        has_file = bool(sample and os.path.exists(sample))
        base_color = "#1e3d59" if has_file else "#222222"

        if 0 <= btn_idx < len(self.buttons):
            self.buttons[btn_idx].configure(text=display_text, fg_color=base_color)

    def _preload_all_slot_samples(self):
        for i in range(len(PHYSICAL_40_KEYS)):
            info = self._get_slot_dict(i)
            sample_path = info.get("sample", "")
            dur = float(info.get("duration", 0.0))
            if sample_path and os.path.exists(sample_path):
                self.beat_engine.live_stretch_pad_sample(sample_path, dur)

    def _get_active_packs_root(self) -> tuple[str, str, int]:
        """Returns (abs_packs_root, grid_folder_name, total_pads) for the current grid_mode."""
        if self.grid_mode == "Full (36)":
            grid_folder, total_pads = "Full_36", len(PHYSICAL_40_KEYS)
        else:
            grid_folder, total_pads = "3x3", 9
        packs_root = os.path.join(os.getcwd(), "Vault", "Presets", grid_folder, "Packs")
        os.makedirs(packs_root, exist_ok=True)
        return packs_root, grid_folder, total_pads

    def _auto_build_manifest_for_manual_folder(self, pack_name: str, pack_dir: str) -> bool:
        valid_exts = (".wav", ".mp3", ".flac", ".ogg")
        audio_files = sorted([
            f for f in os.listdir(pack_dir)
            if os.path.isfile(os.path.join(pack_dir, f)) and f.lower().endswith(valid_exts)
        ])
        if not audio_files:
            return False

        _, grid_folder, total_pads = self._get_active_packs_root()
        slots = {}
        for i in range(total_pads):
            if i < len(audio_files):
                fname = audio_files[i]
                rel_path = os.path.join("Vault", "Presets", grid_folder, "Packs", pack_name, fname).replace("\\", "/")
                clean_label = os.path.splitext(fname)[0].replace("_", " ").replace("-", " ").title()[:16]
            else:
                rel_path = ""
                clean_label = f"Pad {i + 1}"

            slots[f"slot_{i}"] = {
                "label": clean_label,
                "hotkey": PHYSICAL_40_KEYS[i] if i < len(PHYSICAL_40_KEYS) else "",
                "sample": rel_path,
                "base_sample": rel_path,
                "pitch": 0.0,
                "bass": 0.0,
                "treble": 0.0,
                "volume": 1.0,
                "choke": False
            }

        manifest = {
            "pack_name": pack_name,
            "grid_mode": self.grid_mode,
            "pad_count": total_pads,
            "bpm": 120.0,
            "slots": slots
        }
        manifest_path = os.path.join(pack_dir, "pack_manifest.json")
        try:
            with open(manifest_path, "w", encoding="utf-8") as f:
                json.dump(manifest, f, indent=4)
            return True
        except Exception as e:
            print(f"[PackScanner] Failed to index manual folder '{pack_name}': {e}")
            return False

    def _discover_installed_packs(self) -> list[str]:
        """Scans Vault/Presets/<grid_dir>/Packs/ for built-in and manual packs."""
        packs_root, _, _ = self._get_active_packs_root()

        try:
            from core.pack_generator import build_all_expansion_packs
            tier_status = self.auth_manager.get_tier_status()
            build_all_expansion_packs(
                self.grid_mode,
                unlocked_packs=self.auth_manager.get_unlocked_packs(),
                master_key_active=tier_status["full_catalog"]
            )
        except Exception as e:
            print(f"Pack plugin sync warning: {e}")

        found: list[str] = []
        for entry in sorted(os.listdir(packs_root)):
            pack_dir = os.path.join(packs_root, entry)
            if os.path.isdir(pack_dir):
                found.append(entry)

        try:
            from core.pack_generator import discover_pack_plugins
            tier_status = self.auth_manager.get_tier_status()
            if not tier_status["full_catalog"]:
                unlocked = self.auth_manager.get_unlocked_packs()
                for plugin_name in sorted(discover_pack_plugins().keys()):
                    if plugin_name not in unlocked and plugin_name not in found:
                        found.append(f"🔒 {plugin_name}")
        except Exception as e:
            print(f"Locked pack listing warning: {e}")

        return ["Select Pack..."] + found

    def controller_refresh_packs(self):
        current = self.pack_menu.get()
        updated = self._discover_installed_packs()
        self.pack_menu.configure(values=updated)
        if current in updated:
            self.pack_menu.set(current)
        else:
            self.pack_menu.set("Select Pack...")

    def controller_open_account_dialog(self):
        if self.auth_manager.current_user:
            tier_status = self.auth_manager.get_tier_status()
            is_admin = self.auth_manager.is_admin

            win = ctk.CTkToplevel(self)
            win.title("Aurras Account & Admin Console" if is_admin else "Aurras Account Session")
            win.geometry("430x460" if is_admin else "360x240")
            win.resizable(False, False)
            win.transient(self.winfo_toplevel())
            win.grab_set()

            header_color = "#ffcc00" if is_admin else "cyan"
            ctk.CTkLabel(
                win,
                text=f"{'👑' if is_admin else '👤'} {self.auth_manager.current_user}",
                font=("Arial", 16, "bold"),
                text_color=header_color
            ).pack(pady=(14, 2))

            ctk.CTkLabel(
                win,
                text=f"Active Tier: {tier_status['display_name']}",
                font=("Arial", 11, "bold"),
                text_color="#00ffcc"
            ).pack(pady=(0, 8))

            if is_admin:
                admin_box = ctk.CTkFrame(win, fg_color="#1c1c28", corner_radius=8, border_width=1, border_color="#8f6628")
                admin_box.pack(fill="x", padx=16, pady=(4, 10))

                ctk.CTkLabel(
                    admin_box,
                    text="🔑 Admin Product Key Generator",
                    font=("Arial", 13, "bold"),
                    text_color="#ffcc00"
                ).pack(pady=(8, 4))

                from core.pack_generator import discover_pack_plugins
                pack_names = [p for p in discover_pack_plugins().keys() if p != "Starter_Pack"] or ["808_Sub_Beats"]

                type_row = ctk.CTkFrame(admin_box, fg_color="transparent")
                type_row.pack(fill="x", padx=12, pady=4)
                ctk.CTkLabel(type_row, text="License Type:", width=95, anchor="w", font=("Arial", 11)).pack(side="left")
                key_type_menu = ctk.CTkOptionMenu(
                    type_row,
                    values=["Individual Pack", "30-Day Subscription", "Lifetime Pro"],
                    width=210,
                    height=26
                )
                key_type_menu.set("Individual Pack")
                key_type_menu.pack(side="right")

                pack_row = ctk.CTkFrame(admin_box, fg_color="transparent")
                pack_row.pack(fill="x", padx=12, pady=4)
                ctk.CTkLabel(pack_row, text="Target Pack:", width=95, anchor="w", font=("Arial", 11)).pack(side="left")
                target_pack_menu = ctk.CTkOptionMenu(pack_row, values=pack_names, width=210, height=26)
                target_pack_menu.set(pack_names[0])
                target_pack_menu.pack(side="right")

                user_row = ctk.CTkFrame(admin_box, fg_color="transparent")
                user_row.pack(fill="x", padx=12, pady=4)
                ctk.CTkLabel(user_row, text="Customer User:", width=95, anchor="w", font=("Arial", 11)).pack(side="left")
                cust_user_entry = ctk.CTkEntry(user_row, placeholder_text="e.g., Rocky", width=135, height=26)
                cust_user_entry.insert(0, self.auth_manager.current_user)
                cust_user_entry.pack(side="left", padx=(4, 4))

                nonce_entry = ctk.CTkEntry(user_row, placeholder_text="M01", width=65, height=26)
                nonce_entry.insert(0, "M01")
                nonce_entry.pack(side="right")

                generated_key_entry = ctk.CTkEntry(
                    admin_box,
                    font=("Consolas", 12, "bold"),
                    justify="center",
                    height=30,
                    text_color="#00ffcc"
                )
                generated_key_entry.pack(fill="x", padx=12, pady=(8, 6))

                def _generate_and_copy():
                    k_type = key_type_menu.get()
                    if k_type == "Individual Pack":
                        code = self.auth_manager.generate_pack_key(target_pack_menu.get())
                    elif k_type == "30-Day Subscription":
                        u_name = cust_user_entry.get().strip() or self.auth_manager.current_user or "USER"
                        n_code = nonce_entry.get().strip() or "M01"
                        code = self.auth_manager.generate_subscription_key(u_name, n_code)
                    else:
                        u_name = cust_user_entry.get().strip() or self.auth_manager.current_user or "USER"
                        code = self.auth_manager.generate_lifetime_key(u_name)

                    generated_key_entry.delete(0, "end")
                    generated_key_entry.insert(0, code)
                    self.clipboard_clear()
                    self.clipboard_append(code)

                ctk.CTkButton(
                    admin_box,
                    text="⚡ Generate & Copy Product Key",
                    fg_color="#8f6628",
                    hover_color="#b38032",
                    font=("Arial", 11, "bold"),
                    height=28,
                    command=_generate_and_copy
                ).pack(fill="x", padx=12, pady=(2, 10))
                _generate_and_copy()
            else:
                owned_list = ", ".join(sorted(self.auth_manager.get_unlocked_packs()))
                ctk.CTkLabel(
                    win,
                    text=f"Unlocked Packs:\n{owned_list}",
                    font=("Arial", 11),
                    text_color="lightgray",
                    wraplength=310
                ).pack(pady=(6, 12))

            def _do_logout():
                self.auth_manager.logout()
                self.account_btn.configure(text="👤 Sign In", fg_color="#3b3b58")
                self.controller_refresh_packs()
                win.destroy()

            btn_footer = ctk.CTkFrame(win, fg_color="transparent")
            btn_footer.pack(side="bottom", fill="x", padx=16, pady=12)
            ctk.CTkButton(btn_footer, text="Sign Out", width=110, fg_color="#661111", hover_color="#991111", command=_do_logout).pack(side="left")
            ctk.CTkButton(btn_footer, text="Close", width=110, fg_color="#333333", hover_color="#444444", command=win.destroy).pack(side="right")
            return

        win = ctk.CTkToplevel(self)
        win.title("Aurras Account Sign In")
        win.geometry("340x240")
        win.resizable(False, False)
        win.transient(self.winfo_toplevel())
        win.grab_set()

        ctk.CTkLabel(win, text="Aurras Studio Account", font=("Arial", 15, "bold"), text_color="cyan").pack(pady=(14, 4))
        ctk.CTkLabel(win, text="Sign in to sync your unlocked Sound Packs", font=("Arial", 11), text_color="gray").pack(pady=(0, 10))

        user_entry = ctk.CTkEntry(win, placeholder_text="Username", width=260, height=30)
        user_entry.pack(pady=4)
        pass_entry = ctk.CTkEntry(win, placeholder_text="Password", show="*", width=260, height=30)
        pass_entry.pack(pady=4)

        def _handle_auth(is_register: bool):
            u = user_entry.get()
            p = pass_entry.get()
            ok, msg = self.auth_manager.register_user(u, p) if is_register else self.auth_manager.login(u, p)
            if ok:
                badge = f"👑 {self.auth_manager.current_user}" if self.auth_manager.is_admin else f"👤 {self.auth_manager.current_user}"
                self.account_btn.configure(text=badge, fg_color="#8f6628" if self.auth_manager.is_admin else "#1f538d")
                self.controller_refresh_packs()
                messagebox.showinfo("Signed In", msg, parent=win)
                win.destroy()
            else:
                messagebox.showerror("Authentication Failed", msg, parent=win)

        btn_row = ctk.CTkFrame(win, fg_color="transparent")
        btn_row.pack(pady=14)
        ctk.CTkButton(btn_row, text="Sign In", width=120, fg_color="#1f538d", command=lambda: _handle_auth(False)).pack(side="left", padx=6)
        ctk.CTkButton(btn_row, text="Create Account", width=120, fg_color="#006655", command=lambda: _handle_auth(True)).pack(side="left", padx=6)

    def controller_redeem_product_key(self):
        if not self.auth_manager.current_user:
            messagebox.showinfo("Sign In Required", "Please sign in or create an account first so your key is saved automatically.", parent=self)
            self.controller_open_account_dialog()
            if not self.auth_manager.current_user:
                return

        raw_key = simpledialog.askstring(
            "Redeem Sound Pack Key",
            f"Account: {self.auth_manager.current_user}\nEnter your Sound Pack Product Key (or Admin Master Key):",
            parent=self
        )
        if not raw_key or not raw_key.strip():
            return

        from core.pack_generator import discover_pack_plugins
        all_plugin_names = list(discover_pack_plugins().keys())
        ok, msg = self.auth_manager.redeem_product_key(raw_key, all_plugin_names)

        if ok:
            if self.auth_manager.is_admin:
                self.account_btn.configure(text=f"👑 {self.auth_manager.current_user}", fg_color="#8f6628")
            self.controller_refresh_packs()
            messagebox.showinfo("Pack Unlocked", msg, parent=self)
        else:
            messagebox.showerror("Invalid Key", msg, parent=self)

    def controller_browse_and_load_pack_folder(self):
        packs_root, _, _ = self._get_active_packs_root()
        selected_dir = filedialog.askdirectory(
            title=f"Select Sound Pack Folder to Load ({self.grid_mode})",
            initialdir=packs_root
        )
        if not selected_dir:
            return

        raw_folder_name = os.path.basename(os.path.normpath(selected_dir))
        pack_name = re.sub(r"[^a-zA-Z0-9_\-]", "", raw_folder_name.replace(" ", "_")) or "Imported_Pack"
        target_pack_dir = os.path.join(packs_root, pack_name)

        if os.path.abspath(selected_dir) != os.path.abspath(target_pack_dir):
            os.makedirs(target_pack_dir, exist_ok=True)
            valid_exts = (".wav", ".mp3", ".flac", ".ogg", ".json")
            for item in os.listdir(selected_dir):
                src_file = os.path.join(selected_dir, item)
                if os.path.isfile(src_file) and item.lower().endswith(valid_exts):
                    dst_file = os.path.join(target_pack_dir, item)
                    if os.path.abspath(src_file) != os.path.abspath(dst_file):
                        try:
                            shutil.copy2(src_file, dst_file)
                        except Exception as e:
                            print(f"[PackImport] Warning copying {item}: {e}")

        manifest_path = os.path.join(target_pack_dir, "pack_manifest.json")
        if not os.path.isfile(manifest_path):
            built = self._auto_build_manifest_for_manual_folder(pack_name, target_pack_dir)
            if not built:
                messagebox.showwarning(
                    "No Audio Found",
                    f"No supported audio files (.wav, .mp3, .flac, .ogg) were found in:\n{selected_dir}",
                    parent=self
                )
                return

        updated_packs = self._discover_installed_packs()
        self.pack_menu.configure(values=updated_packs)
        self.pack_menu.set(pack_name)
        self.controller_load_sound_pack(pack_name)

    def controller_load_sound_pack(self, pack_name: str):
        if not pack_name or pack_name == "Select Pack...":
            return

        clean_name = pack_name.replace("🔒 ", "").strip()
        tier_status = self.auth_manager.get_tier_status()
        unlocked = self.auth_manager.get_unlocked_packs()

        if not tier_status["full_catalog"] and clean_name not in unlocked:
            if hasattr(self, "pack_menu"):
                self.pack_menu.set("Select Pack...")
            wants_key = messagebox.askyesno(
                "Upgrade Required — Locked Sound Pack",
                f"'{clean_name}' is locked on your current tier ({tier_status['display_name']}).\n\n"
                f"To unlock this pack, redeem:\n"
                f"  • An Individual Pack Key for '{clean_name}'\n"
                f"  • A Monthly Pro Subscription (All Packs)\n"
                f"  • A Lifetime Pro License (All Packs Forever)\n\n"
                f"Do you have a Product Key to redeem right now?",
                parent=self
            )
            if wants_key:
                self.controller_redeem_product_key()
            return

        pack_name = clean_name
        packs_root, _, total_pads = self._get_active_packs_root()

        # In 3x3 Dual-Bank mode, pull 18 pads from Full_36 if available so Bank A (0..8) and Bank B (9..17) both populate
        if self.grid_mode == "3x3":
            try:
                from core.pack_generator import build_all_expansion_packs
                build_all_expansion_packs(
                    "Full (36)",
                    unlocked_packs=unlocked,
                    master_key_active=tier_status["full_catalog"]
                )
            except Exception:
                pass
            full_pack_dir = os.path.join(os.getcwd(), "Vault", "Presets", "Full_36", "Packs", pack_name)
            if os.path.isdir(full_pack_dir):
                pack_dir = full_pack_dir
                total_pads = 18
            else:
                pack_dir = os.path.join(packs_root, pack_name)
        else:
            pack_dir = os.path.join(packs_root, pack_name)

        manifest_path = os.path.join(pack_dir, "pack_manifest.json")
        if not os.path.isfile(manifest_path):
            self._auto_build_manifest_for_manual_folder(pack_name, pack_dir)

        if not os.path.isfile(manifest_path):
            messagebox.showerror("Pack Error", f"Could not load pack '{pack_name}'. No manifest or audio files found.", parent=self)
            return

        try:
            with open(manifest_path, "r", encoding="utf-8") as f:
                manifest = json.load(f)

            pack_bpm = float(manifest.get("bpm", 120.0))
            self.bpm_slider.set(pack_bpm)
            self.bpm_var.set(f"{int(pack_bpm)}")
            self._sync_transport_to_engine()

            pack_slots = manifest.get("slots", {})
            for i in range(total_pads):
                s = pack_slots.get(f"slot_{i}", {})
                self.config_loader.update_hotkey_slot(
                    slot_idx=i,
                    label=s.get("label", f"Pad {i + 1}"),
                    hotkey=PHYSICAL_40_KEYS[i] if i < len(PHYSICAL_40_KEYS) else "",
                    sample_path=s.get("sample", ""),
                    base_sample=s.get("base_sample", s.get("sample", "")),
                    pitch=float(s.get("pitch", 0.0)),
                    bass=float(s.get("bass", 0.0)),
                    treble=float(s.get("treble", 0.0)),
                    duration=float(s.get("duration", 0.0)),
                    volume=float(s.get("volume", 1.0)),
                    choke=bool(s.get("choke", False))
                )

            self.slots_data = self.config_loader.get_hotkey_board_config().get("slots", {})
            self._preload_all_slot_samples()
            self._build_soundboard_grid()
            slot_offset = 9 if (self.grid_mode == "3x3" and self.numlock_bank_b) else 0
            self.controller_select_slot(slot_offset)
        except Exception as e:
            messagebox.showerror("Pack Load Error", f"Failed to load pack '{pack_name}':\n{e}", parent=self)

    def controller_save_sound_pack(self):
        raw_name = simpledialog.askstring(
            "Save Sound Pack",
            f"Enter a name for this {self.grid_mode} Sound Pack:",
            parent=self
        )
        if not raw_name or not raw_name.strip():
            return

        pack_name = re.sub(r"[^a-zA-Z0-9_\-]", "", raw_name.strip().replace(" ", "_"))
        if not pack_name:
            messagebox.showwarning("Invalid Name", "Please enter a valid alphanumeric pack name.", parent=self)
            return

        packs_root, grid_folder, total_pads = self._get_active_packs_root()
        pack_dir = os.path.join(packs_root, pack_name)
        os.makedirs(pack_dir, exist_ok=True)

        pack_slots = {}
        for i in range(total_pads):
            info = self._get_slot_dict(i)
            src_sample = info.get("sample", "")
            rel_dest_sample = ""

            if src_sample and os.path.exists(src_sample):
                ext = os.path.splitext(src_sample)[1] or ".wav"
                safe_label = re.sub(r"[^a-zA-Z0-9_\-]", "", info.get("label", f"pad_{i + 1}").replace(" ", "_")).lower()
                dest_filename = f"pad_{i + 1:02d}_{safe_label}{ext}"
                abs_dest = os.path.join(pack_dir, dest_filename)

                if os.path.abspath(src_sample) != os.path.abspath(abs_dest):
                    try:
                        shutil.copy2(src_sample, abs_dest)
                    except Exception as e:
                        print(f"[PackSave] Warning copying {src_sample}: {e}")

                rel_dest_sample = os.path.join("Vault", "Presets", grid_folder, "Packs", pack_name, dest_filename).replace("\\", "/")

            pack_slots[f"slot_{i}"] = {
                "label": info.get("label", f"Pad {i + 1}"),
                "hotkey": self._get_qwerty_36_key(i),
                "sample": rel_dest_sample,
                "base_sample": rel_dest_sample,
                "pitch": 0.0,
                "bass": 0.0,
                "treble": 0.0,
                "volume": float(info.get("volume", 1.0)),
                "choke": bool(info.get("choke", False))
            }

        manifest = {
            "pack_name": pack_name,
            "grid_mode": self.grid_mode,
            "pad_count": total_pads,
            "bpm": float(self.bpm_slider.get()),
            "slots": pack_slots
        }

        manifest_path = os.path.join(pack_dir, "pack_manifest.json")
        try:
            with open(manifest_path, "w", encoding="utf-8") as f:
                json.dump(manifest, f, indent=4)

            updated_packs = self._discover_installed_packs()
            self.pack_menu.configure(values=updated_packs)
            self.pack_menu.set(pack_name)
            messagebox.showinfo(
                "Sound Pack Saved",
                f"Saved {self.grid_mode} pack '{pack_name}' ({total_pads} pads) to:\nVault/Presets/{grid_folder}/Packs/{pack_name}",
                parent=self
            )
        except Exception as e:
            messagebox.showerror("Pack Save Error", f"Failed to save Sound Pack:\n{e}", parent=self)

    def controller_select_slot(self, index: int):
        """Highlights the chosen pad slot and populates the inspector panel without resetting saved EQ/Pitch."""
        self.selected_button_index = index
        self.slot_selector.set(f"Pad {index + 1}")
        self.editor_title.configure(text=f"Pad {index + 1} Inspector")

        if self.grid_mode == "Full (36)":
            for btn_i, btn in enumerate(self.buttons):
                spec = self.keyboard_engine.get_by_slot(btn_i)
                default_border = spec.finger_color if spec else "#333333"
                btn.configure(border_color="#00ffcc" if btn_i == index else default_border)
        else:
            slot_offset = 9 if self.numlock_bank_b else 0
            for btn_i, btn in enumerate(self.buttons):
                actual_slot = btn_i + slot_offset
                btn.configure(border_color="#00ffcc" if actual_slot == index else "#333333", border_width=2)

        info = self._get_slot_dict(index)

        self.sample_entry.delete(0, "end")
        self.sample_entry.insert(0, info.get("sample", ""))

        self.label_entry.delete(0, "end")
        self.label_entry.insert(0, info.get("label", f"Pad {index + 1}"))

        self.hotkey_entry.delete(0, "end")
        self.hotkey_entry.insert(0, self._get_effective_hotkey(index))

        pitch_val = float(info.get("pitch", 0.0))
        self.pitch_slider.set(pitch_val)
        self.pitch_lbl.configure(text=f"Pitch Shift: {pitch_val:+.1f} st")

        bass_val = int(round(float(info.get("bass", 0.0))))
        self.bass_slider.set(bass_val)
        self.bass_lbl.configure(text=f"Bass EQ: {bass_val:+d} dB")

        treble_val = int(round(float(info.get("treble", 0.0))))
        self.treble_slider.set(treble_val)
        self.treble_lbl.configure(text=f"Treble EQ: {treble_val:+d} dB")

        vol_val = float(info.get("volume", 1.0))
        vol_pct = int(round(vol_val * 100))
        self.vol_slider.set(vol_pct)
        self.vol_lbl.configure(text=f"Pad Volume: {vol_pct}%")

        dur_val = float(info.get("duration", 0.0))
        self.dur_slider.set(int(round(dur_val * 10.0)))
        if dur_val > 0.05:
            scope_tag = "All Keys" if self.stretch_scope_switch.get() == 1 else f"Pad {index + 1}"
            self.dur_lbl.configure(text=f"Riff Stretch: {dur_val:.1f}s ({scope_tag})")
        else:
            self.dur_lbl.configure(text="Riff Stretch: Original")

        if info.get("choke", False):
            self.choke_switch.select()
        else:
            self.choke_switch.deselect()

    def controller_browse_sample(self):
        initial_dir = os.path.join(os.getcwd(), "Vault", "Presets", "Beats")
        os.makedirs(initial_dir, exist_ok=True)

        file_path = filedialog.askopenfilename(
            title=f"Select Instrument/Sample for Pad {self.selected_button_index + 1}",
            initialdir=initial_dir,
            filetypes=[("Audio Files", "*.wav *.mp3 *.flac *.ogg"), ("All Files", "*.*")]
        )
        if file_path:
            try:
                rel_path = os.path.relpath(file_path, os.getcwd()).replace("\\", "/")
                if not rel_path.startswith(".."):
                    file_path = rel_path
            except ValueError:
                pass

            self.sample_entry.delete(0, "end")
            self.sample_entry.insert(0, file_path)

            self.pitch_slider.set(0)
            self.pitch_lbl.configure(text="Pitch Shift: +0.0 st")
            self.bass_slider.set(0)
            self.bass_lbl.configure(text="Bass EQ: +0 dB")
            self.treble_slider.set(0)
            self.treble_lbl.configure(text="Treble EQ: +0 dB")
            self.dur_slider.set(0)
            self.dur_lbl.configure(text="Riff Stretch: Original")

            current_label = self.label_entry.get().strip()
            if not current_label or current_label.startswith("Pad ") or current_label.startswith("Slot "):
                clean_name = os.path.splitext(os.path.basename(file_path))[0].replace("_", " ").title()
                self.label_entry.delete(0, "end")
                self.label_entry.insert(0, clean_name[:16])

            self.controller_save_slot_config()

    def controller_reset_slot_eq(self):
        """Resets Bass & Treble EQ sliders to 0 dB while preserving Pitch, Stretch, and Volume."""
        self.bass_slider.set(0)
        self.bass_lbl.configure(text="Bass EQ: +0 dB")
        self.treble_slider.set(0)
        self.treble_lbl.configure(text="Treble EQ: +0 dB")
        self.controller_save_slot_config()

    def controller_reset_slot_tweaks(self):
        """Resets Pitch, Bass, Treble, Riff Stretch, and Volume to default and restores the base sample."""
        idx = self.selected_button_index
        info = self._get_slot_dict(idx)
        base_sample = info.get("base_sample") or info.get("sample", "")

        if base_sample:
            self.sample_entry.delete(0, "end")
            self.sample_entry.insert(0, base_sample)

        self.pitch_slider.set(0)
        self.pitch_lbl.configure(text="Pitch Shift: +0.0 st")

        self.bass_slider.set(0)
        self.bass_lbl.configure(text="Bass EQ: +0 dB")

        self.treble_slider.set(0)
        self.treble_lbl.configure(text="Treble EQ: +0 dB")

        self.dur_slider.set(0)
        self.dur_lbl.configure(text="Riff Stretch: Original")

        self.vol_slider.set(100)
        self.vol_lbl.configure(text="Pad Volume: 100%")

        self.controller_save_slot_config()

    def controller_save_slot_config(self):
        """Bakes Pitch/Bass/Treble into a parameter-named temp WAV in assets/temp/beats/ and persists slider states."""
        idx = self.selected_button_index
        info = self._get_slot_dict(idx)

        new_label = self.label_entry.get().strip() or f"Pad {idx + 1}"
        entered_hotkey = self.hotkey_entry.get().strip().lower()
        new_hotkey = self._get_qwerty_36_key(idx) if entered_hotkey in NUMPAD_3X3_KEYS else entered_hotkey
        entered_sample = self.sample_entry.get().strip()

        base_sample = info.get("base_sample") or entered_sample
        if entered_sample != info.get("sample"):
            base_sample = entered_sample

        new_pitch = float(self.pitch_slider.get())
        new_bass = float(self.bass_slider.get())
        new_treble = float(self.treble_slider.get())
        new_dur = int(self.dur_slider.get()) / 10.0
        new_vol = float(self.vol_slider.get()) / 100.0
        new_choke = bool(self.choke_switch.get() == 1)

        final_sample = entered_sample
        if base_sample and os.path.exists(base_sample):
            baked = self.beat_engine.render_and_save_tweaked_sample(
                source_path=base_sample,
                pitch_steps=new_pitch,
                bass_db=new_bass,
                treble_db=new_treble,
                target_duration=0.0
            )
            if baked:
                final_sample = baked
                self.sample_entry.delete(0, "end")
                self.sample_entry.insert(0, final_sample)

        self.config_loader.update_hotkey_slot(
            slot_idx=idx,
            label=new_label,
            hotkey=new_hotkey,
            sample_path=final_sample,
            base_sample=base_sample,
            pitch=new_pitch,
            bass=new_bass,
            treble=new_treble,
            duration=new_dur,
            volume=new_vol,
            choke=new_choke
        )
        self.slots_data = self.config_loader.get_hotkey_board_config().get("slots", {})

        if final_sample and os.path.exists(final_sample):
            self.beat_engine.live_stretch_pad_sample(final_sample, new_dur)

        self._refresh_pad_button_text(idx)

    def controller_promote_selected_temp_tweak(self):
        """Moves the selected pad's temp baked audio into Vault/Presets/Beats/ so it persists permanently."""
        idx = self.selected_button_index
        info = self._get_slot_dict(idx)
        cur_sample = info.get("sample", "")

        if not cur_sample or not os.path.exists(cur_sample):
            messagebox.showwarning("No Audio", "This pad does not have an active audio file to save.", parent=self)
            return

        promoted_path = self.beat_engine.promote_temp_sample_to_vault(cur_sample)
        self.sample_entry.delete(0, "end")
        self.sample_entry.insert(0, promoted_path)

        self.config_loader.update_hotkey_slot(
            slot_idx=idx,
            label=info.get("label", f"Pad {idx + 1}"),
            hotkey=info.get("hotkey", PHYSICAL_40_KEYS[idx] if idx < len(PHYSICAL_40_KEYS) else ""),
            sample_path=promoted_path,
            base_sample=info.get("base_sample") or promoted_path,
            pitch=float(info.get("pitch", 0.0)),
            bass=float(info.get("bass", 0.0)),
            treble=float(info.get("treble", 0.0)),
            duration=float(info.get("duration", 0.0)),
            volume=float(info.get("volume", 1.0)),
            choke=bool(info.get("choke", False))
        )
        self.slots_data = self.config_loader.get_hotkey_board_config().get("slots", {})
        self._refresh_pad_button_text(idx)
        messagebox.showinfo("Saved to Vault", f"Tweaked pad audio saved permanently to:\n{promoted_path}", parent=self)

    def controller_promote_all_temp_tweaks(self):
        """Promotes all temp baked pad samples across all 40 slots into Vault/Presets/Beats/ (called on exit if confirmed)."""
        for idx in range(len(PHYSICAL_40_KEYS)):
            info = self._get_slot_dict(idx)
            cur_sample = info.get("sample", "")
            if cur_sample and "assets/temp/beats/" in cur_sample.replace("\\", "/") and os.path.exists(cur_sample):
                promoted_path = self.beat_engine.promote_temp_sample_to_vault(cur_sample)
                self.config_loader.update_hotkey_slot(
                    slot_idx=idx,
                    label=info.get("label", f"Pad {idx + 1}"),
                    hotkey=info.get("hotkey", PHYSICAL_40_KEYS[idx]),
                    sample_path=promoted_path,
                    base_sample=info.get("base_sample") or promoted_path,
                    pitch=float(info.get("pitch", 0.0)),
                    bass=float(info.get("bass", 0.0)),
                    treble=float(info.get("treble", 0.0)),
                    duration=float(info.get("duration", 0.0)),
                    volume=float(info.get("volume", 1.0)),
                    choke=bool(info.get("choke", False))
                )
        self.slots_data = self.config_loader.get_hotkey_board_config().get("slots", {})

    def controller_trigger_slot(self, index: int):
        """Triggers the sample on Pad `index` via BeatEngine, locks captured text tokens, and flashes the pad."""
        self.controller_select_slot(index)
        info = self._get_slot_dict(index)
        sample_path = info.get("sample", "")

        if not sample_path or not os.path.exists(sample_path):
            self.controller_browse_sample()
            return

        # Keep Text-to-Song capture isolated to Full (36) QWERTY mode; never alter text during 3x3 pad play
        if (
            self.grid_mode != "3x3"
            and hasattr(self, "append_keys_switch")
            and self.append_keys_switch.get() == 1
        ):
            bound_key = self._get_qwerty_36_key(index)
            if bound_key:
                self.song_script_entry.insert("end", bound_key)
                self._save_song_script_only()

        fired = self.beat_engine.trigger_pad(
            slot_idx=index,
            file_path=sample_path,
            pitch_steps=0.0,
            volume=float(info.get("volume", 1.0)),
            choke=bool(info.get("choke", False))
        )

        if fired:
            is_rec = self.beat_engine.is_recording and self.beat_engine.is_running
            flash_color = "#cc2222" if is_rec else "#00b894"
            slot_offset = 9 if (self.grid_mode == "3x3" and self.numlock_bank_b) else 0
            btn_idx = index - slot_offset
            if 0 <= btn_idx < len(self.buttons):
                self.buttons[btn_idx].configure(fg_color=flash_color)
            self.after(120, lambda idx=index: self._refresh_pad_button_text(idx))

    # =========================================================================
    # 4. LOOPER TRANSPORT CONTROLLERS & DUAL-CONTROLLER KEYBOARD HOOKS
    # =========================================================================

    def _on_bpm_slider_move(self, val):
        self.bpm_var.set(f"{int(float(val))}")
        self._sync_transport_to_engine()

    def _on_bpm_entry_submit(self, event=None):
        try:
            bpm = max(60.0, min(200.0, float(self.bpm_var.get())))
        except ValueError:
            bpm = 120.0
        self.bpm_var.set(f"{int(bpm)}")
        self.bpm_slider.set(bpm)
        self._sync_transport_to_engine()
        if event is not None:
            self.focus_set()

    def _sync_transport_to_engine(self):
        try:
            bpm = float(self.bpm_slider.get())
        except Exception:
            bpm = 120.0

        bars_str = self.bars_menu.get().split(" ")[0]
        bars = int(bars_str) if bars_str.isdigit() else 2
        quantize = self.quantize_menu.get()
        metro = bool(self.metro_switch.get() == 1)

        self.beat_engine.configure_transport(bpm=bpm, bars=bars, quantize=quantize, metronome=metro)
        self.config_loader.update_looper_transport(bpm=bpm, bars=bars, quantize=quantize, metronome=metro)

    def controller_toggle_loop_play(self):
        status = self.beat_engine.get_status()
        if not status["is_running"]:
            self._sync_transport_to_engine()
            self.beat_engine.start_loop(record_overdub=False)
            self.loop_play_btn.configure(text="⏹ Stop Loop", fg_color="#d97736", hover_color="#e68a00")
        else:
            self.beat_engine.stop_loop()
            self.loop_play_btn.configure(text="▶ Start Loop", fg_color="#1f538d", hover_color="#2968b0")
            self.loop_rec_btn.configure(text="⏺ Overdub Rec", fg_color="#661111")
            self.loop_progress.set(0.0)
            self.beat_counter_lbl.configure(text="BAR 1 : BEAT 1")

    def controller_toggle_loop_record(self):
        status = self.beat_engine.get_status()
        new_rec_state = not status["is_recording"]
        self._sync_transport_to_engine()
        self.beat_engine.set_recording(new_rec_state)

        if new_rec_state:
            self.loop_play_btn.configure(text="⏹ Stop Loop", fg_color="#d97736", hover_color="#e68a00")
            self.loop_rec_btn.configure(text="⏺ Recording ON", fg_color="#ff2222", hover_color="#cc0000")
        else:
            self.loop_rec_btn.configure(text="⏺ Overdub Rec", fg_color="#661111", hover_color="#991111")

    def controller_undo_overdub(self):
        self.beat_engine.undo_overdub()

    def controller_clear_loop(self):
        self.beat_engine.clear_loop()

    def controller_repeat_loop(self):
        """Captures the current loop and repeats it back-to-back into a doubled loop."""
        new_bars = self.beat_engine.duplicate_loop()
        if new_bars > 0:
            bar_label = f"{new_bars} Bars"
            if bar_label in ["1 Bar", "2 Bars", "4 Bars", "8 Bars", "16 Bars"]:
                self.bars_menu.set(bar_label)
            self.config_loader.update_looper_transport(
                bpm=float(self.bpm_slider.get()),
                bars=new_bars,
                quantize=self.quantize_menu.get(),
                metronome=bool(self.metro_switch.get() == 1),
            )
            messagebox.showinfo(
                "Loop Repeated",
                f"Captured loop and repeated it into a {new_bars}-Bar loop!\nYou can now overdub new layers on top.",
                parent=self,
            )
        else:
            messagebox.showwarning(
                "Cannot Repeat Loop",
                "Record a beat into the loop first (or maximum 16 bars already reached).",
                parent=self,
            )

    def controller_export_loop_wav(self):
        initial_dir = os.path.join(os.getcwd(), "Vault", "Presets", "Beats")
        os.makedirs(initial_dir, exist_ok=True)
        default_name = f"beat_loop_{int(self.bpm_slider.get())}bpm_{datetime.now().strftime('%H%M%S')}.wav"

        out_path = filedialog.asksaveasfilename(
            title="Save Layered Beat Loop",
            initialdir=initial_dir,
            initialfile=default_name,
            defaultextension=".wav",
            filetypes=[("WAV Audio (*.wav)", "*.wav")]
        )
        if out_path:
            saved = self.beat_engine.export_loop(out_path)
            if saved:
                messagebox.showinfo("Loop Exported", f"Beat loop saved to:\n{saved}", parent=self)
            else:
                messagebox.showwarning("Empty Loop", "Record some pad hits into the loop first before exporting.", parent=self)

    def controller_send_loop_to_sequencer(self):
        loop_dir = os.path.join(os.getcwd(), "Vault", "Audio", "Loops")
        os.makedirs(loop_dir, exist_ok=True)
        bpm = int(self.bpm_slider.get())
        bars = self.bars_menu.get().split(" ")[0]
        filename = f"Beat_{bpm}BPM_{bars}Bars_{datetime.now().strftime('%H%M%S')}.wav"
        out_path = os.path.join(loop_dir, filename)

        saved = self.beat_engine.export_loop(out_path)
        if not saved:
            messagebox.showwarning(
                "Loop Empty",
                "The loop buffer is currently empty.\n\nClick '⏺ Overdub Rec' and play your pads to record a beat first!",
                parent=self
            )
            return

        if self.on_export_to_sequencer:
            track_title = f"Beat Loop ({bpm} BPM)"
            self.on_export_to_sequencer(saved, track_title)
            messagebox.showinfo("Sent to Sequencer", f"Added '{track_title}' to the Sequencer timeline!", parent=self)

    def _bind_keyboard_triggers(self):
        root = self.winfo_toplevel()
        root.bind("<KeyPress>", self._on_global_key_press, add="+")

    def _on_global_key_press(self, event):
        if not self.winfo_ismapped():
            return

        focused = self.focus_get()
        if isinstance(focused, (ctk.CTkEntry, ctk.CTkTextbox)) or str(type(focused)).endswith("Entry'>"):
            return

        pressed_char = event.keysym.lower()
        key_aliases = {"comma": ",", "period": ".", "semicolon": ";", "slash": "/"}
        pressed_char = key_aliases.get(pressed_char) or pressed_char

        # In 3x3 Numpad Grid mode, Backspace immediately undoes the last overdub hit
        if self.grid_mode == "3x3" and pressed_char == "backspace":
            self.controller_undo_overdub()
            return

        if (
            self.grid_mode != "3x3"
            and hasattr(self, "append_keys_switch")
            and self.append_keys_switch.get() == 1
        ):
            if pressed_char == "space":
                self.song_script_entry.insert("end", " ")
                self._save_song_script_only()
                return
            elif pressed_char == "backspace":
                current_txt = self.song_script_entry.get()
                if current_txt:
                    self.song_script_entry.delete(len(current_txt) - 1, "end")
                    self._save_song_script_only()
                return

        if pressed_char in ("enter", "return", "kp_enter"):
            self.controller_toggle_loop_play()
            return

        bank_shortcut = self.bindings_engine.get_shortcut_key("toggle_numlock_bank").lower()
        if bank_shortcut and pressed_char == bank_shortcut and self.grid_mode == "3x3":
            self.controller_toggle_numlock_bank()
            return

        if self.grid_mode == "3x3":
            self._handle_numpad_3x3_keypress(event, pressed_char)
        else:
            self._handle_qwerty_grid_keypress(pressed_char)

    def _handle_numpad_3x3_keypress(self, event, pressed_char: str):
        """Controller 1 Handler: Maps physical Numpad ON (7-8-9 / 4-5-6 / 1-2-3) & OFF (Home..PgDn) to Slots 0..17."""
        keycode = getattr(event, "keycode", -1)

        sym_on_map = {
            "kp_7": 0, "kp_8": 1, "kp_9": 2,
            "kp_4": 3, "kp_5": 4, "kp_6": 5,
            "kp_1": 6, "kp_2": 7, "kp_3": 8,
        }
        vk_on_map = {
            103: 0, 104: 1, 105: 2,
            100: 3, 101: 4, 102: 5,
            97: 6,  98: 7,  99: 8,
        }

        sym_off_map = {
            "home": 0, "kp_home": 0,
            "up": 1, "kp_up": 1,
            "prior": 2, "kp_prior": 2,
            "left": 3, "kp_left": 3,
            "clear": 4, "kp_begin": 4,
            "right": 5, "kp_right": 5,
            "end": 6, "kp_end": 6,
            "down": 7, "kp_down": 7,
            "next": 8, "kp_next": 8,
        }

        if pressed_char in sym_on_map or keycode in vk_on_map:
            pos = sym_on_map[pressed_char] if pressed_char in sym_on_map else vk_on_map[keycode]
            if self.numlock_bank_b:
                self.numlock_bank_b = False
                self._apply_numlock_bank_ui()
            self.controller_trigger_slot(pos)
        elif pressed_char in sym_off_map:
            pos = sym_off_map[pressed_char]
            if not self.numlock_bank_b:
                self.numlock_bank_b = True
                self._apply_numlock_bank_ui()
            self.controller_trigger_slot(9 + pos)

    def _handle_qwerty_grid_keypress(self, pressed_char: str):
        """Controller 2 Handler: Maps staggered 40-key QWERTY keyboard (1..0, q..p, a..;, z../) to pads."""
        slot_idx = self.keyboard_engine.get_slot_for_key(pressed_char)
        if slot_idx >= 0:
            self.controller_trigger_slot(slot_idx)
            return

        for i in range(len(PHYSICAL_40_KEYS)):
            bound_key = self._get_qwerty_36_key(i)
            if bound_key and pressed_char == bound_key:
                self.controller_trigger_slot(i)
                break

    def _poll_looper_transport(self):
        if not self.winfo_exists():
            return

        if not self.winfo_ismapped() or getattr(self.winfo_toplevel(), "_is_window_moving", False):
            self.after(150, self._poll_looper_transport)
            return

        if self.grid_mode == "3x3":
            want_bank_b = not self._is_os_numlock_on()
            if want_bank_b != self.numlock_bank_b:
                self.numlock_bank_b = want_bank_b
                self._apply_numlock_bank_ui()

        status = self.beat_engine.get_status()
        if status["is_running"]:
            total_beats = status["bars"] * 4
            current_beat = ((status["bar"] - 1) * 4) + status["beat"]
            self.beat_counter_lbl.configure(text=f"BAR {status['bar']} : BEAT {status['beat']}")
            self.loop_progress.set(status["progress"])
            if self.beat_pos_lbl is not None:
                self.beat_pos_lbl.configure(text=f"Beat: {current_beat} / {total_beats}")
        else:
            if self.beat_pos_lbl is not None:
                self.beat_pos_lbl.configure(text="Beat: Stopped")

        self.after(35, self._poll_looper_transport)