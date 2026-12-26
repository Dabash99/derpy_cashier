"""The "ابدأ بمبلغ مدفوع" / "تمديد بمبلغ" dialog: mode (remembers the
last used -- settings.ps_prepaid_last_mode), amount in EGP (free entry
plus quick 10/20/30/50/100 buttons), payment method, and a live preview
of the time it buys.
"""
from __future__ import annotations

import sqlite3

from PySide2.QtWidgets import (
    QComboBox,
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
)

from derby.core.db import settings_repo, users_repo
from derby.core.i18n import ar
from derby.core.utils.money import format_egp, parse_egp_input
from derby.features.playstation import ps_service
from derby.features.pos.exceptions import (
    ApprovalLockedOutError,
    DeviceRateNotSetError,
    InvalidPrepaidAmountError,
    InvalidTransitionError,
    SessionRunningError,
    WrongApprovalPinError,
)

_QUICK_AMOUNTS_EGP = (10, 20, 30, 50, 100)


class PsPrepaidDialog(QDialog):
    def __init__(
        self, conn: sqlite3.Connection, device_id: int, requesting_user: sqlite3.Row, is_extend: bool = False, parent=None
    ) -> None:
        super().__init__(parent)
        self._conn = conn
        self._device_id = device_id
        self._requesting_user = requesting_user
        self._is_extend = is_extend
        self._running_timer = ps_service.get_running_prepaid_timer(conn, device_id) if is_extend else None
        self.setWindowTitle(ar.PS_PREPAID_EXTEND_DIALOG_TITLE if is_extend else ar.PS_PREPAID_DIALOG_TITLE)
        self._build_ui()
        self._update_preview()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        form = QFormLayout()
        layout.addLayout(form)

        self._mode_input = QComboBox()
        self._mode_input.addItem(ar.PS_MODE_SINGLE_LABEL, ps_service.MODE_SINGLE)
        self._mode_input.addItem(ar.PS_MODE_MULTI_LABEL, ps_service.MODE_MULTI)
        if self._is_extend and self._running_timer is not None:
            index = self._mode_input.findData(self._running_timer["mode"])
            if index >= 0:
                self._mode_input.setCurrentIndex(index)
            self._mode_input.setEnabled(False)  # an extension always keeps the timer's own mode
        else:
            last_mode = settings_repo.get(self._conn, "ps_prepaid_last_mode", ps_service.MODE_SINGLE)
            index = self._mode_input.findData(last_mode)
            if index >= 0:
                self._mode_input.setCurrentIndex(index)
        self._mode_input.currentIndexChanged.connect(self._update_preview)
        form.addRow(ar.PS_PREPAID_MODE_LABEL, self._mode_input)

        self._amount_input = QLineEdit()
        self._amount_input.textChanged.connect(self._update_preview)
        form.addRow(ar.PS_PREPAID_AMOUNT_LABEL, self._amount_input)

        quick_row = QHBoxLayout()
        for egp in _QUICK_AMOUNTS_EGP:
            button = QPushButton(str(egp))
            button.clicked.connect(lambda _checked=False, value=egp: self._amount_input.setText(str(value)))
            quick_row.addWidget(button)
        layout.addLayout(quick_row)

        self._payment_input = QComboBox()
        self._payment_input.addItem(ar.PS_PREPAID_PAYMENT_CASH_LABEL, ps_service.PAYMENT_CASH)
        self._payment_input.addItem(ar.PS_PREPAID_PAYMENT_INSTAPAY_LABEL, ps_service.PAYMENT_INSTAPAY)
        form.addRow(ar.PS_PREPAID_PAYMENT_METHOD_LABEL, self._payment_input)

        self._preview_label = QLabel("")
        layout.addWidget(self._preview_label)

        self._pin_input = QLineEdit()
        self._pin_input.setEchoMode(QLineEdit.Password)
        if self._requesting_user["role"] != users_repo.ROLE_OWNER:
            # Only actually read if the amount turns out to be below the
            # minimum (see ps_service.start_prepaid_session) -- shown
            # unconditionally anyway, same as the discount dialog, so the
            # cashier is never surprised by a field appearing mid-flow.
            form.addRow(ar.DISCOUNT_OWNER_PIN_LABEL, self._pin_input)

        self._error_label = QLabel("")
        self._error_label.setProperty("role", "error")
        self._error_label.setWordWrap(True)
        layout.addWidget(self._error_label)

        confirm_button = QPushButton(ar.PS_PREPAID_CONFIRM_BUTTON)

        confirm_button.setProperty("variant", "primary")
        confirm_button.clicked.connect(self._on_confirm)
        layout.addWidget(confirm_button)

    def _amount_piasters(self):
        try:
            return parse_egp_input(self._amount_input.text())
        except ValueError:
            return None

    def _update_preview(self) -> None:
        self._error_label.setText("")
        amount_piasters = self._amount_piasters()
        mode = self._mode_input.currentData()
        if amount_piasters is None or amount_piasters <= 0:
            self._preview_label.setText("")
            return
        try:
            minutes, rate = ps_service.prepaid_minutes_preview(self._conn, self._device_id, mode, amount_piasters)
        except DeviceRateNotSetError as error:
            self._preview_label.setText(str(error))
            return
        preview_text = ar.PS_PREPAID_PREVIEW_LABEL.format(minutes=minutes, rate=format_egp(rate))
        if not self._is_extend and self._requesting_user["role"] != users_repo.ROLE_OWNER:
            required = ps_service.min_minutes(self._conn)
            if 0 < minutes < required:
                preview_text += "\n" + ar.PS_PREPAID_ERROR_BELOW_MINIMUM_HINT.format(minutes=required)
        self._preview_label.setText(preview_text)

    def _on_confirm(self) -> None:
        self._error_label.setText("")
        amount_piasters = self._amount_piasters()
        if amount_piasters is None:
            self._error_label.setText(ar.MENU_PRODUCT_ERROR_PRICE_INVALID)
            return
        mode = self._mode_input.currentData()
        payment_method = self._payment_input.currentData()

        try:
            if self._is_extend:
                ps_service.extend_prepaid_session(
                    self._conn, self._device_id, amount_piasters, payment_method, self._requesting_user
                )
            else:
                settings_repo.set_value(self._conn, "ps_prepaid_last_mode", mode)
                ps_service.start_prepaid_session(
                    self._conn, self._device_id, mode, amount_piasters, payment_method, self._requesting_user,
                    approving_pin=self._pin_input.text(),
                )
        except InvalidPrepaidAmountError as error:
            self._error_label.setText(str(error))
            return
        except (DeviceRateNotSetError, SessionRunningError, InvalidTransitionError) as error:
            self._error_label.setText(str(error))
            return
        except WrongApprovalPinError:
            self._error_label.setText(ar.DISCOUNT_ERROR_WRONG_PIN)
            return
        except ApprovalLockedOutError:
            self._error_label.setText(ar.LOGIN_ERROR_LOCKED.format(minutes=0, seconds=0))
            return
        self.accept()
