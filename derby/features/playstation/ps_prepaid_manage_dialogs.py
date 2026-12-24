"""Two dialogs for a running prepaid timer: transfer it to another free
device, and cancel its invoice with a (full or partial) refund."""
from __future__ import annotations

import sqlite3

from PySide2.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QRadioButton,
    QVBoxLayout,
)

from derby.core.db import ps_devices_repo
from derby.core.i18n import ar
from derby.core.theme import tokens
from derby.core.theme.scale import size_dialog
from derby.core.utils.money import format_egp, parse_egp_input
from derby.features.playstation import ps_prepaid_service, ps_service
from derby.features.pos.exceptions import (
    ApprovalLockedOutError,
    InvalidTransitionError,
    WrongApprovalPinError,
)
from derby.features.pos.owner_pin_prompt import ask_for_owner_pin


class PsPrepaidTransferDialog(QDialog):
    def __init__(self, conn: sqlite3.Connection, device_id: int, user: sqlite3.Row, parent=None) -> None:
        super().__init__(parent)
        self._conn = conn
        self._device_id = device_id
        self._user = user
        self.setWindowTitle(ar.PS_PREPAID_TRANSFER_TITLE)
        size_dialog(self, 0.35, 0.45)
        layout = QVBoxLayout(self)
        hint = QLabel(ar.PS_PREPAID_TRANSFER_HINT)
        hint.setWordWrap(True)
        layout.addWidget(hint)

        self._buttons = []
        free = [
            d for d in ps_devices_repo.list_devices(conn, active_only=True)
            if d["id"] != device_id and ps_service.device_busy_reason(conn, d["id"]) is None
        ]
        for device in free:
            button = QPushButton(device["name"])
            button.setMinimumHeight(tokens.CONTROL_HEIGHT_PRIMARY)
            button.clicked.connect(lambda _c=False, did=device["id"]: self._on_pick(did))
            layout.addWidget(button)
            self._buttons.append(button)
        if not free:
            layout.addWidget(QLabel(ar.PS_PREPAID_TRANSFER_NO_FREE_DEVICE))
        self._error = QLabel("")
        self._error.setProperty("role", "error")
        self._error.setWordWrap(True)
        layout.addWidget(self._error)
        cancel = QPushButton(ar.GENERIC_CANCEL)
        cancel.clicked.connect(self.reject)
        layout.addWidget(cancel)

    def _on_pick(self, target_id: int) -> None:
        try:
            ps_prepaid_service.transfer_prepaid_timer(self._conn, self._device_id, target_id, self._user)
        except (InvalidTransitionError, ps_prepaid_service.TransferTargetBusyError) as error:
            self._error.setText(str(error))
            return
        self.accept()


class PsPrepaidCancelDialog(QDialog):
    def __init__(self, conn: sqlite3.Connection, device_id: int, user: sqlite3.Row, parent=None) -> None:
        super().__init__(parent)
        self._conn = conn
        self._device_id = device_id
        self._user = user
        self._info = ps_prepaid_service.refund_suggestion(conn, device_id)
        self.setWindowTitle(ar.PS_PREPAID_CANCEL_TITLE)
        size_dialog(self, 0.4, 0.6)
        self._build_ui()

    def _build_ui(self) -> None:
        info = self._info
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(ar.PS_PREPAID_REFUND_PAID_LABEL.format(amount=format_egp(info["paid_piasters"]))))
        layout.addWidget(
            QLabel(
                ar.PS_PREPAID_REFUND_USED_LABEL.format(
                    minutes=info["used_minutes"], price=format_egp(info["used_price_piasters"])
                )
            )
        )
        self._full_radio = QRadioButton(ar.PS_PREPAID_REFUND_FULL_OPTION.format(amount=format_egp(info["full_refund_piasters"])))
        self._partial_radio = QRadioButton(
            ar.PS_PREPAID_REFUND_PARTIAL_OPTION.format(amount=format_egp(info["partial_refund_piasters"]))
        )
        self._full_radio.setChecked(True)
        self._full_radio.toggled.connect(self._on_option_changed)
        layout.addWidget(self._full_radio)
        layout.addWidget(self._partial_radio)

        layout.addWidget(QLabel(ar.PS_PREPAID_REFUND_AMOUNT_LABEL))
        self._amount_input = QLineEdit()
        layout.addWidget(self._amount_input)
        layout.addWidget(QLabel(ar.PS_PREPAID_REFUND_REASON_LABEL))
        self._reason_input = QLineEdit()
        layout.addWidget(self._reason_input)
        self._error = QLabel("")
        self._error.setProperty("role", "error")
        self._error.setWordWrap(True)
        layout.addWidget(self._error)

        row = QHBoxLayout()
        self._confirm_button = QPushButton(ar.PS_PREPAID_REFUND_CONFIRM_BUTTON)
        self._confirm_button.setProperty("danger", "true")
        self._confirm_button.setMinimumHeight(tokens.CONTROL_HEIGHT_PRIMARY)
        self._confirm_button.clicked.connect(self._on_confirm)
        row.addWidget(self._confirm_button)
        cancel = QPushButton(ar.GENERIC_CANCEL)
        cancel.setMinimumHeight(tokens.CONTROL_HEIGHT_PRIMARY)
        cancel.clicked.connect(self.reject)
        row.addWidget(cancel)
        layout.addLayout(row)
        self._on_option_changed()

    def _on_option_changed(self, *_args) -> None:
        key = "full_refund_piasters" if self._full_radio.isChecked() else "partial_refund_piasters"
        self._amount_input.setText("{0:.2f}".format(self._info[key] / 100.0).rstrip("0").rstrip("."))

    def _on_confirm(self) -> None:
        self._error.setText("")
        try:
            amount = parse_egp_input(self._amount_input.text())
        except ValueError:
            amount = 0
        if amount <= 0 or amount > self._info["paid_piasters"]:
            self._error.setText(ar.PS_PREPAID_REFUND_ERROR_AMOUNT)
            return
        answer = QMessageBox.question(
            self, ar.PS_PREPAID_CANCEL_TITLE, ar.PS_PREPAID_REFUND_CONFIRM_TEXT.format(amount=format_egp(amount))
        )
        if answer != QMessageBox.Yes:
            return
        pin = None
        if self._user["role"] != "owner":
            pin = ask_for_owner_pin(self)
            if pin is None:
                return
        try:
            ps_prepaid_service.cancel_prepaid_invoice(
                self._conn, self._device_id, amount, self._reason_input.text(), self._user, approving_pin=pin
            )
        except (WrongApprovalPinError, ApprovalLockedOutError):
            self._error.setText(ar.DISCOUNT_ERROR_WRONG_PIN)
            return
        except (ps_prepaid_service.RefundAmountError, InvalidTransitionError) as error:
            self._error.setText(str(error))
            return
        self.accept()
