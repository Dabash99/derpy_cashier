"""The right-hand navigation list. Hides sections the current role can't use."""
from __future__ import annotations

from PySide2.QtCore import QSize, Qt, Signal
from PySide2.QtWidgets import QFrame, QPushButton, QScrollArea, QVBoxLayout, QWidget

from derby.core.i18n import ar
from derby.core.theme import icons, tokens
from derby.core.theme.styled import enable_styled_background
from derby.features.auth import permissions


def _everyone(_role: str) -> bool:
    return True


# (key, label, icon name in assets/brand/icons, phase-if-not-built-yet, permission check)
# Icons are the Figma set (tools/render_figma_icons.py). "daily_stats"
# (الرئيسية) is first on purpose: it is the default landing route for every
# role. Order and labels follow the Figma sidebar exactly.
SECTIONS = [
    ("daily_stats", ar.SIDEBAR_HOME, "home-01", None, _everyone),
    ("menu", ar.SIDEBAR_MENU, "coffee-01", None, permissions.can_manage_menu),
    ("pos", ar.SIDEBAR_CASHIER, "shopping-cart-01", None, permissions.use_pos),
    ("tables", ar.SIDEBAR_TABLES, "dining-table", None, permissions.view_tables),
    ("sales_log", ar.SIDEBAR_SALES_LOG, "invoice-01", None, permissions.view_sales_today),
    ("playstation", ar.SIDEBAR_PLAYSTATION, "game-controller", None, permissions.use_ps),
    ("inventory", ar.SIDEBAR_INVENTORY, "package", None, permissions.manage_inventory),
    ("drawer", ar.SIDEBAR_DRAWER, "safe", None, permissions.view_drawer),
    ("expenses", ar.SIDEBAR_EXPENSES, "wallet-01", None, permissions.can_access_expenses),
    ("supplies", ar.SIDEBAR_SUPPLIES, "shopping-basket-03", None, permissions.view_supplies),
    ("reports", ar.SIDEBAR_REPORTS, "chart", None, permissions.can_access_reports),
    ("customers", ar.SIDEBAR_CUSTOMERS, "user-multiple", None, permissions.view_customers),
    ("shifts_employees", ar.SIDEBAR_SHIFTS_EMPLOYEES, "calendar-03", None, permissions.view_shift_report),
    ("audit_log", ar.SIDEBAR_AUDIT_LOG, "lock-key", None, permissions.view_audit_log),
    ("settings", ar.SIDEBAR_SETTINGS, "settings-01", None, permissions.can_access_settings),
]


class Sidebar(QWidget):
    navigate = Signal(str)

    def __init__(self, role: str, parent: QWidget = None) -> None:
        super().__init__(parent)
        self.setObjectName("Sidebar")
        enable_styled_background(self)
        self._buttons = {}

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # A plain QVBoxLayout here has no way to shrink once its buttons'
        # combined natural height no longer fits the window -- Qt's
        # layout engine responds to that deficit by overlapping items
        # rather than scrolling (confirmed: at 1024x680 with every
        # section enabled, button N+1 starts before button N ends). A
        # scroll area, same pattern as the PlayStation cards and Reports
        # sections, scrolls instead.
        scroll_area = QScrollArea()
        scroll_area.setWidgetResizable(True)
        scroll_area.setFrameShape(QFrame.NoFrame)
        scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        # Wheel-scrollable if the window is ever too short, but no visible bar:
        # the design has none and at 768px the 15 items fit without it.
        scroll_area.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll_area.setObjectName("SidebarScrollArea")

        host = QWidget()
        host.setObjectName("SidebarScrollHost")
        layout = QVBoxLayout(host)
        layout.setContentsMargins(tokens.SIDEBAR_PADDING_X, 0, tokens.SIDEBAR_PADDING_X, tokens.SPACE_3)
        layout.setSpacing(tokens.SIDEBAR_ITEM_GAP)

        for key, label, icon_name, _phase, allowed in SECTIONS:
            if not allowed(role):
                continue
            button = QPushButton(label)
            # Cream icon on the black sidebar; the active item swaps to the
            # "action" variant in set_active().
            button.setIcon(icons.icon(icon_name, variant="light"))
            button.setIconSize(QSize(tokens.ICON_SIZE, tokens.ICON_SIZE))
            button.setCursor(Qt.PointingHandCursor)
            button.setProperty("iconName", icon_name)
            button.clicked.connect(lambda _checked=False, k=key: self.navigate.emit(k))
            layout.addWidget(button)
            self._buttons[key] = button

        layout.addStretch(1)
        scroll_area.setWidget(host)
        # Fixed 240px like the Figma sidebar. The scroll area only matters if
        # the window is ever shorter than the 15 items (min height is 768).
        self.setFixedWidth(tokens.SIDEBAR_WIDTH)
        outer.addWidget(scroll_area)

    def set_active(self, key: str) -> None:
        for button_key, button in self._buttons.items():
            is_active = button_key == key
            button.setProperty("active", "true" if is_active else "false")
            button.setIcon(icons.icon(button.property("iconName"), variant="action" if is_active else "light"))
            button.style().unpolish(button)
            button.style().polish(button)
