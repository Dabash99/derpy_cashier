"""The row of dots under "أدخل الـ PIN": one filled amber dot per typed digit.

Pure display -- the digits themselves live in LoginScreen's hidden line
edit. Figma PinDots: 16px dots, 16px apart (4 dots = 112px wide). The PIN
is 4-6 digits (utils/pin_hash.py), so the row shows 4 dots and grows only
when more than 4 digits are typed.
"""
from __future__ import annotations

from PySide2.QtCore import QRectF, Qt
from PySide2.QtGui import QColor, QPainter, QPen
from PySide2.QtWidgets import QSizePolicy, QWidget

from derby.core.theme import tokens

DOT_SIZE = 16
DOT_GAP = 16
MIN_DOTS = 4
RING_WIDTH = 1.5


class PinDots(QWidget):
    def __init__(self, max_digits: int, parent: QWidget = None) -> None:
        super().__init__(parent)
        self._max_digits = max_digits
        self._filled = 0
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self._update_size()

    def set_filled(self, count: int) -> None:
        self._filled = max(0, min(count, self._max_digits))
        self._update_size()
        self.update()

    def _slots(self) -> int:
        return min(max(MIN_DOTS, self._filled), self._max_digits)

    def _update_size(self) -> None:
        slots = self._slots()
        self.setFixedSize(slots * DOT_SIZE + (slots - 1) * DOT_GAP, DOT_SIZE)

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt override)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        for index in range(self._slots()):
            x = index * (DOT_SIZE + DOT_GAP)
            if index < self._filled:
                painter.setPen(Qt.NoPen)
                painter.setBrush(QColor(tokens.AMBER_500))
                painter.drawEllipse(QRectF(x, 0, DOT_SIZE, DOT_SIZE))
            else:
                painter.setPen(QPen(QColor(tokens.BORDER_PRIMARY), RING_WIDTH))
                painter.setBrush(Qt.NoBrush)
                inset = RING_WIDTH / 2.0
                painter.drawEllipse(QRectF(x + inset, inset, DOT_SIZE - RING_WIDTH, DOT_SIZE - RING_WIDTH))
        painter.end()
