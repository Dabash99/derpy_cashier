"""Small dialogs for player tabs: ask a player's name (with autocomplete),
pick the player an order belongs to, and the player's invoice (close and
pay one player's tab while the others keep playing)."""
from __future__ import annotations

import sqlite3
from typing import List, Optional

from PySide2.QtCore import Qt
from PySide2.QtWidgets import (
    QComboBox,
    QCompleter,
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
)

from derby.core.db import customers_repo
from derby.core.i18n import ar
from derby.core.theme import tokens
from derby.core.theme.scale import size_dialog
from derby.core.utils.money import format_egp
from derby.features.customers import customer_service
from derby.features.customers.exceptions import CustomerError
from derby.features.playstation import match_guard, ps_match_service
from derby.features.pos.exceptions import ApprovalLockedOutError, CreditNotAllowedError, WrongApprovalPinError
from derby.features.pos.owner_pin_prompt import ask_for_owner_pin

_MODE_LABELS = ps_match_service._MODE_LABELS


class PlayerNameDialog(QDialog):
    """Name of a new (or renamed) player. Blank is allowed -- the service
    turns it into "لاعب N". Autocompletes from previous players and
    existing customers."""

    def __init__(self, conn: sqlite3.Connection, title: str, prompt: str, initial: str = "", parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        size_dialog(self, 0.3, 0.25)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(prompt))
        self._input = QLineEdit(initial)
        self._input.setMinimumHeight(tokens.CONTROL_HEIGHT_INPUT)
        completer = QCompleter(ps_match_service.autocomplete_names(conn), self)
        completer.setCaseSensitivity(Qt.CaseInsensitive)
        completer.setFilterMode(Qt.MatchContains)
        self._input.setCompleter(completer)
        layout.addWidget(self._input)
        row = QHBoxLayout()
        ok = QPushButton(ar.GENERIC_OK)
        ok.setProperty("variant", "primary")
        ok.setMinimumHeight(tokens.CONTROL_HEIGHT_PRIMARY)
        ok.clicked.connect(self.accept)
        row.addWidget(ok)
        cancel = QPushButton(ar.GENERIC_CANCEL)
        cancel.setMinimumHeight(tokens.CONTROL_HEIGHT_PRIMARY)
        cancel.clicked.connect(self.reject)
        row.addWidget(cancel)
        layout.addLayout(row)
        self._input.returnPressed.connect(self.accept)

    def name(self) -> str:
        return self._input.text().strip()


class PlayerPickDialog(QDialog):
    """"الطلب ده لمين؟" -- one big button per open player (default = the
    last chosen one, listed first and highlighted) plus "بدون لاعب"."""

    NO_PLAYER = -1

    def __init__(self, players: List[sqlite3.Row], default_player_id: Optional[int], parent=None) -> None:
        super().__init__(parent)
        self.chosen: Optional[int] = None
        self.setWindowTitle(ar.PS_PLAYER_PICK_TITLE)
        size_dialog(self, 0.3, 0.5)
        layout = QVBoxLayout(self)
        ordered = sorted(players, key=lambda p: 0 if p["id"] == default_player_id else 1)
        for player in ordered:
            button = QPushButton(player["name"])
            button.setMinimumHeight(tokens.CONTROL_HEIGHT_PRIMARY + tokens.SPACE_3)
            if player["id"] == default_player_id:
                button.setProperty("variant", "primary")
            button.clicked.connect(lambda _c=False, pid=player["id"]: self._choose(pid))
            layout.addWidget(button)
        none_button = QPushButton(ar.PS_PLAYER_PICK_NONE)
        none_button.setMinimumHeight(tokens.CONTROL_HEIGHT_PRIMARY)
        none_button.clicked.connect(lambda: self._choose(self.NO_PLAYER))
        layout.addWidget(none_button)
        layout.addStretch(1)

    def _choose(self, player_id: int) -> None:
        self.chosen = player_id
        self.accept()


