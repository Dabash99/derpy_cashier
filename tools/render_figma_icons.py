"""Dev-time ONLY: turns the icon SVGs exported from the Figma file into the
PNGs the app loads with QIcon/QPixmap (CLAUDE.md: no QtSvg in derby/).

Input : assets/icons_src/<name>.svg   (downloaded from Figma, one per icon)
        A file named <name>.flipv.svg is flipped vertically while rendering:
        Figma exports some glyphs rotated 180deg + mirrored inside the
        component, and the flip puts them back the way the design shows them.
Output: assets/brand/icons/<name>-<variant>-<size>-<1x|2x>.png

The Figma SVGs bake in one fill color, so each variant is made by rewriting
every fill/stroke color to a color taken from derby/core/theme/tokens.py
(the SVG's own opacity attributes are kept, so duotone icons stay duotone).
Each glyph keeps its own SVG size (e.g. 21.5 x 19.5 on Figma's 24px icon
frame) scaled by canvas/24 and centred -- the same inset the Figma "Icon"
frame uses -- so non-square glyphs are never stretched.

Usage:
    .venv\\Scripts\\python.exe tools\\render_figma_icons.py [--variants a,b] [--sizes n,m] [name ...]
"""
from __future__ import annotations

import os
import re
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from PySide2.QtCore import QByteArray, QRectF, Qt  # noqa: E402
from PySide2.QtGui import QImage, QPainter  # noqa: E402
from PySide2.QtSvg import QSvgRenderer  # noqa: E402
from PySide2.QtWidgets import QApplication  # noqa: E402

from derby.core.theme import tokens  # noqa: E402

SRC_DIR = PROJECT_ROOT / "assets" / "icons_src"
OUT_DIR = PROJECT_ROOT / "assets" / "brand" / "icons"

SIZES = (20, 24)
FIGMA_ICON_FRAME = 24.0
# A "-watermark" SVG is exported at its final size inside Figma's 62.7px box.
WATERMARK_FRAME = 62.7

# variant name -> color (all from tokens). "dark"/"light" keep the names the
# existing icons.icon() callers already use.
VARIANTS = {
    "dark": tokens.ICON_PRIMARY,
    "light": tokens.ICON_ON_INVERSE,
    "secondary": tokens.ICON_SECONDARY,
    "tertiary": tokens.ICON_TERTIARY,
    "muted-on-dark": tokens.ICON_ON_INVERSE_MUTED,
    "action": tokens.ICON_ACTION,
    "amber": tokens.AMBER_500,
    "on-action": tokens.TEXT_ON_AMBER,
    "success": tokens.ICON_SUCCESS,
    "error": tokens.ICON_ERROR,
    "white": tokens.WHITE,
}

# Rendered by default; any other variant is opt-in (--variants a,b) so the
# repo does not carry thousands of PNGs nobody loads.
DEFAULT_VARIANTS = ("dark", "light", "action")

_COLOR_ATTR = re.compile(r'(fill|stroke)="(#[0-9A-Fa-f]{3,8}|[a-zA-Z]+)"')


def recolor(svg_text: str, color: str) -> str:
    def repl(match):
        if match.group(2).lower() in ("none", "transparent"):
            return match.group(0)
        return '{0}="{1}"'.format(match.group(1), color)

    return _COLOR_ATTR.sub(repl, svg_text)


FLIP_SUFFIX = ".flipv"


def render(svg_text: str, size: int, flip_vertical: bool = False, frame: float = FIGMA_ICON_FRAME) -> QImage:
    renderer = QSvgRenderer(QByteArray(svg_text.encode("utf-8")))
    image = QImage(size, size, QImage.Format_ARGB32_Premultiplied)
    image.fill(Qt.transparent)
    scale = size / frame
    natural = renderer.viewBoxF().size()
    width = natural.width() * scale
    height = natural.height() * scale
    painter = QPainter(image)
    painter.setRenderHint(QPainter.Antialiasing)
    if flip_vertical:
        painter.translate(0, size)
        painter.scale(1, -1)
    renderer.render(painter, QRectF((size - width) / 2.0, (size - height) / 2.0, width, height))
    painter.end()
    return image


def main(argv) -> int:
    _app = QApplication.instance() or QApplication([])
    variants = list(DEFAULT_VARIANTS)
    sizes = SIZES
    while argv and argv[0] in ("--variants", "--sizes"):
        if argv[0] == "--variants":
            variants = argv[1].split(",")
        else:
            sizes = tuple(int(item) for item in argv[1].split(","))
        argv = argv[2:]
    unknown = [v for v in variants if v not in VARIANTS]
    if unknown:
        print("unknown variant(s): {0}".format(", ".join(unknown)))
        return 1
    names = argv or sorted(p.stem for p in SRC_DIR.glob("*.svg"))
    names = [name[: -len(FLIP_SUFFIX)] if name.endswith(FLIP_SUFFIX) else name for name in names]
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    count = 0
    for name in names:
        svg_path = SRC_DIR / "{0}.svg".format(name)
        flip = False
        if not svg_path.exists():
            svg_path = SRC_DIR / "{0}{1}.svg".format(name, FLIP_SUFFIX)
            flip = True
        if not svg_path.exists():
            print("missing source: {0}".format(svg_path))
            return 1
        source = svg_path.read_text(encoding="utf-8")
        for variant in variants:
            color = VARIANTS[variant]
            tinted = recolor(source, color)
            for size in sizes:
                for label, scale in (("1x", 1), ("2x", 2)):
                    path = OUT_DIR / "{0}-{1}-{2}-{3}.png".format(name, variant, size, label)
                    render(tinted, size * scale, flip, WATERMARK_FRAME if name.endswith("-watermark") else FIGMA_ICON_FRAME).save(str(path), "PNG")
                    count += 1
    print("wrote {0} PNGs for {1} icons".format(count, len(names)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
