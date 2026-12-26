"""The Tables screen: a "طلب جديد" section for starting a new takeaway
order plus cards for every currently open one, a grid of table cards
(free/busy, total, elapsed time, "من يوم سابق" badge). Clicking a card
hands off to the Cashier screen via the order_opened/table_selected
signals. Table management (add/rename/reorder/disable) is a separate
owner-only tab.
"""
from __future__ import annotations

import sqlite3

from PySide2.QtCore import Qt, Signal
from PySide2.QtWidgets import (
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from derby.core.components.rtl import align_reading_start
from derby.core.db import orders_repo, tables_repo
from derby.core.i18n import ar
from derby.core.theme import tokens
from derby.core.theme.tab_bar import configure_tab_widget
from derby.core.utils.money import format_egp
from derby.core.utils.screen_refresh import RefreshOnChangeMixin
from derby.core.utils.time_utils import parse_utc_iso, to_cairo
from derby.features.auth import permissions
from derby.features.pos import orders_service
from derby.features.pos.cancel_order_ui import confirm_and_cancel_order
from derby.features.pos.invoice_dialog import print_invoice
from derby.features.pos.payment_dialog import PaymentDialog
from derby.features.tables import table_card
from derby.features.tables.move_order_dialog import MoveOrderDialog
from derby.features.tables.table_card import fill_cards_grid
from derby.features.tables.tables_management_panel import TablesManagementPanel


class TablesScreen(RefreshOnChangeMixin, QWidget):
    order_opened = Signal(int)
    # A free table card was clicked -- unlike order_opened, no order row
    # exists yet (lazy creation: see PosScreen.open_table).
    table_selected = Signal(int)
    # "+ طلب تيك أواي" was pressed -- payload is the optional label text
    # (may be ""). Like table_selected, no order row exists yet.
    takeaway_requested = Signal(str)

    def __init__(self, conn: sqlite3.Connection, user: sqlite3.Row, parent: QWidget = None) -> None:
        super().__init__(parent)
        self._conn = conn
        self._user = user
        self._build_ui()
        self.reload()
        self._init_refresh_on_change()

    def _build_ui(self) -> None:
        # Figma 07 Tables: 24px page padding, 16px between blocks.
        layout = QVBoxLayout(self)
        layout.setContentsMargins(tokens.SPACE_6, tokens.SPACE_6, tokens.SPACE_6, 0)
        layout.setSpacing(tokens.SPACE_4)
        title = QLabel(ar.TABLES_TITLE)
        title.setProperty("role", "pageTitle")
        layout.addWidget(title)

        tabs = QTabWidget()
        configure_tab_widget(tabs)
        tabs.addTab(self._build_grid_tab(), ar.TABLES_GRID_TAB)
        if permissions.manage_tables(self._user["role"]):
            self._management_panel = TablesManagementPanel(self._conn)
            self._management_panel.tables_changed.connect(self.reload)
            tabs.addTab(self._management_panel, ar.TABLES_MANAGE_TAB)
        layout.addWidget(tabs, 1)

    def _build_grid_tab(self) -> QWidget:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(0, tokens.SPACE_4, 0, tokens.SPACE_6)
        layout.setSpacing(tokens.SPACE_4)
        scroll.setWidget(tab)

        # "طلب جديد": the takeaway starter. The old header button is replaced
        # by this panel (Figma TakeawayStarter).
        panel = QFrame()
        panel.setProperty("variant", "panel")
        panel_layout = QVBoxLayout(panel)
        inset = tokens.SPACE_4 - 1
        panel_layout.setContentsMargins(inset, inset, inset, inset)
        panel_layout.setSpacing(tokens.SPACE_3)

        new_order_title = QLabel(ar.TABLES_NEW_ORDER_SECTION_TITLE)
        new_order_title.setProperty("role", "sectionTitle")
        align_reading_start(new_order_title)
        panel_layout.addWidget(new_order_title)

        # Input first = right edge in RTL; the button sits at the left end.
        new_order_row = QHBoxLayout()
        new_order_row.setSpacing(tokens.SPACE_3)
        input_column = QVBoxLayout()
        input_column.setSpacing(tokens.SPACE_1)
        field_label = QLabel(ar.TABLES_TAKEAWAY_LABEL_PLACEHOLDER)
        field_label.setProperty("role", "fieldLabel")
        align_reading_start(field_label)
        input_column.addWidget(field_label)
        self._takeaway_label_input = QLineEdit()
        self._takeaway_label_input.setPlaceholderText(ar.TABLES_TAKEAWAY_INPUT_PLACEHOLDER)
        self._takeaway_label_input.returnPressed.connect(self._on_new_takeaway)
        input_column.addWidget(self._takeaway_label_input)
        new_order_row.addLayout(input_column, 1)
        new_takeaway_button = QPushButton(ar.TABLES_NEW_TAKEAWAY_BUTTON)
        new_takeaway_button.setProperty("variant", "primary")
        new_takeaway_button.clicked.connect(self._on_new_takeaway)
        new_order_row.addWidget(new_takeaway_button, 0, Qt.AlignBottom)
        panel_layout.addLayout(new_order_row)

        self._no_takeaway_label = QLabel(ar.TABLES_NO_TAKEAWAY_ORDERS)
        self._no_takeaway_label.setProperty("role", "cardMeta")
        align_reading_start(self._no_takeaway_label)
        panel_layout.addWidget(self._no_takeaway_label)
        layout.addWidget(panel)

        self._tables_grid = QGridLayout()
        self._tables_grid.setSpacing(tokens.SPACE_4)
        layout.addLayout(self._tables_grid)

        self._takeaway_title = QLabel(ar.TABLES_TAKEAWAY_SECTION_TITLE)
        self._takeaway_title.setProperty("role", "sectionTitle")
        align_reading_start(self._takeaway_title)
        layout.addWidget(self._takeaway_title)
        self._takeaway_grid = QGridLayout()
        self._takeaway_grid.setSpacing(tokens.SPACE_4)
        layout.addLayout(self._takeaway_grid)

        layout.addStretch(1)
        return scroll

    def _on_new_takeaway(self) -> None:
        label = self._takeaway_label_input.text().strip()
        self._takeaway_label_input.clear()
        self.takeaway_requested.emit(label)

    def reload(self) -> None:
        self._clear_layout(self._tables_grid)
        cards = [self._build_table_card(table) for table in tables_repo.list_tables(self._conn, active_only=True)]
        fill_cards_grid(self._tables_grid, cards)

        self._clear_layout(self._takeaway_grid)
        takeaway_orders = orders_repo.list_open_takeaway_orders(self._conn)
        self._no_takeaway_label.setVisible(not takeaway_orders)
        self._takeaway_title.setVisible(bool(takeaway_orders))
        fill_cards_grid(self._takeaway_grid, [self._build_takeaway_card(order) for order in takeaway_orders])

    @staticmethod
    def _clear_layout(layout) -> None:
        while layout.count():
            item = layout.takeAt(0)
            if item.widget():
                item.widget().hide()
                item.widget().deleteLater()
            elif item.layout():
                TablesScreen._clear_layout(item.layout())

    def _build_table_card(self, table: sqlite3.Row) -> QWidget:
        order = orders_repo.get_open_order_for_table(self._conn, table["id"])
        items = orders_repo.list_order_items(self._conn, order["id"]) if order is not None else []

        if order is None:
            card = table_card.build_free_card(table["name"], ar.TABLES_FREE_LABEL)
            card.clicked.connect(lambda: self.table_selected.emit(table["id"]))
            return card

        if not items:
            # Lazily-created order that never got an item (normally swept
            # by auto_cancel_empty_open_orders, but shown here too in case
            # that hasn't run yet) -- a plain one-click close, no approval
            # needed since there is nothing to lose.
            card = table_card.build_empty_card(table["name"], ar.TABLES_EMPTY_ORDER_LABEL)
            card.add_button(ar.TABLES_CLOSE_EMPTY_BUTTON, lambda: self._on_close_empty_order(order["id"]))
            return card

        opened_cairo = to_cairo(parse_utc_iso(order["opened_at_utc"]))
        previous_day = orders_service.is_from_previous_business_day(self._conn, order)
        card = table_card.build_busy_card(
            table["name"],
            ar.TABLES_BUSY_LABEL,
            format_egp(order["total_piasters"]),
            table_card.items_summary([(item["name_snapshot"], item["qty"]) for item in items]),
            ar.TABLES_OPENED_AT_LABEL.format(time=opened_cairo.strftime("%H:%M")),
            flag=ar.POS_PREVIOUS_DAY_BADGE if previous_day else None,
        )
        card.clicked.connect(lambda: self.order_opened.emit(order["id"]))
        card.add_button(ar.TABLES_MOVE_ORDER_BUTTON, lambda: self._on_move_order(order["id"]))
        return card

    def _on_close_empty_order(self, order_id: int) -> None:
        orders_service.cancel(self._conn, order_id, self._user)
        self.reload()

    def _build_takeaway_card(self, order: sqlite3.Row) -> QWidget:
        items = orders_repo.list_order_items(self._conn, order["id"])
        opened_cairo = to_cairo(parse_utc_iso(order["opened_at_utc"]))
        title_text = order["label"] or ar.TABLES_TAKEAWAY_ORDER_NUMBER.format(id=order["id"])
        card = table_card.TakeawayCard(title_text)
        card.add_line(ar.TABLES_OPENED_AT_LABEL.format(time=opened_cairo.strftime("%H:%M")), "cardMeta")

        if not items:
            # Same leftover-empty-order case as a table card: one-click
            # close, no approval needed.
            card.add_line(ar.TABLES_EMPTY_ORDER_LABEL, "cardMeta")
            card.add_action(ar.TABLES_CLOSE_EMPTY_BUTTON, lambda: self._on_close_empty_order(order["id"]))
            return card

        card.add_line(ar.TABLES_ITEM_COUNT_LABEL.format(count=len(items)), "cardMetaStrong")
        card.add_line("{0}: {1}".format(ar.TABLES_TOTAL_LABEL, format_egp(order["total_piasters"])), "cardPrice")
        if orders_service.is_from_previous_business_day(self._conn, order):
            card.add_line(ar.POS_PREVIOUS_DAY_BADGE, "cardFlag")

        # Two per row, first button on the right in RTL.
        card.add_action(ar.TABLES_OPEN_ORDER_BUTTON, lambda: self.order_opened.emit(order["id"]))
        card.add_action(ar.POS_PAY_BUTTON, lambda: self._on_quick_pay(order["id"]), variant="primary")
        card.add_action(ar.TABLES_MOVE_TO_TABLE_BUTTON, lambda: self._on_move_to_table(order["id"]))
        card.add_action(ar.POS_CANCEL_ORDER_BUTTON, lambda: self._on_cancel_takeaway(order["id"]), variant="danger")
        return card

    def _on_quick_pay(self, order_id: int) -> None:
        order = orders_repo.get_order(self._conn, order_id)
        dialog = PaymentDialog(self._conn, order, self._user, parent=self)
        if dialog.exec_() == QDialog.Accepted and dialog.paid_order is not None:
            print_invoice(self._conn, dialog.paid_order["id"], is_copy=False, parent=self)
            self.reload()

    def _on_move_to_table(self, order_id: int) -> None:
        dialog = MoveOrderDialog(self._conn, order_id, self._user, parent=self, allowed_kinds=("table",))
        if dialog.exec_() == QDialog.Accepted:
            self.reload()

    def _on_cancel_takeaway(self, order_id: int) -> None:
        if confirm_and_cancel_order(self, self._conn, order_id, self._user):
            self.reload()

    def _on_move_order(self, order_id: int) -> None:
        dialog = MoveOrderDialog(self._conn, order_id, self._user, parent=self)
        if dialog.exec_() == QDialog.Accepted:
            self.reload()
