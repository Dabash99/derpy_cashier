"""Loads the bundled Cairo font from disk -- never from the internet.

Cairo is the only typeface in the app (Figma "YK" file): Arabic text and
Western-digit numbers/prices/timers all use it. Qt's variable-font support
is inconsistent on Windows 7's font backend, so we ship static weight files
instead of a variable-font release.

The design's Medium (500) weight needs Cairo-Medium.ttf. If that file is
absent the app still runs -- Qt substitutes the nearest bundled weight --
and `missing_cairo_files()` reports it so tests/selftest can flag it.
"""
from __future__ import annotations

from pathlib import Path
from typing import Tuple

from PySide2.QtGui import QFont, QFontDatabase

from derby.core.utils.resource_path import resource_path

_CAIRO_FILES = (
    "Cairo-Regular.ttf",
    "Cairo-Medium.ttf",
    "Cairo-SemiBold.ttf",
    "Cairo-Bold.ttf",
)

CAIRO_FAMILY = "Cairo"
ARABIC_FONT_FALLBACK_CHAIN = (CAIRO_FAMILY,)


def _assets_fonts_dir() -> Path:
    return resource_path("assets", "fonts")


def missing_cairo_files() -> Tuple[str, ...]:
    """Which Cairo weights are not on disk, for a startup log line."""
    fonts_dir = _assets_fonts_dir()
    return tuple(name for name in _CAIRO_FILES if not (fonts_dir / name).exists())


def numeric_font(point_size: int = -1, bold: bool = True) -> QFont:
    """For big numeric displays (totals, prices, timers). Same Cairo family
    as everything else -- digits are Western because the strings are
    formatted that way, not because of a different typeface.

    `point_size` defaults to -1 (leave size untouched), so this can be
    combined with a QSS role like role="title" that already sets the size.
    """
    font = QFont()
    font.setFamilies(list(ARABIC_FONT_FALLBACK_CHAIN))
    if point_size > 0:
        font.setPointSize(point_size)
    font.setBold(bold)
    return font


def load_bundled_fonts() -> None:
    fonts_dir = _assets_fonts_dir()
    for file_name in _CAIRO_FILES:
        font_path = fonts_dir / file_name
        if font_path.exists():
            QFontDatabase.addApplicationFont(str(font_path))
