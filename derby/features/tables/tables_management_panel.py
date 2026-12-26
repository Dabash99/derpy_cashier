"""Owner-only: add/rename/reorder/disable tables. Disabling a table with
an open order is rejected -- that's the one business rule beyond plain
CRUD here.
"""
from __future__ import annotations

import sqlite3

from PySide2.QtCore import Qt, Signal
from PySide2.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from derby.core.components.field import LabeledField
from derby.core.db import orders_repo, tables_repo
from derby.core.i18n import ar
from derby.core.theme import tokens

_TABLE_ID_ROLE = 1000


class TablesManagementPanel(QWidget):
    tables_changed = Signal()

    def __init__(self, conn: sqlite3.Connection, parent: QWidget = None) -> None:
        super().__init__(parent)
        self._conn = conn
        self._build_ui()
        self.reload()

    def _build_ui(self) -> None:
        # Figma U/Tables management: one white 20px-padded card with a bold
        # heading, the table list, labelled fields with their buttons, and
        # the order / activate buttons in one row.
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, tokens.SPACE_4, 0, 0)
        card = QFrame()
        card.setProperty("variant", "panel")
        outer.addWidget(card)
        outer.addStretch(1)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(tokens.SPACE_5, tokens.SPACE_5, tokens.SPACE_5, tokens.SPACE_5)
        layout.setSpacing(tokens.SPACE_3)
        title = QLabel(ar.TABLES_TITLE)
        title.setProperty("role", "blockTitle")
        layout.addWidget(title)

        self._list = QListWidget()
        self._list.setMinimumHeight(tokens.CONTROL_HEIGHT_ROW * 3)
        self._list.currentItemChanged.connect(self._refresh_actions_state)
        layout.addWidget(self._list)

        self._message_label = QLabel("")
        self._message_label.setProperty("role", "error")
        self._message_label.setWordWrap(True)
        layout.addWidget(self._message_label)

        add_row = QHBoxLayout()
        add_row.setSpacing(tokens.SPACE_3)
        self._new_name_input = QLineEdit()
        self._new_name_input.setPlaceholderText(ar.TABLES_NAME_PLACEHOLDER)
        add_row.addWidget(LabeledField(ar.TABLES_NAME_PLACEHOLDER, self._new_name_input, width=0), 1)
        add_button = QPushButton(ar.TABLES_ADD_BUTTON)
        add_button.clicked.connect(self._on_add)
        add_row.addWidget(add_button, 0, Qt.AlignBottom)
        layout.addLayout(add_row)

        rename_row = QHBoxLayout()
        rename_row.setSpacing(tokens.SPACE_3)
        self._rename_input = QLineEdit()
        rename_row.addWidget(LabeledField(ar.TABLES_RENAME_LABEL, self._rename_input, width=0), 1)
        rename_button = QPushButton(ar.TABLES_RENAME_BUTTON)
        rename_button.clicked.connect(self._on_rename)
        rename_row.addWidget(rename_button, 0, Qt.AlignBottom)
        layout.addLayout(rename_row)

        actions_row = QHBoxLayout()
        actions_row.setSpacing(tokens.SPACE_3)
        up_button = QPushButton(ar.MENU_CATEGORY_MOVE_UP_BUTTON)
        up_button.clicked.connect(lambda: self._on_move(-1))
        actions_row.addWidget(up_button, 1)
        down_button = QPushButton(ar.MENU_CATEGORY_MOVE_DOWN_BUTTON)
        down_button.clicked.connect(lambda: self._on_move(1))
        actions_row.addWidget(down_button, 1)

        self._toggle_active_button = QPushButton(ar.TABLES_DEACTIVATE_BUTTON)
        self._toggle_active_button.clicked.connect(self._on_toggle_active)
        actions_row.addWidget(self._toggle_active_button, 1)
        layout.addLayout(actions_row)

        self._actions = [rename_button, up_button, down_button, self._toggle_active_button]
        self._set_actions_enabled(False)

    def _set_actions_enabled(self, enabled: bool) -> None:
        for widget in self._actions:
            widget.setEnabled(enabled)

    def _selected_table_id(self):
        item = self._list.currentItem()
        return item.data(_TABLE_ID_ROLE) if item is not None else None

    def reload(self) -> None:
        self._list.blockSignals(True)
        self._list.clear()
        for table in tables_repo.list_tables(self._conn):
            status = "" if table["is_active"] else " ({0})".format(ar.USERS_INACTIVE_LABEL)
            item = QListWidgetItem(table["name"] + status)
            item.setData(_TABLE_ID_ROLE, table["id"])
            self._list.addItem(item)
        self._list.blockSignals(False)
        self._message_label.setText("")
        self._refresh_actions_state()

    def _refresh_actions_state(self) -> None:
        table_id = self._selected_table_id()
        self._set_actions_enabled(table_id is not None)
        if table_id is not None:
            table = tables_repo.get_table(self._conn, table_id)
            self._rename_input.setText(table["name"])
            self._toggle_active_button.setText(
                ar.TABLES_REACTIVATE_BUTTON if not table["is_active"] else ar.TABLES_DEACTIVATE_BUTTON
            )

    def _on_add(self) -> None:
        name = self._new_name_input.text().strip()
        if not name:
            self._message_label.setText(ar.TABLES_ERROR_NAME_REQUIRED)
            return
        tables_repo.create_table(self._conn, name)
        self._new_name_input.clear()
        self.reload()
        self.tables_changed.emit()

    def _on_rename(self) -> None:
        table_id = self._selected_table_id()
        if table_id is None:
            return
        new_name = self._rename_input.text().strip()
        if not new_name:
            self._message_label.setText(ar.TABLES_ERROR_NAME_REQUIRED)
            return
        tables_repo.rename_table(self._conn, table_id, new_name)
        self.reload()
        self.tables_changed.emit()

    def _on_move(self, direction: int) -> None:
        table_id = self._selected_table_id()
        if table_id is None:
            return
        tables_repo.move_table(self._conn, table_id, direction)
        self.reload()
        self.tables_changed.emit()

    def _on_toggle_active(self) -> None:
        table_id = self._selected_table_id()
        if table_id is None:
            return
        table = tables_repo.get_table(self._conn, table_id)
        if table["is_active"]:
            if orders_repo.get_open_order_for_table(self._conn, table_id) is not None:
                self._message_label.setText(ar.TABLES_ERROR_CANNOT_DISABLE_BUSY)
                return
            tables_repo.set_active(self._conn, table_id, False)
        else:
            tables_repo.set_active(self._conn, table_id, True)
        self.reload()
        self.tables_changed.emit()
