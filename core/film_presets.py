"""Built-in and custom film style presets.

Each preset is a plain dict (JSON-serialisable) describing every stage of
the conversion pipeline in core.image_converter. Built-in presets are
read-only; user presets live in presets/custom_presets.json and can be
duplicated, edited, exported and imported.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Optional

BUILT_IN_PRESETS: dict[str, dict] = {
    "Kodak Portra 400": {
        "description": "Warm skin tones, fine grain, neutral shadows",
        "orange_mask_correction": [1.0, 0.72, 0.45],
        "white_balance": {"temperature": 5500, "tint": 5},
        "exposure": 0.0,
        "contrast": -10,
        "highlights": -15,
        "shadows": 10,
        "tone_curve": {
            "r": [[0, 0], [64, 70], [128, 132], [192, 196], [255, 255]],
            "g": [[0, 0], [128, 128], [255, 255]],
            "b": [[0, 5], [128, 122], [255, 245]],
        },
        "color_grade": {
            "shadows_hsl": [30, 10, 0],
            "highlights_hsl": [40, 8, 0],
        },
        "grain": {"amount": 15, "size": 25, "roughness": 50},
        "fade": 5,
    },
    "Kodak Gold 200": {
        "description": "Golden warmth, nostalgic consumer-film look",
        "orange_mask_correction": [1.0, 0.70, 0.42],
        "white_balance": {"temperature": 5900, "tint": 3},
        "exposure": 0.05,
        "contrast": 5,
        "highlights": -10,
        "shadows": 5,
        "tone_curve": {
            "r": [[0, 2], [64, 74], [128, 138], [255, 255]],
            "g": [[0, 0], [128, 130], [255, 252]],
            "b": [[0, 8], [128, 118], [255, 238]],
        },
        "color_grade": {
            "shadows_hsl": [35, 12, 0],
            "highlights_hsl": [45, 15, 2],
        },
        "grain": {"amount": 22, "size": 30, "roughness": 55},
        "fade": 4,
    },
    "Fuji Velvia 50": {
        "description": "Vivid, saturated, high contrast slide-film look",
        "orange_mask_correction": [1.0, 0.95, 0.90],
        "white_balance": {"temperature": 5400, "tint": -2},
        "exposure": 0.0,
        "contrast": 25,
        "highlights": -5,
        "shadows": -10,
        "tone_curve": {
            "r": [[0, 0], [64, 58], [192, 200], [255, 255]],
            "g": [[0, 0], [64, 60], [192, 198], [255, 255]],
            "b": [[0, 0], [64, 62], [192, 200], [255, 255]],
        },
        "color_grade": {
            "shadows_hsl": [220, 8, -2],
            "highlights_hsl": [0, 6, 0],
        },
        "grain": {"amount": 8, "size": 15, "roughness": 35},
        "fade": 0,
    },
    "Fuji Pro 400H": {
        "description": "Soft, pastel, cooler tones with airy highlights",
        "orange_mask_correction": [1.0, 0.74, 0.48],
        "white_balance": {"temperature": 5200, "tint": -4},
        "exposure": 0.1,
        "contrast": -15,
        "highlights": -20,
        "shadows": 15,
        "tone_curve": {
            "r": [[0, 4], [128, 126], [255, 250]],
            "g": [[0, 4], [128, 132], [255, 253]],
            "b": [[0, 8], [128, 132], [255, 250]],
        },
        "color_grade": {
            "shadows_hsl": [180, 8, 2],
            "highlights_hsl": [140, 6, 3],
        },
        "grain": {"amount": 14, "size": 22, "roughness": 45},
        "fade": 8,
    },
    "Ilford HP5 B&W": {
        "description": "Classic black & white, punchy contrast",
        "black_white": True,
        "bw_mix": [0.28, 0.55, 0.17],
        "orange_mask_correction": [1.0, 1.0, 1.0],
        "white_balance": {"temperature": 5500, "tint": 0},
        "exposure": 0.0,
        "contrast": 20,
        "highlights": -10,
        "shadows": 5,
        "tone_curve": {
            "r": [[0, 0], [64, 56], [192, 200], [255, 255]],
            "g": [[0, 0], [64, 56], [192, 200], [255, 255]],
            "b": [[0, 0], [64, 56], [192, 200], [255, 255]],
        },
        "color_grade": {},
        "grain": {"amount": 28, "size": 35, "roughness": 60},
        "fade": 3,
    },
    "Kodak Tri-X 400 B&W": {
        "description": "Gritty black & white, strong grain, deep blacks",
        "black_white": True,
        "bw_mix": [0.30, 0.59, 0.11],
        "orange_mask_correction": [1.0, 1.0, 1.0],
        "white_balance": {"temperature": 5500, "tint": 0},
        "exposure": -0.05,
        "contrast": 30,
        "highlights": -5,
        "shadows": -5,
        "tone_curve": {
            "r": [[0, 0], [48, 36], [200, 212], [255, 255]],
            "g": [[0, 0], [48, 36], [200, 212], [255, 255]],
            "b": [[0, 0], [48, 36], [200, 212], [255, 255]],
        },
        "color_grade": {},
        "grain": {"amount": 40, "size": 45, "roughness": 70},
        "fade": 0,
    },
    "Cinestill 800T": {
        "description": "Tungsten-balanced, cinematic teal shadows and warm glow",
        "orange_mask_correction": [1.0, 0.78, 0.55],
        "white_balance": {"temperature": 4400, "tint": 6},
        "exposure": 0.0,
        "contrast": 0,
        "highlights": -12,
        "shadows": 12,
        "tone_curve": {
            "r": [[0, 6], [128, 134], [255, 252]],
            "g": [[0, 4], [128, 126], [255, 250]],
            "b": [[0, 12], [128, 130], [255, 248]],
        },
        "color_grade": {
            "shadows_hsl": [200, 18, 0],
            "highlights_hsl": [30, 14, 2],
        },
        "grain": {"amount": 26, "size": 32, "roughness": 55},
        "fade": 6,
    },
    "Agfa Vista 200": {
        "description": "Punchy colours with a slight green cast",
        "orange_mask_correction": [1.0, 0.71, 0.44],
        "white_balance": {"temperature": 5600, "tint": -6},
        "exposure": 0.0,
        "contrast": 12,
        "highlights": -8,
        "shadows": 4,
        "tone_curve": {
            "r": [[0, 0], [128, 130], [255, 252]],
            "g": [[0, 2], [128, 134], [255, 255]],
            "b": [[0, 4], [128, 122], [255, 244]],
        },
        "color_grade": {
            "shadows_hsl": [100, 8, 0],
            "highlights_hsl": [55, 10, 0],
        },
        "grain": {"amount": 20, "size": 28, "roughness": 50},
        "fade": 2,
    },
}


class PresetManager:
    """Manages built-in (read-only) and user (custom) presets.

    Custom presets are persisted to a JSON file and merged with the
    built-in set for display. Name collisions resolve in favour of the
    built-in preset; duplicates are auto-suffixed.
    """

    def __init__(self, custom_presets_path: Path):
        """Create a manager backed by the given custom presets JSON file."""
        self.custom_path = Path(custom_presets_path)
        self.custom_presets: dict[str, dict] = {}
        self._load_custom()

    # -- queries ------------------------------------------------------------

    def builtin_names(self) -> list[str]:
        """Return built-in preset names in display order."""
        return list(BUILT_IN_PRESETS.keys())

    def custom_names(self) -> list[str]:
        """Return custom preset names sorted alphabetically."""
        return sorted(self.custom_presets.keys())

    def all_names(self) -> list[str]:
        """Return all preset names, built-in first."""
        return self.builtin_names() + self.custom_names()

    def is_builtin(self, name: str) -> bool:
        """True if the preset is a read-only built-in."""
        return name in BUILT_IN_PRESETS

    def get(self, name: str) -> Optional[dict]:
        """Return a deep copy of the named preset, or None if unknown."""
        if name in BUILT_IN_PRESETS:
            return copy.deepcopy(BUILT_IN_PRESETS[name])
        if name in self.custom_presets:
            return copy.deepcopy(self.custom_presets[name])
        return None

    # -- mutations ----------------------------------------------------------

    def duplicate(self, name: str) -> Optional[str]:
        """Duplicate a preset into the custom set; returns the new name."""
        src = self.get(name)
        if src is None:
            return None
        new_name = self._unique_name(f"{name} Copy")
        self.custom_presets[new_name] = src
        self._save_custom()
        return new_name

    def save_custom(self, name: str, preset: dict) -> bool:
        """Create or update a custom preset. Built-in names are rejected."""
        if name in BUILT_IN_PRESETS:
            return False
        self.custom_presets[name] = copy.deepcopy(preset)
        self._save_custom()
        return True

    def delete_custom(self, name: str) -> bool:
        """Delete a custom preset. Built-ins cannot be deleted."""
        if name in self.custom_presets:
            del self.custom_presets[name]
            self._save_custom()
            return True
        return False

    def export_preset(self, name: str, dest: Path) -> bool:
        """Export a preset (built-in or custom) to a standalone JSON file."""
        preset = self.get(name)
        if preset is None:
            return False
        payload = {"name": name, "preset": preset}
        Path(dest).write_text(
            json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        return True

    def import_preset(self, src: Path) -> Optional[str]:
        """Import a preset from a JSON file; returns the stored name."""
        try:
            payload = json.loads(Path(src).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None
        name = payload.get("name") or Path(src).stem
        preset = payload.get("preset")
        if not isinstance(preset, dict):
            return None
        name = self._unique_name(name)
        self.custom_presets[name] = preset
        self._save_custom()
        return name

    # -- internals ----------------------------------------------------------

    def _unique_name(self, base: str) -> str:
        """Return base, or base (2), (3)... avoiding all existing names."""
        existing = set(BUILT_IN_PRESETS) | set(self.custom_presets)
        if base not in existing:
            return base
        i = 2
        while f"{base} ({i})" in existing:
            i += 1
        return f"{base} ({i})"

    def _load_custom(self) -> None:
        """Load custom presets from disk, tolerating a missing/corrupt file."""
        if not self.custom_path.exists():
            return
        try:
            data = json.loads(self.custom_path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                self.custom_presets = {
                    k: v for k, v in data.items() if isinstance(v, dict)
                }
        except (OSError, json.JSONDecodeError):
            self.custom_presets = {}

    def _save_custom(self) -> None:
        """Persist custom presets to disk."""
        self.custom_path.parent.mkdir(parents=True, exist_ok=True)
        self.custom_path.write_text(
            json.dumps(self.custom_presets, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
