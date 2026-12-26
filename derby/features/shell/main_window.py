"""The logged-in main window: header + sidebar + a content area that
swaps between the feature screens the current role is allowed to see.
"""
from __future__ import annotations

import sqlite3
import sys
from pathlib import Path
from typing import Optional

from PySide2.QtCore import Qt, Signal
from PySide2.QtGui import QKeySequence
from PySide2.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLineEdit,
    QMainWindow,
    QPlainTextEdit,
    QShortcut,
    QStackedWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from derby.core.db import settings_repo
from derby.core.i18n import ar
from derby.core.theme import tokens
from derby.core.theme.styled import enable_styled_background
from derby.core.utils import error_log
from derby.features.audit.audit_log_screen import AuditLogScreen
from derby.features.auth import permissions
from derby.features.closing.closing_banner import ClosingBannerWidget
from derby.features.customers.customers_screen import CustomersScreen
from derby.features.dashboard.daily_stats_screen import DailyStatsScreen
from derby.features.expenses.expenses_screen import ExpensesScreen
from derby.features.inventory.drawer_screen import DrawerScreen
from derby.features.inventory.inventory_screen import InventoryScreen
from derby.features.menu.menu_screen import MenuScreen
from derby.features.playstation.playstation_screen import PlaystationScreen
from derby.features.playstation.prepaid_alarm_banner import PrepaidAlarmBanner
from derby.features.pos.pos_screen import PosScreen
from derby.features.pos.sales_log_screen import SalesLogScreen
from derby.features.reports.reports_screen import ReportsScreen
from derby.features.settings.settings_screen import SettingsScreen
from derby.features.shell.header import Header
from derby.features.shell.idle_filter import IdleTimer
from derby.features.shell.placeholder_screen import PlaceholderScreen
from derby.features.shell.sidebar import SECTIONS, Sidebar
from derby.features.shifts.shifts_employees_screen import ShiftsEmployeesScreen
from derby.features.supplies.supplies_screen import SuppliesScreen
from derby.features.tables.tables_screen import TablesScreen


