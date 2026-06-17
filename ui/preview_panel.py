"""Before/after preview panel.

Shows the loaded negative on the left and the converted positive on the
right, separated by a draggable QSplitter divider. Conversion for the
preview runs on a downscaled copy so preset switching feels instant.

Also hosts manual film-base selection: in "Select Film Base" mode the
user drags a rectangle over the brightest orange area of the NEGATIVE;
the sampled colour is removed from the negative before inversion, and
the film preset is applied only after inversion.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
from PyQt6.QtCore import QPoint, QRect, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QImage, QPixmap
from PyQt6.QtWidgets import (
    QHBoxLayout, QLabel, QPushButton, QRubberBand, QSplitter, QVBoxLayout,
    QWidget,
)

from core.image_converter import (
    apply_orientation,
    auto_straighten,
    convert_negative_to_positive,
    load_image,
)

PREVIEW_MAX_DIM = 1200


def _np_to_pixmap(arr: np.ndarray) -> QPixmap:
    """Convert a float 0..1 RGB array to a QPixmap."""
    arr8 = (np.clip(arr, 0, 1) * 255).astype(np.uint8)
    arr8 = np.ascontiguousarray(arr8)
    h, w = arr8.shape[:2]
    qimg = QImage(arr8.data, w, h, 3 * w, QImage.Format.Format_RGB888).copy()
    return QPixmap.fromImage(qimg)


class _ImageView(QLabel):
    """A QLabel that keeps its pixmap scaled to fit while preserving aspect."""

    def __init__(self) -> None:
        super().__init__()
        self._source: QPixmap | None = None
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setMinimumSize(120, 120)
        self.setObjectName("imageView")

    def set_image(self, pixmap: QPixmap | None) -> None:
        """Set (or clear) the displayed image."""
        self._source = pixmap
        self._rescale()

    def resizeEvent(self, event) -> None:  # noqa: N802 - Qt naming
        super().resizeEvent(event)
        self._rescale()

    def _rescale(self) -> None:
        if self._source is None:
            self.setPixmap(QPixmap())
            return
        scaled = self._source.scaled(
            self.size(),
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        self.setPixmap(scaled)


class _SelectableImageView(_ImageView):
    """Image view that supports rubber-band region selection.

    While selection mode is on, the user drags a rectangle; on release
    the rectangle is mapped from widget coordinates to source-pixmap
    pixel coordinates and emitted as (x0, y0, x1, y1).
    """

    region_selected = pyqtSignal(int, int, int, int)

    def __init__(self) -> None:
        super().__init__()
        self._selecting_enabled = False
        self._origin: QPoint | None = None
        self._band = QRubberBand(QRubberBand.Shape.Rectangle, self)

    def set_selection_enabled(self, enabled: bool) -> None:
        """Toggle rubber-band selection mode (with crosshair cursor)."""
        self._selecting_enabled = enabled
        self.setCursor(
            Qt.CursorShape.CrossCursor if enabled else Qt.CursorShape.ArrowCursor
        )
        if not enabled:
            self._band.hide()
            self._origin = None

    # -- mouse handling ----------------------------------------------------

    def mousePressEvent(self, event) -> None:  # noqa: N802 - Qt naming
        if self._selecting_enabled and self._source is not None:
            self._origin = event.position().toPoint()
            self._band.setGeometry(QRect(self._origin, QSize()))
            self._band.show()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802 - Qt naming
        if self._origin is not None:
            rect = QRect(self._origin, event.position().toPoint()).normalized()
            self._band.setGeometry(rect)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802 - Qt naming
        if self._origin is not None:
            rect = QRect(self._origin, event.position().toPoint()).normalized()
            self._band.hide()
            self._origin = None
            mapped = self._widget_rect_to_pixmap(rect)
            if mapped is not None:
                self.region_selected.emit(*mapped)
        super().mouseReleaseEvent(event)

    def _widget_rect_to_pixmap(self, rect: QRect) -> tuple[int, int, int, int] | None:
        """Map a widget-coordinate rect to source-pixmap pixel coordinates."""
        disp = self.pixmap()
        if self._source is None or disp is None or disp.isNull():
            return None
        if disp.width() == 0 or disp.height() == 0:
            return None
        # The scaled pixmap is centred inside the label.
        off_x = (self.width() - disp.width()) / 2
        off_y = (self.height() - disp.height()) / 2
        sx = self._source.width() / disp.width()
        sy = self._source.height() / disp.height()

        def to_src(px: float, py: float) -> tuple[int, int]:
            x = int((px - off_x) * sx)
            y = int((py - off_y) * sy)
            x = max(0, min(x, self._source.width() - 1))
            y = max(0, min(y, self._source.height() - 1))
            return x, y

        x0, y0 = to_src(rect.left(), rect.top())
        x1, y1 = to_src(rect.right(), rect.bottom())
        if x1 <= x0 or y1 <= y0:
            return None
        return x0, y0, x1, y1


class PreviewPanel(QWidget):
    """Side-by-side negative/positive preview with a draggable divider."""

    load_requested = pyqtSignal()
    base_changed = pyqtSignal()
    save_requested = pyqtSignal()
    orientation_changed = pyqtSignal()

    def __init__(self, i18n, parent: QWidget | None = None):
        """Build the preview panel."""
        super().__init__(parent)
        self.i18n = i18n
        self._negative: np.ndarray | None = None       # original, un-oriented
        self._oriented_neg: np.ndarray | None = None   # display + sampling
        self._film_base: np.ndarray | None = None
        self._source_path: Path | None = None
        self._rotate = 0          # clockwise degrees: 0/90/180/270
        self._mirror = False      # horizontal flip
        self._straighten = False  # auto deskew + perspective correction

        self.title = QLabel()
        self.title.setObjectName("panelTitle")
        self.btn_load = QPushButton()
        self.btn_load.clicked.connect(self.load_requested.emit)
        self.btn_save = QPushButton()
        self.btn_save.clicked.connect(self.save_requested.emit)
        self.btn_save.setEnabled(False)
        self.btn_sample_base = QPushButton()
        self.btn_sample_base.setCheckable(True)
        self.btn_sample_base.toggled.connect(self._on_sample_toggled)
        self.btn_clear_base = QPushButton()
        self.btn_clear_base.clicked.connect(self.clear_film_base)
        self.btn_clear_base.setEnabled(False)

        header = QHBoxLayout()
        header.addWidget(self.title)
        header.addStretch(1)
        header.addWidget(self.btn_sample_base)
        header.addWidget(self.btn_clear_base)
        header.addWidget(self.btn_load)
        header.addWidget(self.btn_save)

        # Orientation toolbar: rotate -90 / +90 / 180 and mirror toggle.
        self.btn_rot_left = QPushButton("↺ 90°")
        self.btn_rot_left.clicked.connect(lambda: self._rotate_by(-90))
        self.btn_rot_right = QPushButton("↻ 90°")
        self.btn_rot_right.clicked.connect(lambda: self._rotate_by(90))
        self.btn_rot_180 = QPushButton("180°")
        self.btn_rot_180.clicked.connect(lambda: self._rotate_by(180))
        self.btn_mirror = QPushButton()
        self.btn_mirror.setCheckable(True)
        self.btn_mirror.toggled.connect(self._on_mirror_toggled)
        self.btn_straighten = QPushButton()
        self.btn_straighten.setCheckable(True)
        self.btn_straighten.toggled.connect(self._on_straighten_toggled)
        self._orient_buttons = [
            self.btn_straighten, self.btn_rot_left, self.btn_rot_right,
            self.btn_rot_180, self.btn_mirror,
        ]
        for b in self._orient_buttons:
            b.setEnabled(False)

        orient_row = QHBoxLayout()
        self.orient_label = QLabel()
        self.orient_label.setObjectName("previewCaption")
        orient_row.addWidget(self.orient_label)
        orient_row.addStretch(1)
        orient_row.addWidget(self.btn_straighten)
        orient_row.addWidget(self.btn_rot_left)
        orient_row.addWidget(self.btn_rot_right)
        orient_row.addWidget(self.btn_rot_180)
        orient_row.addWidget(self.btn_mirror)

        self.base_label = QLabel()
        self.base_label.setObjectName("previewCaption")

        self.neg_label = QLabel()
        self.neg_label.setObjectName("previewCaption")
        self.neg_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.pos_label = QLabel()
        self.pos_label.setObjectName("previewCaption")
        self.pos_label.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.neg_view = _SelectableImageView()
        self.neg_view.region_selected.connect(self._on_region_selected)
        self.pos_view = _ImageView()

        neg_box = QVBoxLayout()
        neg_box.addWidget(self.neg_label)
        neg_box.addWidget(self.neg_view, stretch=1)
        neg_widget = QWidget()
        neg_widget.setLayout(neg_box)

        pos_box = QVBoxLayout()
        pos_box.addWidget(self.pos_label)
        pos_box.addWidget(self.pos_view, stretch=1)
        pos_widget = QWidget()
        pos_widget.setLayout(pos_box)

        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.addWidget(neg_widget)
        self.splitter.addWidget(pos_widget)
        self.splitter.setChildrenCollapsible(False)

        layout = QVBoxLayout(self)
        layout.addLayout(header)
        layout.addLayout(orient_row)
        layout.addWidget(self.base_label)
        layout.addWidget(self.splitter, stretch=1)

        self.retranslate()

    # -- public ---------------------------------------------------------

    def load_negative(self, path: Path) -> bool:
        """Load an image as the preview negative; returns False on error."""
        try:
            img = load_image(Path(path))
        except Exception:  # noqa: BLE001 - any decode failure means 'no preview'
            return False
        h, w = img.shape[:2]
        scale = PREVIEW_MAX_DIM / max(h, w)
        if scale < 1.0:
            new_h, new_w = int(h * scale), int(w * scale)
            ys = (np.linspace(0, h - 1, new_h)).astype(np.int32)
            xs = (np.linspace(0, w - 1, new_w)).astype(np.int32)
            img = img[ys][:, xs]
        self._negative = img
        self._source_path = Path(path)
        self._rebuild_oriented()
        self.btn_save.setEnabled(True)
        for b in self._orient_buttons:
            b.setEnabled(True)
        return True

    def has_negative(self) -> bool:
        """True once a preview negative has been loaded."""
        return self._negative is not None

    def source_path(self) -> Path | None:
        """Path of the currently loaded preview image, if any."""
        return self._source_path

    def orientation(self) -> dict:
        """Return the current orientation as {"rotate", "mirror"}."""
        return {"rotate": self._rotate, "mirror": self._mirror}

    def straighten_enabled(self) -> bool:
        """Whether auto-straighten (deskew + perspective) is on."""
        return self._straighten

    def render_full_positive(self, preset: dict, tuning: dict | None) -> np.ndarray | None:
        """Convert the FULL-resolution source file for export (not the preview).

        Returns a float32 RGB array, or None if no image is loaded / it
        cannot be re-read.
        """
        if self._source_path is None:
            return None
        try:
            full = load_image(self._source_path)
        except Exception:  # noqa: BLE001 - fall back to the preview array
            full = self._negative
        if full is None:
            return None
        return convert_negative_to_positive(
            full, preset, film_base=self.film_base(), tuning=tuning,
            orientation=self.orientation(), straighten=self._straighten,
        )

    def film_base(self) -> list[float] | None:
        """Return the manually sampled film-base colour, or None."""
        if self._film_base is None:
            return None
        return [float(v) for v in self._film_base]

    def clear_film_base(self) -> None:
        """Drop the manual film base and fall back to preset mask correction."""
        self._film_base = None
        self.btn_sample_base.setChecked(False)
        self.btn_clear_base.setEnabled(False)
        self._update_base_label()
        self.base_changed.emit()

    def update_positive(self, preset: dict, tuning: dict | None = None) -> None:
        """Re-run conversion on the preview negative with preset + tuning.

        The (already oriented) preview negative is converted, so the
        positive view reflects the chosen rotation/mirror.
        """
        if self._oriented_neg is None:
            return
        positive = convert_negative_to_positive(
            self._oriented_neg, preset, seed=0,
            film_base=self.film_base(), tuning=tuning,
        )
        self.pos_view.set_image(_np_to_pixmap(positive))

    def retranslate(self) -> None:
        """Update all visible strings after a language switch."""
        self.title.setText(self.i18n.t("panel_preview"))
        self.btn_load.setText(self.i18n.t("btn_load_preview"))
        self.btn_save.setText(self.i18n.t("btn_save_positive"))
        self.btn_sample_base.setText(self.i18n.t("btn_sample_base"))
        self.btn_clear_base.setText(self.i18n.t("btn_clear_base"))
        self.btn_mirror.setText(self.i18n.t("btn_mirror"))
        self.btn_straighten.setText(self.i18n.t("btn_straighten"))
        self.btn_straighten.setToolTip(self.i18n.t("tip_straighten"))
        self.btn_rot_left.setToolTip(self.i18n.t("tip_rotate_left"))
        self.btn_rot_right.setToolTip(self.i18n.t("tip_rotate_right"))
        self.btn_rot_180.setToolTip(self.i18n.t("tip_rotate_180"))
        self.neg_label.setText(self.i18n.t("label_negative"))
        self.pos_label.setText(self.i18n.t("label_positive"))
        self._update_base_label()
        self._update_orient_label()

    # -- orientation ----------------------------------------------------

    def _rotate_by(self, delta: int) -> None:
        """Rotate the image by delta degrees clockwise (cumulative)."""
        if self._negative is None:
            return
        self._rotate = (self._rotate + delta) % 360
        self._apply_orientation_change()

    def _on_mirror_toggled(self, checked: bool) -> None:
        if self._negative is None:
            return
        self._mirror = checked
        self._apply_orientation_change()

    def _on_straighten_toggled(self, checked: bool) -> None:
        if self._negative is None:
            return
        self._straighten = checked
        self._apply_orientation_change()

    def _apply_orientation_change(self) -> None:
        """Rebuild the oriented negative view and request a positive re-render."""
        self._rebuild_oriented()
        self._update_orient_label()
        self.orientation_changed.emit()

    def _rebuild_oriented(self) -> None:
        """Recompute the oriented negative used for display and sampling.

        Auto-straighten (deskew + perspective) runs first when enabled,
        then the manual rotate/mirror — matching the conversion pipeline.
        """
        if self._negative is None:
            self._oriented_neg = None
            return
        base = self._negative
        if self._straighten:
            base = auto_straighten(base)
        self._oriented_neg = apply_orientation(base, self._rotate, self._mirror)
        self.neg_view.set_image(_np_to_pixmap(self._oriented_neg))

    def _update_orient_label(self) -> None:
        mirror = self.i18n.t("orient_on") if self._mirror else self.i18n.t("orient_off")
        straighten = (
            self.i18n.t("orient_on") if self._straighten else self.i18n.t("orient_off")
        )
        self.orient_label.setText(
            self.i18n.t(
                "label_orientation", deg=self._rotate, mirror=mirror,
                straighten=straighten,
            )
        )

    # -- internals ------------------------------------------------------

    def _on_sample_toggled(self, checked: bool) -> None:
        self.neg_view.set_selection_enabled(checked and self._negative is not None)
        if checked:
            self.base_label.setText(self.i18n.t("hint_select_base"))
        else:
            self._update_base_label()

    def _on_region_selected(self, x0: int, y0: int, x1: int, y1: int) -> None:
        """Sample the film base from the selected (oriented) negative region."""
        if self._oriented_neg is None:
            return
        region = self._oriented_neg[y0:y1 + 1, x0:x1 + 1].reshape(-1, 3)
        if region.shape[0] < 4:
            return
        # Bright end of the selection: robust against dust/scratches while
        # representing the brightest orange of the film base.
        self._film_base = np.percentile(region, 90.0, axis=0).astype(np.float32)
        self.btn_sample_base.setChecked(False)
        self.btn_clear_base.setEnabled(True)
        self._update_base_label()
        self.base_changed.emit()

    def _update_base_label(self) -> None:
        if self._film_base is None:
            self.base_label.setText(self.i18n.t("label_film_base_none"))
        else:
            r, g, b = (int(v * 255) for v in self._film_base)
            self.base_label.setText(
                self.i18n.t("label_film_base", r=r, g=g, b=b)
            )
