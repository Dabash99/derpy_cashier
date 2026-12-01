"""PlayStation prepaid alarm playback: MCI -> winsound -> beep fallback
chain, volume, command-string quoting, and stop/cleanup.

winmm/winsound/QApplication.beep are ALWAYS faked here -- this file
must never make the test machine actually play a sound. `_mci_send` is
the one seam between the MCI command-building logic and the real
`ctypes.windll.winmm` call, so every MCI-path test replaces it with a
small in-memory fake that records the command strings it was sent
instead of calling into winmm at all.
"""
from __future__ import annotations

import pytest
from PySide2.QtWidgets import QApplication

from derby.core.utils import error_log
from derby.features.playstation import ps_alarm_catalog, ps_alarm_sound


@pytest.fixture(autouse=True)
def _reset_player_state():
    """The MCI alias/poll-timer state is module-level (one real player
    for the whole process, matching the real app) -- reset it before
    and after every test so tests never leak state into each other."""
    ps_alarm_sound.stop()
    error_log.reset_logger_for_tests()
    yield
    ps_alarm_sound.stop()
    error_log.reset_logger_for_tests()


def _fake_mci_always_succeeds(commands):
    def _fake(command, buffer_size=256):
        commands.append(command)
        if command.startswith("status"):
            return "playing"
        return "0"

    return _fake


def _fake_mci_always_fails(commands):
    def _fake(command, buffer_size=256):
        commands.append(command)
        return None

    return _fake


# --- command-string quoting (pure function, no mocking needed) -------------


def test_quote_path_for_mci_wraps_in_double_quotes():
    from pathlib import Path

    quoted = ps_alarm_sound.quote_path_for_mci(Path("C:/sounds/a.wav"))
    assert quoted.startswith('"')
    assert quoted.endswith('"')


def test_quote_path_for_mci_handles_spaces_and_arabic_characters():
    from pathlib import Path

    path = Path("C:/Users/الكافيه/اصوات المنبه/أفضل رنين.mp3")
    quoted = ps_alarm_sound.quote_path_for_mci(path)
    assert quoted == '"{0}"'.format(str(path))
    # the Arabic text and the spaces must both survive untouched inside the quotes
    assert "أفضل رنين" in quoted
    assert "اصوات المنبه" in quoted


# --- MCI success path: volume + play, one shot ------------------------------


def test_play_alarm_opens_sets_volume_and_plays_via_mci(monkeypatch, tmp_path):
    commands = []
    monkeypatch.setattr(ps_alarm_sound, "_mci_send", _fake_mci_always_succeeds(commands))
    sound_path = tmp_path / "alarm.mp3"
    sound_path.write_bytes(b"fake")

    ps_alarm_sound.play_alarm(sound_path, 42)

    open_commands = [c for c in commands if c.startswith("open ")]
    volume_commands = [c for c in commands if c.startswith("setaudio ")]
    play_commands = [c for c in commands if c.startswith("play ")]
    assert len(open_commands) == 1
    assert str(sound_path) in open_commands[0]
    assert len(volume_commands) == 1
    assert "volume to 420" in volume_commands[0]  # 42% of the 0-1000 MCI scale
    assert len(play_commands) == 1


def test_play_alarm_clamps_volume_to_mci_range(monkeypatch, tmp_path):
    commands = []
    monkeypatch.setattr(ps_alarm_sound, "_mci_send", _fake_mci_always_succeeds(commands))
    sound_path = tmp_path / "alarm.mp3"
    sound_path.write_bytes(b"fake")

    ps_alarm_sound.play_alarm(sound_path, 100)

    volume_commands = [c for c in commands if c.startswith("setaudio ")]
    assert "volume to 1000" in volume_commands[0]


# --- fallback chain: MCI fails -> winsound -> beep, each logged ------------


def test_play_alarm_falls_back_to_winsound_for_a_wav_file_when_mci_fails(monkeypatch, tmp_path):
    commands = []
    monkeypatch.setattr(ps_alarm_sound, "_mci_send", _fake_mci_always_fails(commands))
    played = []
    if ps_alarm_sound.winsound is not None:
        monkeypatch.setattr(ps_alarm_sound.winsound, "PlaySound", lambda *a, **k: played.append(a))
    beeped = []
    monkeypatch.setattr(QApplication, "beep", staticmethod(lambda: beeped.append(True)))

    sound_path = tmp_path / "alarm.wav"
    sound_path.write_bytes(b"fake")
    ps_alarm_sound.play_alarm(sound_path, 80)

    if ps_alarm_sound.winsound is not None:
        assert played, "winsound.PlaySound should have been tried for a .wav file"
        assert str(sound_path) in played[0]
        assert beeped == []
    # on a non-Windows dev machine (no winsound at all) only the beep fires
    assert error_log.log_path().exists()


