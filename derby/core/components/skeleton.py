"""Figma Loading state: a table-shaped skeleton (grey bars in 44px rows)
shown while data is being fetched. Reusable widget; the current screens
load synchronously, so none shows it yet."""
from __future__ import annotations

from PySide2.QtWidgets import QFrame, QHBoxLayout, QVBoxLayout, QWidget

from derby.core.theme import tokens

SKELETON_ROWS = 7
SKELETON_COLUMNS = 4


class LoadingSkeleton(QFrame):
    def __init__(self, rows: int = SKELETON_ROWS, columns: int = SKELETON_COLUMNS, parent: QWidget = None) -> None:
        super().__init__(parent)
        self.setProperty("variant", "panel")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        header = QFrame()
        header.setProperty("variant", "skeletonHeader")
        layout.addWidget(header)
        for _ in range(rows):
            row = QWidget()
            row.setFixedHeight(tokens.CONTROL_HEIGHT_ROW)
            row_layout = QHBoxLayout(row)
            row_layout.setContentsMargins(tokens.SPACE_4, 0, tokens.SPACE_4, 0)
            row_layout.setSpacing(tokens.SPACE_4)
            for _column in range(columns):
                bar = QFrame()
                bar.setProperty("variant", "skeletonBar")
                row_layout.addWidget(bar, 1)
            layout.addWidget(row)
        layout.addStretch(1)
