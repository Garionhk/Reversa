"""Output tuning panel.

User adjustments applied on top of the selected film preset: exposure,
contrast, gamma, saturation, white-balance temperature and per-channel
red/green/blue gains. Every control exposes both a slider and a manual
numeric entry box (kept in sync), plus a Reset button.

The panel emits ``tuning_changed`` whenever a value changes so the main
window can re-render the preview; the current values are read with
``tuning()`` and fed into both preview and batch conversion.
"""

from __future__ import annotations

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QDoubleSpinBox, QHBoxLayout, QLabel, QPushButton, QScrollArea, QSlider,
    QVBoxLayout, QWidget,
)

from core.image_converter import DEFAULT_TUNING

# (key, i18n_label_key, min, max, step, default, decimals)
# Ranges are tightened to 10% of the full adjustment span (±10% around
# each neutral default) for fine control; step and decimals are scaled
# accordingly so the slider keeps its resolution.
TUNING_SPECS = [
    ("exposure", "tune_exposure", -0.30, 0.30, 0.005, 0.0, 3),
    ("contrast", "tune_contrast", -10.0, 10.0, 0.1, 0.0, 1),
    ("gamma", "tune_gamma", 0.90, 1.10, 0.005, 1.0, 3),
    ("saturation", "tune_saturation", 90.0, 110.0, 0.1, 100.0, 1),
    ("temperature", "tune_temperature", -10.0, 10.0, 0.1, 0.0, 1),
    ("red_gain", "tune_red_gain", 0.90, 1.10, 0.005, 1.0, 3),
    ("green_gain", "tune_green_gain", 0.90, 1.10, 0.005, 1.0, 3),
    ("blue_gain", "tune_blue_gain", 0.90, 1.10, 0.005, 1.0, 3),
]

ACCENT_BY_KEY = {
    "red_gain": "#ff6b6b",
    "green_gain": "#00b894",
    "blue_gain": "#0984e3",
    "temperature": "#fdcb6e",
}


class _TuningRow(QWidget):
    """A single tuning control: label + slider + manual numeric box."""

    changed = pyqtSignal()

    def __init__(
        self, key: str, label: str, lo: float, hi: float, step: float,
        default: float, decimals: int, accent: str | None = None,
    ):
        """Build one labelled slider/spinbox pair."""
        super().__init__()
        self.key = key
        self._lo, self._hi, self._step = lo, hi, step
        self._default = default
        self._label_text = label
        self._syncing = False

        self.name_label = QLabel(label)
        self.name_label.setObjectName("tuneLabel")

        self.spin = QDoubleSpinBox()
        self.spin.setRange(lo, hi)
        self.spin.setSingleStep(step)
        self.spin.setDecimals(decimals)
        self.spin.setValue(default)
        self.spin.setFixedWidth(72)
        self.spin.setKeyboardTracking(False)  # emit only on commit/enter

        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(0, int(round((hi - lo) / step)))
        self.slider.setValue(self._to_slider(default))
        if accent:
            self.slider.setStyleSheet(
                f"QSlider::handle:horizontal {{ background: {accent}; }}"
            )

        self.spin.valueChanged.connect(self._on_spin)
        self.slider.valueChanged.connect(self._on_slider)

        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.addWidget(self.name_label)
        header.addStretch(1)
        header.addWidget(self.spin)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 4, 0, 4)
        layout.setSpacing(2)
        layout.addLayout(header)
        layout.addWidget(self.slider)

    # -- value access ------------------------------------------------------

    def value(self) -> float:
        """Current value."""
        return self.spin.value()

    def set_value(self, v: float) -> None:
        """Set value programmatically (syncs both widgets, emits changed)."""
        self.spin.setValue(v)

    def reset(self) -> None:
        """Restore this control to its neutral default."""
        self.set_value(self._default)

    def set_label(self, text: str) -> None:
        """Update the control's translated label."""
        self.name_label.setText(text)

    # -- sync internals ----------------------------------------------------

    def _to_slider(self, v: float) -> int:
        return int(round((v - self._lo) / self._step))

    def _to_value(self, s: int) -> float:
        return self._lo + s * self._step

    def _on_spin(self, v: float) -> None:
        if self._syncing:
            return
        self._syncing = True
        self.slider.setValue(self._to_slider(v))
        self._syncing = False
        self.changed.emit()

    def _on_slider(self, s: int) -> None:
        if self._syncing:
            return
        self._syncing = True
        self.spin.setValue(self._to_value(s))
        self._syncing = False
        self.changed.emit()


class TuningPanel(QWidget):
    """Scrollable panel of output-tuning controls."""

    tuning_changed = pyqtSignal()

    def __init__(self, i18n, parent: QWidget | None = None):
        """Build the panel from TUNING_SPECS."""
        super().__init__(parent)
        self.i18n = i18n
        self.rows: dict[str, _TuningRow] = {}

        self.title = QLabel()
        self.title.setObjectName("panelTitle")
        self.btn_reset = QPushButton()
        self.btn_reset.clicked.connect(self.reset)

        header = QHBoxLayout()
        header.addWidget(self.title)
        header.addStretch(1)
        header.addWidget(self.btn_reset)

        inner = QWidget()
        inner_layout = QVBoxLayout(inner)
        inner_layout.setContentsMargins(2, 2, 2, 2)
        for key, label_key, lo, hi, step, default, decimals in TUNING_SPECS:
            row = _TuningRow(
                key, self.i18n.t(label_key), lo, hi, step, default, decimals,
                accent=ACCENT_BY_KEY.get(key),
            )
            row.changed.connect(self.tuning_changed.emit)
            self.rows[key] = row
            inner_layout.addWidget(row)
        inner_layout.addStretch(1)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(inner)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)

        layout = QVBoxLayout(self)
        layout.addLayout(header)
        layout.addWidget(scroll, stretch=1)

        self.retranslate()

    # -- public ------------------------------------------------------------

    def tuning(self) -> dict:
        """Return the current tuning values as a plain dict."""
        return {key: row.value() for key, row in self.rows.items()}

    def is_neutral(self) -> bool:
        """True when all controls are at their default (no-op) values."""
        return all(
            abs(row.value() - DEFAULT_TUNING.get(key, row.value())) < 1e-6
            for key, row in self.rows.items()
        )

    def reset(self) -> None:
        """Reset every control to neutral (emits a single re-render)."""
        for row in self.rows.values():
            row.blockSignals(True)
            row.reset()
            row.blockSignals(False)
        self.tuning_changed.emit()

    def retranslate(self) -> None:
        """Update translated labels after a language switch."""
        self.title.setText(self.i18n.t("panel_tuning"))
        self.btn_reset.setText(self.i18n.t("btn_reset_tuning"))
        for (key, label_key, *_), row in zip(TUNING_SPECS, self.rows.values()):
            row.set_label(self.i18n.t(label_key))
