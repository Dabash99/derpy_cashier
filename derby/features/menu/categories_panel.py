"""The categories list (right side of the menu screen, per RTL layout):
add, rename, reorder, activate/deactivate, delete/archive, and (when the
"عرض الأقسام المحذوفة" checkbox is on) restore/permanent-delete.
"""
from __future__ import annotations

import sqlite3
from typing import Optional

from PySide2.QtCore import QRectF, QSize, Qt, Signal
from PySide2.QtGui import QColor, QFont, QFontMetrics, QPainter
from PySide2.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QRadioButton,
    QStyle,
    QStyledItemDelegate,
    QVBoxLayout,
    QWidget,
)

from derby.core.db import categories_repo, products_repo
from derby.core.i18n import ar
from derby.core.theme import tokens
from derby.core.theme.styled import enable_styled_background
from derby.features.menu import menu_service

_CATEGORY_ID_ROLE = 1000


class _CategoryDeleteChoiceDialog(QDialog):
    """Shown when the category being deleted still has non-archived
    products: the owner must explicitly choose to move them elsewhere or
    delete the category together with them -- never a silent choice."""

    def __init__(self, category_name: str, product_count: int, other_categories, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle(ar.MENU_CATEGORY_HAS_PRODUCTS_TITLE)
        self._other_categories = other_categories

        layout = QVBoxLayout(self)
        message = QLabel(ar.MENU_CATEGORY_HAS_PRODUCTS_MESSAGE.format(name=category_name, count=product_count))
        message.setWordWrap(True)
        layout.addWidget(message)

        self._move_radio = QRadioButton(ar.MENU_CATEGORY_OPTION_MOVE)
        self._move_radio.setChecked(bool(other_categories))
        self._move_radio.setEnabled(bool(other_categories))
        layout.addWidget(self._move_radio)

        move_row = QHBoxLayout()
        move_row.addWidget(QLabel(ar.MENU_CATEGORY_MOVE_TARGET_LABEL))
        self._target_combo = QComboBox()
        for category in other_categories:
            self._target_combo.addItem(category["name"], category["id"])
        self._target_combo.setEnabled(bool(other_categories))
        move_row.addWidget(self._target_combo)
        layout.addLayout(move_row)

        if not other_categories:
            no_other = QLabel(ar.MENU_CATEGORY_NO_OTHER_CATEGORY_MESSAGE)
            no_other.setWordWrap(True)
            no_other.setProperty("role", "error")
            layout.addWidget(no_other)

        self._delete_with_products_radio = QRadioButton(ar.MENU_CATEGORY_OPTION_DELETE_WITH_PRODUCTS)
        self._delete_with_products_radio.setChecked(not other_categories)
        layout.addWidget(self._delete_with_products_radio)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setText(ar.MENU_DELETE_BUTTON)
        buttons.button(QDialogButtonBox.Cancel).setText(ar.GENERIC_CANCEL)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def strategy(self) -> str:
        if self._move_radio.isChecked():
            return menu_service.STRATEGY_MOVE
        return menu_service.STRATEGY_DELETE_WITH_PRODUCTS

    def target_category_id(self) -> Optional[int]:
        return self._target_combo.currentData()


class _ChipDelegate(QStyledItemDelegate):
    """Draws each category as a Figma Chip (same colors, radius, font and
    height as the QPushButton chips): selected = amber fill with dark text,
    otherwise white with a light border. A real QSS chip is not possible
    for list items (Qt ignores border-radius on ::item)."""

    def paint(self, painter, option, index) -> None:
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing)
        # 4px each side = the gap between chips (list spacing would also shrink the height)
        rect = QRectF(option.rect).adjusted(tokens.SPACE_1 + 0.5, 0.5, -tokens.SPACE_1 - 0.5, -0.5)
        selected = bool(option.state & QStyle.State_Selected)
        fill = QColor(tokens.PRIMARY_FILL if selected else tokens.SURFACE)
        border = QColor(tokens.PRIMARY_FILL if selected else tokens.BORDER_PRIMARY)
        painter.setBrush(fill)
        painter.setPen(border)
        painter.drawRoundedRect(rect, tokens.RADIUS_CHIP, tokens.RADIUS_CHIP)
        painter.setPen(QColor(tokens.TEXT_PRIMARY))
        font = QFont(option.font)
        font.setPixelSize(tokens.FONT_SIZE_BODY)
        font.setWeight(QFont.DemiBold)
        painter.setFont(font)
        painter.drawText(option.rect, Qt.AlignCenter, index.data(Qt.DisplayRole) or "")
        painter.restore()

    def sizeHint(self, option, index) -> QSize:
        font = QFont(option.font)
        font.setPixelSize(tokens.FONT_SIZE_BODY)
        font.setWeight(QFont.DemiBold)
        text_width = QFontMetrics(font).horizontalAdvance(index.data(Qt.DisplayRole) or "")
        return QSize(text_width + 2 * tokens.SPACE_4 + 2 * tokens.SPACE_1, tokens.CHIP_HEIGHT)


