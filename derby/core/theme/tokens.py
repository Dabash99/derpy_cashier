"""Design tokens: the single source of truth for every color, spacing
value, radius, font size/weight, and control height used anywhere in the
app. derby/core/theme/stylesheet.py is the only consumer that turns these
into QSS; nothing else should hardcode a hex color or a pixel value that
belongs here.

Values mirror the Figma file "YK" (Foundations: Brand -> Alias -> Mapped,
Light only). The Figma variable name is noted next to each new token so a
future design sync is a straight lookup. docs/BRAND.md follows this file.
"""
from __future__ import annotations

# ---------------------------------------------------------------------------
# Brand colors (fixed -- docs/BRAND.md)
# ---------------------------------------------------------------------------

JET_BLACK = "#0F0F10"
AMBER_GOLD = "#D98E04"
CREAM = "#FAF6F0"
WHITE = "#FFFFFF"

BLACK_900 = "#0F0F10"
BLACK_700 = "#292929"
BLACK_500 = "#454545"
BLACK_300 = "#777777"
BLACK_100 = "#B8B8BB"

AMBER_900 = "#9C6200"
AMBER_700 = "#B87900"
AMBER_500 = "#D98E04"
AMBER_300 = "#E9AD36"
AMBER_100 = "#F5D18A"

# ---------------------------------------------------------------------------
# Semantic colors, derived from the palette above. These are what
# stylesheet.py (and tests/test_theme_contrast.py) actually reason about --
# never a raw hex in a selector.
# ---------------------------------------------------------------------------

# Surfaces
BACKGROUND = "#EFEBE5"   # Figma surface-secondary: the app/page background (cream is only hover)
SURFACE = WHITE
SURFACE_BORDER = BLACK_100
SIDEBAR_BACKGROUND = JET_BLACK
SIDEBAR_ACTIVE = BLACK_700
HEADER_BACKGROUND = JET_BLACK

# Text
TEXT_PRIMARY = BLACK_900          # on cream/white
TEXT_SECONDARY = BLACK_500        # on cream/white
TEXT_ON_DARK = CREAM              # on black sidebar/header
TEXT_ON_DARK_MUTED = BLACK_100    # on black sidebar/header, de-emphasized
TEXT_ON_AMBER = JET_BLACK         # amber fill always pairs with black text
TEXT_ON_BLACK_FILL = CREAM        # black-fill secondary buttons use cream/white text

# Actions
PRIMARY_FILL = AMBER_500
PRIMARY_FILL_HOVER = AMBER_300
PRIMARY_FILL_PRESSED = AMBER_700
PRIMARY_TEXT = TEXT_ON_AMBER

SECONDARY_FILL = JET_BLACK
SECONDARY_FILL_HOVER = BLACK_700
SECONDARY_FILL_PRESSED = BLACK_900
SECONDARY_TEXT = TEXT_ON_BLACK_FILL

GHOST_BORDER = BLACK_100
GHOST_TEXT = TEXT_PRIMARY

# Semantic state colors. Amber shades stand in for "warning" per
# docs/BRAND.md (amber is the only accent besides black/cream/white); state
# must never be conveyed by color alone -- every usage pairs this with an
# icon or label text, not color by itself.
DANGER = "#B3261E"
DANGER_PRESSED = "#6B1712"
DANGER_TINT = "#F6D4D1"  # light background for a flashing "alarm" card -- paired with DANGER text/border, never color alone
SUCCESS = "#1E6F46"
WARNING = AMBER_900
INFO = BLACK_500

DISABLED_FILL = BLACK_100
DISABLED_TEXT = BLACK_300

# ---------------------------------------------------------------------------
# Figma "Mapped" variables not covered above (names are the Figma ones).
# ---------------------------------------------------------------------------

