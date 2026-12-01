"""PlayStation prepaid alarm sound catalog: discovering the bundled
files under assets/alarm, discovering/copying in owner-browsed files
under %APPDATA%\\Derby\\alarms (sandboxed to tmp_path by the autouse
DERBY_DATA_DIR fixture in conftest.py -- never the real %APPDATA%), and
resolving a stored settings key back to a file.
"""
from __future__ import annotations

from pathlib import Path

from derby.features.playstation import ps_alarm_catalog


def test_list_bundled_sounds_finds_the_real_bundled_files():
    options = ps_alarm_catalog.list_bundled_sounds()
    assert len(options) >= 1
    for option in options:
        assert option.key.startswith("bundled:")
        assert option.path.exists()
        assert option.path.suffix.lower() in ps_alarm_catalog.SUPPORTED_EXTENSIONS


def test_friendly_display_name_is_not_the_raw_filename():
    options = ps_alarm_catalog.list_bundled_sounds()
    dashed = [option for option in options if "-" in option.path.stem or "_" in option.path.stem]
    assert dashed, "expected at least one bundled file with a '-' or '_' in its name to prove the point"
    for option in dashed:
        assert option.display_name != option.path.name
        assert "-" not in option.display_name
        assert "_" not in option.display_name


def test_default_sound_key_is_a_bundled_key():
    key = ps_alarm_catalog.default_sound_key()
    assert key is not None
    assert key.startswith("bundled:")
    assert key in [option.key for option in ps_alarm_catalog.list_bundled_sounds()]


def test_list_custom_sounds_starts_empty_in_a_fresh_sandboxed_app_data_dir():
    assert ps_alarm_catalog.list_custom_sounds() == []


def test_import_custom_sound_copies_into_appdata_alarms_dir(tmp_path):
    source = tmp_path / "my ringtone.wav"
    source.write_bytes(b"RIFF-fake-wav-bytes")

    option = ps_alarm_catalog.import_custom_sound(source)

    assert option.key.startswith("custom:")
    assert option.path.parent == ps_alarm_catalog.alarms_dir()
    assert option.path.exists()
    assert option.path.read_bytes() == b"RIFF-fake-wav-bytes"
    # The copy must survive the original being gone (e.g. a USB stick pulled out).
    source.unlink()
    assert option.path.exists()


def test_import_custom_sound_handles_arabic_and_spaces_in_the_source_name(tmp_path):
    source = tmp_path / "جرس تنبيه جديد.mp3"
    source.write_bytes(b"id3-fake-mp3-bytes")

    option = ps_alarm_catalog.import_custom_sound(source)

    assert option.path.exists()
    assert option.path.name == source.name


def test_import_custom_sound_dedupes_name_collisions(tmp_path):
    first_dir = tmp_path / "a"
    second_dir = tmp_path / "b"
    first_dir.mkdir()
    second_dir.mkdir()
    (first_dir / "ring.wav").write_bytes(b"first")
    (second_dir / "ring.wav").write_bytes(b"second")

    first_option = ps_alarm_catalog.import_custom_sound(first_dir / "ring.wav")
    second_option = ps_alarm_catalog.import_custom_sound(second_dir / "ring.wav")

    assert first_option.path != second_option.path
    assert first_option.path.read_bytes() == b"first"
    assert second_option.path.read_bytes() == b"second"


def test_list_all_sounds_includes_bundled_and_custom(tmp_path):
    source = tmp_path / "custom.wav"
    source.write_bytes(b"x")
    custom_option = ps_alarm_catalog.import_custom_sound(source)

    all_keys = [option.key for option in ps_alarm_catalog.list_all_sounds()]
    assert custom_option.key in all_keys
    for bundled_option in ps_alarm_catalog.list_bundled_sounds():
        assert bundled_option.key in all_keys


def test_resolve_sound_path_returns_none_for_unknown_key():
    assert ps_alarm_catalog.resolve_sound_path("bundled:does-not-exist.mp3") is None
    assert ps_alarm_catalog.resolve_sound_path(None) is None
    assert ps_alarm_catalog.resolve_sound_path("") is None


def test_resolve_sound_path_returns_none_when_the_custom_file_went_missing(tmp_path):
    source = tmp_path / "temp.wav"
    source.write_bytes(b"x")
    option = ps_alarm_catalog.import_custom_sound(source)

    option.path.unlink()

    assert ps_alarm_catalog.resolve_sound_path(option.key) is None


def test_resolve_sound_path_finds_a_bundled_file_by_its_key():
    option = ps_alarm_catalog.list_bundled_sounds()[0]
    resolved = ps_alarm_catalog.resolve_sound_path(option.key)
    assert resolved == option.path


def test_default_bundled_path_matches_the_first_bundled_option():
    bundled = ps_alarm_catalog.list_bundled_sounds()
    assert ps_alarm_catalog.default_bundled_path() == bundled[0].path


def test_alarms_dir_is_under_app_data_dir_not_a_hardcoded_appdata_path():
    from derby.core.utils.paths import app_data_dir

    assert ps_alarm_catalog.alarms_dir() == app_data_dir() / "alarms"
    assert isinstance(ps_alarm_catalog.alarms_dir(), Path)
