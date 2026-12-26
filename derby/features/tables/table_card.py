"""Figma TableCard and TakeawayCard, built on StripCard.

TableCard has three looks: free (green strip, name + badge only), busy
(amber strip, big total, item summary, "opened at", move button) and
empty-order (grey strip, close button). TakeawayCard is the open-takeaway
variant. The screen decides which look and wires the signals; the cards
only draw.
"""
from __future__ import annotations

from typing import List, Optional

from PySide2.QtCore import Qt, Signal
from PySide2.QtWidgets import QHBoxLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout, QWidget

from derby.core.components.badge import TONE_NEUTRAL, TONE_SUCCESS, Badge
from derby.core.components.button_grid import ButtonGrid
from derby.core.components.rtl import align_reading_start
from derby.core.components.strip_card import StripCard
from derby.core.theme import icons, tokens

MAX_SUMMARY_ITEMS = 4

STATE_FREE = "free"
STATE_BUSY = "busy"
STATE_EMPTY = "empty"

_STRIP_BY_STATE = {
    STATE_FREE: tokens.BORDER_SUCCESS,
    STATE_BUSY: tokens.AMBER_500,
    STATE_EMPTY: tokens.BORDER_SECONDARY,
}


def items_summary(lines) -> str:
    """"2× قهوة • 1× موكا" from (name, qty) pairs, capped so a long bill
    stays two lines on the card."""
    parts = ["{0}× {1}".format(qty, name) for name, qty in lines[:MAX_SUMMARY_ITEMS]]
    if len(lines) > MAX_SUMMARY_ITEMS:
        parts.append("…")
    return " • ".join(parts)


def _watermark(card: StripCard, name: str, size: int) -> None:
    card.set_watermark(icons.icon(name, "dark", size).pixmap(size, size))


class TableCard(StripCard):
    """Clickable as a whole for free/busy cards (`clicked`); the empty-order
    card is not clickable, its close button is the only action."""

    clicked = Signal()

    def __init__(self, name: str, state: str, parent: QWidget = None) -> None:
        super().__init__("tableCard", parent)
        self._clickable = state != STATE_EMPTY
        if self._clickable:
            self.setCursor(Qt.PointingHandCursor)
        self.setMinimumHeight(150)

        self._layout = QVBoxLayout(self)
        inset = tokens.SPACE_4 - 1  # card border is 1px: 15 + 1 = Figma's 16px padding
        self._layout.setContentsMargins(inset, inset, inset, inset)
        self._layout.setSpacing(tokens.SPACE_2)

        header = QHBoxLayout()
        header.setSpacing(tokens.SPACE_2)
        # RTL: first widget on the right = name (flex), badge at the left end.
        name_label = QLabel(name)
        name_label.setProperty("role", "cardHeading")
        align_reading_start(name_label)
        header.addWidget(name_label, 1)
        self._badge = Badge("", TONE_NEUTRAL)
        header.addWidget(self._badge)
        self._layout.addLayout(header)
        # Trailing stretch: when the grid makes this card taller than its
        # content (equal-height rows), the free space goes to the bottom
        # instead of stretching the header.
        self._layout.addStretch(1)

        self.set_strip_color(_STRIP_BY_STATE[state])
        _watermark(self, "dining-table", 51 if state == STATE_FREE else 72)

    def set_badge(self, text: str, tone: str) -> None:
        self._badge.set_text(text)
        self._badge.set_tone(tone)

    def add_centered_text(self, text: str, role: str) -> QLabel:
        label = QLabel(text)
        label.setProperty("role", role)
        label.setAlignment(Qt.AlignCenter)
        label.setWordWrap(True)
        self._append(label)
        return label

    def add_flag(self, text: str) -> QLabel:
        label = QLabel(text)
        label.setProperty("role", "cardFlag")
        align_reading_start(label)
        self._append(label)
        return label

    def add_button(self, text: str, callback, variant: Optional[str] = None) -> QPushButton:
        button = QPushButton(text)
        if variant:
            button.setProperty("variant", variant)
        button.clicked.connect(lambda _checked=False: callback())
        self._append(button)
        return button

    def _append(self, widget: QWidget) -> None:
        """Adds below the content so far but above the trailing stretch."""
        self._layout.insertWidget(self._layout.count() - 1, widget)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802 (Qt override)
        super().mouseReleaseEvent(event)
        if self._clickable and event.button() == Qt.LeftButton and self.rect().contains(event.pos()):
            self.clicked.emit()


