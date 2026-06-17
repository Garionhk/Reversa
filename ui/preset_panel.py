"""Preset selector panel.

Shows built-in and custom presets in a list with colour-swatch icons
that preview each film stock's characteristic tone, plus buttons for
edit / duplicate / export / import / delete.
"""

from __future__ import annotations

import numpy as np
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QIcon, QImage, QPixmap
from PyQt6.QtWidgets import (
    QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QPushButton,
    QVBoxLayout, QWidget,
)

from core.film_presets import PresetManager
from core.image_converter import convert_negative_to_positive


def _swatch_icon(preset: dict) -> QIcon:
    """Render a small colour swatch by converting a synthetic negative.

    A tiny horizontal gradient 'negative strip' is run through the real
    conversion pipeline so the swatch genuinely reflects the preset's tone.
    """
    w, h = 48, 28
    ramp = np.linspace(0.15, 0.85, w, dtype=np.float32)
    strip = np.repeat(ramp[None, :, None], h, axis=0)
    strip = np.repeat(strip, 3, axis=2)
    # Simulate an orange-masked negative so mask correction is exercised.
    strip = strip * np.array([0.95, 0.70, 0.45], dtype=np.float32)
    positive = convert_negative_to_positive(1.0 - strip, preset, seed=0)
    arr = (np.clip(positive, 0, 1) * 255).astype(np.uint8)
    arr = np.ascontiguousarray(arr)
    qimg = QImage(arr.data, w, h, 3 * w, QImage.Format.Format_RGB888).copy()
    return QIcon(QPixmap.fromImage(qimg))


class PresetPanel(QWidget):
    """List of film presets with management buttons."""

    preset_selected = pyqtSignal(str)
    edit_requested = pyqtSignal(str)
    duplicate_requested = pyqtSignal(str)
    export_requested = pyqtSignal(str)
    import_requested = pyqtSignal()
    delete_requested = pyqtSignal(str)

    def __init__(self, presets: PresetManager, i18n, parent: QWidget | None = None):
        """Build the panel against a PresetManager and translator."""
        super().__init__(parent)
        self.presets = presets
        self.i18n = i18n

        self.title = QLabel()
        self.title.setObjectName("panelTitle")

        self.list = QListWidget()
        self.list.currentItemChanged.connect(self._on_select)

        self.btn_edit = QPushButton()
        self.btn_dup = QPushButton()
        self.btn_export = QPushButton()
        self.btn_import = QPushButton()
        self.btn_delete = QPushButton()
        self.btn_edit.clicked.connect(lambda: self._emit_for_current(self.edit_requested))
        self.btn_dup.clicked.connect(lambda: self._emit_for_current(self.duplicate_requested))
        self.btn_export.clicked.connect(lambda: self._emit_for_current(self.export_requested))
        self.btn_import.clicked.connect(self.import_requested.emit)
        self.btn_delete.clicked.connect(lambda: self._emit_for_current(self.delete_requested))

        btn_row1 = QHBoxLayout()
        btn_row1.addWidget(self.btn_edit)
        btn_row1.addWidget(self.btn_dup)
        btn_row2 = QHBoxLayout()
        btn_row2.addWidget(self.btn_export)
        btn_row2.addWidget(self.btn_import)
        btn_row2.addWidget(self.btn_delete)

        layout = QVBoxLayout(self)
        layout.addWidget(self.title)
        layout.addWidget(self.list, stretch=1)
        layout.addLayout(btn_row1)
        layout.addLayout(btn_row2)

        self.refresh_list()
        self.retranslate()

    # -- public ---------------------------------------------------------

    def current_preset_name(self) -> str | None:
        """Return the selected preset name, or None for headers/none."""
        item = self.list.currentItem()
        if item is None or not (item.flags() & Qt.ItemFlag.ItemIsSelectable):
            return None
        return item.text()

    def refresh_list(self, select: str | None = None) -> None:
        """Rebuild the preset list (e.g. after add/delete/import)."""
        current = select or self.current_preset_name()
        self.list.blockSignals(True)
        self.list.clear()
        self._add_header(self.i18n.t("preset_builtin_label"))
        for name in self.presets.builtin_names():
            self._add_preset_item(name)
        if self.presets.custom_names():
            self._add_header(self.i18n.t("preset_custom_label"))
            for name in self.presets.custom_names():
                self._add_preset_item(name)
        self.list.blockSignals(False)
        if current:
            self.select_preset(current)
        elif self.list.count() > 1:
            self.list.setCurrentRow(1)

    def select_preset(self, name: str) -> None:
        """Programmatically select a preset by name."""
        for i in range(self.list.count()):
            item = self.list.item(i)
            if item.text() == name and item.flags() & Qt.ItemFlag.ItemIsSelectable:
                self.list.setCurrentRow(i)
                return
        if self.list.count() > 1:
            self.list.setCurrentRow(1)

    def retranslate(self) -> None:
        """Update all visible strings after a language switch."""
        self.title.setText(self.i18n.t("panel_presets"))
        self.btn_edit.setText(self.i18n.t("btn_edit_preset"))
        self.btn_dup.setText(self.i18n.t("btn_duplicate_preset"))
        self.btn_export.setText(self.i18n.t("btn_export_preset"))
        self.btn_import.setText(self.i18n.t("btn_import_preset"))
        self.btn_delete.setText(self.i18n.t("btn_delete_preset"))
        self.refresh_list()

    # -- internals ------------------------------------------------------

    def _add_header(self, text: str) -> None:
        item = QListWidgetItem(text)
        item.setFlags(Qt.ItemFlag.NoItemFlags)
        font = item.font()
        font.setBold(True)
        font.setPointSize(max(font.pointSize() - 1, 9))
        item.setFont(font)
        self.list.addItem(item)

    def _add_preset_item(self, name: str) -> None:
        preset = self.presets.get(name)
        item = QListWidgetItem(name)
        if preset:
            item.setIcon(_swatch_icon(preset))
            item.setToolTip(preset.get("description", ""))
        self.list.addItem(item)

    def _on_select(self, current: QListWidgetItem | None, _prev=None) -> None:
        if current and current.flags() & Qt.ItemFlag.ItemIsSelectable:
            self.preset_selected.emit(current.text())

    def _emit_for_current(self, signal) -> None:
        name = self.current_preset_name()
        if name:
            signal.emit(name)