class MainWindow(QMainWindow):
    lock_requested = Signal()

    def __init__(
        self,
        conn: sqlite3.Connection,
        user: sqlite3.Row,
        idle_timer: IdleTimer,
        db_path: Path,
        parent: QWidget = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(ar.APP_TITLE)
        # A floor, not a fixed size -- the window itself always opens
        # maximized/fullscreen (see apply_window_mode()). 1366x768 is the
        # Figma design size: layouts stretch above it, nothing is designed
        # below it.
        self.setMinimumSize(1366, 768)
        self._conn = conn
        self._user = user
        self._idle_timer = idle_timer
        self._db_path = db_path
        self._screens = {}

        cafe_name = settings_repo.get(conn, "cafe_name", "") or ""
        self._header = Header(cafe_name, user["name"], user["role"])
        self._header.lock_requested.connect(self._on_lock_requested)

        self._sidebar = Sidebar(user["role"])
        self._sidebar.navigate.connect(self._on_navigate)

        self._content_stack = QStackedWidget()
        self._build_screens()

        central = QWidget()
        # Qt mirrors a QHBoxLayout's visual order under RTL layoutDirection,
        # so the widget added FIRST lands at the reading-start edge, which is
        # the right side in RTL. The sidebar column is added first so it
        # sits on the right, as in the design (there is no top bar: the
        # Header is the brand block at the top of that column).
        body_layout = QHBoxLayout(central)
        body_layout.setContentsMargins(0, 0, 0, 0)
        body_layout.setSpacing(0)

        sidebar_column = QWidget()
        sidebar_column.setObjectName("SidebarColumn")
        enable_styled_background(sidebar_column)
        sidebar_column.setFixedWidth(tokens.SIDEBAR_WIDTH)
        sidebar_layout = QVBoxLayout(sidebar_column)
        sidebar_layout.setContentsMargins(0, 0, 0, 0)
        sidebar_layout.setSpacing(0)
        sidebar_layout.addWidget(self._header)
        sidebar_layout.addWidget(self._sidebar, 1)
        body_layout.addWidget(sidebar_column)

        content_column = QVBoxLayout()
        content_column.setContentsMargins(0, 0, 0, 0)
        content_column.setSpacing(0)

        self._closing_banner = None
        if permissions.view_reports(user["role"]):
            self._closing_banner = ClosingBannerWidget(conn, user)
            content_column.addWidget(self._closing_banner)

        # Visible for every role (not owner-only, unlike the closing
        # banner above) -- a cashier is exactly who needs to see "وقت
        # بلايستيشن انتهى" and act on it from whatever screen they are on.
        self._prepaid_alarm_banner = PrepaidAlarmBanner(conn, user)
        content_column.addWidget(self._prepaid_alarm_banner)
        content_column.addWidget(self._content_stack, 1)
        body_layout.addLayout(content_column, 1)

        self.setCentralWidget(central)
        self._navigate_to_default()

        settings_widget = self._screens.get("settings")
        if settings_widget is not None:
            settings_widget._general_form.fullscreen_toggled.connect(self._on_fullscreen_setting_changed)

        QShortcut(QKeySequence(Qt.Key_F11), self, activated=self._toggle_fullscreen)

        self._idle_timer.idle_timeout.connect(self._on_lock_requested)
        self._idle_timer.set_timeout_minutes(int(settings_repo.get(conn, "auto_lock_minutes", "10")))
        self._idle_timer.start()

    def _build_screens(self) -> None:
        for key, _label, _icon_name, phase, allowed in SECTIONS:
            if not allowed(self._user["role"]):
                continue
            if key == "settings":
                widget = SettingsScreen(self._conn, self._user, self._db_path)
                widget._backup_closing_panel.closed_today.connect(self._on_closing_changed)
            elif key == "menu":
                widget = MenuScreen(self._conn, self._user)
            elif key == "pos":
                widget = PosScreen(self._conn, self._user)
            elif key == "tables":
                widget = TablesScreen(self._conn, self._user)
            elif key == "sales_log":
                widget = SalesLogScreen(self._conn, self._user)
            elif key == "playstation":
                widget = PlaystationScreen(self._conn, self._user)
            elif key == "daily_stats":
                widget = DailyStatsScreen(self._conn, self._user)
            elif key == "expenses":
                widget = ExpensesScreen(self._conn, self._user)
            elif key == "supplies":
                widget = SuppliesScreen(self._conn, self._user)
            elif key == "inventory":
                widget = InventoryScreen(self._conn, self._user)
            elif key == "drawer":
                widget = DrawerScreen(self._conn, self._user)
            elif key == "reports":
                widget = ReportsScreen(self._conn, self._user)
            elif key == "audit_log":
                widget = AuditLogScreen(self._conn, self._user)
            elif key == "shifts_employees":
                widget = ShiftsEmployeesScreen(self._conn, self._user)
            elif key == "customers":
                widget = CustomersScreen(self._conn, self._user)
            else:
                widget = PlaceholderScreen(phase)
            self._content_stack.addWidget(widget)
            self._screens[key] = widget

        pos_screen = self._screens.get("pos")
        if pos_screen is not None:
            # Each origin screen is wired with its OWN key (instead of
            # one shared slot) so PosScreen can remember which screen to
            # return to on "back" -- see pos_screen.back_requested and
            # _on_pos_back_requested() below.
            pos_screen.back_requested.connect(self._on_pos_back_requested)

            tables_screen = self._screens.get("tables")
            if tables_screen is not None:
                tables_screen.order_opened.connect(
                    lambda order_id: self._on_order_opened_from_tables(order_id, "tables")
                )
                tables_screen.table_selected.connect(
                    lambda table_id: self._on_table_selected_from_tables(table_id, "tables")
                )
                tables_screen.takeaway_requested.connect(
                    lambda label: self._on_takeaway_requested_from_tables(label, "tables")
                )
            playstation_screen = self._screens.get("playstation")
            if playstation_screen is not None:
                playstation_screen.order_opened.connect(
                    lambda order_id: self._on_order_opened_from_tables(order_id, "playstation")
                )

        daily_stats_screen = self._screens.get("daily_stats")
        if daily_stats_screen is not None:
            # "daily_stats", not "dashboard" -- must match this screen's
            # own key in self._screens (see SECTIONS in sidebar.py) for
            # _on_pos_back_requested()'s lookup to find it again.
            daily_stats_screen.takeaway_requested.connect(
                lambda label: self._on_takeaway_requested_from_tables(label, "daily_stats")
            )
            daily_stats_screen.navigate_requested.connect(self._on_navigate)
            daily_stats_screen.order_opened.connect(
                lambda order_id: self._on_order_opened_from_tables(order_id, "daily_stats")
            )

    def _on_closing_changed(self) -> None:
        if self._closing_banner is not None:
            self._closing_banner.reload()

    def _on_order_opened_from_tables(self, order_id: int, came_from: Optional[str] = None) -> None:
        pos_screen = self._screens.get("pos")
        if pos_screen is not None:
            pos_screen.open_order(order_id, came_from=came_from)
            self._on_navigate("pos")

    def _on_table_selected_from_tables(self, table_id: int, came_from: Optional[str] = None) -> None:
        pos_screen = self._screens.get("pos")
        if pos_screen is not None:
            pos_screen.open_table(table_id, came_from=came_from)
            self._on_navigate("pos")

    def _on_takeaway_requested_from_tables(self, label: str, came_from: Optional[str] = None) -> None:
        pos_screen = self._screens.get("pos")
        if pos_screen is not None:
            pos_screen.start_takeaway_pending(label, came_from=came_from)
            self._on_navigate("pos")

    def _on_pos_back_requested(self, came_from: str) -> None:
        """PosScreen has already shown its own chooser page by the time
        this fires (a safe default that needs no validation) -- this
        only handles the EXTRA step of also switching the main window to
        the remembered origin screen, and only if that key still names a
        real, currently-built screen. An origin that is no longer valid
        (e.g. the role lost access to it, or any other reason it is not
        in self._screens) simply leaves the user on the POS chooser,
        which is already showing -- the required fallback."""
        if came_from and came_from in self._screens:
            self._on_navigate(came_from)

    def _on_navigate(self, key: str) -> None:
        current_key = None
        current_widget = self._content_stack.currentWidget()
        for screen_key, screen_widget in self._screens.items():
            if screen_widget is current_widget:
                current_key = screen_key
                break
        if current_key == "pos" and key != "pos":
            pos_screen = self._screens.get("pos")
            if pos_screen is not None:
                pos_screen.leave_screen()

        widget = self._screens.get(key)
        if widget is not None:
            self._content_stack.setCurrentWidget(widget)
            self._sidebar.set_active(key)
            # Every data screen is built once and then just shown/hidden by
            # the stack, never rebuilt -- its own `showEvent` (see
            # RefreshOnChangeMixin) only requeries when something actually
            # changed while it was hidden. Reloading again here, on every
            # visit, is a cheap safety net on top of that for anything the
            # central "data changed" bus (derby.core.events) missed.
            if hasattr(widget, "reload"):
                try:
                    widget.reload()
                except Exception:
                    error_log.log_exception(*sys.exc_info())

    def _navigate_to_default(self) -> None:
        for key, _label, _icon_name, _phase, _allowed in SECTIONS:
            if key in self._screens:
                self._on_navigate(key)
                return

    def _on_lock_requested(self) -> None:
        self._idle_timer.stop()
        self.lock_requested.emit()

    # --- Esc = back (POS working page only) ------------------------------

    def keyPressEvent(self, event) -> None:
        """Esc triggers the same "back" action as the arrow/"رجوع"
        buttons -- but only when it is unambiguous: no dialog is open (a
        modal QDialog has its own event loop and never reaches this
        override at all, since it isn't this window; the activeModalWidget
        check below is a defensive backstop for any widget that is modal
        without being the active window) and focus is not inside a text
        field being edited, where Esc may have its own meaning instead.
        Overriding keyPressEvent (rather than a QShortcut, whose
        WindowShortcut context depends on this window being the platform's
        "active" window -- not guaranteed under every window manager/
        offscreen test setup) makes this fire deterministically on a
        plain key event delivered to this widget, exactly like every
        other handler here. Any key this method does not claim falls
        through to the default implementation, so no other shortcut
        (e.g. F11) is affected."""
        if event.key() == Qt.Key_Escape and self._try_handle_escape_as_back():
            event.accept()
            return
        super().keyPressEvent(event)

    def _try_handle_escape_as_back(self) -> bool:
        if QApplication.activeModalWidget() is not None:
            return False
        focus_widget = QApplication.focusWidget()
        if isinstance(focus_widget, (QLineEdit, QTextEdit, QPlainTextEdit)):
            return False
        pos_screen = self._screens.get("pos")
        if pos_screen is None:
            return False
        if self._content_stack.currentWidget() is not pos_screen:
            return False
        if not pos_screen.is_on_working_page():
            return False
        pos_screen.go_back()
        return True

    # --- window mode (maximized vs. true fullscreen) --------------------

    def apply_window_mode(self) -> None:
        """Opens (or re-applies) the main window at full screen size,
        never a fixed pixel size -- showFullScreen() if the owner turned
        on "وضع ملء الشاشة" in Settings, showMaximized() otherwise."""
        fullscreen = settings_repo.get(self._conn, "window_fullscreen", "0") == "1"
        if fullscreen:
            self.showFullScreen()
        else:
            self.showMaximized()

    def _toggle_fullscreen(self) -> None:
        fullscreen = settings_repo.get(self._conn, "window_fullscreen", "0") == "1"
        settings_repo.set_value(self._conn, "window_fullscreen", "0" if fullscreen else "1")
        self.apply_window_mode()
        settings_widget = self._screens.get("settings")
        if settings_widget is not None:
            settings_widget._general_form.reload()

    def _on_fullscreen_setting_changed(self, _fullscreen: bool) -> None:
        self.apply_window_mode()
