"""Sound for the PlayStation prepaid alarm/pre-warning -- stdlib winsound
only (async, system sound), with a QApplication.beep() fallback. No
QtMultimedia anywhere (it is excluded from the build, a hard constraint --
see CLAUDE.md), and this must never crash the app: winsound can be flaky
on some Windows 7 machines (missing/disabled sound hardware or driver),
so every call is wrapped in try/except.
"""
from __future__ import annotations

from PySide2.QtWidgets import QApplication

try:
    import winsound
except ImportError:  # pragma: no cover -- winsound is Windows-only
    winsound = None


def _beep_fallback() -> None:
    try:
        QApplication.beep()
    except Exception:
        pass  # a missing/broken sound device must never crash the app


def play_prewarn() -> None:
    """One short, soft notice -- the pre-warning N minutes before a
    prepaid timer ends."""
    if winsound is None:
        _beep_fallback()
        return
    try:
        winsound.MessageBeep(winsound.MB_ICONASTERISK)
    except Exception:
        _beep_fallback()


def play_alarm() -> None:
    """The expiry alarm -- repeated by the caller every
    ps_alarm_repeat_seconds until acknowledged; this just plays one shot."""
    if winsound is None:
        _beep_fallback()
        return
    try:
        winsound.MessageBeep(winsound.MB_ICONEXCLAMATION)
    except Exception:
        _beep_fallback()
