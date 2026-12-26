"""Payment dialog: pick cash or InstaPay. The "received -> change" helper
is UI-only arithmetic -- the spec is explicit that it is never stored.
"""
from __future__ import annotations

import sqlite3
from typing import Optional

from PySide2.QtWidgets import QDialog, QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout

from derby.core.components.field import LabeledField
from derby.core.i18n import ar
from derby.core.theme import tokens
from derby.core.utils.money import format_egp
from derby.features.customers.credit_sale_dialog import CreditSaleDialog
from derby.features.menu.price_parsing import parse_product_price
from derby.features.pos import orders_service
from derby.features.pos.exceptions import SessionRunningError


class PaymentDialog(QDialog):
    def __init__(self, conn: sqlite3.Connection, order: sqlite3.Row, requesting_user: sqlite3.Row, parent=None) -> None:
        super().__init__(parent)
        self._conn = conn
        self._order = order
        self._requesting_user = requesting_user
        self.paid_order: Optional[sqlite3.Row] = None

        self.setWindowTitle(ar.PAYMENT_DIALOG_TITLE)
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)

        # Figma P/Payment: "label  value" on one line, value in the action
        # text color at Display size; received amount as a labelled field.
        total_row = QHBoxLayout()
        total_row.setSpacing(tokens.SPACE_2)
        total_caption = QLabel(ar.PAYMENT_TOTAL_LABEL)
        total_caption.setProperty("role", "blockTitle")
        total_row.addWidget(total_caption)
        total_label = QLabel(format_egp(self._order["total_piasters"]))
        total_label.setProperty("role", "dialogTotal")
        total_row.addWidget(total_label)
        total_row.addStretch(1)
        layout.addLayout(total_row)

        self._received_input = QLineEdit()
        self._received_input.textChanged.connect(self._update_change)
        layout.addWidget(LabeledField(ar.PAYMENT_RECEIVED_LABEL, self._received_input, width=0))

        self._change_label = QLabel("")
        self._change_label.setProperty("role", "successText")
        layout.addWidget(self._change_label)

        buttons_row = QHBoxLayout()
        buttons_row.setSpacing(tokens.SPACE_3)
        cash_button = QPushButton(ar.PAYMENT_CASH_BUTTON)
        cash_button.setProperty("variant", "primary")
        cash_button.clicked.connect(lambda: self._on_pay("cash"))
        buttons_row.addWidget(cash_button)

        instapay_button = QPushButton(ar.PAYMENT_INSTAPAY_BUTTON)
        instapay_button.setProperty("variant", "secondary")
        instapay_button.clicked.connect(lambda: self._on_pay("instapay"))
        buttons_row.addWidget(instapay_button)

        credit_button = QPushButton(ar.PAYMENT_METHOD_CREDIT)
        credit_button.clicked.connect(self._on_credit)
        buttons_row.addWidget(credit_button)
        layout.addLayout(buttons_row)

        self._error_label = QLabel("")
        self._error_label.setProperty("role", "error")
        layout.addWidget(self._error_label)

    def _update_change(self) -> None:
        text = self._received_input.text().strip()
        if not text:
            self._change_label.setText("")
            return
        try:
            received_piasters = parse_product_price(text)
        except ValueError:
            self._change_label.setText("")
            return
        change = received_piasters - self._order["total_piasters"]
        self._change_label.setText("{0}: {1}".format(ar.PAYMENT_CHANGE_LABEL, format_egp(max(0, change))))

    def _on_pay(self, method: str) -> None:
        try:
            self.paid_order = orders_service.pay(self._conn, self._order["id"], method, self._requesting_user)
        except SessionRunningError:
            self._error_label.setText(ar.PS_ERROR_SESSION_RUNNING)
            return
        self.accept()

    def _on_credit(self) -> None:
        dialog = CreditSaleDialog(self._conn, self._order, self._requesting_user, parent=self)
        if dialog.exec_() == QDialog.Accepted and dialog.paid_order is not None:
            self.paid_order = dialog.paid_order
            self.accept()
