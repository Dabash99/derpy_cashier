from __future__ import annotations

from derby.core.db import settings_repo
from derby.features.playstation import ps_alarm_catalog
from derby.features.settings import general_settings_form as form_module
from derby.features.settings.general_settings_form import GeneralSettingsForm


def _fill_minimum_valid_fields(form: GeneralSettingsForm) -> None:
    form._close_time_input.setText("23:59")


def test_save_rejects_invalid_close_time(qapp, db_conn):
    form = GeneralSettingsForm(db_conn)
    form._close_time_input.setText("not-a-time")
    form._on_save()

    assert form._error_label.text() != ""


def test_save_accepts_valid_fields(qapp, db_conn):
    form = GeneralSettingsForm(db_conn)
    _fill_minimum_valid_fields(form)
    form._on_save()

    assert form._error_label.text() == ""


def test_sound_combo_defaults_to_the_first_bundled_sound(qapp, db_conn):
    form = GeneralSettingsForm(db_conn)
    assert form._selected_sound_key == ps_alarm_catalog.default_sound_key()
    assert form._ps_alarm_sound_combo.currentData() == ps_alarm_catalog.default_sound_key()


def test_choosing_a_bundled_sound_from_the_combo_updates_selection(qapp, db_conn):
    form = GeneralSettingsForm(db_conn)
    bundled = ps_alarm_catalog.list_bundled_sounds()
    assert len(bundled) >= 1
    other_option = bundled[-1]
    index = form._ps_alarm_sound_combo.findData(other_option.key)
    assert index >= 0

    form._ps_alarm_sound_combo.setCurrentIndex(index)

    assert form._selected_sound_key == other_option.key


def test_browsing_in_a_sound_copies_it_into_appdata_and_selects_it(qapp, db_conn, tmp_path, monkeypatch):
    source = tmp_path / "my own ringtone.wav"
    source.write_bytes(b"fake-wav-bytes")
    monkeypatch.setattr(
        form_module.QFileDialog, "getOpenFileName", staticmethod(lambda *a, **k: (str(source), ""))
    )

    form = GeneralSettingsForm(db_conn)
    browse_index = form._ps_alarm_sound_combo.findData(form_module._BROWSE_SENTINEL)
    assert browse_index >= 0

    form._ps_alarm_sound_combo.setCurrentIndex(browse_index)

    assert form._selected_sound_key.startswith("custom:")
    copied_path = ps_alarm_catalog.resolve_sound_path(form._selected_sound_key)
    assert copied_path is not None
    assert copied_path.parent == ps_alarm_catalog.alarms_dir()
    assert copied_path.read_bytes() == b"fake-wav-bytes"
    # the combo must show the newly-imported file as selected, not the browse entry itself
    assert form._ps_alarm_sound_combo.currentData() == form._selected_sound_key


def test_cancelling_the_browse_dialog_keeps_the_previous_selection(qapp, db_conn, monkeypatch):
    monkeypatch.setattr(form_module.QFileDialog, "getOpenFileName", staticmethod(lambda *a, **k: ("", "")))

    form = GeneralSettingsForm(db_conn)
    previous_key = form._selected_sound_key
    browse_index = form._ps_alarm_sound_combo.findData(form_module._BROWSE_SENTINEL)

    form._ps_alarm_sound_combo.setCurrentIndex(browse_index)

    assert form._selected_sound_key == previous_key
    assert form._ps_alarm_sound_combo.currentData() == previous_key


def test_save_persists_sound_and_volume_settings(qapp, db_conn):
    form = GeneralSettingsForm(db_conn)
    _fill_minimum_valid_fields(form)
    bundled = ps_alarm_catalog.list_bundled_sounds()[-1]
    index = form._ps_alarm_sound_combo.findData(bundled.key)
    form._ps_alarm_sound_combo.setCurrentIndex(index)
    form._ps_alarm_volume_input.setValue(37)

    form._on_save()

    assert settings_repo.get(db_conn, "ps_alarm_sound") == bundled.key
    assert settings_repo.get(db_conn, "ps_alarm_volume") == "37"
