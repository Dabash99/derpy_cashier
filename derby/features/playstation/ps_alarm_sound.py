"""Sound for the PlayStation prepaid alarm/pre-warning.

Playback engine, in order: Windows MCI (winmm.dll via ctypes) -- plays
WAV/MP3/WMA alike on both Windows 7 and 10 -- falling back to the
stdlib `winsound` module (WAV only), falling back to
QApplication.beep(). No QtMultimedia anywhere (excluded from the build
-- CLAUDE.md hard constraint 4).

This must never crash the app or freeze the UI:
- Every step is wrapped in try/except and logged via
  derby.core.utils.error_log (never raised to the caller).
- MCI's "play" command is itself asynchronous -- it returns immediately
  and Windows plays the file in the background. The only polling here
  is a short QTimer that watches for the sound finishing on its own so
  the MCI alias can be closed; there is no blocking wait anywhere.

Repeating the alarm every ps_alarm_repeat_seconds is the CALLER's job
(AppController's per-second tick in app.py, which already re-invokes
play_alarm() on that cadence) -- this module only ever plays one shot
per call, and always stops/closes whatever was still playing first so
two copies never overlap.
"""
from __future__ import annotations

import ctypes
import itertools
import sys
from pathlib import Path
from typing import Optional

from PySide2.QtCore import QTimer
from PySide2.QtWidgets import QApplication

from derby.core.utils import error_log
from derby.features.playstation import ps_alarm_catalog

try:
    import winsound
except ImportError:  # pragma: no cover -- winsound is Windows-only
    winsound = None

try:
    _winmm = ctypes.windll.winmm  # type: ignore[attr-defined]  # pragma: no cover -- Windows-only
except (AttributeError, OSError):  # pragma: no cover -- non-Windows dev machines
    _winmm = None

_POLL_INTERVAL_MS = 300
_MCI_MAX_VOLUME = 1000

_alias_sequence = itertools.count(1)
_active_alias: Optional[str] = None
_poll_timer: Optional[QTimer] = None


def _log_fallback_step(message: str) -> None:
    """Logs one step of the MCI -> winsound -> beep fallback chain, via
    the same rotating log file as every other error in this app (never
    raised, never shown to the cashier)."""
    try:
        raise RuntimeError(message)
    except RuntimeError:
        error_log.log_exception(*sys.exc_info())


def quote_path_for_mci(path: Path) -> str:
    """Wraps a path in double quotes for an MCI command string -- MCI
    commands are space-delimited, so any path containing a space (or,
    just as importantly, any path made entirely of non-ASCII/Arabic
    characters, which mciSendStringW accepts fine as a wide string but
    which still needs the same quoting if it contains spaces) must be
    quoted. MCI command strings have no escape syntax for an embedded
    double quote, so one is simply not expected in a real file path
    here (this app only ever builds these paths itself, from
    assets/alarm or a copy it made in %APPDATA%\\Derby\\alarms)."""
    return '"{0}"'.format(str(path))


def _mci_send(command: str, buffer_size: int = 256) -> Optional[str]:
    """Sends one MCI command string. Returns the response buffer text on
    success (MCI error code 0), or None on any failure -- a missing
    winmm, a bad command, or a raised exception, each caught here so a
    broken/missing sound device can never crash the app."""
    if _winmm is None:
        return None
    try:
        buffer = ctypes.create_unicode_buffer(buffer_size)
        error_code = _winmm.mciSendStringW(command, buffer, buffer_size, None)
        if error_code != 0:
            return None
        return buffer.value
    except Exception:
        error_log.log_exception(*sys.exc_info())
        return None


def _new_alias() -> str:
    return "derby_ps_alarm_{0}".format(next(_alias_sequence))


def _close_active_alias() -> None:
    global _active_alias
    if _poll_timer is not None:
        _poll_timer.stop()
    if _active_alias is not None:
        _mci_send("stop {0}".format(_active_alias))
        _mci_send("close {0}".format(_active_alias))
        _active_alias = None


