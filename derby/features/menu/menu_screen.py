"""The owner-only Menu screen: products (with categories + search) and
addon groups, in two tabs.
"""
from __future__ import annotations

import sqlite3
from pathlib import Path

from PySide2.QtCore import Qt
from PySide2.QtWidgets import (
    QCheckBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from derby.core.components.field import LabeledField
from derby.core.db import products_repo
from derby.core.i18n import ar
from derby.core.theme import tokens
from derby.core.theme.tab_bar import configure_tab_widget
from derby.features.menu import menu_service
from derby.features.menu.addon_groups_panel import AddonGroupsPanel
from derby.features.menu.arabic_search import filter_products_by_search
from derby.features.menu.categories_panel import CategoriesPanel
from derby.features.menu.csv_export import export_menu_csv
from derby.features.menu.import_dialog import ImportDialog
from derby.features.menu.product_dialog import ProductDialog
from derby.features.menu.products_table import ProductsTable


class MenuScreen(QWidget):
    def __init__(self, conn: sqlite3.Connection, user: sqlite3.Row, parent: QWidget = None) -> None:
        super().__init__(parent)
        self._conn = conn
        self._user = user
        self._user_id = user["id"]
        self._selected_category_id = None
        self._build_ui()
        self._reload_products()

    def _build_ui(self) -> None:
        # Figma 05 Menu: 24px padding / 16px gaps. The product actions sit in
        # the title row (visible on the products tab only), the filters row
        # has the search field + the two filter chips.
        layout = QVBoxLayout(self)
        layout.setContentsMargins(tokens.SPACE_6, tokens.SPACE_6, tokens.SPACE_6, tokens.SPACE_6)
        layout.setSpacing(tokens.SPACE_4)

        header_row = QHBoxLayout()
        header_row.setSpacing(tokens.SPACE_3)
        title = QLabel(ar.MENU_TITLE)
        title.setProperty("role", "pageTitle")
        header_row.addWidget(title)
        header_row.addStretch(1)
        self._header_actions = []
        add_product_button = QPushButton(ar.MENU_PRODUCT_ADD_BUTTON)
        add_product_button.setProperty("variant", "primary")
        add_product_button.clicked.connect(self._on_add_product)
        import_button = QPushButton(ar.MENU_CSV_IMPORT_BUTTON)
        import_button.clicked.connect(self._on_import_csv)
        export_button = QPushButton(ar.MENU_CSV_EXPORT_BUTTON)
        export_button.clicked.connect(self._on_export_csv)
        for button in (add_product_button, import_button, export_button):
            header_row.addWidget(button)
            self._header_actions.append(button)
        layout.addLayout(header_row)

        tabs = QTabWidget()
        configure_tab_widget(tabs)
        tabs.addTab(self._build_products_tab(), ar.MENU_TAB_PRODUCTS)
        self._addon_groups_panel = AddonGroupsPanel(self._conn, self._user)
        tabs.addTab(self._addon_groups_panel, ar.MENU_TAB_ADDONS)
        tabs.currentChanged.connect(self._on_tab_changed)
        layout.addWidget(tabs, 1)

    def _on_tab_changed(self, index: int) -> None:
        for button in self._header_actions:
            button.setVisible(index == 0)

    def _build_products_tab(self) -> QWidget:
        tab = QWidget()
        outer = QVBoxLayout(tab)
        outer.setContentsMargins(0, tokens.SPACE_4, 0, 0)
        outer.setSpacing(tokens.SPACE_4)

        toolbar = QHBoxLayout()
        toolbar.setSpacing(tokens.SPACE_3)
        self._search_input = QLineEdit()
        self._search_input.setPlaceholderText(ar.MENU_SEARCH_PLACEHOLDER)
        self._search_input.textChanged.connect(self._reload_products)
        toolbar.addWidget(LabeledField(ar.MENU_SEARCH_LABEL, self._search_input, width=tokens.MENU_SEARCH_WIDTH))
        toolbar.addStretch(1)

        self._show_inactive_checkbox = QCheckBox(ar.MENU_SHOW_INACTIVE_CHECKBOX)
        self._show_inactive_checkbox.setProperty("variant", "chip")
        self._show_inactive_checkbox.toggled.connect(self._reload_products)
        toolbar.addWidget(self._show_inactive_checkbox, 0, Qt.AlignBottom)

        self._show_archived_checkbox = QCheckBox(ar.MENU_SHOW_ARCHIVED_CHECKBOX)
        self._show_archived_checkbox.setProperty("variant", "chip")
        self._show_archived_checkbox.toggled.connect(self._on_show_archived_toggled)
        toolbar.addWidget(self._show_archived_checkbox, 0, Qt.AlignBottom)

        outer.addLayout(toolbar)

        body = QHBoxLayout()
        body.setSpacing(tokens.SPACE_4)
        self._categories_panel = CategoriesPanel(self._conn, self._user)
        self._categories_panel.selection_changed.connect(self._on_category_selected)
        self._categories_panel.categories_changed.connect(self._reload_products)
        self._categories_panel.setFixedWidth(tokens.MENU_CATEGORIES_WIDTH)
        body.addWidget(self._categories_panel)


        self._products_table = ProductsTable()
        self._products_table.edit_requested.connect(self._on_edit_product)
        self._products_table.toggle_active_requested.connect(self._on_toggle_product_active)
        self._products_table.confirm_price_requested.connect(self._on_confirm_price)
        self._products_table.delete_requested.connect(self._on_delete_product)
        self._products_table.restore_requested.connect(self._on_restore_product)
        self._products_table.permanent_delete_requested.connect(self._on_permanent_delete_product)
        body.addWidget(self._products_table, 1)

        outer.addLayout(body, 1)
        return tab

    def _on_category_selected(self, category_id) -> None:
        self._selected_category_id = category_id
        self._reload_products()

    def _on_show_archived_toggled(self, checked: bool) -> None:
        self._show_inactive_checkbox.setEnabled(not checked)
        self._products_table.set_archived_mode(checked)
        self._reload_products()

    def _reload_products(self) -> None:
        if self._show_archived_checkbox.isChecked():
            products = products_repo.list_archived_products(self._conn, self._selected_category_id)
        else:
            active_only = not self._show_inactive_checkbox.isChecked()
            products = products_repo.list_products(self._conn, self._selected_category_id, active_only)
        filtered = filter_products_by_search(products, self._search_input.text())
        self._products_table.set_products(filtered)

    def _on_add_product(self) -> None:
        dialog = ProductDialog(
            self._conn, self._user_id, default_category_id=self._selected_category_id, parent=self
        )
        if dialog.exec_() == QDialog.Accepted:
            self._reload_products()

    def _on_edit_product(self, product_id: int) -> None:
        dialog = ProductDialog(self._conn, self._user_id, product_id=product_id, parent=self)
        if dialog.exec_() == QDialog.Accepted:
            self._reload_products()

    def _on_toggle_product_active(self, product_id: int) -> None:
        product = products_repo.get_product(self._conn, product_id)
        products_repo.set_active(self._conn, product_id, not product["is_active"])
        self._reload_products()

    def _on_confirm_price(self, product_id: int) -> None:
        products_repo.confirm_price(self._conn, product_id)
        self._reload_products()

    def _on_delete_product(self, product_id: int) -> None:
        product = products_repo.get_product(self._conn, product_id)
        if product is None:
            return
        has_history = menu_service.product_has_history(self._conn, product_id)
        message = (
            ar.MENU_DELETE_ARCHIVE_MESSAGE if has_history else ar.MENU_DELETE_PERMANENT_MESSAGE
        ).format(name=product["name_ar"])
        confirmed = QMessageBox.question(self, ar.MENU_DELETE_CONFIRM_TITLE, message)
        if confirmed != QMessageBox.Yes:
            return
        result = menu_service.delete_product(self._conn, product_id, self._user)
        done_message = (
            ar.MENU_DELETE_DONE_ARCHIVED_MESSAGE if result == menu_service.ARCHIVED else ar.MENU_DELETE_DONE_PERMANENT_MESSAGE
        )
        QMessageBox.information(self, ar.GENERIC_SUCCESS_TITLE, done_message)
        self._reload_products()

    def _on_restore_product(self, product_id: int) -> None:
        try:
            menu_service.restore_product(self._conn, product_id, self._user)
        except menu_service.NameConflictError as error:
            new_name, ok = QInputDialog.getText(
                self, ar.MENU_RESTORE_CONFIRM_TITLE, ar.MENU_RESTORE_NAME_CONFLICT_MESSAGE.format(name=error.name)
            )
            if not ok or not new_name.strip():
                return
            try:
                menu_service.restore_product(self._conn, product_id, self._user, new_name_ar=new_name.strip())
            except menu_service.NameConflictError as second_error:
                QMessageBox.warning(
                    self, ar.GENERIC_ERROR_TITLE, ar.MENU_RESTORE_NAME_CONFLICT_MESSAGE.format(name=second_error.name)
                )
                return
        QMessageBox.information(self, ar.GENERIC_SUCCESS_TITLE, ar.MENU_RESTORE_DONE_MESSAGE)
        self._reload_products()

    def _on_permanent_delete_product(self, product_id: int) -> None:
        product = products_repo.get_product(self._conn, product_id)
        if product is None:
            return
        label = product["archived_name_ar"] or product["name_ar"]
        confirmed = QMessageBox.question(
            self, ar.MENU_PERMANENT_DELETE_CONFIRM_TITLE, ar.MENU_PERMANENT_DELETE_CONFIRM_MESSAGE.format(name=label)
        )
        if confirmed != QMessageBox.Yes:
            return
        try:
            menu_service.permanently_delete_archived_product(self._conn, product_id, self._user)
        except ValueError:
            QMessageBox.warning(self, ar.GENERIC_ERROR_TITLE, ar.MENU_PERMANENT_DELETE_BLOCKED_MESSAGE)
            return
        QMessageBox.information(self, ar.GENERIC_SUCCESS_TITLE, ar.MENU_DELETE_DONE_PERMANENT_MESSAGE)
        self._reload_products()

    def _on_import_csv(self) -> None:
        dialog = ImportDialog(self._conn, self._user_id, parent=self)
        dialog.exec_()
        self._categories_panel.reload()
        self._reload_products()

    def _on_export_csv(self) -> None:
        file_path, _filter = QFileDialog.getSaveFileName(self, ar.MENU_CSV_EXPORT_BUTTON, "menu.csv", "CSV (*.csv)")
        if not file_path:
            return
        export_menu_csv(self._conn, Path(file_path))
        QMessageBox.information(self, ar.GENERIC_SUCCESS_TITLE, ar.MENU_CSV_EXPORT_SUCCESS.format(path=file_path))
