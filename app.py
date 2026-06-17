"""Reversa — main application: QApplication wrapper with darkroom styling."""

from __future__ import annotations

import sys

from PyQt6.QtWidgets import QApplication

from ui.main_window import MainWindow

# Darkroom palette: near-black background, mid-grey panels, warm amber accent.
DARK_STYLESHEET = """
QWidget {
    background-color: #1a1a1a;
    color: #d8d4cd;
    font-size: 13px;
}
QMainWindow, QDialog { background-color: #1a1a1a; }
QLabel#panelTitle {
    color: #c8a96e;
    font-weight: bold;
    font-size: 14px;
    padding: 2px 0;
}
QLabel#previewCaption {
    color: #8a8580;
}
QLabel#hintLabel { color: #888888; font-size: 12px; }
QLabel#imageView {
    background-color: #111111;
    border: 1px solid #333333;
    border-radius: 4px;
}
QListWidget, QPlainTextEdit, QLineEdit, QComboBox {
    background-color: #2b2b2b;
    border: 1px solid #3a3a3a;
    border-radius: 4px;
    padding: 3px;
    selection-background-color: #c8a96e;
    selection-color: #1a1a1a;
}
QPlainTextEdit#jsonEditor, QLabel#previewCaption {
    font-family: Menlo, Consolas, monospace;
}
QListWidget::item { padding: 4px; }
QListWidget::item:selected {
    background-color: #c8a96e;
    color: #1a1a1a;
}
QPushButton {
    background-color: #2b2b2b;
    border: 1px solid #444444;
    border-radius: 4px;
    padding: 5px 12px;
}
QPushButton:hover { background-color: #3a3a3a; border-color: #c8a96e; }
QPushButton:pressed { background-color: #c8a96e; color: #1a1a1a; }
QPushButton:disabled { color: #666666; border-color: #333333; }
QPushButton#accentButton {
    background-color: #c8a96e;
    color: #1a1a1a;
    font-weight: bold;
}
QPushButton#accentButton:hover { background-color: #d9bc85; }
QPushButton#accentButton:disabled { background-color: #5a4f3a; color: #333333; }
QProgressBar {
    background-color: #2b2b2b;
    border: 1px solid #3a3a3a;
    border-radius: 4px;
    height: 14px;
}
QProgressBar::chunk { background-color: #c8a96e; border-radius: 3px; }
QSlider::groove:horizontal {
    height: 4px;
    background: #3a3a3a;
    border-radius: 2px;
}
QSlider::handle:horizontal {
    width: 14px;
    margin: -6px 0;
    border-radius: 7px;
    background: #c8a96e;
}
QMenuBar { background-color: #1a1a1a; }
QMenuBar::item:selected { background-color: #2b2b2b; }
QMenu { background-color: #2b2b2b; border: 1px solid #3a3a3a; }
QMenu::item:selected { background-color: #c8a96e; color: #1a1a1a; }
QSplitter::handle { background-color: #2b2b2b; }
QSplitter::handle:hover { background-color: #c8a96e; }
"""

LIGHT_STYLESHEET = """
QWidget { font-size: 13px; }
QLabel#panelTitle { color: #8a6d3b; font-weight: bold; font-size: 14px; }
QLabel#hintLabel { color: #777777; font-size: 12px; }
QLabel#imageView { background-color: #f0f0f0; border: 1px solid #cccccc; }
QPlainTextEdit#jsonEditor { font-family: Menlo, Consolas, monospace; }
QPushButton#accentButton {
    background-color: #c8a96e; color: #1a1a1a; font-weight: bold;
    border: 1px solid #b09457; border-radius: 4px; padding: 5px 12px;
}
"""


class ReversaApp:
    """Owns the QApplication, the theme, and the main window."""

    def __init__(self, argv: list[str]):
        """Create the Qt application and main window."""
        self.qapp = QApplication(argv)
        self.qapp.setApplicationName("Reversa")
        self.window = MainWindow(self)
        self.apply_theme(self.window.config.get("theme", "dark"))

    def apply_theme(self, theme: str) -> None:
        """Apply the dark or light stylesheet application-wide."""
        self.qapp.setStyleSheet(
            DARK_STYLESHEET if theme == "dark" else LIGHT_STYLESHEET
        )

    def run(self) -> int:
        """Show the window and enter the Qt event loop."""
        self.window.show()
        return self.qapp.exec()


def main(argv: list[str] | None = None) -> int:
    """Application entry point."""
    return ReversaApp(argv if argv is not None else sys.argv).run()
