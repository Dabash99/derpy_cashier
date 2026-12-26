"""Left-hand side of the cashier screen: the cart. Rebuilt from the DB on
every reload() (same simple pattern as the rest of the app) since a
cashier's cart realistically has a handful of lines, not hundreds.
"""
from __future__ import annotations

import sqlite3

from PySide2.QtCore import Qt, QTimer, Signal
from PySide2.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from derby.core.components.rtl import align_reading_start
from derby.core.db import orders_repo, ps_match_rounds_repo, ps_sessions_repo, users_repo
from derby.core.i18n import ar
from derby.core.theme import tokens
from derby.core.theme.styled import enable_styled_background
from derby.core.utils.money import format_egp
from derby.features.playstation import ps_service
from derby.features.pos import orders_service
from derby.features.pos.exceptions import (
    ApprovalLockedOutError,
    QuantityOutOfRangeError,
    WrongApprovalPinError,
)
from derby.features.pos.owner_pin_prompt import ask_for_owner_pin

CART_WIDTH = 340  # Figma Cart


class CartPanel(QFrame):
    discount_requested = Signal()
    pay_requested = Signal()  # the cart's own "دفع <total>" button (the header has one too)
    changed = Signal()  # fires after any successful cart mutation
    pay_allowed_changed = Signal(bool)  # the Cashier screen's top bar "دفع" button follows this

    def __init__(self, conn: sqlite3.Connection, order_id: int, user: sqlite3.Row, parent: QWidget = None) -> None:
        super().__init__(parent)
        self.setProperty("variant", "card")
        enable_styled_background(self)
        self.setFixedWidth(CART_WIDTH)
        self._conn = conn
        self._order_id = order_id
        self._user = user
        self._pay_allowed = True
        self._provisional_session_id = None
        self._provisional_timer = QTimer(self)
        self._provisional_timer.setInterval(1000)
        self._provisional_timer.timeout.connect(self._update_provisional_label)
        self._build_ui()
        self.reload()

    def set_order(self, order_id: int) -> None:
        self._order_id = order_id
        self.reload()

    def _build_ui(self) -> None:
        # Figma Cart: 340px white card, 16px padding, 12px between blocks.
        layout = QVBoxLayout(self)
        layout.setContentsMargins(tokens.SPACE_4, tokens.SPACE_4, tokens.SPACE_4, tokens.SPACE_4)
        layout.setSpacing(tokens.SPACE_3)

        title = QLabel(ar.POS_CART_TITLE)
        title.setProperty("role", "sectionTitle")
        align_reading_start(title)
        layout.addWidget(title)

        self._provisional_label = QLabel("")
        self._provisional_label.setProperty("role", "subtitle")
        self._provisional_label.setWordWrap(True)
        self._provisional_label.setVisible(False)
        layout.addWidget(self._provisional_label)

        scroll_area = QScrollArea()
        scroll_area.setWidgetResizable(True)
        scroll_area.setFrameShape(QFrame.NoFrame)
        scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._lines_host = QWidget()
        self._lines_layout = QVBoxLayout(self._lines_host)
        self._lines_layout.setContentsMargins(0, 0, 0, 0)
        self._lines_layout.setSpacing(tokens.SPACE_3)
        scroll_area.setWidget(self._lines_host)
        layout.addWidget(scroll_area, 1)

        self._subtotal_label = QLabel("")
        self._subtotal_label.setProperty("role", "subtitle")
        align_reading_start(self._subtotal_label)
        layout.addWidget(self._subtotal_label)
        self._discount_label = QLabel("")
        self._discount_label.setProperty("role", "subtitle")
        align_reading_start(self._discount_label)
        layout.addWidget(self._discount_label)
        self._total_label = QLabel("")
        self._total_label.setProperty("role", "cartTotal")
        align_reading_start(self._total_label)
        layout.addWidget(self._total_label)

        self._pay_hint_label = QLabel("")
        self._pay_hint_label.setProperty("role", "error")
        self._pay_hint_label.setWordWrap(True)
        self._pay_hint_label.setVisible(False)
        layout.addWidget(self._pay_hint_label)

        # The header's pay/cancel buttons stay the main controls; this card
        # keeps the discount action (specific to the cart contents) and, as
        # in the design, a full-width pay button showing the amount.
        discount_button = QPushButton(ar.POS_DISCOUNT_BUTTON)
        discount_button.clicked.connect(self.discount_requested.emit)
        layout.addWidget(discount_button)

        self._pay_button = QPushButton(ar.POS_PAY_BUTTON)
        self._pay_button.setProperty("variant", "primary")
        self._pay_button.clicked.connect(self.pay_requested.emit)
        layout.addWidget(self._pay_button)

    def reload(self) -> None:
        while self._lines_layout.count():
            item = self._lines_layout.takeAt(0)
            if item.widget():
                item.widget().hide()
                item.widget().deleteLater()

        order = orders_repo.get_order(self._conn, self._order_id)
        if order is None:
            # No order chosen yet (e.g. the chooser page hasn't handed off
            # to a table/takeaway order) -- show an empty cart, not a crash.
            self._lines_layout.addWidget(QLabel(ar.POS_EMPTY_CART))
            self._lines_layout.addStretch(1)
            self._subtotal_label.setText("")
            self._discount_label.setText("")
            self._total_label.setText("")
            self._pay_button.setText(ar.POS_PAY_BUTTON)
            self._set_running_session(None)
            return

        running_session = None
        if order["device_id"]:
            running_session = ps_sessions_repo.get_running_session(self._conn, order["device_id"])
        self._set_running_session(running_session)

        items = orders_repo.list_order_items(self._conn, self._order_id)
        if not items:
            self._lines_layout.addWidget(QLabel(ar.POS_EMPTY_CART))
        for item in items:
            self._lines_layout.addWidget(self._build_line_widget(item))
        self._lines_layout.addStretch(1)

        self._subtotal_label.setText("{0}: {1}".format(ar.POS_SUBTOTAL_LABEL, format_egp(order["subtotal_piasters"])))
        self._discount_label.setText("{0}: {1}".format(ar.POS_DISCOUNT_LABEL, format_egp(order["discount_piasters"])))
        self._total_label.setText("{0}: {1}".format(ar.POS_TOTAL_LABEL, format_egp(order["total_piasters"])))
        self._pay_button.setText(ar.POS_PAY_AMOUNT_BUTTON.format(total=format_egp(order["total_piasters"])))

    def pay_allowed(self) -> bool:
        """Whether the Cashier screen's top-bar "دفع" button should be
        enabled -- false while a PlayStation session is still running on
        this order (its total isn't final yet)."""
        return self._pay_allowed

    def _set_running_session(self, running_session) -> None:
        self._provisional_session_id = running_session["id"] if running_session is not None else None
        self._pay_allowed = running_session is None
        self._pay_button.setEnabled(self._pay_allowed)
        self.pay_allowed_changed.emit(self._pay_allowed)
        if running_session is not None:
            self._pay_hint_label.setText(ar.POS_PS_SESSION_RUNNING_HINT)
            self._pay_hint_label.setVisible(True)
            self._provisional_label.setVisible(True)
            self._update_provisional_label()
            self._provisional_timer.start()
        else:
            self._pay_hint_label.setVisible(False)
            self._provisional_label.setVisible(False)
            self._provisional_timer.stop()

    def _update_provisional_label(self) -> None:
        if self._provisional_session_id is None:
            return
        session = ps_sessions_repo.get_session(self._conn, self._provisional_session_id)
        if session is None or session["stopped_at_utc"] is not None:
            self._set_running_session(None)
            return
        state = ps_service.current_state(self._conn, session["device_id"])
        mode_label = ar.PS_MODE_SINGLE_LABEL if session["mode"] == ps_service.MODE_SINGLE else ar.PS_MODE_MULTI_LABEL
        self._provisional_label.setText(
            ar.POS_PS_PROVISIONAL_LINE.format(
                device=session["device_name_snapshot"], mode=mode_label, price=format_egp(state["provisional_price_piasters"])
            )
        )

    def _build_line_widget(self, item: sqlite3.Row) -> QWidget:
        # Figma cart line: "name × qty" on the reading-start side, the line
        # price at the far end; the +/-/note/remove controls (existing
        # behaviour, not drawn in the design) sit in a compact row below.
        box = QWidget()
        box.setProperty("variant", "plain")
        outer = QVBoxLayout(box)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(tokens.SPACE_1)

        top_row = QHBoxLayout()
        top_row.setSpacing(tokens.SPACE_2)
        is_plain_product = item["kind"] not in ("ps_time", "ps_match")
        label_text = item["name_snapshot"]
        if is_plain_product:
            label_text = "{0} × {1}".format(label_text, item["qty"])
        if item["player_id"] is not None:
            player = ps_match_rounds_repo.get_player(self._conn, item["player_id"])
            if player is not None:
                label_text += "  [{0}]".format(player["name"])
        name_label = QLabel(label_text)
        name_label.setProperty("role", "cartLine")
        name_label.setWordWrap(True)
        align_reading_start(name_label)
        top_row.addWidget(name_label, 1)
        price_label = QLabel(format_egp(item["line_total_piasters"]))
        price_label.setProperty("role", "cartLine")
        top_row.addWidget(price_label)
        outer.addLayout(top_row)

        row = QHBoxLayout()
        row.setSpacing(tokens.SPACE_1)
        is_ps_time_line = item["kind"] == "ps_time"
        is_ps_match_line = item["kind"] == "ps_match"
        if not is_ps_time_line and not is_ps_match_line:
            minus_button = QPushButton("−")
            minus_button.setProperty("compact", "true")
            minus_button.clicked.connect(lambda: self._on_change_qty(item["id"], item["qty"] - 1))
            row.addWidget(minus_button)

            qty_label = QLabel(str(item["qty"]))
            qty_label.setProperty("role", "cartLine")
            row.addWidget(qty_label)

            plus_button = QPushButton("+")
            plus_button.setProperty("compact", "true")
            plus_button.clicked.connect(lambda: self._on_change_qty(item["id"], item["qty"] + 1))
            row.addWidget(plus_button)

            note_button = QPushButton(ar.POS_NOTE_BUTTON)
            note_button.setProperty("compact", "true")
            note_button.clicked.connect(lambda: self._on_edit_note(item["id"], item["note"] or ""))
            row.addWidget(note_button)
        elif is_ps_match_line:
            # Matches support partial removal (qty > 1 when several
            # presses at the same price merged into one line), but every
            # decrement needs owner approval -- unlike a product's plain
            # minus button, so this one does NOT call change_qty directly.
            minus_button = QPushButton("−")
            minus_button.setProperty("compact", "true")
            minus_button.clicked.connect(lambda: self._on_remove_match(item["id"], 1))
            row.addWidget(minus_button)

            qty_label = QLabel(str(item["qty"]))
            qty_label.setProperty("role", "cartLine")
            row.addWidget(qty_label)

        remove_button = QPushButton(ar.POS_REMOVE_ITEM_BUTTON)
        remove_button.setProperty("compact", "true")
        if is_ps_time_line:
            remove_button.clicked.connect(lambda: self._on_remove_ps_item(item["id"]))
        elif is_ps_match_line:
            remove_button.clicked.connect(lambda: self._on_remove_match(item["id"], item["qty"]))
        else:
            remove_button.clicked.connect(lambda: self._on_remove_item(item["id"]))
        row.addWidget(remove_button)

        row.addStretch(1)
        outer.addLayout(row)

        for addon in orders_repo.list_item_addons(self._conn, item["id"]):
            addon_label = QLabel("+ {0}".format(addon["name_snapshot"]))
            addon_label.setProperty("role", "cardMeta")
            align_reading_start(addon_label)
            outer.addWidget(addon_label)
        if item["note"]:
            note_label = QLabel(item["note"])
            note_label.setProperty("role", "cardMeta")
            align_reading_start(note_label)
            outer.addWidget(note_label)

        return box

    def _on_change_qty(self, item_id: int, new_qty: int) -> None:
        if new_qty < 1:
            self._on_remove_item(item_id)
            return
        try:
            orders_service.change_qty(self._conn, self._order_id, item_id, new_qty)
        except QuantityOutOfRangeError:
            return
        self.reload()
        self.changed.emit()

    def _on_remove_item(self, item_id: int) -> None:
        orders_service.remove_item(self._conn, self._order_id, item_id)
        self.reload()
        self.changed.emit()

    def _on_remove_ps_item(self, item_id: int) -> None:
        confirmed = QMessageBox.question(
            self, ar.POS_REMOVE_PS_LINE_CONFIRM_TITLE, ar.POS_REMOVE_PS_LINE_CONFIRM_MESSAGE
        )
        if confirmed != QMessageBox.Yes:
            return
        approving_pin = None
        if self._user["role"] != users_repo.ROLE_OWNER:
            approving_pin = ask_for_owner_pin(self)
            if approving_pin is None:
                return
        try:
            orders_service.remove_ps_item(self._conn, self._order_id, item_id, self._user, approving_pin=approving_pin)
        except WrongApprovalPinError:
            QMessageBox.warning(self, ar.GENERIC_ERROR_TITLE, ar.DISCOUNT_ERROR_WRONG_PIN)
            return
        except ApprovalLockedOutError:
            QMessageBox.warning(self, ar.GENERIC_ERROR_TITLE, ar.LOGIN_ERROR_LOCKED.format(minutes=0, seconds=0))
            return
        self.reload()
        self.changed.emit()

    def _on_remove_match(self, item_id: int, qty_to_remove: int) -> None:
        item = orders_repo.get_order_item(self._conn, item_id)
        removing_whole_line = item is None or qty_to_remove >= item["qty"]
        message = ar.POS_REMOVE_MATCH_LINE_CONFIRM_MESSAGE if removing_whole_line else ar.POS_REMOVE_MATCH_ONE_CONFIRM_MESSAGE
        confirmed = QMessageBox.question(self, ar.POS_REMOVE_MATCH_CONFIRM_TITLE, message)
        if confirmed != QMessageBox.Yes:
            return
        approving_pin = None
        if self._user["role"] != users_repo.ROLE_OWNER:
            approving_pin = ask_for_owner_pin(self)
            if approving_pin is None:
                return
        try:
            ps_service.remove_match(
                self._conn, self._order_id, item_id, self._user, approving_pin=approving_pin, qty_to_remove=qty_to_remove
            )
        except WrongApprovalPinError:
            QMessageBox.warning(self, ar.GENERIC_ERROR_TITLE, ar.DISCOUNT_ERROR_WRONG_PIN)
            return
        except ApprovalLockedOutError:
            QMessageBox.warning(self, ar.GENERIC_ERROR_TITLE, ar.LOGIN_ERROR_LOCKED.format(minutes=0, seconds=0))
            return
        self.reload()
        self.changed.emit()

    def _on_edit_note(self, item_id: int, current_note: str) -> None:
        text, confirmed = QInputDialog.getText(
            self, ar.POS_NOTE_DIALOG_TITLE, ar.POS_NOTE_DIALOG_TITLE, QLineEdit.Normal, current_note
        )
        if not confirmed:
            return
        orders_service.set_item_note(self._conn, self._order_id, item_id, text)
        self.reload()
        self.changed.emit()
