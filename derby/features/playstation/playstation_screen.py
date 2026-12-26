"""The PlayStation screen: one card per device (state, live elapsed timer,
provisional price, flags) plus an owner-only device management tab.

A single shared 1-second QTimer drives all cards' live labels, and only
runs while at least one session is actually running -- kept light for a
weak PC, per the spec.
"""
from __future__ import annotations

import sqlite3

from PySide2.QtCore import Qt, QTimer, Signal
from PySide2.QtWidgets import (
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from derby.core.components.badge import TONE_DANGER, TONE_DEFAULT, TONE_NEUTRAL, Badge
from derby.core.components.button_grid import ButtonGrid
from derby.core.components.rtl import align_reading_start
from derby.core.components.strip_card import StripCard
from derby.core.db import orders_repo, ps_devices_repo, ps_sessions_repo
from derby.core.i18n import ar
from derby.core.theme import icons, tokens
from derby.core.theme.tab_bar import configure_tab_widget
from derby.core.utils.money import format_egp
from derby.core.utils.screen_refresh import RefreshOnChangeMixin
from derby.features.auth import permissions
from derby.features.playstation import ps_match_service, ps_service
from derby.features.playstation.ps_adjust_start_dialog import PsAdjustStartDialog
from derby.features.playstation.ps_device_management_panel import PsDeviceManagementPanel
from derby.features.playstation.ps_matches_dialog import PsMatchesDialog, format_mmss
from derby.features.playstation.ps_prepaid_dialog import PsPrepaidDialog
from derby.features.playstation.ps_prepaid_manage_dialogs import (
    PsPrepaidCancelDialog,
    PsPrepaidTransferDialog,
)
from derby.features.pos import orders_service
from derby.features.pos.exceptions import DeviceRateNotSetError, InvalidTransitionError, SessionRunningError
from derby.features.tables.move_order_dialog import MoveOrderDialog
from derby.features.tables.table_card import fill_cards_grid


def _format_mmss_or_hmmss(total_seconds: int) -> str:
    hours, remainder = divmod(max(0, total_seconds), 3600)
    minutes, seconds = divmod(remainder, 60)
    if hours:
        return "{0:d}:{1:02d}:{2:02d}".format(hours, minutes, seconds)
    return "{0:02d}:{1:02d}".format(minutes, seconds)

_GRID_COLUMNS = 3  # Figma: 3 equal-width cards per row
_CARD_MIN_WIDTH = 300
_WATERMARK_SIZE = 88

# Strip colors per card state (Figma DeviceCard StateStrip).
_STRIP_FREE = tokens.BORDER_SUCCESS
_STRIP_RUNNING = tokens.AMBER_500
_STRIP_STOPPED = tokens.BORDER_SECONDARY
_STRIP_EXPIRED = tokens.BORDER_ERROR


def _dense(button: QPushButton) -> QPushButton:
    """Figma action buttons on a device card are 32px high (the two match
    buttons stay 40px)."""
    button.setProperty("dense", "true")
    return button


class _DeviceCard(StripCard):
    order_opened = Signal(int)
    state_changed = Signal()

    def __init__(self, conn: sqlite3.Connection, device_id: int, user: sqlite3.Row, parent: QWidget = None) -> None:
        super().__init__("deviceCard", parent)
        self.setMinimumWidth(_CARD_MIN_WIDTH)
        self.setMinimumHeight(150)
        self._conn = conn
        self._device_id = device_id
        self._user = user
        self._alarm_active = False
        self.set_watermark(icons.icon("game-controller", "dark", _WATERMARK_SIZE).pixmap(_WATERMARK_SIZE, _WATERMARK_SIZE))
        self.set_watermark_opacity(0.08)
        self._build_ui()
        self.refresh()

    def _build_ui(self) -> None:
        # Figma DeviceCard: 16px padding, 8px gaps, content aligned to the
        # reading-start edge; widgets are persistent and only shown/hidden
        # by refresh() (cheap enough for the 1-second tick).
        layout = QVBoxLayout(self)
        inset = tokens.SPACE_4 - 1  # card border is 1px
        layout.setContentsMargins(inset, inset, inset, inset)
        layout.setSpacing(tokens.SPACE_2)

        header_row = QHBoxLayout()
        header_row.setSpacing(tokens.SPACE_2)
        self._name_label = QLabel("")
        self._name_label.setProperty("role", "cardHeading")
        align_reading_start(self._name_label)
        header_row.addWidget(self._name_label, 1)
        self._state_label = Badge("", TONE_NEUTRAL)
        header_row.addWidget(self._state_label)
        layout.addLayout(header_row)

        self._elapsed_label = QLabel("")
        self._elapsed_label.setProperty("role", "cardBigNumber")
        self._elapsed_label.setAlignment(Qt.AlignCenter)
        layout.addWidget(self._elapsed_label)

        self._prepaid_countdown_label = QLabel("")
        self._prepaid_countdown_label.setProperty("role", "cardBigNumber")
        self._prepaid_countdown_label.setAlignment(Qt.AlignCenter)
        layout.addWidget(self._prepaid_countdown_label)

        self._prepaid_progress = QProgressBar()
        self._prepaid_progress.setRange(0, 1000)
        self._prepaid_progress.setTextVisible(False)
        layout.addWidget(self._prepaid_progress)

        self._price_label = QLabel("")
        self._price_label.setProperty("role", "cardPrice")
        align_reading_start(self._price_label)
        layout.addWidget(self._price_label)

        self._flags_label = QLabel("")
        self._flags_label.setProperty("role", "cardFlag")
        self._flags_label.setWordWrap(True)
        align_reading_start(self._flags_label)
        layout.addWidget(self._flags_label)

        # --- matches: two buttons + status/count line ----------------------
        # Figma: ماتش فردي | ماتش مشترك (فردي on the left), so مشترك is added
        # first (RTL puts the first widget on the right).
        matches_row = QHBoxLayout()
        matches_row.setSpacing(tokens.SPACE_2)
        self._match_multi_button = QPushButton(ar.PS_MATCH_MULTI_BUTTON)
        self._match_multi_button.clicked.connect(lambda: self._on_add_match(ps_service.MODE_MULTI))
        matches_row.addWidget(self._match_multi_button, 1)
        self._match_single_button = QPushButton(ar.PS_MATCH_SINGLE_BUTTON)
        self._match_single_button.clicked.connect(lambda: self._on_add_match(ps_service.MODE_SINGLE))
        matches_row.addWidget(self._match_single_button, 1)
        layout.addLayout(matches_row)

        self._match_status_label = QLabel("")
        self._match_status_label.setProperty("role", "cardPrice")
        self._match_status_label.setWordWrap(True)
        align_reading_start(self._match_status_label)
        layout.addWidget(self._match_status_label)
        self._match_notice_label = QLabel("")
        self._match_notice_label.setProperty("role", "success")
        align_reading_start(self._match_notice_label)
        layout.addWidget(self._match_notice_label)
        self._match_open_button = _dense(QPushButton(ar.PS_MATCHES_BUTTON))
        self._match_open_button.setProperty("variant", "primary")
        self._match_open_button.clicked.connect(self._on_open_matches)
        layout.addWidget(self._match_open_button)

        # Its own full-width row under the buttons, as in Figma.
        self._match_counts_label = QLabel("")
        self._match_counts_label.setProperty("role", "cardMeta")
        self._match_counts_label.setWordWrap(True)
        align_reading_start(self._match_counts_label)
        layout.addWidget(self._match_counts_label)

        # --- دفع مقدم actions ---------------------------------------------
        self._prepaid_ack_button = _dense(QPushButton(ar.PS_PREPAID_ACK_BUTTON))
        self._prepaid_ack_button.clicked.connect(self._on_ack_prepaid)
        self._prepaid_stop_button = _dense(QPushButton(ar.PS_PREPAID_STOP_BUTTON))
        self._prepaid_stop_button.setProperty("variant", "danger")
        self._prepaid_stop_button.clicked.connect(self._on_stop_prepaid)
        self._prepaid_extend_button = _dense(QPushButton(ar.PS_PREPAID_EXTEND_BUTTON))
        self._prepaid_extend_button.clicked.connect(self._on_extend_prepaid)
        self._prepaid_convert_button = _dense(QPushButton(ar.PS_PREPAID_CONVERT_BUTTON))
        self._prepaid_convert_button.setProperty("variant", "primary")
        self._prepaid_convert_button.clicked.connect(self._on_convert_prepaid)
        self._prepaid_transfer_button = _dense(QPushButton(ar.PS_PREPAID_TRANSFER_BUTTON))
        self._prepaid_transfer_button.clicked.connect(self._on_transfer_prepaid)
        self._prepaid_cancel_button = _dense(QPushButton(ar.PS_PREPAID_CANCEL_BUTTON))
        self._prepaid_cancel_button.setProperty("variant", "danger")
        self._prepaid_cancel_button.clicked.connect(self._on_cancel_prepaid)
        self._prepaid_actions = ButtonGrid()
        for button in (
            self._prepaid_convert_button, self._prepaid_stop_button, self._prepaid_extend_button,
            self._prepaid_ack_button, self._prepaid_transfer_button, self._prepaid_cancel_button,
        ):
            self._prepaid_actions.add_button(button)
        layout.addWidget(self._prepaid_actions)

        # --- session actions ----------------------------------------------
        self._start_single_button = _dense(QPushButton(ar.PS_START_SINGLE_BUTTON))
        self._start_single_button.clicked.connect(lambda: self._on_start(ps_service.MODE_SINGLE))
        self._start_multi_button = _dense(QPushButton(ar.PS_START_MULTI_BUTTON))
        self._start_multi_button.clicked.connect(lambda: self._on_start(ps_service.MODE_MULTI))
        self._prepaid_start_button = _dense(QPushButton(ar.PS_PREPAID_START_BUTTON))
        self._prepaid_start_button.clicked.connect(self._on_start_prepaid)
        self._switch_button = _dense(QPushButton(""))
        self._switch_button.clicked.connect(self._on_switch)
        self._stop_button = _dense(QPushButton(ar.PS_STOP_BUTTON))
        self._stop_button.setProperty("variant", "danger")
        self._stop_button.clicked.connect(self._on_stop)
        self._adjust_start_button = _dense(QPushButton(ar.PS_ADJUST_START_TITLE))
        self._adjust_start_button.clicked.connect(self._on_adjust_start)
        self._open_invoice_button = _dense(QPushButton(ar.PS_OPEN_INVOICE_BUTTON))
        self._open_invoice_button.clicked.connect(self._on_open_invoice)
        self._move_button = _dense(QPushButton(ar.TABLES_MOVE_ORDER_BUTTON))
        self._move_button.clicked.connect(self._on_move)
        self._close_empty_button = _dense(QPushButton(ar.PS_CLOSE_EMPTY_INVOICE_BUTTON))
        self._close_empty_button.clicked.connect(self._on_close_empty_invoice)
        # Registration order is the pairing order for every state (see
        # _layout_actions): running pairs open/stop and adjust/switch; a
        # stopped bill pairs open/move then single/multi; free pairs
        # single/multi and leaves the prepaid start on its own row.
        self._session_buttons = [
            self._open_invoice_button, self._stop_button, self._adjust_start_button, self._switch_button,
            self._move_button, self._start_single_button, self._start_multi_button,
            self._prepaid_start_button, self._close_empty_button,
        ]
        self._session_actions = ButtonGrid()
        for button in self._session_buttons:
            self._session_actions.add_button(button)
        layout.addWidget(self._session_actions)

        self._error_label = QLabel("")
        self._error_label.setProperty("role", "error")
        self._error_label.setWordWrap(True)
        layout.addWidget(self._error_label)
        layout.addStretch(1)

    def has_running_session(self) -> bool:
        return ps_sessions_repo.get_running_session(self._conn, self._device_id) is not None

    def has_active_matches(self) -> bool:
        return ps_match_service.rounds_repo.get_active_session(self._conn, self._device_id) is not None

    def has_active_prepaid_timer(self) -> bool:
        return ps_service.get_running_prepaid_timer(self._conn, self._device_id) is not None

    def _set_state(self, text: str, tone: str, strip: str) -> None:
        self._state_label.set_text(text)
        self._state_label.set_tone(tone)
        self.set_strip_color(strip)

    @staticmethod
    def _show_text(label: QLabel, text: str) -> None:
        label.setText(text)
        label.setVisible(bool(text))

    def refresh(self) -> None:
        """Only sets text/visibility on the persistent widgets above -- no
        widget is ever created or destroyed here, so this is cheap enough
        to call once a second from the shared timer."""
        device = ps_devices_repo.get_device(self._conn, self._device_id)
        self._name_label.setText(device["name"])
        state = ps_service.current_state(self._conn, self._device_id)
        running = state["running_session"]
        order = state["order"]

        self._match_single_button.setEnabled(device["single_match_price_piasters"] > 0)
        self._match_single_button.setToolTip(
            "" if device["single_match_price_piasters"] > 0 else ar.PS_ERROR_MATCH_PRICE_NOT_SET.format(mode=ar.PS_MODE_SINGLE_LABEL)
        )
        self._match_multi_button.setEnabled(device["multi_match_price_piasters"] > 0)
        self._match_multi_button.setToolTip(
            "" if device["multi_match_price_piasters"] > 0 else ar.PS_ERROR_MATCH_PRICE_NOT_SET.format(mode=ar.PS_MODE_MULTI_LABEL)
        )
        created = ps_match_service.sync(self._conn, self._device_id, self._user["id"], notify=False)
        match_state = ps_match_service.get_state(self._conn, self._device_id)
        if match_state is not None:
            text = ar.PS_CARD_MATCH_MODE_LABEL.format(count=match_state["count"], time=format_mmss(match_state["seconds_to_next"]))
            if match_state["pending_count"]:
                text += "\n" + ar.PS_CARD_MATCH_PENDING.format(count=match_state["pending_count"])
            self._match_status_label.setText(text)
            if created:
                self._match_notice_label.setText(ar.PS_MATCHES_ADDED_NOTICE.format(count=match_state["count"]))
                QTimer.singleShot(5000, lambda: self._match_notice_label.setText(""))
        self._match_status_label.setVisible(match_state is not None)
        self._match_notice_label.setVisible(bool(self._match_notice_label.text()) or match_state is not None)
        self._match_open_button.setVisible(match_state is not None)
        self._match_counts_label.setVisible(match_state is None)
        match_counts = ps_service.match_counts_for_order(self._conn, order["id"]) if order is not None else {
            ps_service.MODE_SINGLE: 0, ps_service.MODE_MULTI: 0,
        }
        self._match_counts_label.setText(
            ar.PS_MATCH_COUNTS_LABEL.format(
                single_count=match_counts[ps_service.MODE_SINGLE], multi_count=match_counts[ps_service.MODE_MULTI]
            )
        )

        flags = []
        if state["is_long_session"]:
            flags.append(ar.PS_FLAG_LONG_SESSION)
        if state["is_previous_day"]:
            flags.append(ar.PS_FLAG_PREVIOUS_DAY)
        self._show_text(self._flags_label, " | ".join(flags))

        prepaid = state["prepaid_timer"]
        if running is not None:
            mode_label = ar.PS_MODE_SINGLE_LABEL if running["mode"] == ps_service.MODE_SINGLE else ar.PS_MODE_MULTI_LABEL
            self._set_state(ar.PS_STATE_RUNNING.format(mode=mode_label), TONE_DEFAULT, _STRIP_RUNNING)
            total_seconds = state["elapsed_seconds"]
            hours, remainder = divmod(total_seconds, 3600)
            minutes, seconds = divmod(remainder, 60)
            self._show_text(self._elapsed_label, "{0:02d}:{1:02d}:{2:02d}".format(hours, minutes, seconds))
            self._show_text(
                self._price_label,
                ar.PS_PROVISIONAL_PRICE_LABEL.format(price=format_egp(state["provisional_price_piasters"])),
            )
            self._switch_button.setText(
                ar.PS_SWITCH_TO_MULTI_BUTTON if running["mode"] == ps_service.MODE_SINGLE else ar.PS_SWITCH_TO_SINGLE_BUTTON
            )
            self._set_buttons_visible(
                start=False, switch=True, stop=True, open_invoice=True, move=False, close_empty=False, prepaid_start=False
            )
        elif order is not None and orders_repo.list_order_items(self._conn, order["id"]):
            self._set_state(ar.PS_STATE_STOPPED_WITH_ORDER, TONE_NEUTRAL, _STRIP_STOPPED)
            self._show_text(self._elapsed_label, "")
            self._show_text(self._price_label, "")
            self._set_buttons_visible(
                start=True, switch=False, stop=False, open_invoice=True, move=True, close_empty=False,
                prepaid_start=prepaid is None,
            )
        elif order is not None:
            # A leftover order with no items left (e.g. its only ps_time
            # line was removed) -- one-click close, no approval needed.
            self._set_state(ar.PS_STATE_EMPTY_ORDER, TONE_NEUTRAL, _STRIP_STOPPED)
            self._show_text(self._elapsed_label, "")
            self._show_text(self._price_label, "")
            self._set_buttons_visible(
                start=True, switch=False, stop=False, open_invoice=False, move=False, close_empty=True,
                prepaid_start=prepaid is None,
            )
        else:
            self._set_state(ar.PS_STATE_FREE, TONE_NEUTRAL, _STRIP_FREE)
            self._show_text(self._elapsed_label, "")
            self._show_text(self._price_label, "")
            self._set_buttons_visible(
                start=True, switch=False, stop=False, open_invoice=False, move=False, close_empty=False,
                prepaid_start=prepaid is None,
            )

        if prepaid is not None and running is None:
            # A prepaid device is busy even though it has no open order:
            # say so on the card and take away every way to start another
            # session on it (the service refuses too, this is the UI half).
            self._set_state(ar.PS_STATE_PREPAID, TONE_DEFAULT, _STRIP_RUNNING)
            self._start_single_button.setVisible(False)
            self._start_multi_button.setVisible(False)
            self._prepaid_start_button.setVisible(False)

        self._refresh_prepaid_section(prepaid)
        self._layout_actions(prepaid, order)

    def _layout_actions(self, prepaid, order) -> None:
        """Pairs the visible buttons two per row in the order Figma shows
        for the current state. The open-invoice button is the primary action
        only while a session runs (Figma: default on a stopped bill)."""
        running = self._start_single_button.isHidden() and not self._stop_button.isHidden()
        variant = "primary" if running else ""
        if (self._open_invoice_button.property("variant") or "") != variant:
            self._open_invoice_button.setProperty("variant", variant)
            self._open_invoice_button.style().unpolish(self._open_invoice_button)
            self._open_invoice_button.style().polish(self._open_invoice_button)
        # Figma: on a free device "بدء Single" is the primary action.
        single_variant = "primary" if order is None else ""
        if (self._start_single_button.property("variant") or "") != single_variant:
            self._start_single_button.setProperty("variant", single_variant)
            self._start_single_button.style().unpolish(self._start_single_button)
            self._start_single_button.style().polish(self._start_single_button)
        self._session_actions.set_order(self._session_buttons)

        if prepaid is not None and prepaid["is_expired"]:
            order = [
                self._prepaid_convert_button, self._prepaid_extend_button, self._prepaid_stop_button,
                self._prepaid_ack_button, self._prepaid_transfer_button, self._prepaid_cancel_button,
            ]
        else:
            order = [
                self._prepaid_stop_button, self._prepaid_extend_button, self._prepaid_ack_button,
                self._prepaid_convert_button, self._prepaid_transfer_button, self._prepaid_cancel_button,
            ]
        self._prepaid_actions.set_order(order)
        self._prepaid_actions.setVisible(prepaid is not None)
        self._session_actions.setVisible(any(not b.isHidden() for b in self._session_buttons))

    def has_active_prepaid_alarm(self) -> bool:
        state = ps_service.current_state(self._conn, self._device_id)
        prepaid = state["prepaid_timer"]
        return prepaid is not None and prepaid["should_alarm"]

    def prepaid_device_name(self):
        prepaid = ps_service.current_state(self._conn, self._device_id)["prepaid_timer"]
        return prepaid["device_name"] if prepaid is not None else None

    def set_alarm_flash(self, on: bool) -> None:
        """Toggled every second by the screen's own timer while this
        card's prepaid timer is expired and unacknowledged: the card stays
        red (Figma PrepaidExpired) and blinks back to white on the "off"
        beat. A plain boolean flip, no extra state beyond `_alarm_active`."""
        self.setProperty("prepaidAlarm", "true" if on else "false")
        self.setProperty("flashOff", "true" if (self._alarm_active and not on) else "false")
        self.style().unpolish(self)
        self.style().polish(self)

    def _refresh_prepaid_section(self, prepaid) -> None:
        if prepaid is None:
            self._alarm_active = False
            self.setProperty("prepaidExpired", "false")
            self.set_alarm_flash(False)
            self._prepaid_countdown_label.setVisible(False)
            self._prepaid_progress.setVisible(False)
            for button in (
                self._prepaid_ack_button, self._prepaid_stop_button, self._prepaid_extend_button,
                self._prepaid_convert_button, self._prepaid_transfer_button, self._prepaid_cancel_button,
            ):
                button.setVisible(False)
            return

        mode_label = ar.PS_MODE_SINGLE_LABEL if prepaid["mode"] == ps_service.MODE_SINGLE else ar.PS_MODE_MULTI_LABEL
        self._prepaid_countdown_label.setVisible(True)
        self._prepaid_progress.setVisible(True)
        self._prepaid_ack_button.setVisible(prepaid["should_alarm"])
        self._prepaid_stop_button.setVisible(True)
        self._prepaid_extend_button.setVisible(True)
        self._prepaid_convert_button.setVisible(prepaid["is_expired"])
        self._prepaid_transfer_button.setVisible(True)
        self._prepaid_cancel_button.setVisible(True)

        self._alarm_active = bool(prepaid["should_alarm"])
        self.setProperty("prepaidExpired", "true" if prepaid["is_expired"] else "false")
        if prepaid["is_expired"]:
            self._set_state(
                "{0} — {1}".format(ar.PS_PREPAID_STATE_RUNNING.format(mode=mode_label), ar.PS_PREPAID_STATE_EXPIRED),
                TONE_DANGER,
                _STRIP_EXPIRED,
            )
            self._prepaid_countdown_label.setProperty("role", "cardBigNumberError")
            self._prepaid_countdown_label.setText(
                ar.PS_PREPAID_OVERTIME_LABEL.format(time=_format_mmss_or_hmmss(prepaid["overtime_seconds"]))
            )
            self._prepaid_progress.setValue(1000)
        else:
            self._set_state(ar.PS_PREPAID_STATE_RUNNING.format(mode=mode_label), TONE_DEFAULT, _STRIP_RUNNING)
            self._prepaid_countdown_label.setProperty("role", "cardBigNumber")
            self._prepaid_countdown_label.setText(
                ar.PS_PREPAID_REMAINING_LABEL.format(time=_format_mmss_or_hmmss(prepaid["remaining_seconds"]))
            )
            planned_seconds = max(1, prepaid["planned_minutes"] * 60)
            elapsed_fraction = 1.0 - (prepaid["remaining_seconds"] / float(planned_seconds))
            self._prepaid_progress.setValue(int(max(0.0, min(1.0, elapsed_fraction)) * 1000))
        for widget in (self._prepaid_countdown_label, self):
            widget.style().unpolish(widget)
            widget.style().polish(widget)
        if not prepaid["should_alarm"]:
            # Stays off once silenced ("تم") or while still counting down
            # -- only the screen's own 1-second tick (see PlaystationScreen
            # ._tick) turns it ON, by flipping it every tick while active.
            self.set_alarm_flash(False)

    def _set_buttons_visible(
        self, start: bool, switch: bool, stop: bool, open_invoice: bool, move: bool, close_empty: bool, prepaid_start: bool
    ) -> None:
        self._start_single_button.setVisible(start)
        self._start_multi_button.setVisible(start)
        self._prepaid_start_button.setVisible(start and prepaid_start)
        self._switch_button.setVisible(switch)
        self._stop_button.setVisible(stop)
        self._adjust_start_button.setVisible(stop)  # only meaningful while a session is running
        self._open_invoice_button.setVisible(open_invoice)
        self._move_button.setVisible(move)
        self._close_empty_button.setVisible(close_empty)

    def _on_start(self, mode: str) -> None:
        self._error_label.setText("")
        try:
            ps_service.start_session(self._conn, self._device_id, mode, self._user["id"])
        except (DeviceRateNotSetError, SessionRunningError) as error:
            self._error_label.setText(str(error))
            return
        self.refresh()
        self.state_changed.emit()

    def _on_start_prepaid(self) -> None:
        self._error_label.setText("")
        dialog = PsPrepaidDialog(self._conn, self._device_id, self._user, is_extend=False, parent=self)
        if dialog.exec_() == QDialog.Accepted:
            self.refresh()
            self.state_changed.emit()

    def _on_extend_prepaid(self) -> None:
        self._error_label.setText("")
        dialog = PsPrepaidDialog(self._conn, self._device_id, self._user, is_extend=True, parent=self)
        if dialog.exec_() == QDialog.Accepted:
            self.refresh()
            self.state_changed.emit()

    def _on_stop_prepaid(self) -> None:
        self._error_label.setText("")
        try:
            ps_service.stop_prepaid_session(self._conn, self._device_id, self._user)
        except InvalidTransitionError as error:
            self._error_label.setText(str(error))
            return
        self.set_alarm_flash(False)
        self.refresh()
        self.state_changed.emit()

    def _on_convert_prepaid(self) -> None:
        self._error_label.setText("")
        try:
            ps_service.convert_prepaid_to_hourly(self._conn, self._device_id, self._user)
        except (DeviceRateNotSetError, SessionRunningError, InvalidTransitionError) as error:
            self._error_label.setText(str(error))
            return
        self.set_alarm_flash(False)
        self.refresh()
        self.state_changed.emit()

    def _on_transfer_prepaid(self) -> None:
        self._error_label.setText("")
        dialog = PsPrepaidTransferDialog(self._conn, self._device_id, self._user, parent=self)
        if dialog.exec_() == QDialog.Accepted:
            self.set_alarm_flash(False)
            self.refresh()
            self.state_changed.emit()

    def _on_cancel_prepaid(self) -> None:
        self._error_label.setText("")
        dialog = PsPrepaidCancelDialog(self._conn, self._device_id, self._user, parent=self)
        if dialog.exec_() == QDialog.Accepted:
            self.set_alarm_flash(False)
            self.refresh()
            self.state_changed.emit()

    def _on_ack_prepaid(self) -> None:
        self._error_label.setText("")
        try:
            ps_service.acknowledge_prepaid_alarm(self._conn, self._device_id, self._user)
        except InvalidTransitionError as error:
            self._error_label.setText(str(error))
            return
        self.set_alarm_flash(False)
        self.refresh()
        self.state_changed.emit()

    def _on_open_matches(self) -> None:
        # Parented to the main window, not to this card: a bus refresh
        # rebuilds the cards and would destroy a dialog that is their child.
        dialog = PsMatchesDialog(self._conn, self._device_id, self._user, parent=self.window())
        dialog.exec_()
        self.refresh()
        self.state_changed.emit()

    def _on_add_match(self, mode: str) -> None:
        """ماتش فردي / مشترك: starts matches mode (match #1 at once) or, if
        it already runs, only switches the price type of future matches."""
        self._error_label.setText("")
        try:
            ps_match_service.start_matches(self._conn, self._device_id, mode, self._user)
        except (DeviceRateNotSetError, SessionRunningError) as error:
            self._error_label.setText(str(error))
            return
        self.refresh()
        self.state_changed.emit()

    def _on_switch(self) -> None:
        self._error_label.setText("")
        running = ps_sessions_repo.get_running_session(self._conn, self._device_id)
        if running is None:
            return
        new_mode = ps_service.MODE_MULTI if running["mode"] == ps_service.MODE_SINGLE else ps_service.MODE_SINGLE
        try:
            ps_service.switch_mode(self._conn, self._device_id, new_mode, self._user["id"])
        except DeviceRateNotSetError as error:
            self._error_label.setText(str(error))
            return
        self.refresh()
        self.state_changed.emit()

    def _on_stop(self) -> None:
        ps_service.stop_session(self._conn, self._device_id, self._user["id"])
        self.refresh()
        self.state_changed.emit()

    def _on_adjust_start(self) -> None:
        dialog = PsAdjustStartDialog(self._conn, self._device_id, self._user, parent=self)
        if dialog.exec_() == QDialog.Accepted:
            self.refresh()

    def _on_open_invoice(self) -> None:
        order = orders_repo.get_open_order_for_device(self._conn, self._device_id)
        if order is not None:
            self.order_opened.emit(order["id"])

    def _on_close_empty_invoice(self) -> None:
        order = orders_repo.get_open_order_for_device(self._conn, self._device_id)
        if order is not None:
            orders_service.cancel(self._conn, order["id"], self._user)
            self.refresh()
            self.state_changed.emit()

    def _on_move(self) -> None:
        order = orders_repo.get_open_order_for_device(self._conn, self._device_id)
        if order is None:
            return
        dialog = MoveOrderDialog(self._conn, order["id"], self._user, parent=self)
        if dialog.exec_() == QDialog.Accepted:
            self.refresh()
            self.state_changed.emit()


class PlaystationScreen(RefreshOnChangeMixin, QWidget):
    order_opened = Signal(int)

    def __init__(self, conn: sqlite3.Connection, user: sqlite3.Row, parent: QWidget = None) -> None:
        super().__init__(parent)
        self._conn = conn
        self._user = user
        self._cards = {}
        self._flash_on = False

        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self._tick)

        self._build_ui()
        self.reload()
        self._init_refresh_on_change()

    def _build_ui(self) -> None:
        # Figma 08 PlayStation: 24px page padding, 16px between blocks.
        layout = QVBoxLayout(self)
        layout.setContentsMargins(tokens.SPACE_6, tokens.SPACE_6, tokens.SPACE_6, 0)
        layout.setSpacing(tokens.SPACE_4)
        title = QLabel(ar.PS_TITLE)
        title.setProperty("role", "pageTitle")
        layout.addWidget(title)

        tabs = QTabWidget()
        configure_tab_widget(tabs)
        tabs.addTab(self._build_grid_tab(), ar.PS_GRID_TAB)
        if permissions.manage_ps_devices(self._user["role"]):
            self._management_panel = PsDeviceManagementPanel(self._conn, self._user)
            self._management_panel.devices_changed.connect(self.reload)
            tabs.addTab(self._management_panel, ar.PS_MANAGE_TAB)
        layout.addWidget(tabs, 1)

    def _build_grid_tab(self) -> QWidget:
        # Cards sit in a scrollable grid: three equal-width columns, and a
        # row is as tall as its tallest card (QGridLayout gives every cell
        # of a row the same height).
        tab = QWidget()
        outer = QVBoxLayout(tab)
        outer.setContentsMargins(0, tokens.SPACE_4, 0, 0)
        scroll_area = QScrollArea()
        scroll_area.setWidgetResizable(True)
        scroll_area.setFrameShape(QFrame.NoFrame)
        self._cards_host = QWidget()
        host_layout = QVBoxLayout(self._cards_host)
        host_layout.setContentsMargins(0, 0, 0, tokens.SPACE_6)
        self._cards_layout = QGridLayout()
        self._cards_layout.setSpacing(tokens.SPACE_4)
        host_layout.addLayout(self._cards_layout)
        host_layout.addStretch(1)
        scroll_area.setWidget(self._cards_host)
        scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._scroll_area = scroll_area
        outer.addWidget(scroll_area)
        return tab

    def reload(self) -> None:
        while self._cards_layout.count():
            item = self._cards_layout.takeAt(0)
            if item.widget():
                item.widget().hide()
                item.widget().deleteLater()
        self._cards = {}
        for device in ps_devices_repo.list_devices(self._conn, active_only=True):
            card = _DeviceCard(self._conn, device["id"], self._user, parent=self)
            card.order_opened.connect(self.order_opened.emit)
            card.state_changed.connect(self._update_timer_state)
            self._cards[device["id"]] = card
        fill_cards_grid(self._cards_layout, list(self._cards.values()), _GRID_COLUMNS)
        self._update_timer_state()

    def _tick(self) -> None:
        self._flash_on = not self._flash_on
        for card in self._cards.values():
            card.refresh()
            if card.has_active_prepaid_alarm():
                card.set_alarm_flash(self._flash_on)
        self._update_timer_state()

    def _update_timer_state(self) -> None:
        any_running = any(
            card.has_running_session() or card.has_active_prepaid_timer() or card.has_active_matches()
            for card in self._cards.values()
        )
        if any_running and not self._timer.isActive():
            self._timer.start()
        elif not any_running and self._timer.isActive():
            self._timer.stop()
