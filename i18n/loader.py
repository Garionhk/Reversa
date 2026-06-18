"""JSON-based translation loader.

Loads i18n/language_<code>.json and exposes t(key) lookups with
str.format keyword substitution. Falls back to English when a language
file is missing, and to the raw key when a string is missing.
"""

from __future__ import annotations

import json

from paths import resource_dir

# Resolve via resource_dir so language files are found both in development
# and inside a PyInstaller bundle (sys._MEIPASS/i18n).
I18N_DIR = resource_dir() / "i18n"


class I18n:
    """Translation table with runtime language switching."""

    def __init__(self, lang_code: str = "en"):
        """Load the given language (default English)."""
        self._strings: dict[str, str] = {}
        self.lang_code = "en"
        self.load(lang_code)

    def load(self, lang_code: str) -> None:
        """Load a language file, falling back to English if absent."""
        path = I18N_DIR / f"language_{lang_code}.json"
        if not path.exists():
            lang_code = "en"
            path = I18N_DIR / "language_en.json"
        with open(path, encoding="utf-8") as f:
            self._strings = json.load(f)
        self.lang_code = lang_code

    def t(self, key: str, **kwargs) -> str:
        """Translate key, with optional format kwargs."""
        text = self._strings.get(key, key)
        if kwargs:
            try:
                return text.format(**kwargs)
            except (KeyError, IndexError):
                return text
        return text

    @staticmethod
    def available_languages() -> list[str]:
        """Return language codes for which a JSON file exists."""
        codes = []
        for f in sorted(I18N_DIR.glob("language_*.json")):
            codes.append(f.stem.replace("language_", ""))
        return codes
