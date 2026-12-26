"""Figma StatTile: a small label over a big number on a white card with an
amber strip and a faint chart watermark. Used on Home and Reports.
"""
from __future__ import annotations

from PySide2.QtWidgets import QLabel, QVBoxLayout, QWidget

from derby.core.components.rtl import align_reading_start
from derby.core.components.strip_card import StripCard
from derby.core.theme import icons, tokens

_WATERMARK_SIZE = 64


class StatTile(StripCard):
    def __init__(self, label_text: str, parent: QWidget = None) -> None:
        super().__init__("statTile", parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(tokens.SPACE_4, tokens.SPACE_4, tokens.SPACE_4, tokens.SPACE_4)
        layout.setSpacing(tokens.SPACE_1)

        caption = QLabel(label_text)
        caption.setProperty("role", "tileLabel")
        caption.setWordWrap(True)
        align_reading_start(caption)
        layout.addWidget(caption)

        self._value_label = QLabel("")
        self._value_label.setProperty("role", "tileValue")
        align_reading_start(self._value_label)
        layout.addWidget(self._value_label)
        layout.addStretch(1)

        self.set_watermark(icons.icon("chart-watermark", "dark", _WATERMARK_SIZE).pixmap(_WATERMARK_SIZE, _WATERMARK_SIZE))

    def set_value(self, value_text: str, role: str = "tileValue") -> None:
        """`role` lets a tile whose number IS a status (e.g. "آخر نسخة
        خارجية": سليمة/متأخرة/غير موجودة) recolor itself with the matching
        QLabel[role=...] -- "success"/"warning"/"error" -- instead of the
        plain value style. Callers that still pass the old default "title"
        get the plain value style too."""
        if role == "title":
            role = "tileValue"
        self._value_label.setText(value_text)
        if self._value_label.property("role") != role:
            self._value_label.setProperty("role", role)
            self._value_label.style().unpolish(self._value_label)
            self._value_label.style().polish(self._value_label)
