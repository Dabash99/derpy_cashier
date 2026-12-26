"""PIN-only login screen. No username: the PIN itself identifies the user.

Accepts digits both from the on-screen keypad buttons and from a physical
keyboard, since the cashier PC may or may not have a touchscreen.
"""
from __future__ import annotations

import sqlite3

from PySide2.QtCore import QRegExp, QSize, Qt, QTimer, Signal
from PySide2.QtGui import QRegExpValidator
from PySide2.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from derby.core import audit_service
from derby.core.db import settings_repo, users_repo
from derby.core.i18n import ar
from derby.core.theme import icons, tokens
from derby.features.auth import lockout
from derby.features.auth.pin_dots import PinDots

MAX_PIN_LENGTH = 6

# Figma LoginCard sizes (KeypadKey size is in the stylesheet).
CARD_WIDTH = 420
CARD_PADDING = 40
# Keypad keys that are icons rather than digits (rendered by
# tools/render_figma_icons.py; the glyphs U+232B/U+2713 are missing from
# Cairo and not guaranteed by every Windows font fallback).
KEY_BACKSPACE = "backspace"
KEY_ENTER = "enter"


class LoginScreen(QWidget):
    login_succeeded = Signal(object)  # sqlite3.Row of the logged-in user

    def __init__(self, conn: sqlite3.Connection, parent: QWidget = None) -> None:
        super().__init__(parent)
        self._conn = conn
        self._build_ui()
        self._lock_timer = QTimer(self)
        self._lock_timer.setInterval(1000)
        self._lock_timer.timeout.connect(self._refresh_lock_state)
        self._refresh_lock_state()

    def _build_ui(self) -> None:
        # Figma 03 Auth / Login: a 420px white card centred on the
        # secondary surface. The line edit below still holds the typed PIN
        # (physical keyboard + tests), it is just not drawn -- PinDots shows
        # progress instead.
        self.setObjectName("LoginScreen")
        self.setAttribute(Qt.WA_StyledBackground, True)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setAlignment(Qt.AlignCenter)

        card = QFrame()
        card.setProperty("variant", "authCard")
        card.setFixedWidth(CARD_WIDTH)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(CARD_PADDING, CARD_PADDING, CARD_PADDING, CARD_PADDING)
        layout.setSpacing(tokens.SPACE_5)
        layout.setAlignment(Qt.AlignHCenter)
        outer.addWidget(card)

        brand = QHBoxLayout()
        brand.setSpacing(tokens.SPACE_3)
        brand.setAlignment(Qt.AlignCenter)
        brand_name = QLabel(settings_repo.get(self._conn, "cafe_name", "") or ar.LOGIN_BRAND_NAME)
        brand_name.setProperty("role", "brand")
        mark = QLabel()
        mark.setProperty("variant", "brandMark")
        mark.setFixedSize(41, 48)
        mark.setAlignment(Qt.AlignCenter)
        mark.setPixmap(icons.icon("game-controller", "dark", 24).pixmap(28, 28))
        # RTL: first widget sits on the right, so the mark is added first
        # and the name follows on its left, as in the design.
        brand.addWidget(mark)
        brand.addWidget(brand_name)
        layout.addLayout(brand)

        prompt = QLabel(ar.LOGIN_ENTER_PIN)
        prompt.setProperty("role", "pinPrompt")
        prompt.setAlignment(Qt.AlignCenter)
        layout.addWidget(prompt)

        self._pin_dots = PinDots(MAX_PIN_LENGTH)
        layout.addWidget(self._pin_dots, 0, Qt.AlignHCenter)

        # Not in the layout (it would add a gap): a 1px child of the card
        # that still takes keyboard focus.
        self._pin_display = QLineEdit(card)
        self._pin_display.setEchoMode(QLineEdit.Password)
        self._pin_display.setValidator(QRegExpValidator(QRegExp(r"\d{{0,{0}}}".format(MAX_PIN_LENGTH))))
        self._pin_display.setMaxLength(MAX_PIN_LENGTH)
        self._pin_display.returnPressed.connect(self._on_login_clicked)
        self._pin_display.textChanged.connect(lambda text: self._pin_dots.set_filled(len(text)))
        self._pin_display.setGeometry(0, 0, 1, 1)
        self._pin_display.setStyleSheet("border: none; background: transparent; color: transparent;")

        # A numeric keypad reads 1-2-3 from the left even in an RTL app
        # (Figma draws it that way), so this block is forced LTR.
        keypad = QWidget()
        keypad.setObjectName("LoginKeypad")
        keypad.setAttribute(Qt.WA_StyledBackground, True)
        keypad.setLayoutDirection(Qt.LeftToRight)
        keypad_layout = QGridLayout(keypad)
        keypad_layout.setContentsMargins(0, 0, 0, 0)
        keypad_layout.setSpacing(tokens.SPACE_2)
        keys = [
            ("1", 0, 0), ("2", 0, 1), ("3", 0, 2),
            ("4", 1, 0), ("5", 1, 1), ("6", 1, 2),
            ("7", 2, 0), ("8", 2, 1), ("9", 2, 2),
            (KEY_BACKSPACE, 3, 0), ("0", 3, 1), (KEY_ENTER, 3, 2),
        ]
        self._login_button = None
        for label, row, col in keys:
            button = QPushButton("" if label in (KEY_BACKSPACE, KEY_ENTER) else label)
            if label in (KEY_BACKSPACE, KEY_ENTER):
                button.setIcon(icons.icon("delete-left" if label == KEY_BACKSPACE else "check-mark", "dark", 24))
                button.setIconSize(QSize(24, 24))
            button.setProperty("variant", "keypad")
            button.setFocusPolicy(Qt.NoFocus)
            if label == KEY_BACKSPACE:
                button.clicked.connect(self._backspace)
            elif label == KEY_ENTER:
                button.clicked.connect(self._on_login_clicked)
                self._login_button = button
            else:
                button.clicked.connect(lambda _checked=False, d=label: self._append_digit(d))
            keypad_layout.addWidget(button, row, col)
        layout.addWidget(keypad, 0, Qt.AlignHCenter)

        self._error_label = QLabel("")
        self._error_label.setProperty("role", "error")
        self._error_label.setAlignment(Qt.AlignCenter)
        self._error_label.setWordWrap(True)
        self._error_label.hide()  # takes no space until there is a message
        layout.addWidget(self._error_label)

    def _set_error(self, text: str) -> None:
        self._error_label.setText(text)
        self._error_label.setVisible(bool(text))

    def _backspace(self) -> None:
        self._pin_display.setText(self._pin_display.text()[:-1])

    def _append_digit(self, digit: str) -> None:
        if len(self._pin_display.text()) < MAX_PIN_LENGTH:
            self._pin_display.setText(self._pin_display.text() + digit)

    def _on_login_clicked(self) -> None:
        remaining = lockout.get_lock_remaining(self._conn)
        if remaining is not None:
            self._show_lock_message(remaining)
            return

        pin = self._pin_display.text()
        if not users_repo.has_any_users(self._conn):
            self._set_error(ar.LOGIN_ERROR_NO_ACTIVE_USERS)
            return

        user = users_repo.find_active_user_by_pin(self._conn, pin)
        if user is None:
            audit_service.log(self._conn, "login_failed", summary_ar="محاولة دخول برقم سري خاطئ", severity=audit_service.SEVERITY_WARNING)
            lockout.record_failed_attempt(self._conn)
            self._pin_display.clear()
            remaining_after = lockout.get_lock_remaining(self._conn)
            if remaining_after is not None:
                self._show_lock_message(remaining_after)
            else:
                self._set_error(ar.LOGIN_ERROR_WRONG_PIN)
            return

        lockout.reset_failed_attempts(self._conn)
        audit_service.log(self._conn, "login", user=user, entity_type="user", entity_id=user["id"], summary_ar="تسجيل دخول: {0}".format(user["name"]))
        self._pin_display.clear()
        self._set_error("")
        self.login_succeeded.emit(user)

    def _show_lock_message(self, remaining) -> None:
        total_seconds = max(0, int(remaining.total_seconds()))
        minutes, seconds = divmod(total_seconds, 60)
        self._set_error(ar.LOGIN_ERROR_LOCKED.format(minutes=minutes, seconds=seconds))
        self._login_button.setEnabled(False)
        if not self._lock_timer.isActive():
            self._lock_timer.start()

    def _refresh_lock_state(self) -> None:
        remaining = lockout.get_lock_remaining(self._conn)
        if remaining is None:
            self._lock_timer.stop()
            self._login_button.setEnabled(True)
            if self._error_label.text().startswith(ar.LOGIN_ERROR_LOCKED.split("{")[0]):
                self._set_error("")
        else:
            self._show_lock_message(remaining)

    def showEvent(self, event) -> None:  # noqa: N802 (Qt override)
        super().showEvent(event)
        self._pin_display.clear()
        self._pin_display.setFocus()
        self._refresh_lock_state()
