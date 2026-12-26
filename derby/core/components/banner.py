"""Figma Banner: a 48px warning/error bar with a message and an optional
action button. Replaces the old multi-line alerts card.
"""
from __future__ import annotations

from PySide2.QtWidgets import QHBoxLayout, QLabel, QPushButton, QWidget

from derby.core.components.rtl import align_reading_start
from derby.core.theme import tokens
from derby.core.theme.styled import enable_styled_background

TONE_WARNING = "warning"
TONE_ERROR = "error"


class Banner(QWidget):
    def __init__(self, message: str, tone: str = TONE_WARNING, parent: QWidget = None) -> None:
        super().__init__(parent)
        self.setProperty("variant", "banner")
        self.setProperty("tone", tone)
        enable_styled_background(self)
        self._layout = QHBoxLayout(self)
        self._layout.setContentsMargins(tokens.SPACE_4, tokens.SPACE_3, tokens.SPACE_4, tokens.SPACE_3)
        self._layout.setSpacing(tokens.SPACE_3)

        self._label = QLabel(message)
        self._label.setProperty("role", "bannerText")
        self._label.setWordWrap(True)
        align_reading_start(self._label)
        self._layout.addWidget(self._label, 1)

    def add_action(self, text: str, callback, kind: str = "default") -> QPushButton:
        """Adds a small button at the reading-end side, after the message.
        `kind` is "default", "primary" or "danger" (the Figma button types)."""
        button = QPushButton(text)
        button.setProperty("compact", "true")
        if kind == "primary":
            button.setProperty("variant", "primary")
        elif kind == "danger":
            button.setProperty("variant", "danger")
        button.clicked.connect(lambda _checked=False: callback())
        self._layout.addWidget(button)
        return button

    def set_action(self, text: str, callback) -> QPushButton:
        return self.add_action(text, callback)

    def add_status_label(self) -> QLabel:
        """A small text slot after the buttons (e.g. "تم فتح واتساب")."""
        label = QLabel("")
        label.setProperty("role", "bannerText")
        self._layout.addWidget(label)
        return label
