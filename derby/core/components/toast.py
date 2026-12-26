"""Figma Toast: a small inverse (black) pill with one line of text that
appears over the page and disappears by itself. Reusable widget -- the
current flows do not raise toasts yet, so nothing calls it; it exists so
a screen can adopt it without new styling work.

The Figma drop shadow (Elevation 3) is skipped: QGraphicsEffect is not
used in this app (see stylesheet.py), the black fill carries the contrast.
"""
from __future__ import annotations

from PySide2.QtCore import QTimer
from PySide2.QtWidgets import QHBoxLayout, QLabel, QWidget

from derby.core.theme import tokens
from derby.core.theme.styled import enable_styled_background

DEFAULT_DURATION_MS = 2500


class Toast(QWidget):
    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setProperty("variant", "toast")
        enable_styled_background(self)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(tokens.SPACE_4, tokens.SPACE_3, tokens.SPACE_4, tokens.SPACE_3)
        self._label = QLabel("")
        self._label.setProperty("role", "toastText")
        layout.addWidget(self._label)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.hide)
        self.hide()

    def text(self) -> str:
        return self._label.text()

    def show_message(self, text: str, duration_ms: int = DEFAULT_DURATION_MS) -> None:
        """Shows `text` at the parent's bottom-LEFT corner, 24px from the
        edges (Figma x=24,y=696 of 1366x768). With the RTL sidebar on the
        right, that is the bottom of the content area -- the right corner
        would land on the (black) sidebar."""
        self._label.setText(text)
        self.adjustSize()
        parent = self.parentWidget()
        if parent is not None:
            self.move(
                tokens.SPACE_6,
                parent.height() - self.height() - tokens.SPACE_6,
            )
        self.show()
        self.raise_()
        self._timer.start(duration_ms)
