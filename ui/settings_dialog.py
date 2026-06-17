"""Settings dialog: language, theme and Lightroom bridge toggle."""

from __future__ import annotations

from PyQt6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QLabel,
    QVBoxLayout, QWidget,
)

from i18n.loader import I18n

THEMES = ["dark", "light"]


class SettingsDialog(QDialog):
    """Modal preferences dialog. Read selections after exec() accepts."""

    def __init__(self, i18n: I18n, config: dict, parent: QWidget | None = None):
        """Build the dialog pre-populated from the config dict."""
        super().__init__(parent)
        self.i18n = i18n
        self.setWindowTitle(i18n.t("settings_title"))
        self.setMinimumWidth(420)

        self.lang_combo = QComboBox()
        self._lang_codes = I18n.available_languages()
        for code in self._lang_codes:
            self.lang_combo.addItem(i18n.t(f"lang_{code}"), code)
        current = config.get("language", "en")
        if current in self._lang_codes:
            self.lang_combo.setCurrentIndex(self._lang_codes.index(current))

        self.theme_combo = QComboBox()
        for theme in THEMES:
            self.theme_combo.addItem(theme.capitalize(), theme)
        theme = config.get("theme", "dark")
        if theme in THEMES:
            self.theme_combo.setCurrentIndex(THEMES.index(theme))

        self.lightroom_check = QCheckBox(i18n.t("label_use_lightroom"))
        self.lightroom_check.setChecked(bool(config.get("use_lightroom_bridge", False)))
        hint = QLabel(i18n.t("label_lightroom_hint"))
        hint.setObjectName("hintLabel")
        hint.setWordWrap(True)

        form = QFormLayout()
        form.addRow(i18n.t("menu_language") + ":", self.lang_combo)
        form.addRow(i18n.t("label_theme") + ":", self.theme_combo)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText(i18n.t("btn_save"))
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText(
            i18n.t("btn_cancel")
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(self.lightroom_check)
        layout.addWidget(hint)
        layout.addStretch(1)
        layout.addWidget(buttons)

    # -- results ---------------------------------------------------------

    def selected_language(self) -> str:
        """Language code chosen by the user."""
        return self.lang_combo.currentData()

    def selected_theme(self) -> str:
        """Theme name chosen by the user."""
        return self.theme_combo.currentData()

    def lightroom_enabled(self) -> bool:
        """Whether the Lightroom/NLP bridge is enabled."""
        return self.lightroom_check.isChecked()
