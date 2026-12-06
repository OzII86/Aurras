# --- core/pack_generator.py (Plugin Loader) ---
import os
import json
import importlib
import core.packs as packs_pkg
import pkgutil
import soundfile as sf
import numpy as np
from typing import Dict, Any, List, Optional
from core.packs.dsp_primitives import SAMPLE_RATE
from core.keyboard_layout import PHYSICAL_40_KEYS

FREE_PACKS = {"Starter_Pack"}
ADMIN_MASTER_KEY = "AURRAS-ADMIN-MASTER-2026"

GRID_MODE_DIRS = {
    "3x3": ("3x3", 9),
    "Full (36)": ("Full_36", 40),
    "Full (40)": ("Full_36", 40),
}
# core/keyboard_layout.py
def get_packs_dir_for_grid(grid_mode: str = "3x3") -> tuple[str, str, int]:
    """Returns (abs_packs_dir, grid_folder_name, pad_count) for the requested grid_mode."""
    folder_name, pad_count = GRID_MODE_DIRS.get(grid_mode, ("3x3", 9))
    abs_dir = os.path.join(os.getcwd(), "Vault", "Presets", folder_name, "Packs")
    return abs_dir, folder_name, pad_count


def discover_pack_plugins() -> Dict[str, Any]:
    """
    Dynamically discovers all standalone `pack_*.py` generator modules inside `core/packs/`.
    Each module exposes PACK_NAME (str), DEFAULT_BPM (float), and get_36_pads() -> list.
    """
    
    plugins: Dict[str, Any] = {}

    for _, mod_name, is_pkg in pkgutil.iter_modules(packs_pkg.__path__):
        if is_pkg or not mod_name.startswith("pack_"):
            continue
        try:
            module = importlib.import_module(f"core.packs.{mod_name}")
            pack_name = getattr(module, "PACK_NAME", None)
            if pack_name and hasattr(module, "get_36_pads"):
                plugins[pack_name] = module
        except Exception as e:
            print(f"[PackOrchestrator] Error loading plugin '{mod_name}': {e}")

    # Ensure Starter_Pack is always ordered first in the plugin registry
    ordered = {"Starter_Pack": plugins.pop("Starter_Pack")} if "Starter_Pack" in plugins else {}
    ordered.update(dict(sorted(plugins.items())))
    return ordered

def build_single_pack(
    pack_name: str,
    module: Any,
    grid_mode: str = "3x3",
    force_rebuild: bool = False,
) -> Optional[str]:
    """
    Generates a complete Sound Pack folder containing real synthesized WAV files
    (9 for 3x3, 40 for Full_36) and its pack_manifest.json.
    Automatically upgrades any legacy 36-pad Full_36 manifest to all 40 keys.
    """
    grid_folder, pad_count = GRID_MODE_DIRS.get(grid_mode, ("3x3", 9))
    pack_dir = os.path.join(os.getcwd(), "Vault", "Presets", grid_folder, "Packs", pack_name)
    os.makedirs(pack_dir, exist_ok=True)
    manifest_path = os.path.join(pack_dir, "pack_manifest.json")

    if not force_rebuild and os.path.isfile(manifest_path):
        try:
            with open(manifest_path, "r", encoding="utf-8") as f:
                existing = json.load(f)
            if len(existing.get("slots", {})) >= pad_count:
                return manifest_path
        except Exception:
            pass

    full_pads = module.get_36_pads()
    default_bpm = float(getattr(module, "DEFAULT_BPM", 120.0))

    slots = {}
    for idx in range(pad_count):
        base_fname, label, _old_key, audio_data, choke = full_pads[idx % len(full_pads)]
        key_char = PHYSICAL_40_KEYS[idx] if idx < len(PHYSICAL_40_KEYS) else _old_key

        if idx >= len(full_pads):
            fname = f"pad_{idx + 1:02d}_{base_fname}"
            pad_label = f"{label} Hi"
            ratio = 2.0 ** (5.0 / 12.0)
            new_len = max(1, int(len(audio_data) / ratio))
            arr = np.asarray(audio_data, dtype=np.float32)
            x_new = np.linspace(0, len(arr) - 1, new_len)
            x_old = np.arange(len(arr))
            if arr.ndim == 2:
                wav_samples = np.column_stack([
                    np.interp(x_new, x_old, arr[:, ch]) for ch in range(arr.shape[1])
                ]).astype(np.float32)
            else:
                wav_samples = np.interp(x_new, x_old, arr).astype(np.float32)
        else:
            fname = base_fname
            pad_label = label
            wav_samples = audio_data

        rel_path = os.path.join("Vault", "Presets", grid_folder, "Packs", pack_name, fname).replace("\\", "/")
        abs_path = os.path.join(pack_dir, fname)

        if force_rebuild or not os.path.exists(abs_path):
            sf.write(abs_path, wav_samples, SAMPLE_RATE, subtype="PCM_16")

        slots[f"slot_{idx}"] = {
            "label": pad_label,
            "hotkey": key_char,
            "sample": rel_path,
            "base_sample": rel_path,
            "pitch": 0.0,
            "bass": 0.0,
            "treble": 0.0,
            "duration": 0.0,
            "volume": 1.0,
            "choke": bool(choke),
        }

    manifest = {
        "pack_name": pack_name,
        "grid_mode": grid_mode,
        "pad_count": pad_count,
        "bpm": default_bpm,
        "slots": slots,
    }
    with open(manifest_path, "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=4)

    return manifest_path


def build_all_expansion_packs(
    grid_mode: str = "3x3",
    unlocked_packs: set[str] | None = None,
    master_key_active: bool = False
) -> List[str]:
    """
    Builds only free packs (Starter_Pack) unless `master_key_active` is True
    or the pack name is present in `unlocked_packs`.
    """
    plugins = discover_pack_plugins()
    allowed = set(FREE_PACKS)
    if unlocked_packs:
        allowed.update(unlocked_packs)

    built_names: List[str] = []
    for pack_name, mod in plugins.items():
        if not master_key_active and pack_name not in allowed:
            continue

        build_single_pack(pack_name, mod, grid_mode)
        built_names.append(pack_name)

    return built_names


if __name__ == "__main__":
    for mode in ("3x3", "Full (36)"):
        build_all_expansion_packs(mode)