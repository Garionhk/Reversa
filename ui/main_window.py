"""Main window layout and orchestration.

Wires the preset panel, preview panel and batch panel together, owns the
worker thread for batch runs, the preset editor dialog, the settings
dialog and the menu bar, and persists configuration between sessions.
"""

from __future__ import annotations

import json
from pathlib import Path

from PyQt6.QtCore import QThread, pyqtSignal
from PyQt6.QtGui import QAction
from PyQt6.QtWidgets import (
    QDialog, QDialogButtonBox, QFileDialog, QHBoxLayout, QLabel, QLineEdit,
    QMainWindow, QMessageBox, QPlainTextEdit, QPushButton, QSplitter,
    QVBoxLayout, QWidget,
)
from PyQt6.QtCore import Qt

from core.batch_processor import BatchProcessor, BatchResult
from core.film_presets import PresetManager
from core.image_converter import save_image
from core.lightroom_bridge import LightroomBridge
from i18n.loader import I18n
from ui.batch_panel import BatchPanel
from ui.preset_panel import PresetPanel
from ui.preview_panel import PreviewPanel
from ui.settings_dialog import SettingsDialog
from ui.tuning_panel import TuningPanel
from paths import user_data_dir

# Writable locations (persist next to the user's profile when frozen).
DATA_DIR = user_data_dir()
CONFIG_PATH = DATA_DIR / "config.json"
CUSTOM_PRESETS_PATH = DATA_DIR / "presets" / "custom_presets.json"

DEFAULT_CONFIG = {
    "language": "en",
    "last_input_dir": "",
    "last_output_dir": "",
    "default_preset": "Kodak Portra 400",
    "default_output_format": "jpeg",
    "jpeg_quality": 90,
    "window_geometry": "1200x800+100+100",
    "theme": "dark",
    "use_lightroom_bridge": False,
}

FILE_FILTER = (
    "Images (*.jpg *.jpeg *.png *.tif *.tiff *.bmp *.webp "
    "*.cr2 *.cr3 *.nef *.arw *.dng *.raf *.orf *.rw2)"
)


class BatchWorker(QThread):
    """Runs a BatchProcessor off the UI thread, relaying progress as signals."""

    progress = pyqtSignal(int, int, str)
    finished_with_result = pyqtSignal(object)

    def __init__(self, processor: BatchProcessor):
        """Wrap the given processor."""
        super().__init__()
        self.processor = processor

    def run(self) -> None:
        """QThread entry point: execute the batch."""
        result = self.processor.run(
            progress_callback=lambda c, t, f: self.progress.emit(c, t, f)
        )
        self.finished_with_result.emit(result)