SURFACE_PAGE = CREAM                 # surface-page (hover fills)
SURFACE_SECONDARY = BACKGROUND      # surface-secondary / border-subtle
SURFACE_ACTION_LIGHT = "#FAE8C4"     # surface-action-light
SURFACE_SUCCESS = "#E7F6EE"          # surface-success
SURFACE_ERROR = "#F1D3D2"            # surface-error
SURFACE_WARNING = AMBER_100          # surface-warning
SURFACE_DANGER = DANGER              # surface-danger
SURFACE_DANGER_PRESSED = "#6B1712"   # surface-danger-pressed
BORDER_SUBTLE = SURFACE_SECONDARY    # border-subtle
BORDER_PRIMARY = BLACK_100           # border-primary
BORDER_SECONDARY = "#D9D7D4"         # border-secondary / border-disabled
BORDER_INVERSE = BLACK_500           # border-inverse
BORDER_SUCCESS = SUCCESS             # border-success
BORDER_ERROR = DANGER                 # border-error
BORDER_FOCUS = AMBER_500             # border-focus / border-action
TEXT_TERTIARY = BLACK_300            # text-tertiary / text-disabled
TEXT_ACTION = AMBER_900              # text-action / text-warning
TEXT_SUCCESS = SUCCESS               # text-success
TEXT_ERROR = DANGER                  # text-error
TEXT_ON_DANGER = WHITE               # text-on-danger
ICON_DEFAULT = "#161616"             # Icon/icon-default (Figma raw style)
ICON_PRIMARY = BLACK_900
ICON_SECONDARY = BLACK_500
ICON_TERTIARY = BLACK_300
ICON_ON_INVERSE = CREAM
ICON_ON_INVERSE_MUTED = BLACK_100
ICON_ACTION = AMBER_900
ICON_SUCCESS = SUCCESS
ICON_ERROR = DANGER

# ---------------------------------------------------------------------------
# Spacing scale (px)
# ---------------------------------------------------------------------------

SPACE_1 = 4
SPACE_2 = 8
SPACE_3 = 12
SPACE_4 = 16
SPACE_5 = 20
SPACE_6 = 24
SPACE_8 = 32
SPACE_10 = 40
SPACE_12 = 48
SPACE_16 = 64

# ---------------------------------------------------------------------------
# Radius scale (px)
# ---------------------------------------------------------------------------

RADIUS_SM = 4
RADIUS_MD = 8
RADIUS_LG = 12
RADIUS_XL = 16
RADIUS_PILL = 999

# ---------------------------------------------------------------------------
# Control heights (px). Primary actions and list rows must stay touch-
# friendly even though this is a mouse-first desktop app, since the PS
# corner's device may be used from a touchscreen till.
# ---------------------------------------------------------------------------

CONTROL_HEIGHT_PRIMARY = 48   # primary call-to-action buttons (e.g. "دفع", login)
CONTROL_HEIGHT_DEFAULT = 40   # ordinary buttons -- same height as inputs
CONTROL_HEIGHT_INPUT = 40     # text inputs, combo boxes, spin boxes
EMPTY_PLATE = 48              # Figma EmptyState icon plate
MENU_SEARCH_WIDTH = 320       # Figma 05 Menu search field
CHIP_STRIP_HEIGHT = 40        # menu categories strip (chips row)
MENU_CATEGORIES_WIDTH = 240   # Figma card is 240; the extra room fits the existing category controls
FIELD_WIDTH = 280             # Figma Input/Select width in filter rows
CONTROL_HEIGHT_ROW = 44       # list/table rows

# ---------------------------------------------------------------------------
# Typography
# ---------------------------------------------------------------------------

FONT_SIZE_CAPTION = 12        # Caption-1
FONT_SIZE_BODY = 15           # Body-2 / Label-2
FONT_SIZE_SMALL = 13          # Body-3 / Label-3
FONT_SIZE_SUBTITLE = 16       # Body-1 / Label-1
FONT_SIZE_TITLE = 20          # Title-2
FONT_SIZE_TITLE_LARGE = 24    # Title-1
FONT_SIZE_DISPLAY = 28        # Display-1: totals, prices, timers
FONT_SIZE_DISPLAY_CARD = 36   # big total / timer on Table & PS cards

# Figma line heights (px) for the sizes that use a fixed one; the rest are 1.6x.
LINE_HEIGHT_RATIO = 1.6
LINE_HEIGHT_TITLE_1 = 32
LINE_HEIGHT_TITLE_2 = 28
LINE_HEIGHT_DISPLAY_1 = 36

FONT_WEIGHT_REGULAR = 400
FONT_WEIGHT_MEDIUM = 500
FONT_WEIGHT_SEMIBOLD = 600
FONT_WEIGHT_BOLD = 700

# ---------------------------------------------------------------------------
# Component sizes taken from Figma (outer size, border included)
# ---------------------------------------------------------------------------

KEYPAD_KEY_WIDTH = 96
KEYPAD_KEY_HEIGHT = 48

SIDEBAR_WIDTH = 240
SIDEBAR_PADDING_X = 12
SIDEBAR_PADDING_Y = 24
SIDEBAR_ITEM_HEIGHT = 44
SIDEBAR_ITEM_GAP = 0
ICON_SIZE = 24

# Chips and price pills are 32px high. Qt draws a rounded box wrongly when
# border-radius exceeds half the height (the 999 "full" radius from Figma
# turns into square corners), so QSS uses half the height instead.
CHIP_HEIGHT = 32
RADIUS_CHIP = CHIP_HEIGHT // 2