def test_play_alarm_falls_back_to_beep_when_mci_and_winsound_both_fail(monkeypatch, tmp_path):
    commands = []
    monkeypatch.setattr(ps_alarm_sound, "_mci_send", _fake_mci_always_fails(commands))
    beeped = []
    monkeypatch.setattr(QApplication, "beep", staticmethod(lambda: beeped.append(True)))

    # Both the chosen file and the bundled default are .mp3 (see
    # assets/alarm), which winsound can never play -- so this must
    # reach the beep.
    sound_path = tmp_path / "alarm.mp3"
    sound_path.write_bytes(b"fake")
    ps_alarm_sound.play_alarm(sound_path, 80)

    assert beeped == [True]


def test_play_alarm_fallback_steps_are_logged(monkeypatch, tmp_path):
    commands = []
    monkeypatch.setattr(ps_alarm_sound, "_mci_send", _fake_mci_always_fails(commands))
    monkeypatch.setattr(QApplication, "beep", staticmethod(lambda: None))

    sound_path = tmp_path / "alarm.mp3"
    sound_path.write_bytes(b"fake")
    ps_alarm_sound.play_alarm(sound_path, 80)

    assert error_log.log_path().exists()
    logged = error_log.log_path().read_text(encoding="utf-8")
    assert "MCI" in logged or "beep" in logged.lower()


def test_play_alarm_tries_bundled_default_when_chosen_file_fails_via_mci(monkeypatch, tmp_path):
    commands = []

    def fake_send(command, buffer_size=256):
        commands.append(command)
        default_path_str = str(ps_alarm_catalog.default_bundled_path())
        if command.startswith("open") and default_path_str in command:
            return "0"
        if command.startswith("status"):
            return "playing"
        if command.startswith("open"):
            return None  # the chosen file fails to open via MCI
        return "0"

    monkeypatch.setattr(ps_alarm_sound, "_mci_send", fake_send)
    bad_path = tmp_path / "broken.mp3"
    bad_path.write_bytes(b"not really audio")

    ps_alarm_sound.play_alarm(bad_path, 50)

    opened_paths = [c for c in commands if c.startswith("open ")]
    assert any(str(ps_alarm_catalog.default_bundled_path()) in c for c in opened_paths)


# --- repeat calls never overlap --------------------------------------------


def test_play_alarm_closes_the_previous_alias_before_playing_again(monkeypatch, tmp_path):
    commands = []
    monkeypatch.setattr(ps_alarm_sound, "_mci_send", _fake_mci_always_succeeds(commands))
    sound_path = tmp_path / "alarm.mp3"
    sound_path.write_bytes(b"fake")

    ps_alarm_sound.play_alarm(sound_path, 100)
    first_alias = ps_alarm_sound._active_alias
    ps_alarm_sound.play_alarm(sound_path, 100)
    second_alias = ps_alarm_sound._active_alias

    assert first_alias != second_alias
    stop_commands = [c for c in commands if c.startswith("stop {0}".format(first_alias))]
    assert stop_commands, "the second play_alarm() call should stop the first alias first"


# --- stop/cleanup ------------------------------------------------------------


def test_stop_sends_stop_and_close_and_clears_active_alias(monkeypatch, tmp_path):
    commands = []
    monkeypatch.setattr(ps_alarm_sound, "_mci_send", _fake_mci_always_succeeds(commands))
    sound_path = tmp_path / "alarm.mp3"
    sound_path.write_bytes(b"fake")

    ps_alarm_sound.play_alarm(sound_path, 100)
    alias = ps_alarm_sound._active_alias
    assert alias is not None

    ps_alarm_sound.stop()

    assert ps_alarm_sound._active_alias is None
    assert "stop {0}".format(alias) in commands
    assert "close {0}".format(alias) in commands


def test_stop_stops_the_poll_timer(monkeypatch, tmp_path):
    commands = []
    monkeypatch.setattr(ps_alarm_sound, "_mci_send", _fake_mci_always_succeeds(commands))
    sound_path = tmp_path / "alarm.mp3"
    sound_path.write_bytes(b"fake")

    ps_alarm_sound.play_alarm(sound_path, 100)
    assert ps_alarm_sound._poll_timer.isActive()

    ps_alarm_sound.stop()

    assert not ps_alarm_sound._poll_timer.isActive()


def test_stop_with_nothing_playing_never_raises():
    ps_alarm_sound.stop()  # must be a no-op, not an error


# --- play_prewarn stays a short beep, never the chosen alarm file ----------


def test_play_prewarn_never_touches_mci(monkeypatch):
    calls = []
    monkeypatch.setattr(ps_alarm_sound, "_play_file_via_mci", lambda *a, **k: calls.append(a) or True)
    if ps_alarm_sound.winsound is not None:
        monkeypatch.setattr(ps_alarm_sound.winsound, "MessageBeep", lambda *a, **k: None)
    ps_alarm_sound.play_prewarn()
    assert calls == []
