"""A block of buttons laid out two per row, each filling half the row; an
odd last button takes the whole row (Figma Table/Device/Takeaway card
actions). Never stacks two buttons vertically when they fit side by side.

Buttons are added in visual order from the reading-start edge, i.e. the
first button lands on the right in RTL.
"""
from __future__ import annotations

from typing import List

from PySide2.QtWidgets import QGridLayout, QPushButton, QWidget

from derby.core.theme import tokens

_COLUMNS = 2


class ButtonGrid(QWidget):
    def __init__(self, parent: QWidget = None) -> None:
        super().__init__(parent)
        self._grid = QGridLayout(self)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setHorizontalSpacing(tokens.SPACE_2)
        self._grid.setVerticalSpacing(tokens.SPACE_2)
        for column in range(_COLUMNS):
            self._grid.setColumnStretch(column, 1)
        self._buttons: List[QPushButton] = []

    def add_button(self, button: QPushButton) -> QPushButton:
        # A parentless widget reports isHidden() == True until it is shown, so
        # it must become our child (and be marked "not hidden") before the
        # visibility-based layout looks at it.
        button.setParent(self)
        button.setVisible(True)
        self._buttons.append(button)
        self._relayout()
        return button

    def set_order(self, ordered: List[QPushButton]) -> None:
        """Re-flows the grid with `ordered` (the buttons that should take a
        cell, first = reading-start edge). Callers hide/show the buttons
        themselves; this only decides who pairs with whom, so two visible
        buttons are never left apart by a hidden one between them. A no-op
        when neither the order nor any visibility changed."""
        signature = tuple((id(button), not button.isHidden()) for button in ordered)
        if signature == getattr(self, "_signature", None):
            return
        self._signature = signature
        self._buttons = list(ordered)
        self._relayout()

    def _relayout(self) -> None:
        for button in self._buttons:
            self._grid.removeWidget(button)
        visible = [button for button in self._buttons if not button.isHidden()]
        count = len(visible)
        for index, button in enumerate(visible):
            row, column = divmod(index, _COLUMNS)
            is_lone_last = index == count - 1 and count % _COLUMNS == 1
            if is_lone_last:
                self._grid.addWidget(button, row, 0, 1, _COLUMNS)
            else:
                self._grid.addWidget(button, row, column)
