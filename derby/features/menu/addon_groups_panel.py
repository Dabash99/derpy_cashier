"""Manage addon groups (e.g. "الحجم") and their addons (e.g. "كبير +٥ جنيه").
Groups on the right (RTL), that group's addons on the left.

A single "المحذوفة" checkbox switches both lists into archived mode:
the groups list shows archived groups, and -- once one is selected -- the
addons list shows that group's archived addons, each with "استعادة"/
"حذف نهائي" instead of the normal add/edit/activate/delete actions.
"""
from __future__ import annotations

import sqlite3
from typing import Optional

from PySide2.QtCore import Qt
from PySide2.QtWidgets import (
    QCheckBox,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from derby.core.components.field import LabeledField
from derby.core.db import addons_repo, recipes_repo
from derby.core.i18n import ar
from derby.core.theme import tokens
from derby.core.utils.money import format_egp
from derby.features.inventory.recipe_editor_dialog import RecipeEditorDialog
from derby.features.menu import menu_service
from derby.features.menu.price_parsing import parse_product_price

_ID_ROLE = 1000


class AddonGroupsPanel(QWidget):
    def __init__(self, conn: sqlite3.Connection, user: sqlite3.Row, parent: QWidget = None) -> None:
        super().__init__(parent)
        self._conn = conn
        self._user = user
        self._selected_group_id: Optional[int] = None
        self._show_archived = False
        self._build_ui()
        self.reload()

    def _make_form_card(self):
        card = QFrame()
        card.setProperty("variant", "panel")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(tokens.SPACE_6, tokens.SPACE_6, tokens.SPACE_6, tokens.SPACE_6)
        layout.setSpacing(tokens.SPACE_3)
        return card, layout

    def _build_ui(self) -> None:
        # Two columns (add-ons | groups). Each: heading, a list of a sensible
        # height, then a white form card (24px padding) with labelled fields
        # and one row of equal buttons plus a small danger "delete".
        page = QVBoxLayout(self)
        page.setContentsMargins(0, 0, 0, 0)
        scroll_area = QScrollArea()
        scroll_area.setWidgetResizable(True)
        scroll_area.setFrameShape(QFrame.NoFrame)
        scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        page.addWidget(scroll_area)
        content = QWidget()
        content.setProperty("variant", "plain")
        scroll_area.setWidget(content)
        outer = QHBoxLayout(content)
        outer.setContentsMargins(0, tokens.SPACE_4, 0, tokens.SPACE_6)
        outer.setSpacing(tokens.SPACE_4)

        addons_column = QVBoxLayout()
        addons_column.setSpacing(tokens.SPACE_3)
        addons_title = QLabel(ar.MENU_ADDON_GROUP_NAME_LABEL)
        addons_title.setProperty("role", "blockTitle")
        addons_column.addWidget(addons_title)
        self._addons_list = QListWidget()
        self._addons_list.setMinimumHeight(tokens.CONTROL_HEIGHT_ROW * 4)
        self._addons_list.setMaximumHeight(tokens.CONTROL_HEIGHT_ROW * 6)
        addons_column.addWidget(self._addons_list)

        addons_card, addons_form = self._make_form_card()
        addon_add_row = QHBoxLayout()
        addon_add_row.setSpacing(tokens.SPACE_3)
        self._addon_name_input = QLineEdit()
        self._addon_name_input.setPlaceholderText(ar.MENU_ADDON_NAME_LABEL)
        addon_add_row.addWidget(LabeledField(ar.MENU_ADDON_NAME_LABEL, self._addon_name_input, width=0), 2)
        self._addon_price_input = QLineEdit()
        self._addon_price_input.setPlaceholderText(ar.MENU_ADDON_PRICE_LABEL)
        addon_add_row.addWidget(LabeledField(ar.MENU_ADDON_PRICE_LABEL, self._addon_price_input, width=0), 1)
        addons_form.addLayout(addon_add_row)
        self._add_addon_button = QPushButton(ar.MENU_ADDON_ADD_BUTTON)
        self._add_addon_button.setProperty("variant", "primary")
        self._add_addon_button.clicked.connect(self._on_add_addon)

        addon_buttons = QHBoxLayout()
        addon_buttons.setSpacing(tokens.SPACE_3)
        addon_buttons.addWidget(self._add_addon_button, 1)
        self._toggle_addon_button = QPushButton(ar.MENU_ADDON_GROUP_DEACTIVATE_BUTTON)
        self._toggle_addon_button.clicked.connect(self._on_toggle_addon_active)
        addon_buttons.addWidget(self._toggle_addon_button, 1)
        self._addon_recipe_button = QPushButton(ar.RECIPE_BUTTON)
        self._addon_recipe_button.clicked.connect(self._on_edit_addon_recipe)
        addon_buttons.addWidget(self._addon_recipe_button, 1)
        self._delete_addon_button = QPushButton(ar.MENU_DELETE_BUTTON)
        self._delete_addon_button.setProperty("danger", "true")
        self._delete_addon_button.clicked.connect(self._on_delete_addon)
        addon_buttons.addWidget(self._delete_addon_button)
        self._restore_addon_button = QPushButton(ar.MENU_RESTORE_BUTTON)
        self._restore_addon_button.clicked.connect(self._on_restore_addon)
        addon_buttons.addWidget(self._restore_addon_button, 1)
        self._permanent_delete_addon_button = QPushButton(ar.MENU_PERMANENT_DELETE_BUTTON)
        self._permanent_delete_addon_button.setProperty("danger", "true")
        self._permanent_delete_addon_button.clicked.connect(self._on_permanent_delete_addon)
        addon_buttons.addWidget(self._permanent_delete_addon_button)
        addons_form.addLayout(addon_buttons)
        addons_column.addWidget(addons_card)
        addons_column.addStretch(1)

        self._addon_editing_actions = [
            self._add_addon_button, self._toggle_addon_button, self._addon_recipe_button, self._delete_addon_button,
        ]
        self._addon_archived_actions = [self._restore_addon_button, self._permanent_delete_addon_button]

        outer.addLayout(addons_column, 1)

        groups_column = QVBoxLayout()
        groups_column.setSpacing(tokens.SPACE_3)
        groups_title = QLabel(ar.MENU_ADDON_GROUPS_TITLE)
        groups_title.setProperty("role", "blockTitle")
        groups_column.addWidget(groups_title)

        self._groups_list = QListWidget()
        self._groups_list.setMinimumHeight(tokens.CONTROL_HEIGHT_ROW * 4)
        self._groups_list.setMaximumHeight(tokens.CONTROL_HEIGHT_ROW * 6)
        self._groups_list.currentItemChanged.connect(self._on_group_selected)
        groups_column.addWidget(self._groups_list)

        groups_card, groups_form = self._make_form_card()

        self._message_label = QLabel("")
        self._message_label.setProperty("role", "error")
        self._message_label.setWordWrap(True)
        groups_form.addWidget(self._message_label)

        self._show_archived_checkbox = QCheckBox(ar.MENU_SHOW_ARCHIVED_CHECKBOX)
        self._show_archived_checkbox.toggled.connect(self._on_show_archived_toggled)
        groups_form.addWidget(self._show_archived_checkbox)

        self._group_name_input = QLineEdit()
        self._group_name_input.setPlaceholderText(ar.MENU_ADDON_GROUP_NAME_LABEL)
        groups_form.addWidget(LabeledField(ar.MENU_ADDON_GROUP_NAME_LABEL, self._group_name_input, width=0))

        min_max_row = QHBoxLayout()
        min_max_row.setSpacing(tokens.SPACE_3)
        self._min_select_input = QSpinBox()
        self._min_select_input.setRange(0, 20)
        min_max_row.addWidget(LabeledField(ar.MENU_ADDON_GROUP_MIN_SELECT_LABEL, self._min_select_input, width=0), 1)
        max_column = QVBoxLayout()
        max_column.setSpacing(tokens.SPACE_1)
        self._max_unlimited_checkbox = QCheckBox(ar.MENU_ADDON_GROUP_MAX_SELECT_LABEL)
        self._max_unlimited_checkbox.toggled.connect(lambda checked: self._max_select_input.setDisabled(checked))
        max_column.addWidget(self._max_unlimited_checkbox)
        self._max_select_input = QSpinBox()
        self._max_select_input.setRange(1, 20)
        max_column.addWidget(self._max_select_input)
        min_max_row.addLayout(max_column, 1)
        groups_form.addLayout(min_max_row)

        group_buttons_row = QHBoxLayout()
        group_buttons_row.setSpacing(tokens.SPACE_3)
        self._save_group_button = QPushButton(ar.MENU_ADDON_GROUP_SAVE_BUTTON)
        self._save_group_button.setProperty("variant", "primary")
        self._save_group_button.clicked.connect(self._on_save_group)
        group_buttons_row.addWidget(self._save_group_button, 1)
        self._add_group_button = QPushButton(ar.MENU_ADDON_GROUP_ADD_BUTTON)
        self._add_group_button.clicked.connect(self._on_add_group)
        group_buttons_row.addWidget(self._add_group_button, 1)
        self._toggle_group_button = QPushButton(ar.MENU_ADDON_GROUP_DEACTIVATE_BUTTON)
        self._toggle_group_button.clicked.connect(self._on_toggle_group_active)
        group_buttons_row.addWidget(self._toggle_group_button, 1)
        self._delete_group_button = QPushButton(ar.MENU_DELETE_BUTTON)
        self._delete_group_button.setProperty("danger", "true")
        self._delete_group_button.clicked.connect(self._on_delete_group)
        group_buttons_row.addWidget(self._delete_group_button)
        self._restore_group_button = QPushButton(ar.MENU_RESTORE_BUTTON)
        self._restore_group_button.clicked.connect(self._on_restore_group)
        group_buttons_row.addWidget(self._restore_group_button, 1)
        self._permanent_delete_group_button = QPushButton(ar.MENU_PERMANENT_DELETE_BUTTON)
        self._permanent_delete_group_button.setProperty("danger", "true")
        self._permanent_delete_group_button.clicked.connect(self._on_permanent_delete_group)
        group_buttons_row.addWidget(self._permanent_delete_group_button)
        groups_form.addLayout(group_buttons_row)
        groups_column.addWidget(groups_card)
        groups_column.addStretch(1)

        self._group_editing_actions = [
            self._group_name_input, self._min_select_input, self._max_unlimited_checkbox, self._max_select_input,
            self._save_group_button, self._add_group_button, self._toggle_group_button, self._delete_group_button,
        ]
        self._group_archived_actions = [self._restore_group_button, self._permanent_delete_group_button]

        outer.addLayout(groups_column, 1)
        self._apply_archived_mode()

    # --- archived mode -----------------------------------------------------

    def _apply_archived_mode(self) -> None:
        for widget in self._group_editing_actions:
            widget.setVisible(not self._show_archived)
        for widget in self._group_archived_actions:
            widget.setVisible(self._show_archived)
        for widget in self._addon_editing_actions:
            widget.setVisible(not self._show_archived)
        for widget in self._addon_archived_actions:
            widget.setVisible(self._show_archived)
        self._addon_name_input.setVisible(not self._show_archived)
        self._addon_price_input.setVisible(not self._show_archived)

    def _on_show_archived_toggled(self, checked: bool) -> None:
        self._show_archived = checked
        self._apply_archived_mode()
        self.reload()

    # --- groups ------------------------------------------------------------

    def reload(self) -> None:
        self._groups_list.blockSignals(True)
        self._groups_list.clear()
        groups = (
            addons_repo.list_archived_groups(self._conn) if self._show_archived else addons_repo.list_groups(self._conn)
        )
        found_selected = False
        for group in groups:
            if self._show_archived:
                label = group["name"]
            else:
                status = "" if group["is_active"] else " ({0})".format(ar.USERS_INACTIVE_LABEL)
                label = group["name"] + status
            item = QListWidgetItem(label)
            item.setData(_ID_ROLE, group["id"])
            self._groups_list.addItem(item)
            if group["id"] == self._selected_group_id:
                self._groups_list.setCurrentItem(item)
                found_selected = True
        self._groups_list.blockSignals(False)
        if not found_selected:
            # The previously selected group was just deleted/restored out
            # of this list (archive mode toggled, or a hard delete) --
            # signals were blocked above so _on_group_selected never ran.
            self._selected_group_id = None
        self._reload_addons()

    def _on_group_selected(self, current: Optional[QListWidgetItem], _previous) -> None:
        self._selected_group_id = current.data(_ID_ROLE) if current is not None else None
        if self._selected_group_id is not None:
            group = addons_repo.get_group(self._conn, self._selected_group_id)
            if self._show_archived:
                remaining = addons_repo.list_addons(self._conn, self._selected_group_id, include_archived=True)
                self._permanent_delete_group_button.setEnabled(not remaining)
            else:
                self._group_name_input.setText(group["name"])
                self._min_select_input.setValue(group["min_select"])
                if group["max_select"] is None:
                    self._max_unlimited_checkbox.setChecked(True)
                else:
                    self._max_unlimited_checkbox.setChecked(False)
                    self._max_select_input.setValue(group["max_select"])
                self._toggle_group_button.setText(
                    ar.MENU_ADDON_GROUP_REACTIVATE_BUTTON if not group["is_active"] else ar.MENU_ADDON_GROUP_DEACTIVATE_BUTTON
                )
        self._reload_addons()

    def _on_add_group(self) -> None:
        name = self._group_name_input.text().strip()
        if not name:
            self._message_label.setText(ar.MENU_ADDON_GROUP_ERROR_NAME_REQUIRED)
            return
        addons_repo.create_group(self._conn, name)
        self._group_name_input.clear()
        self.reload()

    def _on_save_group(self) -> None:
        if self._selected_group_id is None:
            return
        name = self._group_name_input.text().strip()
        if not name:
            self._message_label.setText(ar.MENU_ADDON_GROUP_ERROR_NAME_REQUIRED)
            return
        max_select = None if self._max_unlimited_checkbox.isChecked() else self._max_select_input.value()
        addons_repo.update_group(self._conn, self._selected_group_id, name, self._min_select_input.value(), max_select)
        self._message_label.setText("")
        self.reload()

    def _on_toggle_group_active(self) -> None:
        if self._selected_group_id is None:
            return
        group = addons_repo.get_group(self._conn, self._selected_group_id)
        addons_repo.set_group_active(self._conn, self._selected_group_id, not group["is_active"])
        self.reload()

    def _on_delete_group(self) -> None:
        if self._selected_group_id is None:
            return
        group = addons_repo.get_group(self._conn, self._selected_group_id)
        has_history = any(
            menu_service.addon_has_history(self._conn, addon["id"])
            for addon in addons_repo.list_addons(self._conn, self._selected_group_id, include_archived=False)
        )
        message = (ar.MENU_DELETE_ARCHIVE_MESSAGE if has_history else ar.MENU_DELETE_PERMANENT_MESSAGE).format(
            name=group["name"]
        )
        if QMessageBox.question(self, ar.MENU_DELETE_CONFIRM_TITLE, message) != QMessageBox.Yes:
            return
        result = menu_service.delete_addon_group(self._conn, self._selected_group_id, self._user)
        done_message = (
            ar.MENU_DELETE_DONE_ARCHIVED_MESSAGE if result == menu_service.ARCHIVED else ar.MENU_DELETE_DONE_PERMANENT_MESSAGE
        )
        QMessageBox.information(self, ar.GENERIC_SUCCESS_TITLE, done_message)
        self.reload()

    def _on_restore_group(self) -> None:
        if self._selected_group_id is None:
            return
        try:
            menu_service.restore_addon_group(self._conn, self._selected_group_id, self._user)
        except menu_service.NameConflictError as error:
            new_name, ok = QInputDialog.getText(
                self, ar.MENU_RESTORE_CONFIRM_TITLE, ar.MENU_RESTORE_NAME_CONFLICT_MESSAGE.format(name=error.name)
            )
            if not ok or not new_name.strip():
                return
            menu_service.restore_addon_group(self._conn, self._selected_group_id, self._user, new_name=new_name.strip())
        QMessageBox.information(self, ar.GENERIC_SUCCESS_TITLE, ar.MENU_RESTORE_DONE_MESSAGE)
        self.reload()

    def _on_permanent_delete_group(self) -> None:
        if self._selected_group_id is None:
            return
        group = addons_repo.get_group(self._conn, self._selected_group_id)
        label = group["archived_name"] or group["name"]
        if QMessageBox.question(
            self, ar.MENU_PERMANENT_DELETE_CONFIRM_TITLE, ar.MENU_PERMANENT_DELETE_CONFIRM_MESSAGE.format(name=label)
        ) != QMessageBox.Yes:
            return
        try:
            menu_service.permanently_delete_archived_addon_group(self._conn, self._selected_group_id, self._user)
        except ValueError:
            QMessageBox.warning(self, ar.GENERIC_ERROR_TITLE, ar.MENU_PERMANENT_DELETE_BLOCKED_MESSAGE)
            return
        QMessageBox.information(self, ar.GENERIC_SUCCESS_TITLE, ar.MENU_DELETE_DONE_PERMANENT_MESSAGE)
        self._selected_group_id = None
        self.reload()

    # --- addons --------------------------------------------------------------

    def _reload_addons(self) -> None:
        self._addons_list.clear()
        if self._selected_group_id is None:
            return
        if self._show_archived:
            addons = addons_repo.list_archived_addons(self._conn, self._selected_group_id)
        else:
            addons = addons_repo.list_addons(self._conn, self._selected_group_id)
        for addon in addons:
            if self._show_archived:
                label = "{0} (+{1})".format(addon["name"], format_egp(addon["price_delta_piasters"]))
            else:
                status = "" if addon["is_active"] else " ({0})".format(ar.USERS_INACTIVE_LABEL)
                label = "{0} (+{1}){2}".format(addon["name"], format_egp(addon["price_delta_piasters"]), status)
            item = QListWidgetItem(label)
            item.setData(_ID_ROLE, addon["id"])
            self._addons_list.addItem(item)

    def _selected_addon_id(self):
        item = self._addons_list.currentItem()
        return item.data(_ID_ROLE) if item is not None else None

    def _current_group_addons(self, include_archived: bool = False):
        if self._selected_group_id is None:
            return {}
        rows = addons_repo.list_addons(self._conn, self._selected_group_id, include_archived=include_archived)
        return {row["id"]: row for row in rows}

    def _on_add_addon(self) -> None:
        if self._selected_group_id is None:
            return
        name = self._addon_name_input.text().strip()
        if not name:
            self._message_label.setText(ar.MENU_ADDON_ERROR_NAME_REQUIRED)
            return
        try:
            price_delta = parse_product_price(self._addon_price_input.text() or "0")
        except ValueError:
            self._message_label.setText(ar.MENU_ADDON_ERROR_PRICE_INVALID)
            return
        addons_repo.create_addon(self._conn, self._selected_group_id, name, price_delta)
        self._addon_name_input.clear()
        self._addon_price_input.clear()
        self._message_label.setText("")
        self._reload_addons()

    def _on_toggle_addon_active(self) -> None:
        addon_id = self._selected_addon_id()
        if addon_id is None:
            return
        current = self._current_group_addons().get(addon_id)
        if current is None:
            return
        addons_repo.set_addon_active(self._conn, addon_id, not current["is_active"])
        self._reload_addons()

    def _on_edit_addon_recipe(self) -> None:
        addon_id = self._selected_addon_id()
        if addon_id is None:
            return
        addon = self._current_group_addons().get(addon_id)
        if addon is None:
            return
        dialog = RecipeEditorDialog(
            self._conn, recipes_repo.OWNER_ADDON, addon_id, addon["name"], addon["price_delta_piasters"], parent=self
        )
        dialog.exec_()

    def _on_delete_addon(self) -> None:
        addon_id = self._selected_addon_id()
        if addon_id is None:
            return
        addon = self._current_group_addons().get(addon_id)
        if addon is None:
            return
        has_history = menu_service.addon_has_history(self._conn, addon_id)
        message = (ar.MENU_DELETE_ARCHIVE_MESSAGE if has_history else ar.MENU_DELETE_PERMANENT_MESSAGE).format(
            name=addon["name"]
        )
        if QMessageBox.question(self, ar.MENU_DELETE_CONFIRM_TITLE, message) != QMessageBox.Yes:
            return
        result = menu_service.delete_addon(self._conn, addon_id, self._user)
        done_message = (
            ar.MENU_DELETE_DONE_ARCHIVED_MESSAGE if result == menu_service.ARCHIVED else ar.MENU_DELETE_DONE_PERMANENT_MESSAGE
        )
        QMessageBox.information(self, ar.GENERIC_SUCCESS_TITLE, done_message)
        self._reload_addons()

    def _on_restore_addon(self) -> None:
        addon_id = self._selected_addon_id()
        if addon_id is None:
            return
        try:
            menu_service.restore_addon(self._conn, addon_id, self._user)
        except menu_service.NameConflictError as error:
            new_name, ok = QInputDialog.getText(
                self, ar.MENU_RESTORE_CONFIRM_TITLE, ar.MENU_RESTORE_NAME_CONFLICT_MESSAGE.format(name=error.name)
            )
            if not ok or not new_name.strip():
                return
            menu_service.restore_addon(self._conn, addon_id, self._user, new_name=new_name.strip())
        QMessageBox.information(self, ar.GENERIC_SUCCESS_TITLE, ar.MENU_RESTORE_DONE_MESSAGE)
        self._reload_addons()

    def _on_permanent_delete_addon(self) -> None:
        addon_id = self._selected_addon_id()
        if addon_id is None:
            return
        addon = self._current_group_addons(include_archived=True).get(addon_id)
        if addon is None:
            return
        label = addon["archived_name"] or addon["name"]
        if QMessageBox.question(
            self, ar.MENU_PERMANENT_DELETE_CONFIRM_TITLE, ar.MENU_PERMANENT_DELETE_CONFIRM_MESSAGE.format(name=label)
        ) != QMessageBox.Yes:
            return
        try:
            menu_service.permanently_delete_archived_addon(self._conn, addon_id, self._user)
        except ValueError:
            QMessageBox.warning(self, ar.GENERIC_ERROR_TITLE, ar.MENU_PERMANENT_DELETE_BLOCKED_MESSAGE)
            return
        QMessageBox.information(self, ar.GENERIC_SUCCESS_TITLE, ar.MENU_DELETE_DONE_PERMANENT_MESSAGE)
        self._reload_addons()
