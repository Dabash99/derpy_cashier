"""Figma EmptyState: a 48px round icon plate, then one centred message."""
from __future__ import annotations

from PySide2.QtCore import Qt
from PySide2.QtWidgets import QFrame, QLabel, QVBoxLayout, QWidget

from derby.core.theme import tokens
from derby.core.theme.icons import icon


class EmptyState(QWidget):
    def __init__(self, message: str, icon_name: str = "store-remove-01", parent: QWidget = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(tokens.SPACE_6, tokens.SPACE_8, tokens.SPACE_6, tokens.SPACE_8)
        layout.setSpacing(tokens.SPACE_3)
        layout.setAlignment(Qt.AlignCenter)

        plate = QFrame()
        plate.setProperty("variant", "emptyIcon")
        plate_layout = QVBoxLayout(plate)
        plate_layout.setContentsMargins(0, 0, 0, 0)
        glyph = QLabel()
        glyph.setPixmap(icon(icon_name, "secondary", tokens.ICON_SIZE).pixmap(tokens.ICON_SIZE, tokens.ICON_SIZE))
        glyph.setAlignment(Qt.AlignCenter)
        plate_layout.addWidget(glyph)
        layout.addWidget(plate, 0, Qt.AlignHCenter)

        self.message_label = QLabel(message)
        self.message_label.setProperty("role", "emptyMessage")
        self.message_label.setAlignment(Qt.AlignCenter)
        self.message_label.setWordWrap(True)
        layout.addWidget(self.message_label)
