"""The Figma "card with a state strip": a white card whose top edge carries a
6px colored strip and whose bottom-left corner carries a faint watermark icon.
StatTile, OpenOrderCard (and later TableCard/DeviceCard) are all this card
with different content.

QSS paints the background and border (selectors on `variant`); the strip and
watermark are painted here because QSS has no way to draw them. Colors come
from tokens so a state change is one `set_strip_color()` call.
"""
from __future__ import annotations

from typing import Optional

from PySide2.QtCore import QRectF, Qt
from PySide2.QtGui import QColor, QPainter, QPainterPath, QPixmap
from PySide2.QtWidgets import QFrame, QWidget

from derby.core.theme import tokens

STRIP_HEIGHT = 6
WATERMARK_OPACITY = 0.10
WATERMARK_MARGIN_LEFT = 7
WATERMARK_MARGIN_BOTTOM = 3


class StripCard(QFrame):
    def __init__(self, variant: str, parent: QWidget = None) -> None:
        super().__init__(parent)
        self.setProperty("variant", variant)
        self._strip_color = QColor(tokens.AMBER_500)
        self._watermark: Optional[QPixmap] = None
        self._watermark_opacity = WATERMARK_OPACITY

    def set_watermark_opacity(self, opacity: float) -> None:
        self._watermark_opacity = opacity
        self.update()

    def set_strip_color(self, color_hex: str) -> None:
        self._strip_color = QColor(color_hex)
        self.update()

    def set_watermark(self, pixmap: Optional[QPixmap]) -> None:
        self._watermark = pixmap
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt override)
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)

        # Clip to the card's own rounded outline so the strip follows the
        # top corners instead of poking out of them.
        clip = QPainterPath()
        clip.addRoundedRect(QRectF(self.rect()), tokens.RADIUS_LG, tokens.RADIUS_LG)
        painter.setClipPath(clip)

        painter.setPen(Qt.NoPen)
        painter.setBrush(self._strip_color)
        painter.drawRect(QRectF(0, 0, self.width(), STRIP_HEIGHT))

        if self._watermark is not None and not self._watermark.isNull():
            logical_width = self._watermark.width() / self._watermark.devicePixelRatio()
            logical_height = self._watermark.height() / self._watermark.devicePixelRatio()
            x = WATERMARK_MARGIN_LEFT
            y = self.height() - WATERMARK_MARGIN_BOTTOM - logical_height
            painter.setOpacity(self._watermark_opacity)
            painter.drawPixmap(QRectF(x, y, logical_width, logical_height), self._watermark, QRectF(self._watermark.rect()))
        painter.end()
