"""Figma Badge: a small tinted pill (radius 4) with a label and a 6px dot.
Tones: default (amber), success, danger, neutral. The dot repeats the text
color, so state is never color alone -- the label is always there too.
"""
from __future__ import annotations

from PySide2.QtCore import Qt
from PySide2.QtGui import QColor, QPainter
from PySide2.QtWidgets import QFrame, QHBoxLayout, QLabel, QWidget

from derby.core.theme import tokens

TONE_DEFAULT = "default"
TONE_SUCCESS = "success"
TONE_DANGER = "danger"
TONE_NEUTRAL = "neutral"

_DOT_SIZE = 6
_DOT_COLORS = {
    TONE_DEFAULT: tokens.TEXT_PRIMARY,
    TONE_SUCCESS: tokens.TEXT_SUCCESS,
    TONE_DANGER: tokens.TEXT_ERROR,
    TONE_NEUTRAL: tokens.TEXT_SECONDARY,
}


class _Dot(QWidget):
    def __init__(self, color_hex: str, parent: QWidget = None) -> None:
        super().__init__(parent)
        self._color = QColor(color_hex)
        self.setFixedSize(_DOT_SIZE, _DOT_SIZE)

    def set_color(self, color_hex: str) -> None:
        self._color = QColor(color_hex)
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt override)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(Qt.NoPen)
        painter.setBrush(self._color)
        painter.drawEllipse(0, 0, _DOT_SIZE, _DOT_SIZE)
        painter.end()


class Badge(QFrame):
    def __init__(self, text: str = "", tone: str = TONE_DEFAULT, parent: QWidget = None) -> None:
        super().__init__(parent)
        self.setProperty("variant", "badgeBox")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(tokens.SPACE_2, tokens.SPACE_1, tokens.SPACE_2, tokens.SPACE_1)
        layout.setSpacing(6)
        # RTL: first widget is rightmost, so the dot comes first to end up
        # on the right of the text, as drawn in Figma.
        self._dot = _Dot(_DOT_COLORS[tone])
        layout.addWidget(self._dot)
        self._label = QLabel(text)
        self._label.setProperty("role", "badgeText")
        # A long state ("دفع مقدم (Single) — انتهى الوقت") next to a long
        # device name wraps to a second line rather than being clipped.
        self._label.setWordWrap(True)
        layout.addWidget(self._label, 1)
        self.set_tone(tone)

    def set_text(self, text: str) -> None:
        self._label.setText(text)

    def text(self) -> str:
        return self._label.text()

    def set_tone(self, tone: str) -> None:
        self.setProperty("tone", tone)
        self._label.setProperty("tone", tone)
        self._dot.set_color(_DOT_COLORS[tone])
        for widget in (self, self._label):
            widget.style().unpolish(widget)
            widget.style().polish(widget)
