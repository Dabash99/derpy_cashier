"""Text alignment that follows the design, not the text.

QLabel works out the paragraph direction from its text, so a label that is
only digits ("48") is treated as left-to-right and lands on the LEFT edge of
an RTL card, while "48 ج.م" lands on the right. Figma right-aligns all of
them, so card text uses an absolute right alignment instead.
"""
from __future__ import annotations

from PySide2.QtCore import Qt
from PySide2.QtWidgets import QLabel

ALIGN_READING_START = Qt.AlignRight | Qt.AlignAbsolute | Qt.AlignVCenter


def align_reading_start(label: QLabel) -> QLabel:
    label.setAlignment(ALIGN_READING_START)
    return label