class CategoriesPanel(QWidget):
    selection_changed = Signal(object)  # category_id or None
    categories_changed = Signal()

    def __init__(self, conn: sqlite3.Connection, user: sqlite3.Row, parent: QWidget = None) -> None:
        super().__init__(parent)
        self._conn = conn
        self._user = user
        self._show_archived = False
        self._build_ui()
        self.reload()

    def _build_ui(self) -> None:
        # A horizontal strip above the products table: title, the categories as
        # one scrollable row of chips, and a "manage" toggle that reveals the
        # add / rename / move / activate / delete controls (unchanged, just
        # collapsed so the strip stays ~64px tall).
        self.setProperty("variant", "card")
        enable_styled_background(self)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(tokens.SPACE_3, tokens.SPACE_2, tokens.SPACE_3, tokens.SPACE_2)
        outer.setSpacing(tokens.SPACE_2)

        strip = QHBoxLayout()
        strip.setSpacing(tokens.SPACE_3)
        title = QLabel(ar.MENU_CATEGORIES_TITLE)
        title.setProperty("role", "blockTitle")
        strip.addWidget(title)

        self._list = QListWidget()
        self._list.setProperty("chips", "true")
        self._list.setItemDelegate(_ChipDelegate(self._list))
        self._list.setFlow(QListWidget.LeftToRight)
        self._list.setWrapping(False)
        self._list.setSpacing(0)
        self._list.setFixedHeight(tokens.CHIP_STRIP_HEIGHT)
        self._list.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._list.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self._list.setHorizontalScrollMode(QListWidget.ScrollPerPixel)
        self._list.currentItemChanged.connect(self._on_selection_changed)
        strip.addWidget(self._list, 1)

        self._manage_button = QPushButton(ar.MENU_CATEGORIES_MANAGE_BUTTON)
        self._manage_button.setProperty("variant", "chip")
        self._manage_button.setCheckable(True)
        self._manage_button.toggled.connect(lambda checked: self._controls_frame.setVisible(checked))
        strip.addWidget(self._manage_button)
        outer.addLayout(strip)

        self._controls_frame = QWidget()
        self._controls_frame.setProperty("variant", "plain")
        self._controls_frame.setVisible(False)
        controls_layout = QVBoxLayout(self._controls_frame)
        controls_layout.setContentsMargins(0, 0, 0, 0)
        controls_layout.setSpacing(tokens.SPACE_2)
        outer.addWidget(self._controls_frame)

        self._message_label = QLabel("")
        self._message_label.setProperty("role", "error")
        self._message_label.setWordWrap(True)
        controls_layout.addWidget(self._message_label)

        self._show_archived_checkbox = QCheckBox(ar.MENU_SHOW_ARCHIVED_CHECKBOX)
        self._show_archived_checkbox.toggled.connect(self._on_show_archived_toggled)
        controls_layout.addWidget(self._show_archived_checkbox)

        add_row = QHBoxLayout()
        self._new_name_input = QLineEdit()
        self._new_name_input.setPlaceholderText(ar.MENU_CATEGORY_NAME_PLACEHOLDER)
        add_row.addWidget(self._new_name_input)
        add_button = QPushButton(ar.MENU_CATEGORY_ADD_BUTTON)
        add_button.clicked.connect(self._on_add)
        add_row.addWidget(add_button)
        controls_layout.addLayout(add_row)

        actions_row = QHBoxLayout()
        self._rename_input = QLineEdit()
        actions_row.addWidget(self._rename_input)
        rename_button = QPushButton(ar.MENU_CATEGORY_RENAME_BUTTON)
        rename_button.clicked.connect(self._on_rename)
        actions_row.addWidget(rename_button)
        controls_layout.addLayout(actions_row)

        move_row = QHBoxLayout()
        up_button = QPushButton(ar.MENU_CATEGORY_MOVE_UP_BUTTON)
        up_button.clicked.connect(lambda: self._on_move(-1))
        move_row.addWidget(up_button)
        down_button = QPushButton(ar.MENU_CATEGORY_MOVE_DOWN_BUTTON)
        down_button.clicked.connect(lambda: self._on_move(1))
        move_row.addWidget(down_button)
        self._toggle_active_button = QPushButton(ar.MENU_CATEGORY_DEACTIVATE_BUTTON)
        self._toggle_active_button.clicked.connect(self._on_toggle_active)
        move_row.addWidget(self._toggle_active_button)
        controls_layout.addLayout(move_row)

        delete_row = QHBoxLayout()
        self._delete_button = QPushButton(ar.MENU_DELETE_BUTTON)
        self._delete_button.setProperty("danger", "true")
        self._delete_button.clicked.connect(self._on_delete)
        delete_row.addWidget(self._delete_button)
        self._restore_button = QPushButton(ar.MENU_RESTORE_BUTTON)
        self._restore_button.clicked.connect(self._on_restore)
        delete_row.addWidget(self._restore_button)
        self._permanent_delete_button = QPushButton(ar.MENU_PERMANENT_DELETE_BUTTON)
        self._permanent_delete_button.setProperty("danger", "true")
        self._permanent_delete_button.clicked.connect(self._on_permanent_delete)
        delete_row.addWidget(self._permanent_delete_button)
        controls_layout.addLayout(delete_row)

        self._editing_actions = [rename_button, up_button, down_button, self._toggle_active_button, self._delete_button]
        self._archived_actions = [self._restore_button, self._permanent_delete_button]
        self._actions_widgets = self._editing_actions + self._archived_actions
        self._apply_archived_mode()
        self._set_actions_enabled(False)

    def _set_actions_enabled(self, enabled: bool) -> None:
        for widget in self._actions_widgets:
            widget.setEnabled(enabled)

    def _apply_archived_mode(self) -> None:
        for widget in self._editing_actions:
            widget.setVisible(not self._show_archived)
        for widget in self._archived_actions:
            widget.setVisible(self._show_archived)

    def selected_category_id(self):
        item = self._list.currentItem()
        return item.data(_CATEGORY_ID_ROLE) if item is not None else None

    def _on_show_archived_toggled(self, checked: bool) -> None:
        self._show_archived = checked
        self._apply_archived_mode()
        self.reload()

    def reload(self) -> None:
        previously_selected = self.selected_category_id()
        self._list.blockSignals(True)
        self._list.clear()

        if self._show_archived:
            for category in categories_repo.list_archived_categories(self._conn):
                item = QListWidgetItem(category["name"])
                item.setData(_CATEGORY_ID_ROLE, category["id"])
                self._list.addItem(item)
                if category["id"] == previously_selected:
                    self._list.setCurrentItem(item)
        else:
            all_item = QListWidgetItem(ar.MENU_ALL_CATEGORIES)
            all_item.setData(_CATEGORY_ID_ROLE, None)
            self._list.addItem(all_item)
            if previously_selected is None:
                self._list.setCurrentItem(all_item)

            for category in categories_repo.list_categories(self._conn):
                status = "" if category["is_active"] else " ({0})".format(ar.USERS_INACTIVE_LABEL)
                item = QListWidgetItem(category["name"] + status)
                item.setData(_CATEGORY_ID_ROLE, category["id"])
                self._list.addItem(item)
                if category["id"] == previously_selected:
                    self._list.setCurrentItem(item)
        self._list.blockSignals(False)
        self._message_label.setText("")
        self._refresh_actions_state()

    def _refresh_actions_state(self) -> None:
        category_id = self.selected_category_id()
        self._set_actions_enabled(category_id is not None)
        if category_id is None:
            return
        category = categories_repo.get_category(self._conn, category_id)
        if self._show_archived:
            remaining = products_repo.list_products(self._conn, category_id=category_id, include_archived=True)
            self._permanent_delete_button.setEnabled(not remaining)
        else:
            self._rename_input.setText(category["name"])
            self._toggle_active_button.setText(
                ar.MENU_CATEGORY_REACTIVATE_BUTTON if not category["is_active"] else ar.MENU_CATEGORY_DEACTIVATE_BUTTON
            )

    def _on_selection_changed(self, _current, _previous) -> None:
        self._refresh_actions_state()
        if not self._show_archived:
            self.selection_changed.emit(self.selected_category_id())

    def _on_add(self) -> None:
        name = self._new_name_input.text().strip()
        if not name:
            self._message_label.setText(ar.MENU_CATEGORY_ERROR_NAME_REQUIRED)
            return
        if categories_repo.is_name_duplicate(self._conn, name):
            self._message_label.setText(ar.MENU_CATEGORY_ERROR_NAME_TAKEN)
            return
        categories_repo.create_category(self._conn, name)
        self._new_name_input.clear()
        self.reload()
        self.categories_changed.emit()

    def _on_rename(self) -> None:
        category_id = self.selected_category_id()
        if category_id is None:
            return
        new_name = self._rename_input.text().strip()
        if not new_name:
            self._message_label.setText(ar.MENU_CATEGORY_ERROR_NAME_REQUIRED)
            return
        if categories_repo.is_name_duplicate(self._conn, new_name, exclude_id=category_id):
            self._message_label.setText(ar.MENU_CATEGORY_ERROR_NAME_TAKEN)
            return
        categories_repo.rename_category(self._conn, category_id, new_name)
        self.reload()
        self.categories_changed.emit()

    def _on_move(self, direction: int) -> None:
        category_id = self.selected_category_id()
        if category_id is None:
            return
        categories_repo.move_category(self._conn, category_id, direction)
        self.reload()
        self.categories_changed.emit()

    def _on_toggle_active(self) -> None:
        category_id = self.selected_category_id()
        if category_id is None:
            return
        category = categories_repo.get_category(self._conn, category_id)
        categories_repo.set_active(self._conn, category_id, not category["is_active"])
        self.reload()
        self.categories_changed.emit()

    def _on_delete(self) -> None:
        category_id = self.selected_category_id()
        if category_id is None:
            return
        category = categories_repo.get_category(self._conn, category_id)
        non_archived = menu_service.category_non_archived_products(self._conn, category_id)

        strategy = None
        target_category_id = None
        if non_archived:
            other_categories = [
                row for row in categories_repo.list_categories(self._conn) if row["id"] != category_id
            ]
            dialog = _CategoryDeleteChoiceDialog(category["name"], len(non_archived), other_categories, parent=self)
            if dialog.exec_() != QDialog.Accepted:
                return
            strategy = dialog.strategy()
            target_category_id = dialog.target_category_id()
            if strategy == menu_service.STRATEGY_MOVE and target_category_id is None:
                QMessageBox.warning(self, ar.GENERIC_ERROR_TITLE, ar.MENU_CATEGORY_NO_OTHER_CATEGORY_MESSAGE)
                return
        else:
            has_history = bool(products_repo.list_products(self._conn, category_id=category_id, include_archived=True))
            message = (
                ar.MENU_DELETE_ARCHIVE_MESSAGE if has_history else ar.MENU_DELETE_PERMANENT_MESSAGE
            ).format(name=category["name"])
            if QMessageBox.question(self, ar.MENU_DELETE_CONFIRM_TITLE, message) != QMessageBox.Yes:
                return

        try:
            result = menu_service.delete_category(
                self._conn, category_id, self._user, strategy=strategy, target_category_id=target_category_id
            )
        except menu_service.NameConflictError as error:
            QMessageBox.warning(self, ar.GENERIC_ERROR_TITLE, ar.MENU_CATEGORY_MOVE_NAME_CONFLICT_MESSAGE.format(name=error.name))
            return

        done_message = (
            ar.MENU_DELETE_DONE_ARCHIVED_MESSAGE if result == menu_service.ARCHIVED else ar.MENU_DELETE_DONE_PERMANENT_MESSAGE
        )
        QMessageBox.information(self, ar.GENERIC_SUCCESS_TITLE, done_message)
        self.reload()
        self.categories_changed.emit()

    def _on_restore(self) -> None:
        category_id = self.selected_category_id()
        if category_id is None:
            return
        try:
            menu_service.restore_category(self._conn, category_id, self._user)
        except menu_service.NameConflictError as error:
            new_name, ok = QInputDialog.getText(
                self, ar.MENU_RESTORE_CONFIRM_TITLE, ar.MENU_RESTORE_NAME_CONFLICT_MESSAGE.format(name=error.name)
            )
            if not ok or not new_name.strip():
                return
            try:
                menu_service.restore_category(self._conn, category_id, self._user, new_name=new_name.strip())
            except menu_service.NameConflictError as second_error:
                QMessageBox.warning(
                    self, ar.GENERIC_ERROR_TITLE, ar.MENU_RESTORE_NAME_CONFLICT_MESSAGE.format(name=second_error.name)
                )
                return
        QMessageBox.information(self, ar.GENERIC_SUCCESS_TITLE, ar.MENU_RESTORE_DONE_MESSAGE)
        self.reload()
        self.categories_changed.emit()

    def _on_permanent_delete(self) -> None:
        category_id = self.selected_category_id()
        if category_id is None:
            return
        category = categories_repo.get_category(self._conn, category_id)
        label = category["archived_name"] or category["name"]
        if QMessageBox.question(
            self, ar.MENU_PERMANENT_DELETE_CONFIRM_TITLE, ar.MENU_PERMANENT_DELETE_CONFIRM_MESSAGE.format(name=label)
        ) != QMessageBox.Yes:
            return
        try:
            menu_service.permanently_delete_archived_category(self._conn, category_id, self._user)
        except ValueError:
            QMessageBox.warning(self, ar.GENERIC_ERROR_TITLE, ar.MENU_PERMANENT_DELETE_BLOCKED_MESSAGE)
            return
        QMessageBox.information(self, ar.GENERIC_SUCCESS_TITLE, ar.MENU_DELETE_DONE_PERMANENT_MESSAGE)
        self.reload()
        self.categories_changed.emit()
