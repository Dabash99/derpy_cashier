"""Non-blocking banner at the top of the main window: one row per
PlayStation prepaid timer that has expired and not yet been
acknowledged, visible from ANY screen (the cashier may be on the POS
screen when the alarm fires). Driven by AppController's own 1-second
scheduler (see app.py) -- this widget only renders whatever list of
{device_id, device_name} it is handed, it runs no timer of its own.
"""
from __future__ import annotations

import sqlite3

from PySide2.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from derby.core.i18n import ar
from derby.core.theme.styled import enable_styled_background
from derby.features.playstation import ps_alarm_sound, ps_service
from derby.features.playstation.ps_prepaid_dialog import PsPrepaidDialog
from derby.features.pos.exceptions import DeviceRateNotSetError, InvalidTransitionError, SessionRunningError


class PrepaidAlarmBanner(QWidget):
    def __init__(self, conn: sqlite3.Connection, user: sqlite3.Row, parent: QWidget = None) -> None:
        super().__init__(parent)
        self.setObjectName("PrepaidAlarmBanner")
        self.setProperty("variant", "banner")
        enable_styled_background(self)
        self._conn = conn
        self._user = user
        self._shown_device_ids = ()
        self._rows_layout = QVBoxLayout(self)
        self._rows_layout.setContentsMargins(12, 8, 12, 8)
        self._rows_layout.setSpacing(4)
        self.setVisible(False)

    def set_alarming_devices(self, devices) -> None:
        """`devices` is a list of {"device_id": int, "device_name": str}
        -- called every tick by AppController, purely from its in-memory
        cache, so this stays cheap. Rows are only rebuilt when the actual
        set of alarming devices changes, not on every tick."""
        device_ids = tuple(sorted(d["device_id"] for d in devices))
        if device_ids == self._shown_device_ids:
            return
        self._shown_device_ids = device_ids
        while self._rows_layout.count():
            item = self._rows_layout.takeAt(0)
            if item.widget():
                item.widget().hide()
                item.widget().deleteLater()
        for device in devices:
            self._rows_layout.addWidget(self._build_row(device["device_id"], device["device_name"]))
        self.setVisible(bool(devices))

    def _build_row(self, device_id: int, device_name: str) -> QWidget:
        row = QWidget()
        layout = QHBoxLayout(row)
        text_label = QLabel(ar.PS_PREPAID_ALARM_BANNER_TEXT.format(device=device_name))
        text_label.setProperty("role", "error")
        layout.addWidget(text_label)

        ack_button = QPushButton(ar.PS_PREPAID_ACK_BUTTON)
        ack_button.clicked.connect(lambda _c=False, d=device_id: self._on_ack(d))
        layout.addWidget(ack_button)

        stop_button = QPushButton(ar.PS_PREPAID_STOP_BUTTON)
        stop_button.setProperty("danger", "true")
        stop_button.clicked.connect(lambda _c=False, d=device_id: self._on_stop(d))
        layout.addWidget(stop_button)

        extend_button = QPushButton(ar.PS_PREPAID_EXTEND_BUTTON)
        extend_button.clicked.connect(lambda _c=False, d=device_id: self._on_extend(d))
        layout.addWidget(extend_button)

        convert_button = QPushButton(ar.PS_PREPAID_CONVERT_BUTTON)
        convert_button.setProperty("variant", "primary")
        convert_button.clicked.connect(lambda _c=False, d=device_id: self._on_convert(d))
        layout.addWidget(convert_button)

        return row

    def _on_ack(self, device_id: int) -> None:
        ps_alarm_sound.stop()
        try:
            ps_service.acknowledge_prepaid_alarm(self._conn, device_id, self._user)
        except InvalidTransitionError:
            pass

    def _on_stop(self, device_id: int) -> None:
        ps_alarm_sound.stop()
        try:
            ps_service.stop_prepaid_session(self._conn, device_id, self._user)
        except InvalidTransitionError:
            pass

    def _on_extend(self, device_id: int) -> None:
        ps_alarm_sound.stop()
        dialog = PsPrepaidDialog(self._conn, device_id, self._user, is_extend=True, parent=self)
        dialog.exec_()

    def _on_convert(self, device_id: int) -> None:
        ps_alarm_sound.stop()
        try:
            ps_service.convert_prepaid_to_hourly(self._conn, device_id, self._user)
        except (DeviceRateNotSetError, SessionRunningError, InvalidTransitionError):
            pass
