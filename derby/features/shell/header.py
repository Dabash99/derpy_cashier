"""Top block of the sidebar: cafe name, current user + role, and the manual
lock button.

The Figma shell has no top bar -- the sidebar starts with the brand name --
so this is no longer a full-width header. The user line and lock button are
not drawn in the design but are existing behaviour, so they live here in the
brand block instead of being dropped.
"""
from __future__ import annotations

from PySide2.QtCore import QSize, Qt, Signal
from PySide2.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from derby.core.db.users_repo import ROLE_OWNER
from derby.core.i18n import ar
from derby.core.theme import icons, tokens
from derby.core.theme.styled import enable_styled_background


class Header(QWidget):
    lock_requested = Signal()

    def __init__(self, cafe_name: str, user_name: str, role: str, parent: QWidget = None) -> None:
        super().__init__(parent)
        self.setObjectName("Header")
        enable_styled_background(self)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(
            tokens.SIDEBAR_PADDING_X, tokens.SIDEBAR_PADDING_Y, tokens.SIDEBAR_PADDING_X, tokens.SPACE_3
        )
        layout.setSpacing(tokens.SPACE_2)

        # RTL: the first widget sits on the right edge, as in the design.
        text_column = QVBoxLayout()
        text_column.setSpacing(0)

        self._cafe_name_label = QLabel(cafe_name or ar.LOGIN_BRAND_NAME)
        self._cafe_name_label.setProperty("role", "sidebarBrand")
        text_column.addWidget(self._cafe_name_label)

        role_label = ar.HEADER_USER_ROLE_OWNER if role == ROLE_OWNER else ar.HEADER_USER_ROLE_CASHIER
        self._user_label = QLabel("{0} — {1}".format(user_name, role_label))
        self._user_label.setProperty("role", "sidebarUser")
        text_column.addWidget(self._user_label)
        layout.addLayout(text_column, 1)

        lock_button = QPushButton()
        lock_button.setProperty("variant", "sidebarIcon")
        lock_button.setIcon(icons.icon("lock", variant="light"))
        lock_button.setIconSize(QSize(20, 20))
        lock_button.setToolTip(ar.HEADER_LOCK_BUTTON)
        lock_button.setCursor(Qt.PointingHandCursor)
        lock_button.clicked.connect(self.lock_requested.emit)
        layout.addWidget(lock_button, 0, Qt.AlignTop)
