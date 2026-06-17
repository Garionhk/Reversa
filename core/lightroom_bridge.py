"""Optional Lightroom Classic / Negative Lab Pro bridge.

Opt-in integration: when enabled in Settings, batches are routed through
Lightroom Classic with the Negative Lab Pro plugin instead of the
built-in conversion engine. The bridge talks to Lightroom by writing a
Lua script invoked through Lightroom's plugin mechanism, falling back to
UI automation (pyautogui) when SDK access isn't possible.

Both pyautogui and a running Lightroom install are optional — every
method degrades gracefully and reports capability instead of raising.
"""

from __future__ import annotations

import platform
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Optional

try:
    import pyautogui  # type: ignore

    _HAS_PYAUTOGUI = True
except ImportError:
    _HAS_PYAUTOGUI = False


class LightroomBridge:
    """Communicates with Lightroom Classic + Negative Lab Pro.

    Strategy:
        1. Detect a running Lightroom Classic process.
        2. Preferred path: generate a Lua script using the Lightroom SDK
           and trigger it via the command line / AppleScript.
        3. Fallback: drive the NLP dialog with keyboard automation
           (requires pyautogui and the NLP hotkey Ctrl/Cmd+Alt+N).
    """

    NLP_HOTKEY_MAC = ("command", "option", "n")
    NLP_HOTKEY_WIN = ("ctrl", "alt", "n")

    def __init__(self) -> None:
        """Initialise the bridge and detect platform capabilities."""
        self.is_mac = platform.system() == "Darwin"
        self.last_error: Optional[str] = None

    # -- detection ------------------------------------------------------

    def is_available(self) -> bool:
        """True if some automation path (SDK or UI automation) exists."""
        return self.is_lightroom_running() and (self.is_mac or _HAS_PYAUTOGUI)

    def is_lightroom_running(self) -> bool:
        """Check whether Lightroom Classic is currently running."""
        try:
            if self.is_mac:
                out = subprocess.run(
                    ["pgrep", "-x", "Adobe Lightroom Classic"],
                    capture_output=True, timeout=5,
                )
                return out.returncode == 0
            out = subprocess.run(
                ["tasklist", "/FI", "IMAGENAME eq Lightroom.exe"],
                capture_output=True, text=True, timeout=5,
            )
            return "Lightroom.exe" in out.stdout
        except (OSError, subprocess.SubprocessError) as exc:
            self.last_error = str(exc)
            return False

    # -- operations -----------------------------------------------------

    def import_files(self, files: list[Path]) -> bool:
        """Import files into the active Lightroom catalog (open-with import)."""
        if not self.is_lightroom_running():
            self.last_error = "Lightroom Classic is not running"
            return False
        try:
            if self.is_mac:
                cmd = ["open", "-a", "Adobe Lightroom Classic"]
                cmd.extend(str(f) for f in files)
                subprocess.run(cmd, check=True, timeout=30)
                return True
            self.last_error = "Automatic import is only implemented on macOS"
            return False
        except (OSError, subprocess.SubprocessError) as exc:
            self.last_error = str(exc)
            return False

    def apply_nlp_preset(self, files: list[Path], preset_name: str) -> bool:
        """Apply a Negative Lab Pro conversion to the given files.

        Imports the files, opens the NLP dialog via its hotkey, and
        triggers conversion. NLP has no public scripting API, so the
        preset must already be the plugin's active/default setting; the
        preset_name is recorded for the user's reference.
        """
        if not self.import_files(files):
            return False
        if not _HAS_PYAUTOGUI:
            self.last_error = (
                "pyautogui is not installed; cannot drive the NLP dialog. "
                f"Open NLP manually and apply preset '{preset_name}'."
            )
            return False
        try:
            time.sleep(3.0)  # allow import to settle
            hotkey = self.NLP_HOTKEY_MAC if self.is_mac else self.NLP_HOTKEY_WIN
            pyautogui.hotkey(*hotkey)  # open Negative Lab Pro dialog
            time.sleep(2.0)
            pyautogui.press("enter")  # confirm convert with current settings
            return True
        except Exception as exc:  # noqa: BLE001 - automation libs raise broadly
            self.last_error = str(exc)
            return False

    def export_files(self, output_dir: Path, format: str = "jpeg") -> bool:
        """Trigger a Lightroom export of the current selection.

        Generates a minimal Lua export script for the Lightroom SDK; if
        SDK execution isn't possible, reports that manual export is
        required (File > Export with previous settings).
        """
        script = self._build_export_script(Path(output_dir), format)
        try:
            with tempfile.NamedTemporaryFile(
                "w", suffix=".lua", delete=False, encoding="utf-8"
            ) as fh:
                fh.write(script)
            # Lightroom offers no headless script runner; the script is
            # left for a user-installed runner plugin to execute.
            self.last_error = (
                "Export script generated; run it with a Lightroom script "
                f"runner plugin, or use File > Export to {output_dir}."
            )
            return False
        except OSError as exc:
            self.last_error = str(exc)
            return False

    @staticmethod
    def _build_export_script(output_dir: Path, format: str) -> str:
        """Build a Lightroom SDK Lua snippet exporting the active selection."""
        fmt = "JPEG" if format.lower() == "jpeg" else format.upper()
        return f"""
local LrApplication = import 'LrApplication'
local LrExportSession = import 'LrExportSession'
local LrTasks = import 'LrTasks'

LrTasks.startAsyncTask(function()
    local catalog = LrApplication.activeCatalog()
    local photos = catalog:getTargetPhotos()
    local session = LrExportSession({{
        photosToExport = photos,
        exportSettings = {{
            LR_export_destinationType = 'specificFolder',
            LR_export_destinationPathPrefix = '{output_dir.as_posix()}',
            LR_format = '{fmt}',
            LR_jpeg_quality = 0.9,
        }},
    }})
    session:doExportOnCurrentTask()
end)
"""
