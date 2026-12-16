import tkinter as tk
import customtkinter as ctk
from typing import Callable, Dict, Any, List, Optional
from ui.led_meter import LEDMeter

DEFAULT_2X4_MODULES: List[str] = [
"Pitch", "Echo", "Gain", "Speed",
"Bass", "Low", "Mid", "High",
]

AVAILABLE_FX_MODULES: Dict[str, Dict[str, Any]] = {
    "Pitch": {"param": "fx_pitch", "min": -12.0, "max": 12.0,  "default": 0.0},
    "Echo":  {"param": "fx_echo",  "min": 0.0,   "max": 100.0, "default": 0.0},
    "Gain":  {"param": "gain",     "min": -24.0, "max": 24.0,  "default": 0.0},
    "Speed": {"param": "fx_speed", "min": 0.5,   "max": 2.0,   "default": 1.0},
    "Bass":  {"param": "eq_bass",  "min": -24.0, "max": 24.0,  "default": 0.0},
    "Low":   {"param": "eq_low",   "min": -24.0, "max": 24.0,  "default": 0.0},
    "Mid":   {"param": "eq_mid",   "min": -24.0, "max": 24.0,  "default": 0.0},
    "High":  {"param": "eq_high",  "min": -24.0, "max": 24.0,  "default": 0.0},
}

VOICE_SOUND_MODIFIERS: Dict[str, Dict[str, Any]] = {
    "Abyssal Demon (-10 st)": {
        "tier": "free",
        "docstring": "Deep -10 st pitch shift + 62Hz sub-octave chest rumble, dark formant & growl drive.",
        "overrides": {
            "fx_pitch": -10.0, "fx_sub": 0.65, "fx_formant": 340.0, "fx_growl": 0.75,
            "eq_bass": 14.0, "eq_low": 8.0, "eq_mid": -9.0, "eq_high": -11.0, "fx_echo": 24.0,
        },
    },
    "Sub-Bass Titan (-6 st)": {
        "tier": "free",
        "docstring": "Heavy -6 st baritone drop with punchy sub-bass and warm low-mid resonance.",
        "overrides": {
            "fx_pitch": -6.0, "fx_sub": 0.45, "fx_formant": 480.0, "fx_growl": 0.35,
            "eq_bass": 12.0, "eq_low": 9.0, "eq_mid": -2.0, "eq_high": -4.0, "fx_echo": 12.0,
        },
    },
    "Tactical Radio (1.4kHz)": {
        "tier": "free",
        "docstring": "Tight 1.4kHz bandpass vocal projection with sub-bass cut and crisp overdrive.",
        "overrides": {
            "fx_pitch": 0.0, "fx_sub": 0.0, "fx_formant": 1400.0, "fx_growl": 0.45,
            "eq_bass": -22.0, "eq_low": -14.0, "eq_mid": 14.0, "eq_high": -10.0, "gain": 5.0,
        },
    },
    "Helium Chipmunk (+8 st)": {
        "tier": "free",
        "docstring": "Bright +8 st upward pitch shift with 2.4kHz nasal formant and crisp treble lift.",
        "overrides": {
            "fx_pitch": 8.0, "fx_sub": 0.0, "fx_formant": 2400.0, "fx_growl": 0.0,
            "eq_bass": -18.0, "eq_low": -10.0, "eq_mid": 8.0, "eq_high": 14.0, "fx_echo": 6.0,
        },
    },
    "Crystal Pixie (+12 st)": {
        "tier": "pro",
        "docstring": "Full +12 st octave shift with 3.2kHz airy formant shimmer and light stereo echo.",
        "overrides": {
            "fx_pitch": 12.0, "fx_sub": 0.0, "fx_formant": 3200.0, "fx_growl": 0.0,
            "eq_bass": -22.0, "eq_low": -14.0, "eq_mid": 6.0, "eq_high": 16.0, "fx_echo": 16.0,
        },
    },
}


