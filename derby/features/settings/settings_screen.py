"""Owner-only Settings screen: general settings, users, update check,
and the closing/backup/WhatsApp tab.
"""
from __future__ import annotations

import sqlite3
from pathlib import Path

from PySide2.QtCore import Qt
from PySide2.QtWidgets import QFrame, QLabel, QScrollArea, QTabWidget, QVBoxLayout, QWidget

from derby.core.i18n import ar
from derby.core.theme import tokens
from derby.core.theme.tab_bar import configure_tab_widget
from derby.features.closing.backup_closing_panel import BackupClosingPanel
from derby.features.dashboard.alerts_settings_panel import AlertsSettingsPanel
from derby.features.pos.discount_presets_panel import DiscountPresetsPanel
from derby.features.settings.about_panel import AboutPanel
from derby.features.settings.advanced_tools_panel import AdvancedToolsPanel
from derby.features.settings.general_settings_form import GeneralSettingsForm
from derby.features.settings.update_check_panel import UpdateCheckPanel
from derby.features.settings.users_management import UsersManagementWidget


class _ExtrasPanel(QWidget):
    """One combined tab for the two Phase 11 Part E settings panels --
    kept as a single tab (not two) so the settings tab bar does not grow
    past what fits at the app's minimum window width (1024px); see
    tests/test_tab_bar_and_titles.py.
    """

    def __init__(self, conn: sqlite3.Connection, user: sqlite3.Row, parent: QWidget = None) -> None:
        super().__init__(parent)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll_area = QScrollArea()
        scroll_area.setWidgetResizable(True)
        scroll_area.setFrameShape(QFrame.NoFrame)
        scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        content = QWidget()
        content.setProperty("variant", "plain")
        layout = QVBoxLayout(content)
        self.discount_presets_panel = DiscountPresetsPanel(conn, user)
        self.alerts_settings_panel = AlertsSettingsPanel(conn, user)
        # Each panel sits in its own white card (Figma settings cards).
        for panel in (self.discount_presets_panel, self.alerts_settings_panel):
            card = QFrame()
            card.setProperty("variant", "panel")
            card_layout = QVBoxLayout(card)
            card_layout.setContentsMargins(tokens.SPACE_5, tokens.SPACE_3, tokens.SPACE_5, tokens.SPACE_5)
            card_layout.addWidget(panel)
            layout.addWidget(card)
        layout.setContentsMargins(0, tokens.SPACE_4, tokens.SPACE_2, tokens.SPACE_4)
        layout.setSpacing(tokens.SPACE_4)
        layout.addStretch(1)
        scroll_area.setWidget(content)
        outer.addWidget(scroll_area)


class SettingsScreen(QWidget):
    def __init__(self, conn: sqlite3.Connection, user: sqlite3.Row, db_path: Path, parent: QWidget = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(tokens.SPACE_6, tokens.SPACE_6, tokens.SPACE_6, 0)
        layout.setSpacing(tokens.SPACE_4)

        title = QLabel(ar.SETTINGS_TITLE)
        title.setProperty("role", "pageTitle")
        layout.addWidget(title)

        tabs = QTabWidget()
        configure_tab_widget(tabs)
        self._general_form = GeneralSettingsForm(conn, user)
        self._users_widget = UsersManagementWidget(conn, user["id"])
        self._update_panel = UpdateCheckPanel(conn)
        self._backup_closing_panel = BackupClosingPanel(conn, user, db_path)
        self._advanced_tools_panel = AdvancedToolsPanel(conn, user, db_path)
        self._extras_panel = _ExtrasPanel(conn, user)
        self._general_form.saved.connect(self._update_panel.reload)

        # The General tab has grown past what fits without scrolling at
        # the app's minimum window size (1024x680, see tests/
        # test_ui_sweep.py) -- a QScrollArea around it, same pattern as
        # _ExtrasPanel above, keeps every row at its own natural height
        # instead of QFormLayout silently squeezing (and overlapping)
        # rows into whatever fixed height the tab happened to have.
        # self._general_form stays the plain form widget itself (not the
        # scroll area) -- other code (MainWindow, _update_panel.reload)
        # reaches into it directly.
        tabs.addTab(self._general_form, ar.SETTINGS_TAB_GENERAL)
        tabs.addTab(self._users_widget, ar.SETTINGS_TAB_USERS)
        tabs.addTab(self._update_panel, ar.SETTINGS_TAB_UPDATES)
        tabs.addTab(self._backup_closing_panel, ar.CLOSING_SETTINGS_TAB)
        tabs.addTab(self._extras_panel, ar.SETTINGS_TAB_EXTRAS)
        tabs.addTab(AboutPanel(), ar.SETTINGS_TAB_ABOUT)
        tabs.addTab(self._advanced_tools_panel, ar.SETTINGS_TAB_ADVANCED)
        layout.addWidget(tabs, 1)
