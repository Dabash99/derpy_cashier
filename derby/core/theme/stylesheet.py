"""Builds the single app-wide Qt stylesheet from derby/core/theme/tokens.py.

No gradients, shadows (QGraphicsEffect), or transition effects — those
visibly lag on old office PCs with weak/no GPU. Buttons and inputs are
sized generously (big tap targets) since the PlayStation corner's device
may be used from a touchscreen.

Backward-compatible selectors already used across every screen keep
working unchanged: role="title"/"subtitle"/"error" on QLabel, danger="true"
and flat="true" on QPushButton, active="true"/"false" on sidebar buttons,
and the #Sidebar/#Header object names. `variant="..."` is the newer,
broader hook (primary/secondary/ghost/card/chip/badge/table) screens can
opt into per docs/BRAND.md's visual language. A QPushButton with no
variant set renders as a neutral white/bordered button, NOT amber --
amber is reserved for variant="primary" on the handful of genuine
primary call-to-action buttons (pay, login, confirm payment), matching
docs/BRAND.md's 15%-amber usage ratio; tagging every button amber would
blow well past that and make nothing stand out.
"""
from __future__ import annotations

from derby.core.theme import tokens
from derby.core.utils.resource_path import resource_path

FONT_FAMILY = "Cairo"


def build_stylesheet() -> str:
    return """
    * {{
        font-family: "{font}";
        font-size: {font_size_body}px;
        color: {text_primary};
    }}

    QWidget {{
        background-color: {background};
    }}

    QMainWindow {{
        background-color: {background};
    }}

    /* Figma Dialog: white surface (24px padding / 14px gaps are applied by
       theme/dialog_style.py, QSS padding does not move a layout). */
    QDialog {{
        background-color: {surface};
    }}

    /* ---- Buttons --------------------------------------------------- */

    QCheckBox, QRadioButton {{
        min-height: {control_height_default}px;
        background-color: transparent;
    }}

    /* Figma Button: 40px, radius 8, Label-1 SemiBold. Every variant keeps a
       1px border (same color as its fill when it has no visible border) so
       the 2px focus border below can swap in with 1px less padding and not
       move the text. */
    QPushButton {{
        background-color: {surface};
        color: {text_primary};
        border: 1px solid {border_primary};
        border-radius: {radius_md}px;
        padding: 0px {space_4}px;
        min-height: {btn_content}px;
        font-size: {font_size_subtitle}px;
        font-weight: 600;
    }}

    QPushButton:hover {{
        background-color: {surface_page};
    }}

    QPushButton:pressed {{
        background-color: {surface_secondary};
    }}

    QPushButton:disabled {{
        background-color: {disabled_fill};
        color: {text_tertiary};
        border: 1px solid {border_secondary};
    }}

    /* Disabled wins over every variant fill (Figma Button / Disabled). */
    QPushButton[variant="primary"]:disabled, QPushButton[variant="secondary"]:disabled,
    QPushButton[variant="danger"]:disabled, QPushButton[danger="true"]:disabled {{
        background-color: {disabled_fill};
        color: {text_tertiary};
        border: 1px solid {border_secondary};
    }}

    QPushButton[variant="primary"] {{
        background-color: {primary_fill};
        color: {primary_text};
        border: 1px solid {primary_fill};
    }}

    QPushButton[variant="primary"]:hover {{
        background-color: {primary_fill_hover};
        border: 1px solid {primary_fill_hover};
    }}

    QPushButton[variant="primary"]:pressed {{
        background-color: {primary_fill_pressed};
        border: 1px solid {primary_fill_pressed};
    }}

    QPushButton[variant="secondary"] {{
        background-color: {secondary_fill};
        color: {secondary_text};
        border: 1px solid {secondary_fill};
    }}

    QPushButton[variant="secondary"]:hover {{
        background-color: {secondary_fill_hover};
        border: 1px solid {secondary_fill_hover};
    }}

    QPushButton[variant="secondary"]:pressed {{
        background-color: {secondary_fill_pressed};
        border: 1px solid {secondary_fill_pressed};
    }}

    QPushButton[flat="true"], QPushButton[variant="ghost"] {{
        background-color: transparent;
        color: {ghost_text};
        border: 1px solid {ghost_border};
    }}

    QPushButton[flat="true"]:hover, QPushButton[variant="ghost"]:hover {{
        background-color: {surface_page};
    }}

    QPushButton[flat="true"]:pressed, QPushButton[variant="ghost"]:pressed {{
        background-color: {surface_secondary};
    }}

    QPushButton[flat="true"]:disabled, QPushButton[variant="ghost"]:disabled {{
        background-color: transparent;
        color: {text_tertiary};
        border: 1px solid {border_secondary};
    }}

    QPushButton[danger="true"], QPushButton[variant="danger"] {{
        background-color: {danger};
        color: {text_on_danger};
        border: 1px solid {danger};
    }}

    QPushButton[danger="true"]:hover, QPushButton[variant="danger"]:hover {{
        background-color: {danger};
    }}

    QPushButton[danger="true"]:pressed, QPushButton[variant="danger"]:pressed {{
        background-color: {danger_pressed};
        border: 1px solid {danger_pressed};
    }}

    QPushButton[danger="true"]:disabled, QPushButton[variant="danger"]:disabled {{
        background-color: {disabled_fill};
        color: {text_tertiary};
        border: 1px solid {disabled_fill};
    }}

    /* A square, icon-only button (e.g. the Cashier working-page back
       button) -- min/max-width pinned to the SAME control-height token
       the base QPushButton rule above already uses for min-height, so
       the box is always exactly square and scales with that one token
       rather than a separate fixed width. */
    QPushButton[variant="iconSquare"] {{
        min-width: {btn_content}px;
        max-width: {btn_content}px;
        padding: 0px;
    }}

    /* ---- Focus (keyboard accessibility) ------------------------------
       Figma draws focus as a 2px border-focus border inside the box. QSS
       has no "inside outline", so the border grows from 1px to 2px and the
       padding shrinks by 1px to keep the box (and the text) where it was. */

    QPushButton:focus {{
        border: 2px solid {border_focus};
        padding: 0px {space_4_less}px;
        min-height: {btn_content_focus}px;
    }}

    /* ---- Inputs (Figma Input / Select) -------------------------------- */

    QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QTextEdit, QPlainTextEdit {{
        background-color: {surface};
        border: 1px solid {border_primary};
        border-radius: {radius_md}px;
        padding: 0px {space_3}px;
        min-height: {btn_content_input}px;
        font-size: {font_size_body}px;
        selection-background-color: {surface_action_light};
        selection-color: {text_primary};
    }}

    /* Figma Select: arrow-down-01 icon (24px) at the reading-end side. Qt
       mirrors subcontrol-position under RTL, so "right" lands on the left. */
    QComboBox::drop-down {{
        subcontrol-origin: padding;
        subcontrol-position: center right;
        width: {icon_size}px;
        border: none;
        margin-right: {space_2}px;
    }}

    QComboBox::down-arrow {{
        image: url({combo_arrow});
        width: {icon_size}px;
        height: {icon_size}px;
    }}

    /* SpinBox steppers: Figma has no spinner; keep them but as quiet
       arrow icons (arrow-down-01, flipped for up) instead of Qt's boxes. */
    QSpinBox::up-button, QDoubleSpinBox::up-button {{
        subcontrol-origin: border;
        subcontrol-position: top left;
        width: {icon_size}px;
        border: none;
        background: transparent;
    }}

    QSpinBox::down-button, QDoubleSpinBox::down-button {{
        subcontrol-origin: border;
        subcontrol-position: bottom left;
        width: {icon_size}px;
        border: none;
        background: transparent;
    }}

    QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {{
        image: url({spin_up});
        width: 16px;
        height: 16px;
    }}

    QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {{
        image: url({combo_arrow});
        width: 16px;
        height: 16px;
    }}

    QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus,
    QTextEdit:focus, QPlainTextEdit:focus {{
        border: 2px solid {border_focus};
        padding: 0px {space_3_less}px;
        min-height: {btn_content_input_focus}px;
    }}

    QLineEdit[error="true"], QComboBox[error="true"], QSpinBox[error="true"] {{
        border: 2px solid {border_error};
        padding: 0px {space_3_less}px;
        min-height: {btn_content_input_focus}px;
    }}

    QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled,
    QDoubleSpinBox:disabled, QTextEdit:disabled, QPlainTextEdit:disabled {{
        background-color: {surface_secondary};
        border: 1px solid {border_secondary};
        color: {text_tertiary};
    }}

    /* Field label above an input: Label-2 Medium, secondary text. */
    QLabel[role="fieldLabel"] {{
        color: {text_secondary};
        font-weight: 500;
    }}

    /* Figma Toast (inverse pill) and Loading skeleton bars. */
    QWidget[variant="toast"] {{
        background-color: {sidebar_background};
        border-radius: {radius_md}px;
    }}

    QLabel[role="toastText"] {{
        color: {cream};
        font-weight: 600;
    }}

    QFrame[variant="skeletonHeader"] {{
        background-color: {sidebar_background};
        border: none;
        min-height: {header_min_height}px;
        max-height: {header_min_height}px;
    }}

    QFrame[variant="skeletonBar"] {{
        background-color: {border_secondary};
        border: none;
        border-radius: {radius_sm}px;
        min-height: 16px;
        max-height: 16px;
    }}

    /* Figma EmptyState: 48px round plate + Label-1 SemiBold message. */
    QFrame[variant="emptyIcon"] {{
        background-color: {surface_secondary};
        border: none;
        border-radius: {empty_plate_radius}px;
        min-width: {empty_plate}px;
        max-width: {empty_plate}px;
        min-height: {empty_plate}px;
        max-height: {empty_plate}px;
    }}

    QLabel[role="emptyMessage"] {{
        color: {text_secondary};
        font-weight: 600;
    }}

    /* Dialog heading (Figma Title-2 Bold, 20px). */
    QLabel[role="dialogTitle"] {{
        font-size: {font_size_title}px;
        font-weight: 700;
    }}

    /* Dialog total (Figma Display-1 Bold, action text color) and the
       green confirmation line ("الباقي: ..."). */
    QLabel[role="dialogTotal"] {{
        color: {text_action};
        font-size: {font_size_display}px;
        font-weight: 700;
    }}

    QLabel[role="successText"] {{
        color: {text_success};
        font-size: {font_size_subtitle}px;
        font-weight: 700;
    }}

    /* Block heading inside a page/card (Figma Label-1 Bold, 16px). */
    QLabel[role="blockTitle"] {{
        font-size: {font_size_subtitle}px;
        font-weight: 700;
    }}

    /* Small muted explanation under a title or a toggle (Caption-1). */
    QLabel[role="captionMuted"] {{
        color: {text_secondary};
        font-size: {font_size_caption}px;
    }}

    /* Secondary body text (footers, summaries). */
    QLabel[role="bodySecondary"] {{
        color: {text_secondary};
    }}

    /* Inline validation message under an input: Caption-1 Medium. */
    QLabel[role="fieldError"] {{
        color: {text_error};
        font-size: {font_size_caption}px;
        font-weight: 500;
    }}

    /* ---- Labels -------------------------------------------------- */

    QLabel {{
        background-color: transparent;
    }}

    QLabel[role="title"] {{
        font-size: {font_size_title}px;
        font-weight: 700;
        padding-right: 8px;
    }}

    QLabel[role="subtitle"] {{
        color: {text_secondary};
    }}

    QLabel[role="error"] {{
        color: {danger};
    }}

    QLabel[role="success"] {{
        color: {success};
        font-weight: 600;
    }}

    QLabel[role="warning"] {{
        color: {warning};
        font-weight: 600;
    }}

    /* Figma text styles used by the Home / card components. */
    QLabel[role="pageTitle"] {{
        font-size: {font_size_display}px;
        font-weight: 700;
    }}

    QLabel[role="sectionTitle"] {{
        font-size: {font_size_subtitle}px;
        font-weight: 700;
    }}

    QLabel[role="tileLabel"] {{
        color: {text_secondary};
        font-size: {font_size_small}px;
        font-weight: 500;
    }}

    QLabel[role="tileValue"],
    QFrame[variant="statTile"] QLabel[role="success"],
    QFrame[variant="statTile"] QLabel[role="warning"],
    QFrame[variant="statTile"] QLabel[role="error"] {{
        font-size: {font_size_title_large}px;
        font-weight: 700;
    }}

    QLabel[role="cardName"] {{
        font-size: {font_size_subtitle}px;
        font-weight: 700;
    }}

    QLabel[role="cardTimer"] {{
        font-size: {font_size_title}px;
        font-weight: 700;
    }}

    QLabel[role="cardPrice"] {{
        font-size: {font_size_body}px;
        font-weight: 600;
    }}

    QLabel[role="cardMeta"] {{
        color: {text_secondary};
        font-size: {font_size_small}px;
    }}

    QLabel[role="bannerText"] {{
        font-size: {font_size_body}px;
        font-weight: 600;
    }}

    QLabel[variant="chip"] {{
        background-color: {surface};
        border: 1px solid {border_primary};
        border-radius: {radius_chip}px;
        padding: {space_1}px {space_4}px;
    }}

    /* Figma Badge: radius 4, 4/8 padding, Caption-1 SemiBold. `tone`
       picks the fill/text pair; state is never color alone -- every badge
       carries its own label text. */
    QLabel[variant="badge"] {{
        background-color: {surface_action_light};
        color: {text_primary};
        border-radius: {radius_sm}px;
        padding: {space_1}px {space_2}px;
        font-size: {font_size_caption}px;
        font-weight: 600;
    }}

    QLabel[variant="badge"][tone="success"] {{
        background-color: {surface_success};
        color: {text_success};
    }}

    QLabel[variant="badge"][tone="danger"] {{
        background-color: {surface_error};
        color: {text_error};
    }}

    QLabel[variant="badge"][tone="neutral"] {{
        background-color: {surface_secondary};
        color: {text_secondary};
    }}

    /* Badge component (components/badge.py): box + label, tinted by tone. */
    QFrame[variant="badgeBox"] {{
        background-color: {surface_action_light};
        border: none;
        border-radius: {radius_sm}px;
    }}

    QFrame[variant="badgeBox"][tone="success"] {{ background-color: {surface_success}; }}
    QFrame[variant="badgeBox"][tone="danger"] {{ background-color: {surface_error}; }}
    QFrame[variant="badgeBox"][tone="neutral"] {{ background-color: {surface_secondary}; }}

    QLabel[role="badgeText"] {{
        background-color: transparent;
        color: {text_primary};
        font-size: {font_size_caption}px;
        font-weight: 600;
    }}

    QLabel[role="badgeText"][tone="success"] {{ color: {text_success}; }}
    QLabel[role="badgeText"][tone="danger"] {{ color: {text_error}; }}
    QLabel[role="badgeText"][tone="neutral"] {{ color: {text_secondary}; }}

    /* ---- Chips (Figma Chip: 32px pill, Label-2 SemiBold) -------------- */

    QPushButton[variant="chip"] {{
        background-color: {surface};
        color: {text_primary};
        border: 1px solid {border_primary};
        border-radius: {radius_chip}px;
        padding: 0px {space_4}px;
        min-height: 32px;
        max-height: 32px;
        font-size: {font_size_body}px;
        font-weight: 600;
    }}

    QPushButton[variant="chip"]:hover {{
        background-color: {surface_page};
    }}

    QPushButton[variant="chip"][selected="true"], QPushButton[variant="chip"]:checked {{
        background-color: {primary_fill};
        color: {primary_text};
        border: 1px solid {primary_fill};
    }}

    /* Figma Checkbox: 20px box, 1.5px border, radius 4; checked = action
       fill with a check mark. */
    QCheckBox::indicator {{
        width: 17px;
        height: 17px;
        background-color: {surface};
        border: 1.5px solid {border_primary};
        border-radius: {radius_sm}px;
    }}

    QCheckBox::indicator:checked {{
        background-color: {primary_fill};
        border-color: {primary_fill};
        image: url({check_mark});
    }}

    QCheckBox::indicator:disabled {{
        background-color: {disabled_fill};
        border-color: {border_secondary};
    }}

    /* A checkable filter drawn as a Figma Chip (menu "show inactive"). */
    QCheckBox[variant="chip"] {{
        background-color: {surface};
        color: {text_primary};
        border: 1px solid {border_primary};
        border-radius: {radius_chip}px;
        padding: 0px {space_4}px;
        min-height: 30px;
        spacing: 0px;
        font-size: {font_size_body}px;
        font-weight: 600;
    }}

    QCheckBox[variant="chip"]::indicator {{
        width: 0px;
        height: 0px;
        border: none;
        background: transparent;
        image: none;
    }}

    QCheckBox[variant="chip"]:checked {{
        background-color: {primary_fill};
        color: {primary_text};
        border: 1px solid {primary_fill};
    }}

    /* ---- Cards / surfaces ------------------------------------------- */

    QFrame[variant="card"], QWidget[variant="card"] {{
        background-color: {surface};
        border: 1px solid {surface_border};
        border-radius: {radius_lg}px;
    }}

    /* PlayStation prepaid alarm: flashed on/off by the screen's own
       1-second timer (see playstation_screen.py) -- color is paired with
       the card's own text/buttons, never used alone to convey state. */
    QFrame[variant="card"][prepaidAlarm="true"] {{
        background-color: {danger_tint};
        border: 2px solid {danger};
    }}

    /* ---- StripCard family (Figma StatTile / OpenOrderCard) -------------
       Background + border here; the 6px strip and the watermark are
       painted by components/strip_card.py. */

    QFrame[variant="statTile"] {{
        background-color: {surface};
        border: 1px solid {border_primary};
        border-radius: {radius_lg}px;
    }}

    QFrame[variant="statTile"] QLabel, QFrame[variant="openOrderCard"] QLabel {{
        background-color: transparent;
    }}

    /* Figma OpenOrderCard: 1px border, 4px on the right (reading-start)
       edge. PlayStation cards use the action color; an order open for too
       long ("stale") turns action-light with an inverse border. */
    QFrame[variant="openOrderCard"] {{
        background-color: {surface};
        border: 1px solid {border_primary};
        border-right: 4px solid {border_primary};
        border-radius: {radius_lg}px;
    }}

    QFrame[variant="openOrderCard"][kind="playstation"] {{
        border: 1px solid {amber_500};
        border-right: 4px solid {amber_500};
    }}

    QFrame[variant="openOrderCard"][stale="true"] {{
        background-color: {surface_action_light};
        border: 1px solid {border_inverse};
        border-right: 4px solid {border_inverse};
    }}

    /* ---- Table / Takeaway / Device cards (StripCard family) ------------ */

    QFrame[variant="tableCard"] {{
        background-color: {surface};
        border: 1px solid {border_primary};
        border-radius: {radius_lg}px;
    }}

    QFrame[variant="tableCard"] QLabel {{
        background-color: transparent;
    }}

    QLabel[role="cardHeading"] {{
        font-size: {font_size_title}px;
        font-weight: 700;
    }}

    QLabel[role="cardBigNumber"] {{
        font-size: {font_size_card_display}px;
        font-weight: 700;
    }}

    QLabel[role="cardMetaCenter"] {{
        color: {text_secondary};
        font-size: {font_size_small}px;
    }}

    QLabel[role="cardMetaStrong"] {{
        font-size: {font_size_small}px;
        font-weight: 500;
    }}

    QLabel[role="cardFlag"] {{
        color: {text_error};
        font-size: {font_size_caption}px;
        font-weight: 600;
    }}

    /* ---- PlayStation DeviceCard ---------------------------------------- */

    QFrame[variant="deviceCard"] {{
        background-color: {surface};
        border: 1px solid {border_primary};
        border-radius: {radius_lg}px;
    }}

    QFrame[variant="deviceCard"] QLabel {{
        background-color: transparent;
    }}

    /* PrepaidExpired: error fill + 2px error border. While the alarm is
       unacknowledged the card blinks to white on the "off" beat. */
    QFrame[variant="deviceCard"][prepaidExpired="true"] {{
        background-color: {surface_error};
        border: 2px solid {border_error};
    }}

    QFrame[variant="deviceCard"][prepaidExpired="true"][flashOff="true"] {{
        background-color: {surface};
    }}

    QLabel[role="cardBigNumberError"] {{
        color: {text_error};
        font-size: {font_size_card_display}px;
        font-weight: 700;
    }}

    /* Figma card actions: 32px high (the match buttons stay 40px). */
    QPushButton[dense="true"] {{
        min-height: 30px;
        padding: 0px {space_2}px;
    }}

    QPushButton[dense="true"]:focus {{
        padding: 0px {dense_pad_focus}px;
    }}

    /* Figma ProgressBar: 12px track, dark fill, fully rounded ends. */
    QProgressBar {{
        background-color: {border_primary};
        border: none;
        border-radius: 6px;
        min-height: 12px;
        max-height: 12px;
    }}

    QProgressBar::chunk {{
        background-color: {jet_black};
        border-radius: 6px;
    }}

    /* "طلب جديد" panel and other white panels that hold a form. */
    QFrame[variant="panel"] {{
        background-color: {surface};
        border: 1px solid {border_primary};
        border-radius: {radius_lg}px;
    }}

    QFrame[variant="panel"] QLabel {{
        background-color: transparent;
    }}

    /* ---- Cashier product cards (Phase 10) ------------------------------ */

    /* Figma ProductCard: radius 12, strip + watermark painted by StripCard. */
    QFrame[variant="productCard"] {{
        background-color: {surface};
        border: 1px solid {border_primary};
        border-radius: {radius_lg}px;
    }}

    QFrame[variant="productCard"]:hover {{
        border: 1px solid {amber_500};
    }}

    QFrame[variant="productCard"][pressed="true"] {{
        border: 1px solid {amber_500};
        background-color: {surface_action_light};
    }}

    QFrame[variant="productCard"] QLabel {{
        background-color: transparent;
    }}

    QLabel[role="productName"] {{
        font-size: {font_size_subtitle}px;
        font-weight: 600;
    }}

    QFrame[variant="productCard"] QLabel[variant="pricePill"] {{
        background-color: {primary_fill};
        color: {primary_text};
        border-radius: {radius_chip}px;
        padding: {space_1}px {space_3}px;
        font-size: {font_size_body}px;
        font-weight: 700;
    }}

    /* A bare row container that must show its card, not the page color. */
    QWidget[variant="plain"] {{
        background: transparent;
    }}

    QLabel[role="cartLine"] {{
        font-size: {font_size_body}px;
        font-weight: 500;
    }}

    QLabel[role="cartTotal"] {{
        font-size: {font_size_title_large}px;
        font-weight: 700;
    }}

    /* Figma Banner: 48px, warning fill, 2px amber bottom edge, radius 8.
       tone="error" swaps to the error fill. */
    QWidget[variant="banner"] {{
        background-color: {surface_warning};
        border-bottom: 2px solid {amber_300};
        border-radius: {radius_md}px;
        min-height: 48px;
    }}

    QWidget[variant="banner"][tone="error"] {{
        background-color: {surface_error};
        border-bottom: 2px solid {danger};
    }}

    QWidget[variant="banner"] QLabel {{
        background-color: transparent;
    }}

    /* Small button inside banners/rows (not a Figma size; keeps a banner at 48px). */
    QPushButton[compact="true"] {{
        min-height: 26px;
        padding: 0px {space_3}px;
        font-size: {font_size_small}px;
    }}

    QPushButton[compact="true"]:focus {{
        padding: 0px {space_3_less}px;
    }}

    /* ---- Scrollbars: thin, rounded, no arrow buttons ------------------ */

    QScrollBar:vertical {{
        background: transparent;
        width: {space_2}px;
        margin: 0px;
    }}

    QScrollBar::handle:vertical {{
        background: {border_primary};
        border-radius: {radius_sm}px;
        min-height: {control_height_default}px;
    }}

    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
        height: 0px;
        border: none;
        background: none;
    }}

    QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
        background: none;
    }}

    QScrollArea, QScrollArea > QWidget, QScrollArea > QWidget > QWidget {{
        background: transparent;
        border: none;
    }}

    /* ---- Sidebar / header -------------------------------------------- */

    #Sidebar, QWidget[variant="sidebar"] {{
        background-color: {sidebar_background};
    }}

    /* Qt's native vertical scrollbar (groove + square up/down arrow
       buttons) is never styled anywhere else in the app and renders in
       the OS's own light-grey widget style -- against the black sidebar
       that showed up as a stray light/black square right under the
       header, at both ends of the scrollbar track. A borderless, thin,
       themed bar (no arrow-button subcontrols at all) replaces it. */
    #SidebarScrollArea QScrollBar:vertical {{
        background: transparent;
        width: {space_2}px;
        margin: 0px;
    }}

    #SidebarScrollArea QScrollBar::handle:vertical {{
        background: {surface_border};
        border-radius: {radius_sm}px;
        min-height: {control_height_default}px;
    }}

    #SidebarScrollArea QScrollBar::handle:vertical:hover {{
        background: {amber_500};
    }}

    #SidebarScrollArea QScrollBar::add-line:vertical,
    #SidebarScrollArea QScrollBar::sub-line:vertical {{
        height: 0px;
        border: none;
        background: none;
    }}

    #SidebarScrollArea QScrollBar::add-page:vertical,
    #SidebarScrollArea QScrollBar::sub-page:vertical {{
        background: none;
    }}

    #SidebarScrollArea, #SidebarScrollArea QWidget {{
        background-color: transparent;
        border: none;
    }}

    #Sidebar QPushButton, QWidget[variant="sidebar"] QPushButton {{
        background-color: transparent;
        color: {text_on_dark};
        text-align: left;
        border: none;
        border-radius: 0px;
        padding: 0px {space_4}px;
        min-height: {sidebar_item_height}px;
        max-height: {sidebar_item_height}px;
        font-size: {font_size_subtitle}px;
        font-weight: 500;
    }}

    #Sidebar QPushButton:hover, QWidget[variant="sidebar"] QPushButton:hover {{
        background-color: {sidebar_active};
    }}

    /* Figma SidebarItem Active: inverse-hover fill, 3px action bar on the
       right edge, Label-1 Bold in text-action. */
    #Sidebar QPushButton[active="true"], QWidget[variant="sidebar"] QPushButton[active="true"] {{
        background-color: {sidebar_active};
        color: {text_action};
        font-weight: 700;
        border-right: 3px solid {amber_500};
    }}

    #SidebarColumn, #Header, QWidget[variant="header"] {{
        background-color: {header_background};
        color: {text_on_dark};
    }}

    /* Brand block (Figma sidebar title: Title-2 Bold, cream). */
    #Header QLabel, QWidget[variant="header"] QLabel {{
        color: {text_on_dark};
        background-color: transparent;
    }}

    #Header QLabel[role="sidebarBrand"] {{
        font-size: {font_size_title}px;
        font-weight: 700;
    }}

    #Header QLabel[role="sidebarUser"] {{
        color: {text_on_dark_muted};
        font-size: {font_size_caption}px;
        font-weight: 500;
    }}

    /* Icon-only button on the black sidebar (Figma IconButton, hover fill). */
    #Header QPushButton[variant="sidebarIcon"] {{
        background-color: transparent;
        border: none;
        border-radius: {radius_md}px;
        padding: 0px;
        min-width: 36px;
        max-width: 36px;
        min-height: 36px;
        max-height: 36px;
    }}

    #Header QPushButton[variant="sidebarIcon"]:hover {{
        background-color: {sidebar_active};
    }}

    /* ---- Login (Figma 03 Auth / Login) -------------------------------- */

    #LoginScreen {{
        background-color: {surface_secondary};
    }}

    QFrame[variant="authCard"] {{
        background-color: {surface};
        border: 1px solid {border_primary};
        border-radius: {radius_xl}px;
    }}

    QFrame[variant="authCard"] QLabel {{
        background-color: transparent;
    }}

    QLabel[role="brand"] {{
        font-size: 26px;
        font-weight: 700;
    }}

    QFrame[variant="authCard"] QLabel[variant="brandMark"] {{
        background-color: {primary_fill};
        border-radius: {radius_lg}px;
    }}

    QLabel[role="pinPrompt"] {{
        font-size: {font_size_subtitle}px;
        font-weight: 700;
    }}

    /* Figma KeypadKey: 96x48 outer, Title-2 SemiBold. Size lives here, not
       in setFixedSize(): Qt re-derives min/max size from the stylesheet when
       a widget is polished and would overwrite it. QSS sizes exclude the
       1px border, hence the "- 2". */
    QPushButton[variant="keypad"] {{
        font-size: {font_size_title}px;
        font-weight: 600;
        padding: 0px;
        min-width: {keypad_w}px;
        max-width: {keypad_w}px;
        min-height: {keypad_h}px;
        max-height: {keypad_h}px;
    }}

    #LoginKeypad {{
        background-color: transparent;
    }}

    /* ---- Tables -------------------------------------------------- */

    /* Figma TableHeader (inverse, 40px, semibold 15) + TableRow (44px,
       subtle bottom border). The frame is a 12px-radius white card. */

    QTableWidget, QTableView, QWidget[variant="table"] {{
        background-color: {surface};
        border: 1px solid {border_primary};
        border-radius: {radius_xl}px;
        gridline-color: {border_subtle};
        outline: 0;
    }}

    /* A table drawn inside a card: the card already has the border. */
    QTableWidget[embedded="true"] {{
        border: none;
        border-radius: 0px;
    }}

    QHeaderView {{
        background-color: {sidebar_background};
        border: none;
        border-top-left-radius: {radius_lg}px;
        border-top-right-radius: {radius_lg}px;
    }}

    QHeaderView::section {{
        background-color: {sidebar_background};
        color: {cream};
        border: none;
        padding: 0px {space_4}px;
        min-height: {header_min_height}px;
        font-size: {font_size_body}px;
        font-weight: 600;
    }}

    QTableWidget::item, QTableView::item {{
        min-height: {control_height_row}px;
        padding: 0px {space_4}px;
        border-bottom: 1px solid {border_subtle};
    }}

    /* Dense tables (menu products): 8px instead of 16px per side. */
    QTableWidget[compactCells="true"]::item {{
        padding: 0px {space_2}px;
    }}

    QTableWidget[compactCells="true"] QHeaderView::section {{
        padding: 0px {space_2}px;
    }}

    QTableWidget::item:selected, QTableView::item:selected {{
        background-color: {surface_secondary};
        color: {text_primary};
    }}

    QListWidget {{
        background-color: {surface};
        border: 1px solid {surface_border};
        border-radius: {radius_md}px;
    }}

    /* Chips row (menu categories): each item is a Figma Chip. */
    QListWidget[chips="true"] {{
        border: none;
        background: transparent;
    }}

    QListWidget[chips="true"]::item {{
        min-height: 30px;
        max-height: 30px;
        padding: 0px {space_4}px;
        border: 1px solid {border_primary};
        border-radius: {radius_chip}px;
        background-color: {surface};
        font-weight: 600;
    }}

    QListWidget[chips="true"]::item:selected {{
        background-color: {primary_fill};
        color: {primary_text};
        border: 1px solid {primary_fill};
    }}

    QListWidget::item {{
        min-height: {control_height_row}px;
        padding: {space_2}px {space_3}px;
    }}

    QListWidget::item:selected {{
        background-color: {amber_100};
        color: {text_on_amber};
    }}

    /* ---- Simple proportional bars (dashboard category/PS split) ---- */

    QWidget[variant="barTrack"] {{
        background-color: {surface_border};
        border-radius: {radius_sm}px;
    }}

    QWidget[variant="barFill"] {{
        background-color: {sidebar_background};
        border-radius: {radius_sm}px;
    }}

    QWidget[variant="barFillAccent"] {{
        background-color: {amber_500};
        border-radius: {radius_sm}px;
    }}

    /* ---- Tabs -------------------------------------------------- */

    QTabWidget::pane {{
        border: none;
        background: transparent;
    }}

    QTabBar::tab {{
        min-height: 44px;
        padding: 0px {space_4}px;
        margin-right: 0px;
        border: none;
        color: {text_secondary};
        font-size: {font_size_subtitle}px;
        font-weight: 500;
        border-bottom: 2px solid transparent;
    }}

    QTabBar::tab:selected {{
        color: {text_action};
        font-weight: 600;
        border-bottom: 2px solid {amber_500};
    }}
    """.format(
        font=FONT_FAMILY,
        font_size_body=tokens.FONT_SIZE_BODY,
        font_size_small=tokens.FONT_SIZE_SMALL,
        font_size_title=tokens.FONT_SIZE_TITLE,
        font_size_caption=tokens.FONT_SIZE_CAPTION,
        radius_xl=tokens.RADIUS_XL,
        jet_black=tokens.JET_BLACK,
        font_size_card_display=tokens.FONT_SIZE_DISPLAY_CARD,
        font_size_display=tokens.FONT_SIZE_DISPLAY,
        font_size_title_large=tokens.FONT_SIZE_TITLE_LARGE,
        border_inverse=tokens.BORDER_INVERSE,
        sidebar_item_height=tokens.SIDEBAR_ITEM_HEIGHT,
        keypad_w=tokens.KEYPAD_KEY_WIDTH - 2,
        keypad_h=tokens.KEYPAD_KEY_HEIGHT - 2,
        surface_page=tokens.SURFACE_PAGE,
        surface_warning=tokens.SURFACE_WARNING,
        surface_secondary=tokens.SURFACE_SECONDARY,
        surface_action_light=tokens.SURFACE_ACTION_LIGHT,
        surface_success=tokens.SURFACE_SUCCESS,
        surface_error=tokens.SURFACE_ERROR,
        border_primary=tokens.BORDER_PRIMARY,
        border_secondary=tokens.BORDER_SECONDARY,
        border_focus=tokens.BORDER_FOCUS,
        border_error=tokens.BORDER_ERROR,
        text_tertiary=tokens.TEXT_TERTIARY,
        text_action=tokens.TEXT_ACTION,
        text_success=tokens.TEXT_SUCCESS,
        text_error=tokens.TEXT_ERROR,
        text_on_danger=tokens.TEXT_ON_DANGER,
        space_3_less=tokens.SPACE_3 - 1,
        space_4_less=tokens.SPACE_4 - 1,
        font_size_subtitle=tokens.FONT_SIZE_SUBTITLE,
        text_primary=tokens.TEXT_PRIMARY,
        text_secondary=tokens.TEXT_SECONDARY,
        text_on_dark=tokens.TEXT_ON_DARK,
        text_on_dark_muted=tokens.TEXT_ON_DARK_MUTED,
        text_on_amber=tokens.TEXT_ON_AMBER,
        background=tokens.BACKGROUND,
        surface=tokens.SURFACE,
        surface_border=tokens.SURFACE_BORDER,
        amber_100=tokens.AMBER_100,
        amber_300=tokens.AMBER_300,
        amber_500=tokens.AMBER_500,
        header_min_height=40,
        dense_pad_focus=tokens.SPACE_2 - 1,
        spin_up=resource_path("assets", "brand", "icons", "arrow-up-01-dark-24-1x.png").as_posix(),
        check_mark=resource_path("assets", "brand", "icons", "check-mark-dark-16-1x.png").as_posix(),
        # QSS min-height is the content box: subtract the 1px border (2px when focused).
        btn_content=tokens.CONTROL_HEIGHT_DEFAULT - 2,
        btn_content_focus=tokens.CONTROL_HEIGHT_DEFAULT - 4,
        btn_content_input=tokens.CONTROL_HEIGHT_INPUT - 2,
        btn_content_input_focus=tokens.CONTROL_HEIGHT_INPUT - 4,
        empty_plate=tokens.EMPTY_PLATE,
        empty_plate_radius=tokens.EMPTY_PLATE // 2,
        combo_arrow=resource_path("assets", "brand", "icons", "arrow-down-01-dark-24-1x.png").as_posix(),
        cream=tokens.CREAM,
        border_subtle=tokens.BORDER_SUBTLE,
        primary_fill=tokens.PRIMARY_FILL,
        primary_fill_hover=tokens.PRIMARY_FILL_HOVER,
        primary_fill_pressed=tokens.PRIMARY_FILL_PRESSED,
        primary_text=tokens.PRIMARY_TEXT,
        secondary_fill=tokens.SECONDARY_FILL,
        secondary_fill_hover=tokens.SECONDARY_FILL_HOVER,
        secondary_fill_pressed=tokens.SECONDARY_FILL_PRESSED,
        secondary_text=tokens.SECONDARY_TEXT,
        ghost_text=tokens.GHOST_TEXT,
        ghost_border=tokens.GHOST_BORDER,
        danger=tokens.DANGER,
        danger_pressed=tokens.DANGER_PRESSED,
        danger_tint=tokens.DANGER_TINT,
        success=tokens.SUCCESS,
        warning=tokens.WARNING,
        disabled_fill=tokens.DISABLED_FILL,
        sidebar_background=tokens.SIDEBAR_BACKGROUND,
        sidebar_active=tokens.SIDEBAR_ACTIVE,
        header_background=tokens.HEADER_BACKGROUND,
        radius_sm=tokens.RADIUS_SM,
        radius_md=tokens.RADIUS_MD,
        radius_lg=tokens.RADIUS_LG,
        radius_chip=tokens.RADIUS_CHIP,
        space_1=tokens.SPACE_1,
        space_2=tokens.SPACE_2,
        icon_size=tokens.ICON_SIZE,
        space_3=tokens.SPACE_3,
        space_4=tokens.SPACE_4,
        control_height_default=tokens.CONTROL_HEIGHT_DEFAULT,
        control_height_row=tokens.CONTROL_HEIGHT_ROW,
    )