def build_default_track_fx_modules() -> List[Dict[str, Any]]:
    """Returns the 8 locked default 2x4 DSP modules for a track."""
    return [
        {
            "name": name,
            "param": AVAILABLE_FX_MODULES[name]["param"],
            "value": AVAILABLE_FX_MODULES[name]["default"],
            "hpf": False,
            "mute": False,
        }
        for name in DEFAULT_2X4_MODULES
    ]


class FXInsertModuleCard(ctk.CTkFrame):
    """Single compact vertical DSP cell inside the 2x4 Default Matrix."""

    def __init__(
        self,
        master,
        fx_name: str,
        spec: Dict[str, Any],
        initial_val: float,
        is_hpf: bool,
        is_muted: bool,
        on_value_change: Callable[[str, float, bool, bool], None],
        **kwargs
    ):
        super().__init__(
            master, fg_color="#1e1e1e", corner_radius=0,
            border_width=1, border_color="#2b4c7e", width=84, height=160, **kwargs
        )
        self.pack_propagate(False)
        self.fx_name = fx_name
        self.spec = spec
        self.is_hpf = is_hpf
        self.is_muted = is_muted
        self.on_value_change = on_value_change

        ctk.CTkLabel(self, text=fx_name, font=("Arial", 10, "bold"), text_color="#00ffcc").pack(pady=(2, 1))

        btn_row = ctk.CTkFrame(self, fg_color="transparent")
        btn_row.pack(pady=(0, 2))

        self.btn_hpf = ctk.CTkButton(
            btn_row, text="HPF", width=28, height=16, font=("Arial", 8, "bold"),
            fg_color="#1f538d" if self.is_hpf else "#333333",
            command=self._toggle_hpf
        )
        if fx_name == "Gain":
            self.btn_hpf.pack(side="left", padx=2)

        self.btn_mute = ctk.CTkButton(
            btn_row, text="M", width=24, height=16, font=("Arial", 8, "bold"),
            fg_color="#8b0000" if self.is_muted else "#333333",
            command=self._toggle_mute
        )
        self.btn_mute.pack(side="left", padx=2)

        body = ctk.CTkFrame(self, fg_color="transparent")
        body.pack(expand=True, fill="y", pady=(1, 2))

        self.slider = ctk.CTkSlider(
            body,
            from_=spec["min"],
            to=spec["max"],
            orientation="vertical",
            width=14,
            height=78,
            command=self._on_slide
        )
        self.slider.set(initial_val)
        self.slider.pack(side="left", padx=(0, 4))

        self.meter = LEDMeter(body, height=78)
        self.meter.pack(side="left")

    def _on_slide(self, val):
        self.on_value_change(self.fx_name, float(val), self.is_hpf, self.is_muted)

    def _toggle_hpf(self):
        self.is_hpf = not self.is_hpf
        self.btn_hpf.configure(fg_color="#1f538d" if self.is_hpf else "#333333")
        self.on_value_change(self.fx_name, float(self.slider.get()), self.is_hpf, self.is_muted)

    def _toggle_mute(self):
        self.is_muted = not self.is_muted
        self.btn_mute.configure(fg_color="#8b0000" if self.is_muted else "#333333")
        self.on_value_change(self.fx_name, float(self.slider.get()), self.is_hpf, self.is_muted)