class PsPlayerInvoiceDialog(QDialog):
    """A player's invoice: matches grouped by price, orders, total; pay by
    cash / InstaPay / آجل. آجل links to the customer with the same name if
    one exists, otherwise the cashier picks or creates one."""

    def __init__(self, conn: sqlite3.Connection, player_id: int, user: sqlite3.Row, parent=None) -> None:
        super().__init__(parent)
        self._conn = conn
        self._player_id = player_id
        self._user = user
        self.closed_ok = False
        self.device_closed = False
        self._tab = ps_match_service.player_tab(conn, player_id)
        self.setWindowTitle(ar.PS_PLAYER_INVOICE_TITLE.format(name=self._tab["player"]["name"]))
        size_dialog(self, 0.4, 0.7)
        self._build_ui()

    def _build_ui(self) -> None:
        tab = self._tab
        layout = QVBoxLayout(self)
        if tab["total_piasters"] == 0:
            layout.addWidget(QLabel(ar.PS_PLAYER_INVOICE_EMPTY))
        for group in tab["match_groups"]:
            layout.addWidget(
                QLabel(
                    "{0}: {1}".format(
                        _MODE_LABELS[group["mode"]],
                        ar.PS_PLAYER_INVOICE_MATCH_LINE.format(
                            count=group["count"], price=format_egp(group["price_piasters"]),
                            total=format_egp(group["total_piasters"]),
                        ),
                    )
                )
            )
        for item in tab["items"]:
            layout.addWidget(QLabel("{0} × {1} = {2}".format(item["name_snapshot"], item["qty"], format_egp(item["line_total_piasters"]))))
        total = QLabel(ar.PS_PLAYER_INVOICE_TOTAL.format(total=format_egp(tab["total_piasters"])))
        total.setProperty("role", "title")
        layout.addWidget(total)

        self._error = QLabel("")
        self._error.setProperty("role", "error")
        self._error.setWordWrap(True)

        if tab["total_piasters"] == 0:
            dismiss = QPushButton(ar.PS_PLAYER_DISMISS_BUTTON)
            dismiss.setMinimumHeight(tokens.CONTROL_HEIGHT_PRIMARY)
            dismiss.clicked.connect(lambda: self._close(ps_match_service.PAY_CASH))
            layout.addWidget(dismiss)
        else:
            row = QHBoxLayout()
            for label, method in (
                (ar.PS_PLAYER_PAY_CASH, ps_match_service.PAY_CASH),
                (ar.PS_PLAYER_PAY_INSTAPAY, ps_match_service.PAY_INSTAPAY),
            ):
                button = QPushButton(label)
                button.setProperty("variant", "primary")
                button.setMinimumHeight(tokens.CONTROL_HEIGHT_PRIMARY + tokens.SPACE_3)
                button.clicked.connect(lambda _c=False, m=method: self._close(m))
                row.addWidget(button)
            self._credit_button = QPushButton(ar.PS_PLAYER_PAY_CREDIT)
            self._credit_button.setMinimumHeight(tokens.CONTROL_HEIGHT_PRIMARY + tokens.SPACE_3)
            self._credit_button.clicked.connect(self._on_credit)
            row.addWidget(self._credit_button)
            layout.addLayout(row)
        layout.addWidget(self._error)
        cancel = QPushButton(ar.GENERIC_CANCEL)
        cancel.setMinimumHeight(tokens.CONTROL_HEIGHT_DEFAULT)
        cancel.clicked.connect(self.reject)
        layout.addWidget(cancel)

    # -- flow -------------------------------------------------------------

    def _on_credit(self) -> None:
        dialog = PlayerCreditCustomerDialog(self._conn, self._tab["player"], self._user, parent=self)
        if dialog.exec_() == QDialog.Accepted and dialog.customer_id is not None:
            self._close(ps_match_service.PAY_CREDIT, customer_id=dialog.customer_id)

    def _close(self, method: str, customer_id: Optional[int] = None) -> None:
        self._error.setText("")
        finish_device = False
        notes: List[str] = []
        if ps_match_service.is_last_open_player(self._conn, self._player_id):
            reasons = match_guard.close_blockers(self._conn, self._tab["player"]["device_id"], excluding_player_id=self._player_id)
            if reasons:
                notes = reasons
            else:
                answer = QMessageBox.question(self, ar.PS_PLAYER_INVOICE_TITLE.format(name=self._tab["player"]["name"]),
                                              ar.PS_PLAYER_CLOSE_DEVICE_CONFIRM)
                if answer != QMessageBox.Yes:
                    return
                finish_device = True
        self._attempt(method, customer_id, finish_device, None, notes)

    def _attempt(self, method, customer_id, finish_device, pin, notes) -> None:
        try:
            result = ps_match_service.close_player_invoice(
                self._conn, self._player_id, method, self._user, customer_id=customer_id,
                approving_pin=pin, finish_device=finish_device,
            )
        except (WrongApprovalPinError, ApprovalLockedOutError) as error:
            if pin is not None:
                self._error.setText(str(error))
                return
            entered = ask_for_owner_pin(self)
            if entered is None:
                return
            self._attempt(method, customer_id, finish_device, entered, notes)
            return
        except CreditNotAllowedError:
            self._error.setText(ar.CUSTOMERS_CASHIER_NOT_ALLOWED)
            return
        except match_guard.DeviceCloseBlockedError as error:
            self._error.setText(str(error))
            return
        except (ps_match_service.MatchError, CustomerError) as error:
            self._error.setText(str(error))
            return
        self.closed_ok = True
        self.device_closed = result["device_closed"]
        if notes:
            QMessageBox.information(self, ar.PS_BLOCK_TITLE, ar.PS_PLAYER_CLOSE_DEVICE_BLOCKED + "\n" + "\n".join(notes))
        self.accept()


