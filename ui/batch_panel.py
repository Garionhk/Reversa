"""Batch processing panel.

File/folder selection (with drag-and-drop), output folder and format
options, progress bar, and start/pause/stop controls. The actual
conversion runs on a QThread owned by the main window; this panel only
emits intent signals and renders state.
"""

from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QComboBox, QHBoxLayout, QLabel, QListWidget, QProgressBar, QPushButton,
    QSlider, QVBoxLayout, QWidget,
)

from core.batch_processor import collect_files

OUTPUT_FORMATS = [("JPEG", "jpeg"), ("TIFF 16-bit", "tiff"), ("PNG", "png")]


class _DropList(QListWidget):
    """File list accepting drag-and-drop of files and folders."""

    paths_dropped = pyqtSignal(list)

    def __init__(self) -> None:
        super().__init__()
        self.setAcceptDrops(True)

    def dragEnterEvent(self, event) -> None:  # noqa: N802 - Qt naming
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dragMoveEvent(self, event) -> None:  # noqa: N802 - Qt naming
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event) -> None:  # noqa: N802 - Qt naming
        paths = [Path(u.toLocalFile()) for u in event.mimeData().urls()]
        if paths:
            self.paths_dropped.emit(paths)
        event.acceptProposedAction()


class BatchPanel(QWidget):
    """Bottom panel: queue, output options, progress and batch controls."""

    start_requested = pyqtSignal()
    pause_requested = pyqtSignal()
    stop_requested = pyqtSignal()
    select_folder_requested = pyqtSignal()
    add_files_requested = pyqtSignal()
    select_output_requested = pyqtSignal()
    file_activated = pyqtSignal(Path)

    def __init__(self, i18n, parent: QWidget | None = None):
        """Build the batch panel."""
        super().__init__(parent)
        self.i18n = i18n
        self.files: list[Path] = []
        self.output_dir: Path | None = None
        self._paused = False

        self.title = QLabel()
        self.title.setObjectName("panelTitle")

        # Input row
        self.lbl_input = QLabel()
        self.btn_folder = QPushButton()
        self.btn_files = QPushButton()
        self.btn_clear = QPushButton()
        self.lbl_count = QLabel()
        self.btn_folder.clicked.connect(self.select_folder_requested.emit)
        self.btn_files.clicked.connect(self.add_files_requested.emit)
        self.btn_clear.clicked.connect(self.clear_files)

        input_row = QHBoxLayout()
        input_row.addWidget(self.lbl_input)
        input_row.addWidget(self.btn_folder)
        input_row.addWidget(self.btn_files)
        input_row.addWidget(self.btn_clear)
        input_row.addWidget(self.lbl_count)
        input_row.addStretch(1)

        # File queue with drag-and-drop
        self.file_list = _DropList()
        self.file_list.setMaximumHeight(110)
        self.file_list.paths_dropped.connect(self.add_paths)
        self.file_list.itemDoubleClicked.connect(
            lambda item: self.file_activated.emit(Path(item.toolTip()))
        )

        # Output row
        self.lbl_output = QLabel()
        self.btn_output = QPushButton()
        self.lbl_output_dir = QLabel()
        self.btn_output.clicked.connect(self.select_output_requested.emit)

        output_row = QHBoxLayout()
        output_row.addWidget(self.lbl_output)
        output_row.addWidget(self.btn_output)
        output_row.addWidget(self.lbl_output_dir)
        output_row.addStretch(1)

        # Format row
        self.lbl_format = QLabel()
        self.format_combo = QComboBox()
        for label, _value in OUTPUT_FORMATS:
            self.format_combo.addItem(label)
        self.lbl_quality = QLabel()
        self.quality_slider = QSlider(Qt.Orientation.Horizontal)
        self.quality_slider.setRange(10, 100)
        self.quality_slider.setValue(90)
        self.quality_slider.setMaximumWidth(220)
        self.lbl_quality_value = QLabel("90")
        self.quality_slider.valueChanged.connect(
            lambda v: self.lbl_quality_value.setText(str(v))
        )
        self.format_combo.currentIndexChanged.connect(self._on_format_change)

        format_row = QHBoxLayout()
        format_row.addWidget(self.lbl_format)
        format_row.addWidget(self.format_combo)
        format_row.addSpacing(16)
        format_row.addWidget(self.lbl_quality)
        format_row.addWidget(self.quality_slider)
        format_row.addWidget(self.lbl_quality_value)
        format_row.addStretch(1)

        # Controls + progress
        self.btn_start = QPushButton()
        self.btn_start.setObjectName("accentButton")
        self.btn_pause = QPushButton()
        self.btn_stop = QPushButton()
        self.btn_pause.setEnabled(False)
        self.btn_stop.setEnabled(False)
        self.btn_start.clicked.connect(self.start_requested.emit)
        self.btn_pause.clicked.connect(self._on_pause_clicked)
        self.btn_stop.clicked.connect(self.stop_requested.emit)

        controls_row = QHBoxLayout()
        controls_row.addWidget(self.btn_start)
        controls_row.addWidget(self.btn_pause)
        controls_row.addWidget(self.btn_stop)
        controls_row.addStretch(1)

        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.lbl_progress = QLabel("")

        progress_row = QHBoxLayout()
        progress_row.addWidget(self.progress, stretch=1)
        progress_row.addWidget(self.lbl_progress)

        layout = QVBoxLayout(self)
        layout.addWidget(self.title)
        layout.addLayout(input_row)
        layout.addWidget(self.file_list)
        layout.addLayout(output_row)
        layout.addLayout(format_row)
        layout.addLayout(controls_row)
        layout.addLayout(progress_row)

        self.retranslate()

    # -- queue management -------------------------------------------------

    def add_paths(self, paths: list[Path]) -> None:
        """Add files/folders (expanded to supported images) to the queue."""
        new_files = collect_files(paths)
        existing = set(self.files)
        for f in new_files:
            if f not in existing:
                self.files.append(f)
                existing.add(f)
        self._refresh_file_list()

    def clear_files(self) -> None:
        """Empty the input queue."""
        self.files = []
        self._refresh_file_list()

    def set_output_dir(self, path: Path) -> None:
        """Set and display the output directory."""
        self.output_dir = Path(path)
        self.lbl_output_dir.setText(str(self.output_dir))

    # -- options -----------------------------------------------------------

    def selected_format(self) -> str:
        """Return the chosen output format value ("jpeg"/"tiff"/"png")."""
        return OUTPUT_FORMATS[self.format_combo.currentIndex()][1]

    def set_format(self, fmt: str) -> None:
        """Select a format by value."""
        for i, (_label, value) in enumerate(OUTPUT_FORMATS):
            if value == fmt:
                self.format_combo.setCurrentIndex(i)
                return

    def jpeg_quality(self) -> int:
        """Return the JPEG quality slider value."""
        return self.quality_slider.value()

    # -- batch state -------------------------------------------------------

    def set_running(self, running: bool) -> None:
        """Toggle control enablement for a running/stopped batch."""
        self.btn_start.setEnabled(not running)
        self.btn_pause.setEnabled(running)
        self.btn_stop.setEnabled(running)
        self.btn_folder.setEnabled(not running)
        self.btn_files.setEnabled(not running)
        self.btn_clear.setEnabled(not running)
        if not running:
            self._paused = False
            self.btn_pause.setText(self.i18n.t("btn_pause"))

    def set_paused(self, paused: bool) -> None:
        """Reflect pause state on the pause/resume button."""
        self._paused = paused
        self.btn_pause.setText(
            self.i18n.t("btn_resume") if paused else self.i18n.t("btn_pause")
        )

    def update_progress(self, current: int, total: int, filename: str) -> None:
        """Update the progress bar and status label."""
        self.progress.setMaximum(max(total, 1))
        self.progress.setValue(current)
        self.lbl_progress.setText(
            self.i18n.t(
                "progress_format", current=current, total=total, filename=filename
            )
        )

    def reset_progress(self) -> None:
        """Clear progress display."""
        self.progress.setValue(0)
        self.lbl_progress.setText("")

    # -- i18n ----------------------------------------------------------------

    def retranslate(self) -> None:
        """Update all visible strings after a language switch."""
        t = self.i18n.t
        self.title.setText(t("panel_batch"))
        self.lbl_input.setText(t("label_input") + ":")
        self.btn_folder.setText("📁 " + t("btn_select_folder"))
        self.btn_files.setText("📄 " + t("btn_add_files"))
        self.btn_clear.setText("🗑 " + t("btn_clear"))
        self.lbl_output.setText(t("label_output") + ":")
        self.btn_output.setText("📁 " + t("btn_select_output"))
        self.lbl_format.setText(t("label_format") + ":")
        self.lbl_quality.setText(t("label_quality") + ":")
        self.btn_start.setText("▶ " + t("btn_start_batch"))
        self.btn_pause.setText(
            t("btn_resume") if self._paused else t("btn_pause")
        )
        self.btn_stop.setText("⏹ " + t("btn_stop"))
        self.file_list.setToolTip(t("drop_hint"))
        if self.output_dir is None:
            self.lbl_output_dir.setText(t("label_no_output_dir"))
        self._refresh_count()

    # -- internals -------------------------------------------------------

    def _refresh_file_list(self) -> None:
        self.file_list.clear()
        for f in self.files:
            self.file_list.addItem(f.name)
            self.file_list.item(self.file_list.count() - 1).setToolTip(str(f))
        self._refresh_count()

    def _refresh_count(self) -> None:
        self.lbl_count.setText(
            self.i18n.t("label_files_count", count=len(self.files))
        )

    def _on_format_change(self, index: int) -> None:
        is_jpeg = OUTPUT_FORMATS[index][1] == "jpeg"
        self.quality_slider.setEnabled(is_jpeg)
        self.lbl_quality.setEnabled(is_jpeg)
        self.lbl_quality_value.setEnabled(is_jpeg)

    def _on_pause_clicked(self) -> None:
        self.pause_requested.emit()