class FXModifierItemCard(ctk.CTkFrame):
    """Voice/Sound Changer card inside the scrollable modifier list."""

    def __init__(
        self,
        master,
        mod_name: str,
        spec: Dict[str, Any],
        enabled: bool,
        scrubber_pct: float,
        on_modifier_change: Callable[[str, bool, float], None],
        on_remove: Callable[[str], None],
        **kwargs
    ):
        super().__init__(
            master, fg_color="#222633", corner_radius=6,
            border_width=1, border_color="#00ffcc" if enabled else "#3a3a3a", **kwargs
        )
        self.mod_name = mod_name
        self.spec = spec
        self.enabled = enabled
        self.on_modifier_change = on_modifier_change
        self.on_remove = on_remove
        self._tooltip_win: Optional[tk.Toplevel] = None

        top = ctk.CTkFrame(self, fg_color="transparent")
        top.pack(fill="x", padx=6, pady=(4, 2))

        self.name_lbl = ctk.CTkLabel(
            top, text=mod_name, font=("Arial", 10, "bold"),
            text_color="#00ffcc" if enabled else "#aaaaaa", anchor="w"
        )
        self.name_lbl.pack(side="left", fill="x", expand=True)

        self.io_switch = ctk.CTkSwitch(
            top, text="I/O", width=46, font=("Arial", 8, "bold"),
            progress_color="#00b894", command=self._on_toggle_io
        )
        if enabled:
            self.io_switch.select()
        self.io_switch.pack(side="right")

        self.scrubber = ctk.CTkSlider(
            self, from_=0, to=100, number_of_steps=100, height=12,
            progress_color="#00ffcc", command=self._on_scrub
        )
        self.scrubber.set(scrubber_pct)
        self.scrubber.pack(fill="x", padx=6, pady=(2, 5))

        for w in (self, self.name_lbl):
            w.bind("<Enter>", self._on_hover_enter)
            w.bind("<Leave>", self._on_hover_leave)
            w.bind("<Button-3>", self._on_right_click)

    def _on_toggle_io(self):
        self.enabled = (self.io_switch.get() == 1)
        self.configure(border_color="#00ffcc" if self.enabled else "#3a3a3a")
        self.name_lbl.configure(text_color="#00ffcc" if self.enabled else "#aaaaaa")
        self.on_modifier_change(self.mod_name, self.enabled, float(self.scrubber.get()))

    def _on_scrub(self, val):
        self.on_modifier_change(self.mod_name, self.enabled, float(val))

    def _on_hover_enter(self, event):
        doc = self.spec.get("docstring", "")
        print(f"[FX Modifier: {self.mod_name}] {doc}")
        if self._tooltip_win is not None:
            return
        self._tooltip_win = tk.Toplevel(self)
        self._tooltip_win.wm_overrideredirect(True)
        self._tooltip_win.wm_geometry(f"+{event.x_root + 12}+{event.y_root + 12}")
        frame = tk.Frame(self._tooltip_win, bg="#111622", bd=1, relief="solid", padx=8, pady=6)
        frame.pack()
        tk.Label(
            frame, text=f"🎛 {self.mod_name} [{self.spec.get('tier', 'free').upper()}]",
            fg="#00ffcc", bg="#111622", font=("Arial", 9, "bold"), anchor="w"
        ).pack(fill="x")
        tk.Label(
            frame, text=doc, fg="white", bg="#111622",
            font=("Arial", 8), wraplength=220, justify="left"
        ).pack(fill="x", pady=(2, 0))

    def _on_hover_leave(self, event):
        if self._tooltip_win is not None:
            self._tooltip_win.destroy()
            self._tooltip_win = None

    def _on_right_click(self, event):
        menu = tk.Menu(self, tearoff=0, bg="#1e2430", fg="white", activebackground="#8b0000")
        menu.add_command(label=f"✖ Remove {self.mod_name}", command=lambda: self.on_remove(self.mod_name))
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()