def build_free_card(name: str, badge_text: str) -> TableCard:
    card = TableCard(name, STATE_FREE)
    card.set_badge(badge_text, TONE_NEUTRAL)
    return card


def build_busy_card(
    name: str, badge_text: str, total_text: str, summary: str, since_text: str, flag: Optional[str] = None
) -> TableCard:
    card = TableCard(name, STATE_BUSY)
    card.set_badge(badge_text, TONE_SUCCESS)
    card.add_centered_text(total_text, "cardBigNumber")
    if summary:
        card.add_centered_text(summary, "cardMetaCenter")
    card.add_centered_text(since_text, "cardMetaCenter")
    if flag:
        card.add_flag(flag)
    return card


def build_empty_card(name: str, badge_text: str) -> TableCard:
    card = TableCard(name, STATE_EMPTY)
    card.set_badge(badge_text, TONE_NEUTRAL)
    return card


class TakeawayCard(StripCard):
    """Open takeaway order: name, opened-at, item count, total, and the
    four actions in a two-per-row grid."""

    def __init__(self, title: str, parent: QWidget = None) -> None:
        super().__init__("tableCard", parent)
        self.setMinimumHeight(150)
        self._layout = QVBoxLayout(self)
        inset = tokens.SPACE_4 - 1
        self._layout.setContentsMargins(inset, inset, inset, inset)
        self._layout.setSpacing(tokens.SPACE_2)
        self._actions = ButtonGrid()

        heading = QLabel(title)
        heading.setProperty("role", "sectionTitle")
        align_reading_start(heading)
        self._layout.addWidget(heading)
        self._actions_added = False
        _watermark(self, "package", 188)

    def add_line(self, text: str, role: str) -> QLabel:
        label = QLabel(text)
        label.setProperty("role", role)
        align_reading_start(label)
        self._layout.addWidget(label)
        return label

    def add_action(self, text: str, callback, variant: Optional[str] = None) -> QPushButton:
        if not self._actions_added:
            self._layout.addStretch(1)
            self._layout.addWidget(self._actions)
            self._actions_added = True
        button = QPushButton(text)
        if variant:
            button.setProperty("variant", variant)
        button.clicked.connect(lambda _checked=False: callback())
        return self._actions.add_button(button)


def fill_cards_grid(grid, cards: List[QWidget], columns: int = 3) -> None:
    """Equal-width columns, equal-height rows, `columns` cards per row. The
    first card goes to the reading-start edge. Short last rows keep their
    cards at normal width (empty cells stay empty)."""
    for column in range(columns):
        grid.setColumnStretch(column, 1)
    for index, card in enumerate(cards):
        row, column = divmod(index, columns)
        # Ignored width: otherwise each card's own size hint leaks into the
        # column widths and "equal" columns come out a few px apart.
        card.setSizePolicy(QSizePolicy.Ignored, card.sizePolicy().verticalPolicy())
        grid.addWidget(card, row, column)
    # QGridLayout adds no spacing around an empty column, which would widen
    # the cards of a short last row; empty placeholder cells keep every
    # column exactly as wide as in the full rows.
    for column in range(len(cards) % columns or columns, columns):
        placeholder = QWidget()
        placeholder.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        grid.addWidget(placeholder, (len(cards) - 1) // columns, column)
