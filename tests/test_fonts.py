"""Cairo is the only bundled typeface. A missing weight file (e.g. Medium)
must degrade gracefully rather than error, and be reported accurately."""
from __future__ import annotations

import shutil

from derby.core.theme import fonts


def test_cairo_is_the_only_family():
    assert fonts.CAIRO_FAMILY == "Cairo"
    assert fonts.ARABIC_FONT_FALLBACK_CHAIN == (fonts.CAIRO_FAMILY,)


def test_load_bundled_fonts_does_not_raise_when_a_weight_is_absent(qapp, tmp_path, monkeypatch):
    fake_fonts_dir = tmp_path / "fonts"
    fake_fonts_dir.mkdir()
    shutil.copyfile(fonts._assets_fonts_dir() / "Cairo-Regular.ttf", fake_fonts_dir / "Cairo-Regular.ttf")
    monkeypatch.setattr(fonts, "_assets_fonts_dir", lambda: fake_fonts_dir)

    fonts.load_bundled_fonts()

    assert set(fonts.missing_cairo_files()) == {
        "Cairo-Medium.ttf",
        "Cairo-SemiBold.ttf",
        "Cairo-Bold.ttf",
    }


def test_numeric_font_uses_cairo_and_leaves_size_alone_by_default(qapp):
    font = fonts.numeric_font()
    assert list(font.families()) == [fonts.CAIRO_FAMILY]
    assert font.bold() is True


def test_numeric_font_applies_explicit_point_size_when_given(qapp):
    font = fonts.numeric_font(18, bold=False)
    assert font.pointSize() == 18
    assert font.bold() is False
