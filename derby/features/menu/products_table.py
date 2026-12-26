"""The products table (middle of the menu screen): thumbnail, names,
price, status, "needs review" badge. Thumbnails are only loaded for rows
actually scrolled into view, on top of images.py's own small pixmap
cache -- a 106-row menu should never have to decode 106 images at once.
"""
from __future__ import annotations

from PySide2.QtCore import QSize, Qt, QTimer, Signal
from PySide2.QtGui import QBrush, QColor, QIcon, QPainter, QPainterPath, QPixmap
from PySide2.QtWidgets import (
    QHBoxLayout,
    QHeaderView,
    QPushButton,
    QTableWidget,
    QVBoxLayout,
    QWidget,
)

from derby.core.i18n import ar
from derby.core.theme import tokens
from derby.core.theme.table_style import centered_item, configure_table, right_item
from derby.core.utils.money import format_egp
from derby.features.menu import images

_COLUMN_IMAGE = 0
_COLUMN_NAME_AR = 1
_COLUMN_NAME_EN = 2
_COLUMN_PRICE = 3
_COLUMN_STATUS = 4
_COLUMN_REVIEW = 5
_COLUMN_ACTIONS = 6


_THUMB_SIZE = 44
_THUMB_RADIUS = 8
_ROW_HEIGHT = 56


