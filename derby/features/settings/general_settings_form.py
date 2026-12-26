"""The plain key/value settings fields (not users, not update-check)."""
from __future__ import annotations

import re
import sqlite3

from PySide2.QtCore import Qt, Signal
from PySide2.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from derby.core import audit_service
from derby.core.components.field import LabeledField
from derby.core.db import settings_repo
from derby.core.events import bus
from derby.core.i18n import ar
from derby.core.theme import tokens
from derby.features.playstation import ps_alarm_catalog, ps_alarm_sound

_CLOSE_TIME_PATTERN = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")
_BROWSE_SENTINEL = "__browse__"
_AUDITED_KEYS = (
    ("cafe_name", ar.SETTINGS_CAFE_NAME_LABEL),
    ("business_close_time", ar.SETTINGS_CLOSE_TIME_LABEL),
    ("ps_min_minutes", ar.SETTINGS_PS_MIN_MINUTES_LABEL),
    ("rounding_step_egp", ar.SETTINGS_ROUNDING_STEP_LABEL),
    ("auto_lock_minutes", ar.SETTINGS_AUTO_LOCK_LABEL),
    ("ps_alarm_sound_enabled", ar.SETTINGS_PS_ALARM_SOUND_LABEL),
    ("ps_prewarn_minutes", ar.SETTINGS_PS_PREWARN_MINUTES_LABEL),
    ("ps_alarm_repeat_seconds", ar.SETTINGS_PS_ALARM_REPEAT_SECONDS_LABEL),
    ("ps_alarm_sound", ar.SETTINGS_PS_ALARM_SOUND_FILE_LABEL),
    ("ps_alarm_volume", ar.SETTINGS_PS_ALARM_VOLUME_LABEL),
)


