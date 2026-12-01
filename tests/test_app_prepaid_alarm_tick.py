"""AppController's per-second prepaid-alarm tick (derby/app.py) --
specifically that it repeats the chosen alarm sound every
ps_alarm_repeat_seconds (via overtime_seconds % repeat_seconds == 0)
and passes the cached sound path/volume through to
ps_alarm_sound.play_alarm, without ever touching the database or a
real QApplication event loop.

Builds a bare AppController instance (bypassing __init__, which wires a
whole window stack) and calls its tick method directly -- this is the
same pattern as testing any other pure-ish method on a GUI controller
class without constructing the GUI.
"""
from __future__ import annotations

from datetime import timedelta
from pathlib import Path

import derby.app as app_module
from derby.app import AppController
from derby.core.utils.time_utils import utc_now
from derby.features.playstation import ps_alarm_sound


def _make_controller(entry, repeat_seconds=10, sound_enabled=True, sound_path=None, volume=80):
    controller = AppController.__new__(AppController)
    controller._prepaid_cache = [entry]
    controller._prepaid_prewarned_ids = set()
    controller._prepaid_sound_enabled = sound_enabled
    controller._prepaid_prewarn_minutes = 5
    controller._prepaid_repeat_seconds = repeat_seconds
    controller._prepaid_alarm_sound_path = sound_path
    controller._prepaid_alarm_volume = volume
    controller._main_window = None
    return controller


def _expired_entry(started_at, planned_minutes=10, acknowledged=False):
    return {
        "timer": {"id": 1, "prewarned_at_utc": "2020-01-01T00:00:00+00:00"},
        "device_id": 7,
        "device_name": "PS1",
        "started_at": started_at,
        "planned_minutes": planned_minutes,
        "is_acknowledged": acknowledged,
    }


def test_tick_repeats_the_alarm_every_repeat_seconds(monkeypatch):
    started_at = utc_now() - timedelta(minutes=10)
    entry = _expired_entry(started_at, planned_minutes=10)
    sound_path = Path("C:/fake/alarm.mp3")
    controller = _make_controller(entry, repeat_seconds=10, sound_path=sound_path, volume=55)

    calls = []
    monkeypatch.setattr(ps_alarm_sound, "play_alarm", lambda path, volume: calls.append((path, volume)))

    for overtime_seconds in (0, 3, 7, 10, 14, 20, 29, 30):
        fake_now = started_at + timedelta(minutes=10, seconds=overtime_seconds)
        monkeypatch.setattr(app_module, "utc_now", lambda now=fake_now: now)
        AppController._on_prepaid_tick(controller)

    # overtime 0, 10, 20, 30 are multiples of repeat_seconds=10 -- the
    # others (3, 7, 14, 29) must NOT re-trigger the sound.
    assert calls == [(sound_path, 55)] * 4


def test_tick_never_plays_when_sound_is_disabled(monkeypatch):
    started_at = utc_now() - timedelta(minutes=10)
    entry = _expired_entry(started_at, planned_minutes=10)
    controller = _make_controller(entry, repeat_seconds=10, sound_enabled=False)

    calls = []
    monkeypatch.setattr(ps_alarm_sound, "play_alarm", lambda path, volume: calls.append((path, volume)))

    fake_now = started_at + timedelta(minutes=10, seconds=10)
    monkeypatch.setattr(app_module, "utc_now", lambda now=fake_now: now)
    AppController._on_prepaid_tick(controller)

    assert calls == []


def test_tick_never_plays_once_acknowledged(monkeypatch):
    started_at = utc_now() - timedelta(minutes=10)
    entry = _expired_entry(started_at, planned_minutes=10, acknowledged=True)
    controller = _make_controller(entry, repeat_seconds=10)

    calls = []
    monkeypatch.setattr(ps_alarm_sound, "play_alarm", lambda path, volume: calls.append((path, volume)))

    fake_now = started_at + timedelta(minutes=10, seconds=10)
    monkeypatch.setattr(app_module, "utc_now", lambda now=fake_now: now)
    AppController._on_prepaid_tick(controller)

    assert calls == []