def _poll_active_alias() -> None:
    """QTimer callback (never a blocking sleep): checks whether the
    currently-playing alias has finished on its own, and if so closes
    it to free the MCI device."""
    global _active_alias
    if _active_alias is None:
        if _poll_timer is not None:
            _poll_timer.stop()
        return
    status = _mci_send("status {0} mode".format(_active_alias), buffer_size=32)
    if status is None or status.strip().lower() != "playing":
        _mci_send("close {0}".format(_active_alias))
        _active_alias = None
        if _poll_timer is not None:
            _poll_timer.stop()


def _track_alias(alias: str) -> None:
    global _active_alias, _poll_timer
    _active_alias = alias
    if _poll_timer is None:
        _poll_timer = QTimer()
        _poll_timer.setInterval(_POLL_INTERVAL_MS)
        _poll_timer.timeout.connect(_poll_active_alias)
    _poll_timer.start()


def _play_file_via_mci(path: Path, volume_percent: int) -> bool:
    _close_active_alias()  # never let two alarm sounds overlap
    alias = _new_alias()
    if _mci_send("open {0} alias {1}".format(quote_path_for_mci(path), alias)) is None:
        _log_fallback_step("MCI could not open alarm sound file: {0}".format(path))
        return False
    volume_mci = max(0, min(_MCI_MAX_VOLUME, int(round(volume_percent * (_MCI_MAX_VOLUME / 100.0)))))
    _mci_send("setaudio {0} volume to {1}".format(alias, volume_mci))
    if _mci_send("play {0}".format(alias)) is None:
        _log_fallback_step("MCI could not play alarm sound file: {0}".format(path))
        _mci_send("close {0}".format(alias))
        return False
    _track_alias(alias)
    return True


def _play_file_via_winsound(path: Optional[Path]) -> bool:
    """winsound only plays WAV -- a non-.wav file (both bundled sounds
    ship as .mp3) is skipped straight to the beep fallback, logged the
    same as any other fallback step."""
    if winsound is None or path is None:
        return False
    if path.suffix.lower() != ".wav":
        _log_fallback_step("winsound cannot play non-WAV alarm sound file: {0}".format(path))
        return False
    try:
        winsound.PlaySound(str(path), winsound.SND_FILENAME | winsound.SND_ASYNC)
        return True
    except Exception:
        error_log.log_exception(*sys.exc_info())
        return False


def _beep_fallback() -> None:
    try:
        QApplication.beep()
    except Exception:
        pass  # a missing/broken sound device must never crash the app


def play_prewarn() -> None:
    """One short, soft notice -- the pre-warning N minutes before a
    prepaid timer ends. Deliberately the plain system asterisk sound,
    not the owner's chosen alarm file: short/unobtrusive is the whole
    point here, unlike the loud expiry alarm."""
    if winsound is None:
        _beep_fallback()
        return
    try:
        winsound.MessageBeep(winsound.MB_ICONASTERISK)
    except Exception:
        _beep_fallback()


def play_alarm(sound_path: Optional[Path] = None, volume_percent: int = 100) -> None:
    """The expiry alarm -- repeated by the caller every
    ps_alarm_repeat_seconds until acknowledged; this just plays one shot
    of `sound_path` (the owner's chosen sound, resolved by
    ps_alarm_catalog.resolve_sound_path) at `volume_percent`, falling
    through MCI -> the bundled default file -> winsound -> a beep."""
    chosen_path = Path(sound_path) if sound_path is not None else None
    if chosen_path is not None and _play_file_via_mci(chosen_path, volume_percent):
        return

    default_path = ps_alarm_catalog.default_bundled_path()
    if default_path is not None and default_path != chosen_path:
        if _play_file_via_mci(default_path, volume_percent):
            return

    if _play_file_via_winsound(chosen_path):
        return
    if _play_file_via_winsound(default_path):
        return

    _log_fallback_step("Falling back to a plain beep for the PlayStation prepaid alarm")
    _beep_fallback()


def stop() -> None:
    """Stops and closes whatever alarm sound is currently playing via
    MCI, and stops the completion-poll timer. Called when the
    cashier/owner acknowledges/stops/extends/converts a prepaid timer,
    when the owner presses "إيقاف" in Settings, and on app quit."""
    _close_active_alias()
