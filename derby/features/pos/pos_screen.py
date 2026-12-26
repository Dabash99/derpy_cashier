"""The Cashier screen: choose a table/takeaway to start, then the usual
product-grid + cart layout. Also reachable with a specific order already
chosen (open_order), which is how the Tables screen hands off to it.
"""
from __future__ import annotations

import sqlite3
from typing import Optional

from PySide2.QtCore import QSize, Qt, Signal
from PySide2.QtWidgets import (
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from derby.core.components.field import LabeledField
from derby.core.components.rtl import align_reading_start
from derby.core.db import (
    addons_repo,
    orders_repo,
    products_repo,
    ps_devices_repo,
    ps_match_rounds_repo,
    tables_repo,
)
from derby.core.i18n import ar
from derby.core.theme import icons, tokens
from derby.core.utils.money import format_egp
from derby.core.utils.time_utils import parse_utc_iso, to_cairo
from derby.features.playstation.ps_player_dialogs import PlayerPickDialog
from derby.features.pos import orders_service
from derby.features.pos.addon_dialog import AddonDialog
from derby.features.pos.cancel_order_ui import confirm_and_cancel_order
from derby.features.pos.cart_panel import CartPanel
from derby.features.pos.discount_dialog import DiscountDialog
from derby.features.pos.invoice_dialog import print_invoice
from derby.features.pos.payment_dialog import PaymentDialog
from derby.features.pos.product_grid import ProductGrid
from derby.features.tables import table_card


class PosScreen(QWidget):
    # Emitted when the user backs out of the working page (arrow button,
    # the "رجوع" button, Esc, or automatically after a successful
    # pay/cancel) -- payload is the screen key ("tables"/"playstation"/
    # "daily_stats", i.e. the dashboard) the working page was entered
    # FROM, or "" if it was entered directly from this screen's own
    # chooser (nothing to return to but the chooser, which this screen
    # has already shown itself by the time this fires). MainWindow
    # listens and additionally navigates to that screen -- see
    # main_window._on_pos_back_requested.
    back_requested = Signal(str)

    def __init__(self, conn: sqlite3.Connection, user: sqlite3.Row, parent: QWidget = None) -> None:
        super().__init__(parent)
        self._conn = conn
        self._user = user
        self._last_player_by_order = {}
        self._current_order_id = None
        # Set while the working page shows a table/takeaway that has no
        # order row yet -- see _materialize_pending_order().
        self._pending_table_id = None
        self._pending_is_takeaway = False
        self._pending_label = None
        # Which screen (if any) the working page was navigated in FROM --
        # see open_table()/open_order()/start_takeaway_pending() and
        # go_back(). None means "entered from this screen's own chooser",
        # i.e. there is nowhere to go back to but that chooser.
        self._came_from = None

        self._stack = QStackedWidget()
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(self._stack)

        self._chooser_page = self._build_chooser_page()
        self._stack.addWidget(self._chooser_page)

        self._working_page, self._order_label, self._product_grid, self._cart_panel = self._build_working_page()
        self._stack.addWidget(self._working_page)

        self._refresh_chooser()

    # --- chooser (no order selected yet) ------------------------------------

    def _build_chooser_page(self) -> QWidget:
        # Same components as the Tables screen: title, "طلب جديد" panel for
        # takeaway, then TableCards in 3 equal columns. Clicking a card
        # opens the same working page as before (open_table handles both a
        # free table -> pending page and a busy one -> its open order).
        page = QWidget()
        outer = QVBoxLayout(page)
        outer.setContentsMargins(tokens.SPACE_6, tokens.SPACE_6, tokens.SPACE_6, 0)
        outer.setSpacing(tokens.SPACE_4)
        title = QLabel(ar.POS_TITLE)
        title.setProperty("role", "pageTitle")
        outer.addWidget(title)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        outer.addWidget(scroll, 1)
        body = QWidget()
        body.setProperty("variant", "plain")
        layout = QVBoxLayout(body)
        layout.setContentsMargins(0, 0, 0, tokens.SPACE_6)
        layout.setSpacing(tokens.SPACE_4)
        scroll.setWidget(body)

        panel = QFrame()
        panel.setProperty("variant", "panel")
        panel_layout = QVBoxLayout(panel)
        inset = tokens.SPACE_4 - 1
        panel_layout.setContentsMargins(inset, inset, inset, inset)
        panel_layout.setSpacing(tokens.SPACE_3)
        panel_title = QLabel(ar.TABLES_NEW_ORDER_SECTION_TITLE)
        panel_title.setProperty("role", "sectionTitle")
        align_reading_start(panel_title)
        panel_layout.addWidget(panel_title)
        new_order_row = QHBoxLayout()
        new_order_row.setSpacing(tokens.SPACE_3)
        self._takeaway_label_input = QLineEdit()
        self._takeaway_label_input.setPlaceholderText(ar.TABLES_TAKEAWAY_INPUT_PLACEHOLDER)
        self._takeaway_label_input.returnPressed.connect(self._on_takeaway_clicked)
        new_order_row.addWidget(
            LabeledField(ar.TABLES_TAKEAWAY_LABEL_PLACEHOLDER, self._takeaway_label_input, width=0), 1
        )
        takeaway_button = QPushButton(ar.POS_TAKEAWAY_BUTTON)
        takeaway_button.setProperty("variant", "primary")
        takeaway_button.clicked.connect(self._on_takeaway_clicked)
        new_order_row.addWidget(takeaway_button, 0, Qt.AlignBottom)
        panel_layout.addLayout(new_order_row)
        layout.addWidget(panel)

        self._chooser_grid = QGridLayout()
        self._chooser_grid.setSpacing(tokens.SPACE_4)
        layout.addLayout(self._chooser_grid)
        layout.addStretch(1)
        return page

    def _on_takeaway_clicked(self) -> None:
        label = self._takeaway_label_input.text().strip() or None
        self._takeaway_label_input.clear()
        self.start_takeaway_pending(label)

    def _refresh_chooser(self) -> None:
        while self._chooser_grid.count():
            item = self._chooser_grid.takeAt(0)
            if item.widget():
                item.widget().hide()
                item.widget().deleteLater()

        cards = []
        for table in tables_repo.list_tables(self._conn, active_only=True):
            order = orders_repo.get_open_order_for_table(self._conn, table["id"])
            items = orders_repo.list_order_items(self._conn, order["id"]) if order is not None else []
            if order is not None and items:
                opened = to_cairo(parse_utc_iso(order["opened_at_utc"]))
                card = table_card.build_busy_card(
                    table["name"],
                    ar.TABLES_BUSY_LABEL,
                    format_egp(order["total_piasters"]),
                    table_card.items_summary([(item["name_snapshot"], item["qty"]) for item in items]),
                    ar.TABLES_OPENED_AT_LABEL.format(time=opened.strftime("%H:%M")),
                )
            else:
                card = table_card.build_free_card(table["name"], ar.TABLES_FREE_LABEL)
            card.clicked.connect(lambda tid=table["id"]: self._on_start_table(tid))
            cards.append(card)
        table_card.fill_cards_grid(self._chooser_grid, cards)

    def open_table(self, table_id: int, came_from: Optional[str] = None) -> None:
        """Entry point for both the chooser grid above and the Tables
        screen's card click: an existing order is opened as-is, but a free
        table opens a PENDING working page with no order row at all --
        one is only created once the first item/session makes it real.

        `came_from` is the screen key to return to on "back" -- None
        (the chooser-grid's own default) means "nowhere but this
        screen's own chooser"."""
        order = orders_repo.get_open_order_for_table(self._conn, table_id)
        if order is not None:
            self.open_order(order["id"], came_from=came_from)
            return
        table = tables_repo.get_table(self._conn, table_id)
        self._current_order_id = None
        self._pending_table_id = table_id
        self._pending_is_takeaway = False
        self._pending_label = None
        self._came_from = came_from
        self._order_label.setText(table["name"] if table is not None else "")
        self._cart_panel.set_order(None)
        self._stack.setCurrentWidget(self._working_page)

    def _on_start_table(self, table_id: int) -> None:
        self.open_table(table_id)

    def start_takeaway_pending(self, label: Optional[str] = None, came_from: Optional[str] = None) -> None:
        """Entry point for both the chooser page's own button and the
        Tables/dashboard screens' "+ طلب تيك أواي" -- opens an EMPTY draft
        with no order row yet (lazy creation, same rule as a free table).
        See open_table() for what `came_from` means."""
        self._current_order_id = None
        self._pending_table_id = None
        self._pending_is_takeaway = True
        self._pending_label = (label or "").strip() or None
        self._came_from = came_from
        self._order_label.setText(self._pending_label or ar.TABLES_TAKEAWAY_SECTION)
        self._cart_panel.set_order(None)
        self._stack.setCurrentWidget(self._working_page)

    def _materialize_pending_order(self) -> Optional[int]:
        """Called the moment an order actually needs to exist (first item
        added). Returns None if there is nothing pending AND no current
        order either (shouldn't normally happen from the UI)."""
        if self._current_order_id is not None:
            return self._current_order_id
        if self._pending_is_takeaway:
            order = orders_service.create_takeaway_order(self._conn, self._user["id"], label=self._pending_label)
        elif self._pending_table_id is not None:
            order = orders_service.get_or_create_table_order(self._conn, self._pending_table_id, self._user["id"])
        else:
            return None
        self._current_order_id = order["id"]
        self._pending_table_id = None
        self._pending_is_takeaway = False
        self._pending_label = None
        self._cart_panel.set_order(self._current_order_id)
        return self._current_order_id

    # --- working page (an order is open) --------------------------------------

    def _build_working_page(self):
        page = QWidget()
        # Figma 06 POS: 24px page padding, 16px between header and body.
        outer = QVBoxLayout(page)
        outer.setContentsMargins(tokens.SPACE_6, tokens.SPACE_6, tokens.SPACE_6, tokens.SPACE_6)
        outer.setSpacing(tokens.SPACE_4)

        # Order matters under RTL: Qt mirrors a QHBoxLayout so the widget
        # added first lands at the right/start edge. The back ARROW is
        # added first on purpose -- it belongs at the top-start corner of
        # the header (CLAUDE.md Part E spec), a discoverable affordance
        # in addition to (not instead of) the existing "رجوع" text button,
        # which stays at the end where it always was. "دفع" (primary) is
        # added right after the title so it sits closest to the start
        # side of the right-hand button group, "رجوع" last (least
        # prominent, a plain exit action).
        header = QHBoxLayout()
        header.setSpacing(tokens.SPACE_3)

        # Icon-only, square ("iconSquare" variant -- stylesheet.py pins
        # width to the same control-height token as its height, so it
        # never becomes the tall/narrow box a bare-text QPushButton with
        # no explicit width turns into). The icon itself is a rendered
        # PNG (icons.icon(), never raw SVG at runtime -- CLAUDE.md hard
        # constraint 4), replacing the old literal "→" glyph.
        self._back_arrow_button = QPushButton()
        self._back_arrow_button.setProperty("variant", "iconSquare")
        self._back_arrow_button.setIcon(icons.icon("arrow_back", variant="dark"))
        self._back_arrow_button.setIconSize(QSize(20, 20))
        self._back_arrow_button.setToolTip(ar.POS_BACK_ARROW_TOOLTIP)
        self._back_arrow_button.setAccessibleName(ar.POS_BACK_ARROW_TOOLTIP)
        self._back_arrow_button.clicked.connect(self.go_back)
        header.addWidget(self._back_arrow_button)

        order_label = QLabel("")
        order_label.setProperty("role", "pageTitle")
        header.addWidget(order_label)
        header.addStretch(1)

        self._pay_button = QPushButton(ar.POS_PAY_BUTTON)
        self._pay_button.setProperty("variant", "primary")
        self._pay_button.clicked.connect(self._on_pay_requested)
        header.addWidget(self._pay_button)

        cancel_button = QPushButton(ar.POS_CANCEL_ORDER_BUTTON)
        cancel_button.setProperty("danger", "true")
        cancel_button.clicked.connect(self._on_cancel_requested)
        header.addWidget(cancel_button)

        back_button = QPushButton(ar.POS_BACK_TO_TABLES_BUTTON)
        back_button.clicked.connect(self.go_back)
        header.addWidget(back_button)
        outer.addLayout(header)

        # Products first = right edge in RTL; the fixed-width cart lands on
        # the left, as in the design.
        body = QHBoxLayout()
        body.setSpacing(tokens.SPACE_4)
        product_grid = ProductGrid(self._conn)
        product_grid.product_clicked.connect(self._on_product_clicked)
        body.addWidget(product_grid, 1)

        cart_panel = CartPanel(self._conn, order_id=0, user=self._user)
        cart_panel.discount_requested.connect(self._on_discount_requested)
        cart_panel.pay_requested.connect(self._on_pay_requested)
        cart_panel.pay_allowed_changed.connect(self._pay_button.setEnabled)
        body.addWidget(cart_panel)

        outer.addLayout(body, 1)
        return page, order_label, product_grid, cart_panel

    def open_order(self, order_id: int, came_from: Optional[str] = None) -> None:
        self._current_order_id = order_id
        self._pending_table_id = None
        self._pending_is_takeaway = False
        self._pending_label = None
        self._came_from = came_from
        order = orders_repo.get_order(self._conn, order_id)
        if order["table_id"]:
            table = tables_repo.get_table(self._conn, order["table_id"])
            self._order_label.setText(table["name"] if table is not None else "")
        elif order["device_id"]:
            device = ps_devices_repo.get_device(self._conn, order["device_id"])
            self._order_label.setText(device["name"] if device is not None else "")
        else:
            self._order_label.setText(order["label"] or ar.TABLES_TAKEAWAY_SECTION)
        self._cart_panel.set_order(order_id)
        self._stack.setCurrentWidget(self._working_page)

    def leave_screen(self) -> None:
        """Called by MainWindow whenever navigation moves away from the
        Cashier screen -- cleans up a pending (never materialized)
        selection and sweeps any order that ended up open with no items."""
        self._current_order_id = None
        self._pending_table_id = None
        self._pending_is_takeaway = False
        self._pending_label = None
        self._came_from = None
        orders_service.auto_cancel_empty_open_orders(self._conn, self._user["id"])

    def is_on_working_page(self) -> bool:
        """Used by MainWindow to decide whether Esc should act as "back"
        right now (only meaningful while an order is actually open)."""
        return self._stack.currentWidget() is self._working_page

    def go_back(self) -> None:
        """The single "back" action -- wired to both the arrow button and
        the "رجوع" text button, and to Esc (see MainWindow). Also what
        a successful pay/cancel falls through to below, so "return to
        where we came from" and "leave_screen()'s sweep runs" are
        guaranteed on every exit from the working page, not just an
        explicit button press."""
        self._on_back_to_chooser()

    def _on_back_to_chooser(self) -> None:
        # Captured before leave_screen() clears it.
        came_from = self._came_from
        self.leave_screen()
        self._refresh_chooser()
        self._stack.setCurrentWidget(self._chooser_page)
        # Always land on this screen's own chooser first (a safe default
        # that needs no validation), then let MainWindow additionally
        # navigate to the remembered origin screen if there is one it
        # still recognizes -- see main_window._on_pos_back_requested for
        # the "origin is gone -> stay on the POS chooser" fallback.
        self.back_requested.emit(came_from or "")

    def _on_product_clicked(self, product_id: int) -> None:
        group_ids = addons_repo.get_product_group_ids(self._conn, product_id)
        active_groups = [gid for gid in group_ids if addons_repo.get_group(self._conn, gid)["is_active"]]

        addon_ids = []
        if active_groups:
            product = products_repo.get_product(self._conn, product_id)
            dialog = AddonDialog(self._conn, product_id, product["name_ar"], parent=self)
            if dialog.exec_() != QDialog.Accepted:
                return
            addon_ids = dialog.selected_addon_ids()

        order_id = self._materialize_pending_order()
        player_id = self._pick_player_for_order(order_id)
        if player_id == PlayerPickDialog.NO_PLAYER - 1:
            return  # the cashier dismissed the "which player?" question
        orders_service.add_item(self._conn, order_id, product_id, 1, addon_ids, None, self._user["id"], player_id=player_id)
        self._cart_panel.reload()

    def _pick_player_for_order(self, order_id: int):
        """On a device bill whose matches session has open players, asks
        which player the product belongs to (default: the last one picked
        on this bill). Returns the player id, None for "no player", or
        NO_PLAYER-1 if dismissed. Any other bill, or a device with no
        players, is untouched -- no question asked."""
        order = orders_repo.get_order(self._conn, order_id)
        if order is None or order["device_id"] is None:
            return None
        session = ps_match_rounds_repo.get_active_session(self._conn, order["device_id"])
        if session is None:
            return None
        players = ps_match_rounds_repo.list_players(self._conn, session["id"])
        if not players:
            return None
        default_id = self._last_player_by_order.get(order_id)
        if default_id not in [p["id"] for p in players]:
            default_id = None
        dialog = PlayerPickDialog(players, default_id, parent=self)
        if dialog.exec_() != QDialog.Accepted:
            return PlayerPickDialog.NO_PLAYER - 1
        if dialog.chosen == PlayerPickDialog.NO_PLAYER:
            return None
        self._last_player_by_order[order_id] = dialog.chosen
        return dialog.chosen

    def _on_pay_requested(self) -> None:
        if self._current_order_id is None:
            # Nothing was ever added -- same "empty cart" outcome as a
            # materialized order with a zero subtotal.
            QMessageBox.warning(self, ar.GENERIC_ERROR_TITLE, ar.POS_ERROR_EMPTY_CART_PAY)
            return
        order = orders_repo.get_order(self._conn, self._current_order_id)
        if order["subtotal_piasters"] <= 0:
            QMessageBox.warning(self, ar.GENERIC_ERROR_TITLE, ar.POS_ERROR_EMPTY_CART_PAY)
            return
        dialog = PaymentDialog(self._conn, order, self._user, parent=self)
        if dialog.exec_() == QDialog.Accepted and dialog.paid_order is not None:
            print_invoice(self._conn, dialog.paid_order["id"], is_copy=False, parent=self)
            self._on_back_to_chooser()

    def _on_discount_requested(self) -> None:
        if self._current_order_id is None:
            QMessageBox.information(self, ar.POS_CART_TITLE, ar.POS_EMPTY_CART)
            return
        dialog = DiscountDialog(self._conn, self._current_order_id, self._user, parent=self)
        dialog.exec_()
        self._cart_panel.reload()

    def _on_cancel_requested(self) -> None:
        if self._current_order_id is None:
            # Nothing was ever materialized -- just leave, there is
            # nothing in the database to cancel or approve.
            self._on_back_to_chooser()
            return
        if confirm_and_cancel_order(self, self._conn, self._current_order_id, self._user):
            self._on_back_to_chooser()