class PresetEditorDialog(QDialog):
    """Edits a preset as formatted JSON with a rename field."""

    def __init__(self, i18n: I18n, name: str, preset: dict, parent=None):
        """Open the editor pre-filled with the preset's JSON."""
        super().__init__(parent)
        self.i18n = i18n
        self.setWindowTitle(i18n.t("preset_editor_title"))
        self.setMinimumSize(560, 520)

        name_row = QHBoxLayout()
        name_row.addWidget(QLabel(i18n.t("preset_name_label") + ":"))
        self.name_edit = QLineEdit(name)
        name_row.addWidget(self.name_edit, stretch=1)

        self.editor = QPlainTextEdit()
        self.editor.setObjectName("jsonEditor")
        self.editor.setPlainText(json.dumps(preset, indent=2, ensure_ascii=False))

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText(i18n.t("btn_save"))
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText(
            i18n.t("btn_cancel")
        )
        buttons.accepted.connect(self._validate_and_accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(name_row)
        layout.addWidget(self.editor, stretch=1)
        layout.addWidget(buttons)
        self.result_preset: dict | None = None

    def _validate_and_accept(self) -> None:
        try:
            data = json.loads(self.editor.toPlainText())
            if not isinstance(data, dict):
                raise ValueError("preset must be a JSON object")
        except (json.JSONDecodeError, ValueError) as exc:
            QMessageBox.warning(self, self.i18n.t("error_title"), str(exc))
            return
        self.result_preset = data
        self.accept()


class MainWindow(QMainWindow):
    """Top-level application window."""

    def __init__(self, app):
        """Build the window; app is the ReversaApp (for theme switching)."""
        super().__init__()
        self.app = app
        self.config = self._load_config()
        self.i18n = I18n(self.config.get("language", "en"))
        self.presets = PresetManager(CUSTOM_PRESETS_PATH)
        self.lightroom = LightroomBridge()

        self.worker: BatchWorker | None = None
        self.processor: BatchProcessor | None = None

        self._build_ui()
        self._build_menu()
        self._apply_config_to_ui()
        self.refresh_ui()

    # -- construction -----------------------------------------------------

    def _build_ui(self) -> None:
        self.preset_panel = PresetPanel(self.presets, self.i18n)
        self.preview_panel = PreviewPanel(self.i18n)
        self.tuning_panel = TuningPanel(self.i18n)
        self.batch_panel = BatchPanel(self.i18n)

        self.preset_panel.preset_selected.connect(self._on_preset_selected)
        self.preset_panel.edit_requested.connect(self._on_edit_preset)
        self.preset_panel.duplicate_requested.connect(self._on_duplicate_preset)
        self.preset_panel.export_requested.connect(self._on_export_preset)
        self.preset_panel.import_requested.connect(self._on_import_preset)
        self.preset_panel.delete_requested.connect(self._on_delete_preset)

        self.preview_panel.load_requested.connect(self._on_load_preview)
        self.preview_panel.base_changed.connect(self._on_film_base_changed)
        self.preview_panel.save_requested.connect(self._on_save_positive)
        self.preview_panel.orientation_changed.connect(self._on_tuning_changed)

        self.tuning_panel.tuning_changed.connect(self._on_tuning_changed)

        self.batch_panel.select_folder_requested.connect(self._on_select_folder)
        self.batch_panel.add_files_requested.connect(self._on_add_files)
        self.batch_panel.select_output_requested.connect(self._on_select_output)
        self.batch_panel.start_requested.connect(self._on_start_batch)
        self.batch_panel.pause_requested.connect(self._on_pause_batch)
        self.batch_panel.stop_requested.connect(self._on_stop_batch)
        self.batch_panel.file_activated.connect(self._on_file_activated)

        top_split = QSplitter(Qt.Orientation.Horizontal)
        top_split.addWidget(self.preset_panel)
        top_split.addWidget(self.preview_panel)
        top_split.addWidget(self.tuning_panel)
        top_split.setStretchFactor(0, 0)
        top_split.setStretchFactor(1, 1)
        top_split.setStretchFactor(2, 0)
        top_split.setSizes([240, 700, 280])

        main_split = QSplitter(Qt.Orientation.Vertical)
        main_split.addWidget(top_split)
        main_split.addWidget(self.batch_panel)
        main_split.setStretchFactor(0, 1)
        main_split.setStretchFactor(1, 0)

        # Top bar with an always-visible language toggle in the top-right
        # corner of the interface. It cycles to the next available
        # language and shows which one that is.
        self.btn_lang = QPushButton()
        self.btn_lang.setObjectName("accentButton")
        self.btn_lang.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_lang.clicked.connect(self._on_toggle_language)

        top_bar = QHBoxLayout()
        top_bar.setContentsMargins(0, 0, 0, 0)
        top_bar.addStretch(1)
        top_bar.addWidget(self.btn_lang)

        container = QWidget()
        layout = QVBoxLayout(container)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.addLayout(top_bar)
        layout.addWidget(main_split)
        self.setCentralWidget(container)

    def _build_menu(self) -> None:
        bar = self.menuBar()
        self.lang_menu = bar.addMenu("")
        self._lang_actions: list[QAction] = []
        for code in I18n.available_languages():
            action = QAction(self.i18n.t(f"lang_{code}"), self)
            action.setCheckable(True)
            action.setData(code)
            action.triggered.connect(
                lambda _checked, c=code: self.switch_language(c)
            )
            self.lang_menu.addAction(action)
            self._lang_actions.append(action)

        self.settings_menu = bar.addMenu("")
        self.settings_action = QAction("", self)
        self.settings_action.triggered.connect(self._on_open_settings)
        self.settings_menu.addAction(self.settings_action)

    def _next_language_code(self) -> str:
        """Return the language to switch to when the toggle is pressed."""
        codes = I18n.available_languages()
        if not codes:
            return self.i18n.lang_code
        if self.i18n.lang_code in codes:
            i = codes.index(self.i18n.lang_code)
            return codes[(i + 1) % len(codes)]
        return codes[0]

    def _on_toggle_language(self) -> None:
        """Switch to the next available language."""
        self.switch_language(self._next_language_code())

    def _apply_config_to_ui(self) -> None:
        geo = self.config.get("window_geometry", "1200x800+100+100")
        try:
            size, x, y = geo.split("+")
            w, h = size.split("x")
            self.resize(int(w), int(h))
            self.move(int(x), int(y))
        except (ValueError, AttributeError):
            self.resize(1200, 800)
        self.batch_panel.set_format(self.config.get("default_output_format", "jpeg"))
        self.batch_panel.quality_slider.setValue(
            int(self.config.get("jpeg_quality", 90))
        )
        out_dir = self.config.get("last_output_dir", "")
        if out_dir and Path(out_dir).is_dir():
            self.batch_panel.set_output_dir(Path(out_dir))
        default = self.config.get("default_preset", "")
        if default:
            self.preset_panel.select_preset(default)

    # -- i18n ----------------------------------------------------------------

    def switch_language(self, code: str) -> None:
        """Load a new language, persist it, and refresh every label."""
        self.i18n.load(code)
        self.config["language"] = self.i18n.lang_code
        self._save_config()
        self.refresh_ui()

    def refresh_ui(self) -> None:
        """Re-apply all translated strings to the entire UI."""
        self.setWindowTitle("🎞 " + self.i18n.t("app_title"))
        self.lang_menu.setTitle(self.i18n.t("menu_language"))
        self.settings_menu.setTitle(self.i18n.t("menu_settings"))
        self.settings_action.setText(self.i18n.t("menu_settings") + "…")
        for action in self._lang_actions:
            code = action.data()
            action.setText(self.i18n.t(f"lang_{code}"))
            action.setChecked(code == self.i18n.lang_code)
        # The button shows the language it will switch to.
        next_code = self._next_language_code()
        self.btn_lang.setText("🌐 " + self.i18n.t(f"lang_{next_code}"))
        self.btn_lang.setToolTip(self.i18n.t("menu_language"))
        self.preset_panel.retranslate()
        self.preview_panel.retranslate()
        self.tuning_panel.retranslate()
        self.batch_panel.retranslate()

    # -- preset handlers ----------------------------------------------------

    def _current_preset(self) -> dict | None:
        name = self.preset_panel.current_preset_name()
        return self.presets.get(name) if name else None

    def _render_preview(self) -> None:
        """Re-render the positive preview with current preset + tuning."""
        preset = self._current_preset()
        if preset and self.preview_panel.has_negative():
            self.preview_panel.update_positive(preset, self.tuning_panel.tuning())

    def _on_preset_selected(self, name: str) -> None:
        self.config["default_preset"] = name
        self._render_preview()

    def _on_edit_preset(self, name: str) -> None:
        if self.presets.is_builtin(name):
            QMessageBox.information(
                self, self.i18n.t("preset_editor_title"),
                self.i18n.t("preset_readonly_msg"),
            )
            return
        preset = self.presets.get(name)
        if preset is None:
            return
        dlg = PresetEditorDialog(self.i18n, name, preset, self)
        if dlg.exec() == QDialog.DialogCode.Accepted and dlg.result_preset is not None:
            new_name = dlg.name_edit.text().strip() or name
            if new_name != name:
                self.presets.delete_custom(name)
            self.presets.save_custom(new_name, dlg.result_preset)
            self.preset_panel.refresh_list(select=new_name)

    def _on_duplicate_preset(self, name: str) -> None:
        new_name = self.presets.duplicate(name)
        if new_name:
            self.preset_panel.refresh_list(select=new_name)

    def _on_export_preset(self, name: str) -> None:
        dest, _ = QFileDialog.getSaveFileName(
            self, self.i18n.t("btn_export_preset"),
            str(Path.home() / f"{name}.json"), "JSON (*.json)",
        )
        if dest:
            self.presets.export_preset(name, Path(dest))

    def _on_import_preset(self) -> None:
        src, _ = QFileDialog.getOpenFileName(
            self, self.i18n.t("btn_import_preset"), str(Path.home()),
            "JSON (*.json)",
        )
        if not src:
            return
        name = self.presets.import_preset(Path(src))
        if name:
            self.preset_panel.refresh_list(select=name)
        else:
            QMessageBox.warning(
                self, self.i18n.t("error_title"),
                self.i18n.t("error_import_preset"),
            )

    def _on_delete_preset(self, name: str) -> None:
        if self.presets.is_builtin(name):
            QMessageBox.information(
                self, self.i18n.t("error_title"),
                self.i18n.t("preset_readonly_msg"),
            )
            return
        answer = QMessageBox.question(
            self, self.i18n.t("btn_delete_preset"),
            self.i18n.t("confirm_delete_preset", name=name),
        )
        if answer == QMessageBox.StandardButton.Yes:
            self.presets.delete_custom(name)
            self.preset_panel.refresh_list()

    # -- preview handlers ----------------------------------------------------

    def _on_load_preview(self) -> None:
        start = self.config.get("last_input_dir", "") or str(Path.home())
        path, _ = QFileDialog.getOpenFileName(
            self, self.i18n.t("btn_load_preview"), start, FILE_FILTER
        )
        if path:
            self._load_preview_file(Path(path))

    def _on_file_activated(self, path: Path) -> None:
        self._load_preview_file(path)

    def _on_film_base_changed(self) -> None:
        """Re-render the positive after the film base is sampled or cleared."""
        self._render_preview()

    def _on_tuning_changed(self) -> None:
        """Re-render the positive after an output-tuning control changes."""
        self._render_preview()

    def _load_preview_file(self, path: Path) -> None:
        if not self.preview_panel.load_negative(path):
            QMessageBox.warning(
                self, self.i18n.t("error_title"), self.i18n.t("error_no_preview")
            )
            return
        self.config["last_input_dir"] = str(path.parent)
        self._render_preview()

    def _on_save_positive(self) -> None:
        """Save the single previewed positive (preset + tuning + base) to disk."""
        preset = self._current_preset()
        if preset is None or not self.preview_panel.has_negative():
            return
        src = self.preview_panel.source_path()
        start_dir = self.config.get("last_output_dir", "") or str(Path.home())
        suggested = f"{(src.stem if src else 'positive')}_positive.png"
        path, selected = QFileDialog.getSaveFileName(
            self, self.i18n.t("btn_save_positive"),
            str(Path(start_dir) / suggested),
            "PNG (*.png);;TIFF 16-bit (*.tif *.tiff);;JPEG (*.jpg *.jpeg)",
        )
        if not path:
            return
        ext = Path(path).suffix.lower()
        if ext in (".tif", ".tiff"):
            fmt = "tiff"
        elif ext in (".jpg", ".jpeg"):
            fmt = "jpeg"
        else:
            fmt = "png"
        positive = self.preview_panel.render_full_positive(
            preset, self.tuning_panel.tuning()
        )
        if positive is None:
            QMessageBox.warning(
                self, self.i18n.t("error_title"), self.i18n.t("error_no_preview")
            )
            return
        try:
            save_image(
                positive, Path(path), fmt=fmt,
                jpeg_quality=self.batch_panel.jpeg_quality(),
            )
        except Exception as exc:  # noqa: BLE001 - surface any write error
            QMessageBox.warning(self, self.i18n.t("error_title"), str(exc))
            return
        self.config["last_output_dir"] = str(Path(path).parent)
        QMessageBox.information(
            self, self.i18n.t("save_done_title"),
            self.i18n.t("save_done_msg", path=path),
        )

    # -- batch handlers --------------------------------------------------------

    def _on_select_folder(self) -> None:
        start = self.config.get("last_input_dir", "") or str(Path.home())
        folder = QFileDialog.getExistingDirectory(
            self, self.i18n.t("btn_select_folder"), start
        )
        if folder:
            self.config["last_input_dir"] = folder
            self.batch_panel.add_paths([Path(folder)])

    def _on_add_files(self) -> None:
        start = self.config.get("last_input_dir", "") or str(Path.home())
        files, _ = QFileDialog.getOpenFileNames(
            self, self.i18n.t("btn_add_files"), start, FILE_FILTER
        )
        if files:
            self.config["last_input_dir"] = str(Path(files[0]).parent)
            self.batch_panel.add_paths([Path(f) for f in files])

    def _on_select_output(self) -> None:
        start = self.config.get("last_output_dir", "") or str(Path.home())
        folder = QFileDialog.getExistingDirectory(
            self, self.i18n.t("btn_select_output"), start
        )
        if folder:
            self.config["last_output_dir"] = folder
            self.batch_panel.set_output_dir(Path(folder))

    def _on_start_batch(self) -> None:
        if not self.batch_panel.files:
            QMessageBox.warning(
                self, self.i18n.t("error_title"), self.i18n.t("error_no_files")
            )
            return
        if self.batch_panel.output_dir is None:
            QMessageBox.warning(
                self, self.i18n.t("error_title"), self.i18n.t("error_no_output")
            )
            return
        preset = self._current_preset()
        if preset is None:
            return

        if self.config.get("use_lightroom_bridge") and self.lightroom.is_available():
            name = self.preset_panel.current_preset_name() or ""
            self.lightroom.apply_nlp_preset(self.batch_panel.files, name)
            return

        self.processor = BatchProcessor(
            files=self.batch_panel.files,
            preset=preset,
            output_dir=self.batch_panel.output_dir,
            options={
                "format": self.batch_panel.selected_format(),
                "jpeg_quality": self.batch_panel.jpeg_quality(),
                "film_base": self.preview_panel.film_base(),
                "tuning": self.tuning_panel.tuning(),
                "orientation": self.preview_panel.orientation(),
                "straighten": self.preview_panel.straighten_enabled(),
            },
        )
        if self.processor.existing_outputs():
            answer = QMessageBox.question(
                self, self.i18n.t("app_title"), self.i18n.t("confirm_overwrite")
            )
            if answer != QMessageBox.StandardButton.Yes:
                return

        self.config["default_output_format"] = self.batch_panel.selected_format()
        self.config["jpeg_quality"] = self.batch_panel.jpeg_quality()
        self._save_config()

        self.batch_panel.reset_progress()
        self.batch_panel.set_running(True)
        self.worker = BatchWorker(self.processor)
        self.worker.progress.connect(self.batch_panel.update_progress)
        self.worker.finished_with_result.connect(self._on_batch_finished)
        self.worker.start()

    def _on_pause_batch(self) -> None:
        if not self.processor:
            return
        if self.processor.is_paused:
            self.processor.resume()
            self.batch_panel.set_paused(False)
        else:
            self.processor.pause()
            self.batch_panel.set_paused(True)

    def _on_stop_batch(self) -> None:
        if self.processor:
            self.processor.cancel()

    def _on_batch_finished(self, result: BatchResult) -> None:
        self.batch_panel.set_running(False)
        msg_key = "batch_cancelled_msg" if result.cancelled else "batch_complete_msg"
        QMessageBox.information(
            self, self.i18n.t("batch_complete_title"),
            self.i18n.t(msg_key, success=result.succeeded, failed=result.failed),
        )
        self.worker = None
        self.processor = None

    # -- settings / persistence --------------------------------------------------

    def _on_open_settings(self) -> None:
        dlg = SettingsDialog(self.i18n, self.config, self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        self.config["use_lightroom_bridge"] = dlg.lightroom_enabled()
        theme = dlg.selected_theme()
        if theme != self.config.get("theme"):
            self.config["theme"] = theme
            self.app.apply_theme(theme)
        lang = dlg.selected_language()
        if lang != self.i18n.lang_code:
            self.switch_language(lang)
        else:
            self._save_config()

    def closeEvent(self, event) -> None:  # noqa: N802 - Qt naming
        """Persist window geometry and config on exit."""
        if self.processor:
            self.processor.cancel()
        if self.worker:
            self.worker.wait(5000)
        g = self.geometry()
        self.config["window_geometry"] = (
            f"{g.width()}x{g.height()}+{g.x()}+{g.y()}"
        )
        self._save_config()
        super().closeEvent(event)

    def _load_config(self) -> dict:
        config = dict(DEFAULT_CONFIG)
        try:
            data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                config.update(data)
        except (OSError, json.JSONDecodeError):
            pass
        return config

    def _save_config(self) -> None:
        try:
            CONFIG_PATH.write_text(
                json.dumps(self.config, indent=2, ensure_ascii=False),
                encoding="utf-8",
            )
        except OSError:
            pass
