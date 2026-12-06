# core/input_bindings.py
"""
Standalone Headless Engine (HIVE / EMA Archive Ready):
Manages user-editable Mouse Gesture & Global Keyboard Shortcut bindings with
JSON persistence (config/input_bindings.json) and instant default resets.
Zero UI or audio dependencies.
"""
import os
import json
from typing import Dict, Any

ENGINE_MANIFEST = {
    "module_name": "input_bindings",
    "version": "1.0.0",
    "category": "input_routing",
    "dependencies": ["stdlib_only"],
    "hive_read_access": True,
    "exports": ["InputBindingsEngine", "DEFAULT_BINDINGS"],
    "use_cases": [
        "User-editable mouse gesture mapping (Left/Right Hold+Drag, Clicks, Wheel)",
        "Global keyboard shortcut persistence & runtime rebinding",
        "Cross-application input profiles for HIVE / EMA standalone engines",
    ],
}

DEFAULT_BINDINGS: Dict[str, Dict[str, Any]] = {
    "timeline_mouse": {
        "select_or_drag_clip": {
            "label": "Select / Move Clip",
            "binding": "Left-Click + Drag",
            "event": "<Button-1>",
            "motion": "<B1-Motion>",
            "release": "<ButtonRelease-1>",
        },
        "select_region": {
            "label": "Highlight Time Region",
            "binding": "Ctrl + Left-Drag",
            "event": "<Control-Button-1>",
            "motion": "<Control-B1-Motion>",
            "release": "<Control-ButtonRelease-1>",
        },
        "clip_context_or_trim": {
            "label": "Clip Context / Slip Trim",
            "binding": "Right-Click + Drag",
            "event": "<Button-3>",
            "motion": "<B3-Motion>",
            "release": "<ButtonRelease-3>",
        },
        "zoom_timeline": {
            "label": "Zoom Timeline Horizontal",
            "binding": "MouseWheel",
            "event": "<MouseWheel>",
            "motion": "",
            "release": "",
        },
    },
    "soundboard_mouse": {
        "trigger_pad": {
            "label": "Trigger / Play Pad",
            "binding": "Left-Click",
            "event": "<Button-1>",
            "motion": "",
            "release": "",
        },
        "inspect_pad": {
            "label": "Open Pad in Inspector",
            "binding": "Right-Click",
            "event": "<Button-3>",
            "motion": "",
            "release": "",
        },
        "quick_pitch_drag": {
            "label": "Quick Pitch Bend Drag",
            "binding": "Right-Hold + Drag",
            "event": "<Button-3>",
            "motion": "<B3-Motion>",
            "release": "<ButtonRelease-3>",
        },
    },
    "global_shortcuts": {
        "play_stop": {"label": "Play / Stop Transport", "key": "space"},
        "toggle_record": {"label": "Arm / Toggle Record", "key": "r"},
        "undo_action": {"label": "Undo Last Action", "key": "Control-z"},
        "delete_region": {"label": "Delete Selected Region", "key": "Delete"},
        "toggle_numlock_bank": {"label": "Switch 3x3 Bank A/B", "key": "Tab"},
    },
}


class InputBindingsEngine:
    """Headless persistence & lookup engine for custom mouse gestures and hotkeys."""

    def __init__(self, config_path: str = "config/input_bindings.json"):
        self.config_path = config_path
        self.bindings: Dict[str, Dict[str, Any]] = {}
        self.load()

    def load(self) -> Dict[str, Dict[str, Any]]:
        os.makedirs(os.path.dirname(self.config_path) or ".", exist_ok=True)
        if os.path.isfile(self.config_path):
            try:
                with open(self.config_path, "r", encoding="utf-8") as f:
                    loaded = json.load(f)
                self.bindings = self._merge_defaults(loaded)
                return self.bindings
            except Exception as e:
                print(f"[InputBindings] Error reading config, restoring defaults: {e}")

        self.reset_to_defaults()
        return self.bindings

    def _merge_defaults(self, loaded: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
        merged = json.loads(json.dumps(DEFAULT_BINDINGS))
        for section, actions in merged.items():
            if isinstance(loaded.get(section), dict):
                for action_id, spec in actions.items():
                    if isinstance(loaded[section].get(action_id), dict):
                        spec.update(loaded[section][action_id])
        return merged

    def save(self):
        os.makedirs(os.path.dirname(self.config_path) or ".", exist_ok=True)
        with open(self.config_path, "w", encoding="utf-8") as f:
            json.dump(self.bindings, f, indent=4)

    def reset_to_defaults(self):
        self.bindings = json.loads(json.dumps(DEFAULT_BINDINGS))
        self.save()

    def update_mouse_binding(self, section: str, action_id: str, preset_name: str):
        preset_map = {
            "Left-Click": ("<Button-1>", "", ""),
            "Left-Click + Drag": ("<Button-1>", "<B1-Motion>", "<ButtonRelease-1>"),
            "Ctrl + Left-Drag": ("<Control-Button-1>", "<Control-B1-Motion>", "<Control-ButtonRelease-1>"),
            "Shift + Left-Drag": ("<Shift-Button-1>", "<Shift-B1-Motion>", "<Shift-ButtonRelease-1>"),
            "Right-Click": ("<Button-3>", "", ""),
            "Right-Click + Drag": ("<Button-3>", "<B3-Motion>", "<ButtonRelease-3>"),
            "Right-Hold + Drag": ("<Button-3>", "<B3-Motion>", "<ButtonRelease-3>"),
            "Middle-Click + Drag": ("<Button-2>", "<B2-Motion>", "<ButtonRelease-2>"),
            "MouseWheel": ("<MouseWheel>", "", ""),
        }
        if section in self.bindings and action_id in self.bindings[section]:
            ev, mot, rel = preset_map.get(preset_name, ("<Button-1>", "", ""))
            self.bindings[section][action_id]["binding"] = preset_name
            self.bindings[section][action_id]["event"] = ev
            self.bindings[section][action_id]["motion"] = mot
            self.bindings[section][action_id]["release"] = rel
            self.save()

    def update_shortcut(self, action_id: str, new_key: str):
        if "global_shortcuts" in self.bindings and action_id in self.bindings["global_shortcuts"]:
            self.bindings["global_shortcuts"][action_id]["key"] = new_key.strip()
            self.save()

    def get_mouse_spec(self, section: str, action_id: str) -> Dict[str, Any]:
        return self.bindings.get(section, {}).get(action_id, {})

    def get_shortcut_key(self, action_id: str) -> str:
        return self.bindings.get("global_shortcuts", {}).get(action_id, {}).get("key", "")