# core/keyboard_layout.py
"""
Standalone Headless Engine (HIVE / EMA Archive Ready):
Models a staggered physical QWERTY keyboard matrix (4 rows x 9-10 keys) with
spatial stagger offsets, finger-zone metadata, and bidirectional key/slot lookup.
Zero UI or audio dependencies — designed for plug-and-play reuse in DAW pad matrices,
typing tutors, and macro controllers.
"""
from dataclasses import dataclass, asdict
from typing import List, Dict, Optional, Tuple

ENGINE_MANIFEST = {
    "module_name": "keyboard_layout",
    "version": "1.0.0",
    "category": "input_topology",
    "dependencies": ["stdlib_only"],
    "hive_read_access": True,
    "exports": [
        "KeySpec",
        "KeyboardLayoutEngine",
        "PHYSICAL_36_ROWS",
        "PHYSICAL_36_KEYS",
    ],
    "use_cases": [
        "Visual physical-keyboard pad grids (DAW soundboards)",
        "Touch-typing tutor games & finger-zone drills",
        "Hardware macro layer visualizers",
    ],
}

# 4 staggered physical keyboard rows (9 keys per row = 36 physical pads)
PHYSICAL_36_ROWS: List[Dict] = [
    {
        "row_idx": 0,
        "name": "Number Row",
        "stagger_ratio": 0.0,
        "keys": ["1", "2", "3", "4", "5", "6", "7", "8", "9"],
        "fingers": ["L_PINKY", "L_RING", "L_MIDDLE", "L_INDEX", "L_INDEX", "R_INDEX", "R_INDEX", "R_MIDDLE", "R_RING"],
    },
    {
        "row_idx": 1,
        "name": "Top QWERTY Row",
        "stagger_ratio": 0.35,
        "keys": ["q", "w", "e", "r", "t", "y", "u", "i", "o"],
        "fingers": ["L_PINKY", "L_RING", "L_MIDDLE", "L_INDEX", "L_INDEX", "R_INDEX", "R_INDEX", "R_MIDDLE", "R_RING"],
    },
    {
        "row_idx": 2,
        "name": "Home Row",
        "stagger_ratio": 0.60,
        "keys": ["a", "s", "d", "f", "g", "h", "j", "k", "l"],
        "fingers": ["L_PINKY", "L_RING", "L_MIDDLE", "L_INDEX", "L_INDEX", "R_INDEX", "R_INDEX", "R_MIDDLE", "R_RING"],
    },
    {
        "row_idx": 3,
        "name": "Bottom Row",
        "stagger_ratio": 0.95,
        "keys": ["z", "x", "c", "v", "b", "n", "m", ",", "."],
        "fingers": ["L_PINKY", "L_RING", "L_MIDDLE", "L_INDEX", "L_INDEX", "R_INDEX", "R_INDEX", "R_MIDDLE", "R_RING"],
    },
]

PHYSICAL_36_KEYS: List[str] = [
    k for row in PHYSICAL_36_ROWS for k in row["keys"]
]


@dataclass(frozen=True)
class KeySpec:
    slot_idx: int
    key: str
    display_label: str
    row: int
    col: int
    stagger_ratio: float
    finger_zone: str
    is_home_row: bool


class KeyboardLayoutEngine:
    """Headless spatial keyboard topology engine for 36-key staggered QWERTY grids."""

    def __init__(self, rows_spec: Optional[List[Dict]] = None):
        self.rows_spec = rows_spec if rows_spec is not None else PHYSICAL_36_ROWS
        self._specs: List[KeySpec] = []
        self._key_to_spec: Dict[str, KeySpec] = {}
        self._build_index()

    def _build_index(self):
        self._specs.clear()
        self._key_to_spec.clear()
        idx = 0
        for row_info in self.rows_spec:
            r_idx = int(row_info["row_idx"])
            stagger = float(row_info.get("stagger_ratio", 0.0))
            keys = row_info["keys"]
            fingers = row_info.get("fingers", ["ANY"] * len(keys))
            for c_idx, k in enumerate(keys):
                norm_k = k.lower()
                spec = KeySpec(
                    slot_idx=idx,
                    key=norm_k,
                    display_label=norm_k.upper(),
                    row=r_idx,
                    col=c_idx,
                    stagger_ratio=stagger,
                    finger_zone=fingers[c_idx] if c_idx < len(fingers) else "ANY",
                    is_home_row=(r_idx == 2),
                )
                self._specs.append(spec)
                self._key_to_spec[norm_k] = spec
                idx += 1

    def get_all_keys(self) -> List[KeySpec]:
        return list(self._specs)

    def get_rows(self) -> List[List[KeySpec]]:
        grouped: Dict[int, List[KeySpec]] = {}
        for spec in self._specs:
            grouped.setdefault(spec.row, []).append(spec)
        return [grouped[r] for r in sorted(grouped.keys())]

    def get_by_slot(self, slot_idx: int) -> Optional[KeySpec]:
        return self._specs[slot_idx] if 0 <= slot_idx < len(self._specs) else None

    def get_by_key(self, key_char: str) -> Optional[KeySpec]:
        return self._key_to_spec.get(key_char.strip().lower())

    def get_slot_for_key(self, key_char: str) -> int:
        spec = self.get_by_key(key_char)
        return spec.slot_idx if spec else -1

    def to_hive_schema(self) -> Dict:
        """Exports full topology & manifest for HIVE Librarian / ChromaDB indexing."""
        return {
            "manifest": ENGINE_MANIFEST,
            "total_keys": len(self._specs),
            "keys": [asdict(s) for s in self._specs],
        }