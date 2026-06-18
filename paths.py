"""Filesystem locations that work both in development and when frozen.

When the app is packaged with PyInstaller, read-only resources (the i18n
files) live inside the bundle's temporary extraction directory
(``sys._MEIPASS``), while writable files (config.json, custom presets)
must go to a persistent per-user directory instead — writing into the
bundle's temp folder would be lost when the app exits.
"""

from __future__ import annotations

import os
import platform
import sys
from pathlib import Path

APP_NAME = "Reversa"


def _is_frozen() -> bool:
    """True when running from a PyInstaller (or similar) bundle."""
    return getattr(sys, "frozen", False)


def resource_dir() -> Path:
    """Base directory for bundled, read-only resources (e.g. i18n files)."""
    if _is_frozen():
        # PyInstaller extracts data files here; falls back to the exe dir.
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
    # In development this file sits at the project root (reversa/).
    return Path(__file__).resolve().parent


def user_data_dir() -> Path:
    """Persistent, writable per-user directory for settings and presets.

    Created on first access. In development this is the project root so
    behaviour is unchanged; when frozen it is the platform's per-user
    application-data location.
    """
    if _is_frozen():
        system = platform.system()
        if system == "Windows":
            base = Path(os.environ.get("APPDATA", Path.home()))
        elif system == "Darwin":
            base = Path.home() / "Library" / "Application Support"
        else:
            base = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
        directory = base / APP_NAME
    else:
        directory = Path(__file__).resolve().parent
    directory.mkdir(parents=True, exist_ok=True)
    return directory
