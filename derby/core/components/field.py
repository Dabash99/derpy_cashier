"""Figma Input / Select wrapper: a small label above the control, 4px
apart, with a fixed width (280px by default) so filter rows line up."""
from __future__ import annotations

from PySide2.QtWidgets import QLabel, QVBoxLayout, QWidget

from derby.core.components.rtl import align_reading_start
from derby.core.theme import tokens


class LabeledField(QWidget):
    def __init__(self, label_text: str, control: QWidget, width: int = tokens.FIELD_WIDTH, parent: QWidget = None) -> None:
        super().__init__(parent)
        self.control = control
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(tokens.SPACE_1)
        self.label = QLabel(label_text)
        self.label.setProperty("role", "fieldLabel")
        align_reading_start(self.label)
        layout.addWidget(self.label)
        layout.addWidget(control)
        if width:
            self.setFixedWidth(width)