class FXInsertRack(ctk.CTkFrame):
    """2x4 Default DSP Grid + Standalone Scrollable FX Modifiers Panel."""

    def __init__(
        self,
        master,
        on_fx_updated: Callable[[str, float, bool, bool], None],
        on_modifier_updated: Callable[[str, bool, float], None],
        mod_master=None,
        **kwargs
    ):
        super().__init__(master, fg_color="#161616", corner_radius=4, height=334, **kwargs)
        self.on_fx_updated = on_fx_updated
        self.on_modifier_updated = on_modifier_updated

        self.active_modules: List[Dict[str, Any]] = []
        self.active_modifiers: List[Dict[str, Any]] = []
        self.cards: Dict[str, FXInsertModuleCard] = {}
        self._rendered_mod_sig: Optional[tuple] = None

        left_grid = ctk.CTkFrame(self, fg_color="transparent")
        left_grid.pack(side="left", fill="both", expand=True, padx=3, pady=3)

        self.top_row = ctk.CTkFrame(left_grid, fg_color="transparent")
        self.top_row.pack(fill="x", pady=(0, 2))

        self.bottom_row = ctk.CTkFrame(left_grid, fg_color="transparent")
        self.bottom_row.pack(fill="x", pady=(2, 0))

        self.mod_wrapper = ctk.CTkFrame(
            mod_master if mod_master is not None else master,
            fg_color="#1b1e26",
            corner_radius=4,
            width=195,
            height=334,
        )
        self.mod_wrapper.pack_propagate(False)

        pan_bar = ctk.CTkFrame(left_grid, fg_color="#1e1e1e", height=26, corner_radius=4)
        pan_bar.pack(fill="x", padx=3, pady=(4, 0))
        pan_bar.pack_propagate(False)

        ctk.CTkLabel(
            pan_bar, text="Stereo Out:", font=("Arial", 9, "bold"), text_color="#00ffcc"
        ).pack(side="left", padx=(8, 6))

        self.pan_switch = ctk.CTkSegmentedButton(
            pan_bar,
            values=["L", "Both", "R"],
            width=165,
            height=20,
            font=("Arial", 9, "bold"),
            selected_color="#1f538d",
            command=self._on_pan_switch_changed,
        )
        self.pan_switch.set("Both")
        self.pan_switch.pack(side="right", padx=6, pady=3)

        ctk.CTkLabel(
            self.mod_wrapper, text="FX Modifiers (I/O)", font=("Arial", 10, "bold"), text_color="#00ffcc"
        ).pack(pady=(4, 2))

        self.mod_scroll = ctk.CTkScrollableFrame(self.mod_wrapper, fg_color="transparent", width=175)
        self.mod_scroll.pack(fill="both", expand=True, padx=4, pady=(0, 4))

        self.active_modules = build_default_track_fx_modules()
        self.render_slots()
        self.render_modifiers()

    def set_track_state(self, modules: List[Dict[str, Any]], modifiers: List[Dict[str, Any]]):
        """Swaps active track DSP state in-place (< 2ms, zero widget destruction)."""
        existing_by_name = {m["name"]: m for m in modules}
        ordered: List[Dict[str, Any]] = []
        for name in DEFAULT_2X4_MODULES:
            spec = AVAILABLE_FX_MODULES[name]
            if name in existing_by_name:
                ordered.append(existing_by_name[name])
            else:
                ordered.append({
                    "name": name,
                    "param": spec["param"],
                    "value": spec["default"],
                    "hpf": False,
                    "mute": False,
                })
        modules[:] = ordered
        self.active_modules = modules
        self.active_modifiers = modifiers

        # Update the 8 existing 2x4 cards in-place instead of destroying/recreating them
        if len(self.cards) < 8:
            self.render_slots()
        else:
            for mod in self.active_modules:
                fx_name = mod["name"]
                card = self.cards.get(fx_name)
                if card is not None:
                    spec = AVAILABLE_FX_MODULES[fx_name]
                    card.is_hpf = bool(mod.get("hpf", False))
                    card.is_muted = bool(mod.get("mute", False))
                    card.btn_hpf.configure(fg_color="#1f538d" if card.is_hpf else "#333333")
                    card.btn_mute.configure(fg_color="#8b0000" if card.is_muted else "#333333")
                    card.slider.set(float(mod.get("value", spec["default"])))

            mod_sig = tuple((m["name"], bool(m.get("enabled", True))) for m in self.active_modifiers)
            if mod_sig != self._rendered_mod_sig:
                self._rendered_mod_sig = mod_sig
                self.render_modifiers()

    def add_modifier(self, mod_name: str) -> bool:
        if mod_name not in VOICE_SOUND_MODIFIERS:
            return False
        if any(m["name"] == mod_name for m in self.active_modifiers):
            return False
        self.active_modifiers.append({"name": mod_name, "enabled": True, "scrubber": 100.0})
        self.render_modifiers()
        self.on_modifier_updated(mod_name, True, 100.0)
        return True

    def remove_modifier(self, mod_name: str):
        self.active_modifiers[:] = [m for m in self.active_modifiers if m["name"] != mod_name]
        self.render_modifiers()
        self.on_modifier_updated(mod_name, False, 0.0)

    def render_slots(self):
        for w in self.top_row.winfo_children():
            w.destroy()
        for w in self.bottom_row.winfo_children():
            w.destroy()
        self.cards.clear()

        for slot_i, mod in enumerate(self.active_modules[:8]):
            target_row = self.top_row if slot_i < 4 else self.bottom_row
            fx_name = mod["name"]
            spec = AVAILABLE_FX_MODULES[fx_name]
            card = FXInsertModuleCard(
                target_row,
                fx_name=fx_name,
                spec=spec,
                initial_val=float(mod.get("value", spec["default"])),
                is_hpf=bool(mod.get("hpf", False)),
                is_muted=bool(mod.get("mute", False)),
                on_value_change=self._handle_card_change,
            )
            card.pack(side="left", padx=3, pady=1)
            self.cards[fx_name] = card

    def update_slot_values_in_place(self, param_updates: Dict[str, float]):
        """Updates 2x4 sliders in-place without destroying/recreating widgets during live scrubbing."""
        for mod in self.active_modules:
            p = mod["param"]
            if p in param_updates:
                new_val = float(param_updates[p])
                mod["value"] = new_val
                card = self.cards.get(mod["name"])
                if card is not None:
                    card.slider.set(new_val)

    def render_modifiers(self):
        for w in self.mod_scroll.winfo_children():
            w.destroy()

        if not self.active_modifiers:
            ctk.CTkLabel(
                self.mod_scroll,
                text="Click '+' on Hardware I/O\nto add Voice / Sound\nFX Modifiers.",
                font=("Arial", 9),
                text_color="gray",
                justify="center",
            ).pack(pady=35)
            return

        for mod in self.active_modifiers:
            m_name = mod["name"]
            spec = VOICE_SOUND_MODIFIERS.get(m_name)
            if not spec:
                continue
            card = FXModifierItemCard(
                self.mod_scroll,
                mod_name=m_name,
                spec=spec,
                enabled=bool(mod.get("enabled", True)),
                scrubber_pct=float(mod.get("scrubber", 100.0)),
                on_modifier_change=self._handle_modifier_change,
                on_remove=self.remove_modifier,
            )
            card.pack(fill="x", pady=3)

    def _handle_card_change(self, fx_name: str, val: float, is_hpf: bool, is_muted: bool):
        for mod in self.active_modules:
            if mod["name"] == fx_name:
                mod["value"] = val
                mod["hpf"] = is_hpf
                mod["mute"] = is_muted
                break
        self.on_fx_updated(fx_name, val, is_hpf, is_muted)

    def _on_pan_switch_changed(self, choice: str):
        pan_val = -100.0 if choice == "L" else (100.0 if choice == "R" else 0.0)
        self.on_fx_updated("__PAN__", pan_val, False, False)

    def set_pan_from_value(self, pan_val: float):
        mode = "L" if pan_val <= -35.0 else ("R" if pan_val >= 35.0 else "Both")
        if self.pan_switch.get() != mode:
            self.pan_switch.set(mode)

    def _handle_modifier_change(self, mod_name: str, enabled: bool, scrubber_pct: float):
        for mod in self.active_modifiers:
            if mod["name"] == mod_name:
                mod["enabled"] = enabled
                mod["scrubber"] = scrubber_pct
                break
        self.on_modifier_updated(mod_name, enabled, scrubber_pct)

    def update_meters(self, peak: float):
        for card in self.cards.values():
            card.meter.set_level(0.0 if card.is_muted else peak)