def _rounded_thumbnail(pixmap: QPixmap = None) -> QPixmap:
    """A _THUMB_SIZE square with 8px corners. Without a product photo it is
    the Figma ThumbCell placeholder (action-light square)."""
    result = QPixmap(_THUMB_SIZE, _THUMB_SIZE)
    result.fill(Qt.transparent)
    painter = QPainter(result)
    painter.setRenderHint(QPainter.Antialiasing)
    path = QPainterPath()
    path.addRoundedRect(0, 0, _THUMB_SIZE, _THUMB_SIZE, _THUMB_RADIUS, _THUMB_RADIUS)
    if pixmap is None or pixmap.isNull():
        painter.fillPath(path, QBrush(QColor(tokens.SURFACE_ACTION_LIGHT)))
    else:
        painter.setClipPath(path)
        scaled = pixmap.scaled(_THUMB_SIZE, _THUMB_SIZE, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
        painter.drawPixmap((_THUMB_SIZE - scaled.width()) // 2, (_THUMB_SIZE - scaled.height()) // 2, scaled)
    painter.end()
    return result


class ProductsTable(QWidget):
    edit_requested = Signal(int)
    toggle_active_requested = Signal(int)
    confirm_price_requested = Signal(int)
    delete_requested = Signal(int)
    restore_requested = Signal(int)
    permanent_delete_requested = Signal(int)

    def __init__(self, parent: QWidget = None) -> None:
        super().__init__(parent)
        self._products = []
        self._loaded_rows = set()
        self._archived_mode = False
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(tokens.SPACE_3)

        self._table = QTableWidget(0, 7)
        self._table.setHorizontalHeaderLabels(
            [
                ar.MENU_COLUMN_IMAGE,
                ar.MENU_COLUMN_NAME_AR,
                ar.MENU_COLUMN_NAME_EN,
                ar.MENU_COLUMN_PRICE,
                ar.MENU_COLUMN_STATUS,
                ar.MENU_COLUMN_REVIEW,
                ar.MENU_COLUMN_ACTIONS,
            ]
        )
        self._table.setIconSize(QSize(_THUMB_SIZE, _THUMB_SIZE))
        self._table.setEditTriggers(QTableWidget.NoEditTriggers)
        self._table.setSelectionBehavior(QTableWidget.SelectRows)
        configure_table(
            self._table,
            stretch_columns=(_COLUMN_NAME_AR, _COLUMN_NAME_EN),
            fixed_widths={_COLUMN_IMAGE: 84, _COLUMN_PRICE: 96, _COLUMN_STATUS: 72, _COLUMN_REVIEW: 80, _COLUMN_ACTIONS: 270},
        )
        # Same height for every row, whatever buttons it has.
        self._table.verticalHeader().setSectionResizeMode(QHeaderView.Fixed)
        self._table.verticalHeader().setDefaultSectionSize(_ROW_HEIGHT)
        self._table.verticalScrollBar().valueChanged.connect(lambda _value: self._load_visible_thumbnails())
        self._table.cellDoubleClicked.connect(self._on_double_clicked)
        layout.addWidget(self._table)

        # Figma: the actions are small buttons inside each row (created for
        # the visible rows only, see _load_visible_thumbnails); they select
        # the row and call the same handlers the old bottom buttons used.

    def set_archived_mode(self, archived_mode: bool) -> None:
        """Switches the per-row actions between the normal editor set (edit/
        activate/confirm price/delete) and the المحذوفة set (restore/
        permanent delete only) -- called by menu_screen when the
        "المحذوفة" filter is toggled."""
        self._archived_mode = archived_mode
        self._loaded_rows = set()
        for row in range(self._table.rowCount()):
            self._table.removeCellWidget(row, _COLUMN_ACTIONS)
        QTimer.singleShot(0, self._load_visible_thumbnails)

    def _build_row_actions(self, row: int, product) -> QWidget:
        host = QWidget()
        host.setProperty("variant", "plain")
        layout = QHBoxLayout(host)
        layout.setContentsMargins(tokens.SPACE_2, 0, tokens.SPACE_2, 0)
        layout.setSpacing(tokens.SPACE_2)

        def add(text, handler, danger=False):
            button = QPushButton(text)
            button.setProperty("dense", "true")
            if danger:
                button.setProperty("danger", "true")
            button.clicked.connect(lambda _c=False, r=row: (self._table.setCurrentCell(r, _COLUMN_NAME_AR), handler()))
            layout.addWidget(button)

        if self._archived_mode:
            add(ar.MENU_RESTORE_BUTTON, self._on_restore_clicked)
            add(ar.MENU_PERMANENT_DELETE_BUTTON, self._on_permanent_delete_clicked, danger=True)
        else:
            add(ar.MENU_PRODUCT_EDIT_BUTTON, self._on_edit_clicked)
            add(
                ar.MENU_PRODUCT_REACTIVATE_BUTTON if not product["is_active"] else ar.MENU_PRODUCT_DEACTIVATE_BUTTON,
                self._on_toggle_active_clicked,
            )
            if product["needs_price_review"]:
                add(ar.MENU_PRODUCT_CONFIRM_PRICE_BUTTON, self._on_confirm_price_clicked)
            add(ar.MENU_DELETE_BUTTON, self._on_delete_clicked, danger=True)
        layout.addStretch(1)
        return host

    def set_products(self, products) -> None:
        self._products = list(products)
        self._loaded_rows = set()
        self._table.setRowCount(len(self._products))
        for row, product in enumerate(self._products):
            placeholder_item = centered_item("")
            placeholder_item.setIcon(QIcon(_rounded_thumbnail()))
            self._table.setItem(row, _COLUMN_IMAGE, placeholder_item)
            # Narrow columns elide long names with "…", so the full name is a tooltip.
            name_ar_item = right_item(product["name_ar"])
            name_ar_item.setToolTip(product["name_ar"])
            self._table.setItem(row, _COLUMN_NAME_AR, name_ar_item)
            name_en_item = right_item(product["name_en"] or "")
            name_en_item.setToolTip(product["name_en"] or "")
            self._table.setItem(row, _COLUMN_NAME_EN, name_en_item)
            self._table.setItem(row, _COLUMN_PRICE, centered_item(format_egp(product["price_piasters"])))
            status_text = ar.USERS_INACTIVE_LABEL if not product["is_active"] else ar.USERS_ACTIVE_LABEL
            self._table.setItem(row, _COLUMN_STATUS, centered_item(status_text))
            review_text = ar.MENU_NEEDS_REVIEW_BADGE if product["needs_price_review"] else ""
            self._table.setItem(row, _COLUMN_REVIEW, centered_item(review_text))
        QTimer.singleShot(0, self._load_visible_thumbnails)

    def _load_visible_thumbnails(self) -> None:
        row_count = self._table.rowCount()
        if row_count == 0:
            return
        first_row = self._table.rowAt(0)
        last_row = self._table.rowAt(max(0, self._table.viewport().height() - 1))
        if first_row == -1:
            first_row = 0
        if last_row == -1:
            last_row = row_count - 1

        for row in range(first_row, last_row + 1):
            if row in self._loaded_rows or row >= len(self._products):
                continue
            self._loaded_rows.add(row)
            product = self._products[row]
            self._table.setCellWidget(row, _COLUMN_ACTIONS, self._build_row_actions(row, product))
            pixmap = images.load_thumbnail_pixmap(product["image_file"])
            item = self._table.item(row, _COLUMN_IMAGE)
            if pixmap is not None and item is not None:
                item.setIcon(QIcon(_rounded_thumbnail(pixmap)))

    def selected_product_id(self):
        row = self._table.currentRow()
        if row < 0 or row >= len(self._products):
            return None
        return self._products[row]["id"]

    def _on_double_clicked(self, row: int, _column: int) -> None:
        if not self._archived_mode and 0 <= row < len(self._products):
            self.edit_requested.emit(self._products[row]["id"])

    def _on_edit_clicked(self) -> None:
        product_id = self.selected_product_id()
        if product_id is not None:
            self.edit_requested.emit(product_id)

    def _on_toggle_active_clicked(self) -> None:
        product_id = self.selected_product_id()
        if product_id is not None:
            self.toggle_active_requested.emit(product_id)

    def _on_confirm_price_clicked(self) -> None:
        product_id = self.selected_product_id()
        if product_id is not None:
            self.confirm_price_requested.emit(product_id)

    def _on_delete_clicked(self) -> None:
        product_id = self.selected_product_id()
        if product_id is not None:
            self.delete_requested.emit(product_id)

    def _on_restore_clicked(self) -> None:
        product_id = self.selected_product_id()
        if product_id is not None:
            self.restore_requested.emit(product_id)

    def _on_permanent_delete_clicked(self) -> None:
        product_id = self.selected_product_id()
        if product_id is not None:
            self.permanent_delete_requested.emit(product_id)