class GeneralSettingsForm(QWidget):
    saved = Signal()
    fullscreen_toggled = Signal(bool)

    def __init__(self, conn: sqlite3.Connection, user: sqlite3.Row = None, parent: QWidget = None) -> None:
        super().__init__(parent)
        self._conn = conn
        self._user = user
        self._build_ui()
        self.reload()

    def _build_ui(self) -> None:
        # Figma 17 Settings / General: two white 20px-padded cards (the
        # general fields; "التنبيه والقفل"), then a full-width save button.
        # Every control of the alert card is backed by an existing settings
        # key (ps_prewarn_minutes, ps_alarm_repeat_seconds, ps_alarm_sound,
        # ps_alarm_volume, auto_lock_minutes), so nothing is hidden.
        page = QVBoxLayout(self)
        page.setContentsMargins(0, 0, 0, 0)
        page.setSpacing(tokens.SPACE_3)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        page.addWidget(scroll, 1)
        content = QWidget()
        content.setProperty("variant", "plain")
        scroll.setWidget(content)
        outer = QVBoxLayout(content)
        outer.setContentsMargins(0, tokens.SPACE_4, tokens.SPACE_2, tokens.SPACE_4)
        outer.setSpacing(tokens.SPACE_4)
        self._loading = False

        general_card, general_layout = self._make_card()
        general_layout.addWidget(self._card_heading(ar.SETTINGS_GENERAL_CARD_TITLE, ar.SETTINGS_GENERAL_CARD_DESC))
        grid = QGridLayout()
        grid.setHorizontalSpacing(tokens.SPACE_3)
        grid.setVerticalSpacing(tokens.SPACE_3)
        grid.setColumnStretch(2, 1)  # fields keep FIELD_WIDTH; the spare room stays empty

        self._cafe_name_input = QLineEdit()
        grid.addWidget(LabeledField(ar.SETTINGS_CAFE_NAME_LABEL, self._cafe_name_input), 0, 0)
        self._close_time_input = QLineEdit()
        self._close_time_input.setPlaceholderText("23:59")
        grid.addWidget(LabeledField(ar.SETTINGS_CLOSE_TIME_LABEL, self._close_time_input), 0, 1)
        self._ps_min_minutes_input = QSpinBox()
        self._ps_min_minutes_input.setRange(1, 180)
        grid.addWidget(LabeledField(ar.SETTINGS_PS_MIN_MINUTES_LABEL, self._ps_min_minutes_input), 1, 0)
        self._rounding_step_input = QSpinBox()
        self._rounding_step_input.setRange(1, 100)
        grid.addWidget(LabeledField(ar.SETTINGS_ROUNDING_STEP_LABEL, self._rounding_step_input), 1, 1)
        general_layout.addLayout(grid)

        self._ps_alarm_sound_checkbox = QCheckBox(ar.SETTINGS_PS_ALARM_SOUND_LABEL)
        general_layout.addWidget(self._ps_alarm_sound_checkbox)
        general_layout.addWidget(self._hint(ar.SETTINGS_PS_ALARM_SOUND_HINT))

        # Applied immediately on toggle (and saved right away, not only
        # on "حفظ") -- it is a display preference, not business data, so
        # it should behave like F11: instant, no save step.
        self._fullscreen_checkbox = QCheckBox(ar.SETTINGS_FULLSCREEN_LABEL)
        self._fullscreen_checkbox.setToolTip(ar.SETTINGS_FULLSCREEN_HINT)
        self._fullscreen_checkbox.toggled.connect(self._on_fullscreen_toggled)
        general_layout.addWidget(self._fullscreen_checkbox)
        general_layout.addWidget(self._hint(ar.SETTINGS_FULLSCREEN_HINT))
        outer.addWidget(general_card)

        alerts_card, alerts_layout = self._make_card()
        alerts_layout.addWidget(self._card_heading(ar.SETTINGS_ALERTS_LOCK_TITLE, ar.SETTINGS_ALERTS_LOCK_DESC))

        timing_row = QHBoxLayout()
        timing_row.setSpacing(tokens.SPACE_3)
        self._ps_prewarn_minutes_input = QSpinBox()
        self._ps_prewarn_minutes_input.setRange(0, 60)
        timing_row.addWidget(LabeledField(ar.SETTINGS_PS_PREWARN_MINUTES_LABEL, self._ps_prewarn_minutes_input))
        self._ps_alarm_repeat_seconds_input = QSpinBox()
        self._ps_alarm_repeat_seconds_input.setRange(3, 120)
        timing_row.addWidget(LabeledField(ar.SETTINGS_PS_ALARM_REPEAT_SECONDS_LABEL, self._ps_alarm_repeat_seconds_input))
        timing_row.addStretch(1)
        alerts_layout.addLayout(timing_row)

        sound_row = QHBoxLayout()
        sound_row.setSpacing(tokens.SPACE_3)
        self._selected_sound_key = None
        self._ps_alarm_sound_combo = QComboBox()
        self._ps_alarm_sound_combo.currentIndexChanged.connect(self._on_sound_combo_changed)
        sound_row.addWidget(LabeledField(ar.SETTINGS_PS_ALARM_SOUND_FILE_LABEL, self._ps_alarm_sound_combo, width=tokens.FIELD_WIDTH * 2 + tokens.SPACE_3))
        stop_sound_button = QPushButton(ar.SETTINGS_PS_ALARM_STOP_SOUND_BUTTON)
        stop_sound_button.clicked.connect(self._on_stop_sound)
        sound_row.addWidget(stop_sound_button, 0, Qt.AlignBottom)
        test_sound_button = QPushButton(ar.SETTINGS_PS_ALARM_TEST_SOUND_BUTTON)
        test_sound_button.setProperty("variant", "secondary")
        test_sound_button.clicked.connect(self._on_test_sound)
        sound_row.addWidget(test_sound_button, 0, Qt.AlignBottom)
        sound_row.addStretch(1)
        alerts_layout.addLayout(sound_row)

        lock_row = QHBoxLayout()
        lock_row.setSpacing(tokens.SPACE_3)
        self._ps_alarm_volume_input = QSpinBox()
        self._ps_alarm_volume_input.setRange(0, 100)
        lock_row.addWidget(LabeledField(ar.SETTINGS_PS_ALARM_VOLUME_LABEL, self._ps_alarm_volume_input))
        self._auto_lock_input = QSpinBox()
        self._auto_lock_input.setRange(1, 120)
        lock_row.addWidget(LabeledField(ar.SETTINGS_AUTO_LOCK_LABEL, self._auto_lock_input))
        lock_row.addStretch(1)
        alerts_layout.addLayout(lock_row)

        volume_hint_label = QLabel(ar.SETTINGS_PS_ALARM_VOLUME_HINT)
        volume_hint_label.setProperty("role", "bodySecondary")
        volume_hint_label.setWordWrap(True)
        alerts_layout.addWidget(volume_hint_label)
        outer.addWidget(alerts_card)

        # whatsapp_number and the backup folders moved to the dedicated
        # "النسخ الاحتياطي والإقفال" tab (Phase 7), which has richer
        # validation (Egyptian-number hint, same-drive warning, folder
        # test buttons) -- editing them in two places would be confusing.

        outer.addStretch(1)

        self._error_label = QLabel("")
        self._error_label.setProperty("role", "error")
        self._error_label.setWordWrap(True)
        page.addWidget(self._error_label)

        # Sticky bar: both buttons are live only while something changed.
        # Saving still goes through the same _on_save as before; "تراجع"
        # just re-reads the saved values (reload()).
        bar = QHBoxLayout()
        bar.setSpacing(tokens.SPACE_3)
        self._save_button = QPushButton(ar.SETTINGS_SAVE_BUTTON)
        self._save_button.setProperty("variant", "primary")
        self._save_button.clicked.connect(self._on_save)
        bar.addWidget(self._save_button)
        self._revert_button = QPushButton(ar.SETTINGS_REVERT_BUTTON)
        self._revert_button.clicked.connect(self.reload)
        bar.addWidget(self._revert_button)
        bar.addStretch(1)
        page.addLayout(bar)
        self._connect_dirty_tracking()

    def _card_heading(self, title: str, description: str) -> QWidget:
        host = QWidget()
        host.setProperty("variant", "plain")
        column = QVBoxLayout(host)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        title_label = QLabel(title)
        title_label.setProperty("role", "blockTitle")
        column.addWidget(title_label)
        column.addWidget(self._hint(description))
        return host

    @staticmethod
    def _hint(text: str) -> QLabel:
        label = QLabel(text)
        label.setProperty("role", "captionMuted")
        label.setWordWrap(True)
        return label

    def _connect_dirty_tracking(self) -> None:
        for edit in (self._cafe_name_input, self._close_time_input):
            edit.textChanged.connect(self._mark_dirty)
        for spin in (
            self._ps_min_minutes_input, self._rounding_step_input, self._ps_prewarn_minutes_input,
            self._ps_alarm_repeat_seconds_input, self._ps_alarm_volume_input, self._auto_lock_input,
        ):
            spin.valueChanged.connect(self._mark_dirty)
        self._ps_alarm_sound_checkbox.toggled.connect(self._mark_dirty)
        self._ps_alarm_sound_combo.currentIndexChanged.connect(self._mark_dirty)
        self._set_dirty(False)

    def _mark_dirty(self, *_args) -> None:
        if not self._loading:
            self._set_dirty(True)

    def _set_dirty(self, dirty: bool) -> None:
        self._save_button.setEnabled(dirty)
        self._revert_button.setEnabled(dirty)

    @staticmethod
    def _make_card():
        card = QFrame()
        card.setProperty("variant", "panel")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(tokens.SPACE_5, tokens.SPACE_5, tokens.SPACE_5, tokens.SPACE_5)
        card_layout.setSpacing(tokens.SPACE_3)
        return card, card_layout

    def reload(self) -> None:
        self._loading = True
        try:
            self._reload_values()
        finally:
            self._loading = False
        self._set_dirty(False)

    def _reload_values(self) -> None:
        values = settings_repo.get_all(self._conn)
        self._cafe_name_input.setText(values["cafe_name"])
        self._close_time_input.setText(values["business_close_time"])
        self._ps_min_minutes_input.setValue(int(values["ps_min_minutes"]))
        self._rounding_step_input.setValue(int(values["rounding_step_egp"]))
        self._auto_lock_input.setValue(int(values["auto_lock_minutes"]))
        self._ps_alarm_sound_checkbox.setChecked(values.get("ps_alarm_sound_enabled", "1") == "1")
        self._ps_prewarn_minutes_input.setValue(int(values.get("ps_prewarn_minutes") or "5"))
        self._ps_alarm_repeat_seconds_input.setValue(int(values.get("ps_alarm_repeat_seconds") or "10"))
        self._selected_sound_key = values.get("ps_alarm_sound") or ps_alarm_catalog.default_sound_key()
        self._reload_sound_options()
        self._ps_alarm_volume_input.setValue(int(values.get("ps_alarm_volume") or "100"))
        # Blocked so re-reading the saved value here (e.g. after an F11
        # toggle elsewhere) does not re-emit fullscreen_toggled and loop
        # back into MainWindow.apply_window_mode() a second time.
        self._fullscreen_checkbox.blockSignals(True)
        self._fullscreen_checkbox.setChecked(values.get("window_fullscreen") == "1")
        self._fullscreen_checkbox.blockSignals(False)
        self._error_label.setText("")

    def _on_fullscreen_toggled(self, checked: bool) -> None:
        settings_repo.set_value(self._conn, "window_fullscreen", "1" if checked else "0")
        self.fullscreen_toggled.emit(checked)

    def _reload_sound_options(self) -> None:
        self._ps_alarm_sound_combo.blockSignals(True)
        self._ps_alarm_sound_combo.clear()
        for option in ps_alarm_catalog.list_all_sounds():
            self._ps_alarm_sound_combo.addItem(option.display_name, option.key)
        self._ps_alarm_sound_combo.addItem(ar.SETTINGS_PS_ALARM_SOUND_BROWSE_OPTION, _BROWSE_SENTINEL)
        self._ps_alarm_sound_combo.blockSignals(False)
        self._set_sound_combo_selection(self._selected_sound_key)

    def _set_sound_combo_selection(self, key) -> None:
        index = self._ps_alarm_sound_combo.findData(key)
        if index < 0:
            index = 0
        self._ps_alarm_sound_combo.blockSignals(True)
        self._ps_alarm_sound_combo.setCurrentIndex(index)
        self._ps_alarm_sound_combo.blockSignals(False)

    def _on_sound_combo_changed(self, index: int) -> None:
        if self._ps_alarm_sound_combo.itemData(index) != _BROWSE_SENTINEL:
            self._selected_sound_key = self._ps_alarm_sound_combo.itemData(index)
            return
        file_path, _filter = QFileDialog.getOpenFileName(
            self, ar.SETTINGS_PS_ALARM_SOUND_BROWSE_DIALOG_TITLE, "", ps_alarm_catalog.FILE_DIALOG_FILTER
        )
        if not file_path:
            self._set_sound_combo_selection(self._selected_sound_key)
            return
        try:
            option = ps_alarm_catalog.import_custom_sound(file_path)
        except OSError:
            self._error_label.setText(ar.SETTINGS_PS_ALARM_SOUND_IMPORT_ERROR)
            self._set_sound_combo_selection(self._selected_sound_key)
            return
        self._selected_sound_key = option.key
        self._reload_sound_options()

    def _on_test_sound(self) -> None:
        sound_path = ps_alarm_catalog.resolve_sound_path(self._selected_sound_key) or ps_alarm_catalog.default_bundled_path()
        ps_alarm_sound.play_alarm(sound_path, self._ps_alarm_volume_input.value())

    def _on_stop_sound(self) -> None:
        ps_alarm_sound.stop()

    def _on_save(self) -> None:
        close_time_text = self._close_time_input.text().strip()
        if not _CLOSE_TIME_PATTERN.match(close_time_text):
            self._error_label.setText(ar.SETTINGS_ERROR_INVALID_TIME)
            return

        before = settings_repo.get_all(self._conn)
        settings_repo.set_value(self._conn, "cafe_name", self._cafe_name_input.text().strip())
        settings_repo.set_value(self._conn, "business_close_time", close_time_text)
        settings_repo.set_value(self._conn, "ps_min_minutes", str(self._ps_min_minutes_input.value()))
        settings_repo.set_value(self._conn, "rounding_step_egp", str(self._rounding_step_input.value()))
        settings_repo.set_value(self._conn, "auto_lock_minutes", str(self._auto_lock_input.value()))
        settings_repo.set_value(self._conn, "ps_alarm_sound_enabled", "1" if self._ps_alarm_sound_checkbox.isChecked() else "0")
        settings_repo.set_value(self._conn, "ps_prewarn_minutes", str(self._ps_prewarn_minutes_input.value()))
        settings_repo.set_value(self._conn, "ps_alarm_repeat_seconds", str(self._ps_alarm_repeat_seconds_input.value()))
        settings_repo.set_value(self._conn, "ps_alarm_sound", self._selected_sound_key or "")
        settings_repo.set_value(self._conn, "ps_alarm_volume", str(self._ps_alarm_volume_input.value()))
        after = settings_repo.get_all(self._conn)

        changed = {key: {"before": before[key], "after": after[key]} for key, _label in _AUDITED_KEYS if before.get(key) != after.get(key)}
        if changed:
            audit_service.log(
                self._conn, "settings_changed", user=self._user, entity_type="settings",
                summary_ar="تغيير إعدادات عامة: {0}".format(", ".join(changed.keys())),
                details=changed,
            )
            if any(key.startswith("ps_alarm_") or key == "ps_prewarn_minutes" for key in changed):
                # AppController's prepaid scheduler only re-reads these on
                # bus.changed (never on its own per-second tick, see
                # app.py) -- nudge it now instead of waiting for the next
                # unrelated PlayStation write.
                bus.notify()

        self._error_label.setText("")
        self._set_dirty(False)
        self.saved.emit()
