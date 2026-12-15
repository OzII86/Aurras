import customtkinter as ctk
from typing import Callable, Optional
from ui.led_meter import LEDMeter


class HardwareIOBlock(ctk.CTkFrame):
    """
    Locked-size Master Hardware I/O column:
      - Tall 155px vertical faders + LED meters for Mic, Speakers, and Master FX
      - Fade & Pan horizontal sliders with dedicated 'M' mute toggles + '+' FX Modifier button
      - Master Loop toggle (full timeline looping) & Rec Mode toggle
    """

    def __init__(
        self,
        master,
        on_change_callback: Callable,
        on_add_fx_callback: Optional[Callable[[], None]] = None,
        on_master_loop_toggle: Optional[Callable[[bool], None]] = None,
        **kwargs
    ):
        super().__init__(master, fg_color="#1a1a1a", corner_radius=6, width=225, height=360, **kwargs)
        self.pack_propagate(False)
        self.on_change_callback = on_change_callback
        self.on_add_fx_callback = on_add_fx_callback
        self.on_master_loop_toggle = on_master_loop_toggle

        self.rec_to_new_track = False
        self.master_loop_enabled = False
        self.fade_muted = False
        self.pan_muted = False

        ctk.CTkLabel(self, text="Hardware I/O", font=("Arial", 10, "bold"), text_color="#cccccc").pack(pady=(5, 4))

        # --- TOP 3-COLUMN TALL VERTICAL STRIPS: MIC | SPEAKERS | FX ---
        io_row = ctk.CTkFrame(self, fg_color="transparent")
        io_row.pack(fill="both", expand=True, padx=6, pady=2)

        # 1. MIC STRIP
        mic_col = ctk.CTkFrame(io_row, fg_color="transparent")
        mic_col.pack(side="left", expand=True, fill="both")
        ctk.CTkLabel(mic_col, text="Mic", font=("Arial", 9, "bold")).pack()
        mic_inner = ctk.CTkFrame(mic_col, fg_color="transparent")
        mic_inner.pack(expand=True, pady=2)
        self.mic_slider = ctk.CTkSlider(
            mic_inner, from_=0, to=100, number_of_steps=100,
            orientation="vertical", height=155, width=15, command=on_change_callback
        )
        self.mic_slider.set(80)
        self.mic_slider.pack(side="left", padx=(0, 4))
        self.mic_meter = LEDMeter(mic_inner, height=155)
        self.mic_meter.pack(side="left")

        # 2. SPEAKERS STRIP
        spk_col = ctk.CTkFrame(io_row, fg_color="transparent")
        spk_col.pack(side="left", expand=True, fill="both")
        ctk.CTkLabel(spk_col, text="Speakers", font=("Arial", 9, "bold")).pack()
        spk_inner = ctk.CTkFrame(spk_col, fg_color="transparent")
        spk_inner.pack(expand=True, pady=2)
        self.speaker_slider = ctk.CTkSlider(
            spk_inner, from_=0, to=100, number_of_steps=100,
            orientation="vertical", height=155, width=15, command=on_change_callback
        )
        self.speaker_slider.set(75)
        self.speaker_slider.pack(side="left", padx=(0, 4))
        self.speaker_meter = LEDMeter(spk_inner, height=155)
        self.speaker_meter.pack(side="left")

        # 3. MASTER VOICE FX STRIP
        fx_col = ctk.CTkFrame(io_row, fg_color="transparent")
        fx_col.pack(side="left", expand=True, fill="both")
        ctk.CTkLabel(fx_col, text="FX", font=("Arial", 9, "bold"), text_color="#00ffcc").pack()
        fx_inner = ctk.CTkFrame(fx_col, fg_color="transparent")
        fx_inner.pack(expand=True, pady=2)
        self.voice_fx_slider = ctk.CTkSlider(
            fx_inner, from_=-12, to=12, number_of_steps=24,
            orientation="vertical", height=155, width=15, command=on_change_callback
        )
        self.voice_fx_slider.set(0)
        self.voice_fx_slider.pack(side="left", padx=(0, 4))
        self.fx_meter = LEDMeter(fx_inner, height=155)
        self.fx_meter.pack(side="left")

        # --- MIDDLE ROW: [M + FADE] | [M + PAN] | ['+' FX MODIFIER LOADER] ---
        mid_row = ctk.CTkFrame(self, fg_color="transparent")
        mid_row.pack(fill="x", padx=6, pady=(4, 4))

        # Fade Sub-Column
        fade_box = ctk.CTkFrame(mid_row, fg_color="transparent")
        fade_box.pack(side="left", expand=True, fill="x", padx=(0, 2))
        self.fade_m_btn = ctk.CTkButton(
            fade_box, text="M", width=22, height=18, font=("Arial", 8, "bold"),
            fg_color="#333333", hover_color="#555555", command=self._toggle_fade_mute
        )
        self.fade_m_btn.pack()
        ctk.CTkLabel(fade_box, text="Fade", font=("Arial", 8)).pack()
        self.mic_fade = ctk.CTkSlider(fade_box, from_=0, to=2, width=62, height=11, command=on_change_callback)
        self.mic_fade.set(0.15)
        self.mic_fade.pack()

        # Pan Sub-Column
        pan_box = ctk.CTkFrame(mid_row, fg_color="transparent")
        pan_box.pack(side="left", expand=True, fill="x", padx=2)
        self.pan_m_btn = ctk.CTkButton(
            pan_box, text="M", width=22, height=18, font=("Arial", 8, "bold"),
            fg_color="#333333", hover_color="#555555", command=self._toggle_pan_mute
        )
        self.pan_m_btn.pack()
        ctk.CTkLabel(pan_box, text="Pan", font=("Arial", 8)).pack()
        self.master_pan = ctk.CTkSlider(pan_box, from_=-100, to=100, width=62, height=11, command=on_change_callback)
        self.master_pan.set(0)
        self.master_pan.pack()

        # '+' FX Modifier Loader Button
        self.add_fx_btn = ctk.CTkButton(
            mid_row, text="+", width=34, height=34, corner_radius=6,
            fg_color="#1f538d", hover_color="#2968b0", font=("Arial", 16, "bold"),
            command=self._handle_add_fx
        )
        self.add_fx_btn.pack(side="right", padx=(4, 2), pady=(10, 0))

        # --- BOTTOM TRANSPORT CONTROLS: MASTER LOOP & REC MODE ---
        btn_row = ctk.CTkFrame(self, fg_color="transparent")
        btn_row.pack(fill="x", padx=8, pady=(2, 6))

        self.master_loop_btn = ctk.CTkButton(
            btn_row, text="🔁 Master Loop: OFF", height=24, font=("Arial", 9, "bold"),
            fg_color="#2a2a2a", hover_color="#3a3a3a",
            command=self._toggle_master_loop
        )
        self.master_loop_btn.pack(fill="x", pady=(0, 3))

        self.rec_mode_btn = ctk.CTkButton(
            btn_row, text="Rec Mode: Overwrite", height=24, font=("Arial", 9, "bold"),
            fg_color="#333333", hover_color="#444444",
            command=self._toggle_rec_mode
        )
        self.rec_mode_btn.pack(fill="x")

    def _toggle_fade_mute(self):
        self.fade_muted = not self.fade_muted
        self.fade_m_btn.configure(fg_color="#8b0000" if self.fade_muted else "#333333")
        self.on_change_callback(0)

    def _toggle_pan_mute(self):
        self.pan_muted = not self.pan_muted
        self.pan_m_btn.configure(fg_color="#8b0000" if self.pan_muted else "#333333")
        self.on_change_callback(0)

    def _handle_add_fx(self):
        if self.on_add_fx_callback:
            self.on_add_fx_callback()

    def _toggle_master_loop(self):
        self.master_loop_enabled = not self.master_loop_enabled
        if self.master_loop_enabled:
            self.master_loop_btn.configure(text="🔁 Master Loop: ON", fg_color="#007a63", hover_color="#00997a")
        else:
            self.master_loop_btn.configure(text="🔁 Master Loop: OFF", fg_color="#2a2a2a", hover_color="#3a3a3a")
        if self.on_master_loop_toggle:
            self.on_master_loop_toggle(self.master_loop_enabled)

    def _toggle_rec_mode(self):
        self.rec_to_new_track = not self.rec_to_new_track
        if self.rec_to_new_track:
            self.rec_mode_btn.configure(text="Rec Mode: New Track", fg_color="#1f538d", hover_color="#143a63")
        else:
            self.rec_mode_btn.configure(text="Rec Mode: Overwrite", fg_color="#333333", hover_color="#444444")
        self.on_change_callback(0)

    def get_values(self) -> dict:
        return {
            "mic_vol": self.mic_slider.get(),
            "speaker_vol": self.speaker_slider.get(),
            "voice_fx": self.voice_fx_slider.get(),
            "mic_fade": 0.0 if self.fade_muted else self.mic_fade.get(),
            "master_pan": 0.0 if self.pan_muted else self.master_pan.get(),
            "master_loop": self.master_loop_enabled,
            "rec_new_track": self.rec_to_new_track,
        }

    def update_meters(self, peaks: dict):
        self.mic_meter.set_level(peaks.get("mic", 0.0))
        self.speaker_meter.set_level(peaks.get("speaker", 0.0))
        self.fx_meter.set_level(peaks.get("eq", peaks.get("delay", 0.0)))