class PlayerCreditCustomerDialog(QDialog):
    """Pick the customer for a player's آجل invoice: the customer with the
    player's name if there is one, otherwise choose from the list or
    create one right here."""

    def __init__(self, conn: sqlite3.Connection, player: sqlite3.Row, user: sqlite3.Row, parent=None) -> None:
        super().__init__(parent)
        self._conn = conn
        self._user = user
        self.customer_id: Optional[int] = None
        self.setWindowTitle(ar.CUSTOMERS_CREDIT_SALE_DIALOG_TITLE)
        size_dialog(self, 0.35, 0.4)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(ar.CUSTOMERS_SELECT_CUSTOMER_LABEL))
        self._combo = QComboBox()
        self._combo.setMinimumHeight(tokens.CONTROL_HEIGHT_INPUT)
        layout.addWidget(self._combo)
        new_row = QHBoxLayout()
        self._new_name = QLineEdit(player["name"] if ps_match_service.find_customer_by_name(conn, player["name"]) is None else "")
        self._new_name.setPlaceholderText(ar.CUSTOMERS_NAME_LABEL)
        new_row.addWidget(self._new_name)
        add = QPushButton(ar.CUSTOMERS_NEW_CUSTOMER_BUTTON)
        add.clicked.connect(self._on_add)
        new_row.addWidget(add)
        layout.addLayout(new_row)
        self._error = QLabel("")
        self._error.setProperty("role", "error")
        layout.addWidget(self._error)
        confirm = QPushButton(ar.CUSTOMERS_CREDIT_SALE_DIALOG_TITLE)
        confirm.setProperty("variant", "primary")
        confirm.setMinimumHeight(tokens.CONTROL_HEIGHT_PRIMARY)
        confirm.clicked.connect(self._on_confirm)
        layout.addWidget(confirm)
        self._reload(select_id=player["customer_id"])

    def _reload(self, select_id: Optional[int] = None) -> None:
        self._combo.clear()
        for customer in customers_repo.list_customers(self._conn, active_only=True):
            self._combo.addItem(customer["name"], customer["id"])
        if select_id is not None:
            index = self._combo.findData(select_id)
            if index >= 0:
                self._combo.setCurrentIndex(index)

    def _on_add(self) -> None:
        try:
            customer = customer_service.create_customer(self._conn, self._new_name.text(), None, None, None, self._user)
        except CustomerError:
            self._error.setText(ar.CUSTOMERS_ERROR_NAME_REQUIRED)
            return
        self._reload(select_id=customer["id"])

    def _on_confirm(self) -> None:
        self.customer_id = self._combo.currentData()
        if self.customer_id is not None:
            self.accept()
