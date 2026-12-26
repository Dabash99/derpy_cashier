"""Covers the redesigned cashier product cards (derby/features/pos/
product_card.py) and the grid that lays them out (product_grid.py),
offscreen per the project's working rules.
"""
from __future__ import annotations

from PySide2.QtGui import QFont, QFontMetrics, QImage

from derby.core.db import categories_repo, products_repo
from derby.core.i18n import ar
from derby.features.pos.product_card import ProductCard, wrap_to_lines


def test_wrap_to_lines_never_exceeds_two_lines_and_elides_with_ellipsis(qapp):
    metrics = QFontMetrics(QFont("Arial", 10))
    long_name = "آيس أمريكان كوفي حليب بالكراميل وقطع الشوكولاتة الفاخرة جدا جدا جدا"
    lines = wrap_to_lines(long_name, metrics, 150)
    assert len(lines) <= 2
    assert lines[-1].endswith("…")


def test_wrap_to_lines_short_name_fits_on_one_line_no_ellipsis(qapp):
    metrics = QFontMetrics(QFont("Arial", 10))
    lines = wrap_to_lines("قهوة", metrics, 150)
    assert len(lines) == 1
    assert not lines[0].endswith("…")


def test_wrap_to_lines_handles_a_single_very_long_word_with_no_spaces(qapp):
    metrics = QFontMetrics(QFont("Arial", 10))
    word = "سوبر" * 20
    lines = wrap_to_lines(word, metrics, 150)
    assert len(lines) <= 2
    assert lines[-1].endswith("…")


def test_product_card_with_no_image_shows_placeholder(qapp):
    card = ProductCard("قهوة", 2500, None)
    assert not card._image_label.pixmap().isNull()


def test_product_card_with_missing_image_file_falls_back_to_placeholder(qapp):
    card = ProductCard("قهوة", 2500, "does-not-exist.jpg")
    card.load_image()
    assert not card._image_label.pixmap().isNull()


def test_product_card_with_huge_and_tiny_images_render_at_fixed_card_size(qapp, tmp_path, monkeypatch):
    monkeypatch.setattr("derby.features.menu.images.app_data_dir", lambda: tmp_path)
    from derby.features.menu import images

    huge_source = tmp_path / "huge.png"
    huge_image = QImage(4000, 3000, QImage.Format_RGB32)
    huge_image.fill(0xFF0000)
    huge_image.save(str(huge_source), "PNG")
    huge_file = images.save_product_image(huge_source)

    tiny_source = tmp_path / "tiny.png"
    tiny_image = QImage(4, 4, QImage.Format_RGB32)
    tiny_image.fill(0x00FF00)
    tiny_image.save(str(tiny_source), "PNG")
    tiny_file = images.save_product_image(tiny_source)

    from derby.features.pos.product_card import IMAGE_HEIGHT, IMAGE_WIDTH

    for file_name in (huge_file, tiny_file):
        card = ProductCard("منتج", 1000, file_name)
        card.load_image()
        pixmap = card._image_label.pixmap()
        assert not pixmap.isNull()
        assert pixmap.width() == IMAGE_WIDTH
        assert pixmap.height() == IMAGE_HEIGHT


def test_product_card_name_label_never_clips_a_very_long_arabic_name(qapp):
    long_name = "جالكسي حجم كبير مع إضافات كريمة وشوكولاتة ورقائق بسكويت فاخرة جدا"
    card = ProductCard(long_name, 2500, None)
    text = card._name_label.text()
    assert text.count("\n") <= 1  # at most 2 lines


def test_product_card_long_price_renders_without_error(qapp):
    card = ProductCard("منتج", 99999999, None)
    assert "ج.م" in card._price_label.text()


def test_product_grid_builds_with_many_category_chips(qapp, db_conn):
    # Each category needs at least one active product to earn a chip --
    # see test_product_grid_hides_category_chip_with_no_active_products.
    for index in range(15):
        category_id = categories_repo.create_category(db_conn, "قسم {0}".format(index))
        products_repo.create_product(db_conn, category_id, "منتج {0}".format(index), "", 1000)
    from derby.features.pos.product_grid import ProductGrid

    grid = ProductGrid(db_conn)
    assert grid._chips_layout.count() >= 16  # 15 categories + "الكل" (+ stretch)


def test_product_grid_handles_products_with_edge_case_names_and_prices(qapp, db_conn):
    category_id = categories_repo.create_category(db_conn, "مشروبات")
    products_repo.create_product(db_conn, category_id, "آيس أمريكان كوفي حليب", "", 2500)
    products_repo.create_product(db_conn, category_id, "جالكسي حجم كبير", "", 15000)
    products_repo.create_product(
        db_conn, category_id, "اسم طويل جدا جدا جدا جدا جدا جدا جدا جدا جدا جدا جدا", "", 99999999
    )

    from derby.features.pos.product_grid import ProductGrid

    grid = ProductGrid(db_conn)
    assert len(grid._cards) == 3


def test_product_grid_click_emits_product_id(qapp, db_conn):
    category_id = categories_repo.create_category(db_conn, "مشروبات")
    product_id = products_repo.create_product(db_conn, category_id, "قهوة", "", 2500)

    from derby.features.pos.product_grid import ProductGrid

    grid = ProductGrid(db_conn)
    received = []
    grid.product_clicked.connect(received.append)
    grid._cards[0].clicked.emit()
    assert received == [product_id]


def test_product_grid_never_shows_an_archived_product_or_category(qapp, db_conn):
    """The cashier must never see an archived item (CLAUDE.md: "hidden
    from the cashier, the products table, CSV export, and every
    picker") -- even one with real order history, archived here via
    menu_service exactly as the Menu screen's "حذف" button would."""
    from derby.core.db import orders_repo, users_repo
    from derby.features.menu import menu_service
    from derby.features.pos.product_grid import ProductGrid

    owner_id = users_repo.create_user(db_conn, "Owner", users_repo.ROLE_OWNER, "1111")
    owner = users_repo.get_user(db_conn, owner_id)
    category_id = categories_repo.create_category(db_conn, "مشروبات")
    kept_id = products_repo.create_product(db_conn, category_id, "شاي", "", 1500)
    archived_product_id = products_repo.create_product(db_conn, category_id, "قهوة", "", 2500)
    order_id = orders_repo.create_order(db_conn, None, owner_id)
    orders_repo.create_order_item(db_conn, order_id, "product", archived_product_id, "قهوة", 2500, 1, 2500)
    menu_service.delete_product(db_conn, archived_product_id, owner)
    assert products_repo.get_product(db_conn, archived_product_id)["is_archived"] == 1

    other_category_id = categories_repo.create_category(db_conn, "فارغ")
    other_product_id = products_repo.create_product(db_conn, other_category_id, "عصير", "", 1000)
    order_id_2 = orders_repo.create_order(db_conn, None, owner_id)
    orders_repo.create_order_item(db_conn, order_id_2, "product", other_product_id, "عصير", 1000, 1, 1000)
    menu_service.delete_category(db_conn, other_category_id, owner, strategy=menu_service.STRATEGY_DELETE_WITH_PRODUCTS)
    assert categories_repo.get_category(db_conn, other_category_id)["is_archived"] == 1

    grid = ProductGrid(db_conn)
    assert kept_id is not None
    shown_names = {card._name_label.text() for card in grid._cards}
    assert shown_names == {"شاي"}
    chip_labels = {button.text() for button in grid._chip_buttons.values()}
    assert "فارغ" not in chip_labels


# --- category-chip list logic (data-level; see category_chips_do_not_clip
# below for the widget-sizing regression this is paired with) -------------


def test_categories_with_chips_is_pure_and_keeps_only_categories_with_a_product():
    """_categories_with_chips() is plain Python (no Qt, no sqlite) --
    exercised here with bare dicts to prove the filtering rule in
    isolation from the widget: an active category earns a chip only
    once it has at least one row in the active-products list."""
    from derby.features.pos.product_grid import _categories_with_chips

    categories = [{"id": 1, "name": "فيها منتج"}, {"id": 2, "name": "فارغة"}, {"id": 3, "name": "فيها منتجين"}]
    products = [{"category_id": 1}, {"category_id": 3}, {"category_id": 3}]

    result = _categories_with_chips(categories, products)

    assert [category["id"] for category in result] == [1, 3]


def test_categories_with_chips_preserves_input_order():
    from derby.features.pos.product_grid import _categories_with_chips

    categories = [{"id": 5, "name": "ب"}, {"id": 2, "name": "أ"}]
    products = [{"category_id": 2}, {"category_id": 5}]

    result = _categories_with_chips(categories, products)

    assert [category["id"] for category in result] == [5, 2]


def test_categories_with_chips_empty_products_yields_no_chips():
    from derby.features.pos.product_grid import _categories_with_chips

    categories = [{"id": 1, "name": "أ"}]

    assert _categories_with_chips(categories, []) == []


def test_product_grid_hides_category_chip_with_no_active_products(qapp, db_conn):
    """An active, non-archived category with zero active products
    (none at all, or all of them inactive/archived) would otherwise be
    an empty, useless filter chip -- CLAUDE.md's required result for
    this screen is "all" plus every active category that HAS an active
    product."""
    from derby.core.db import users_repo
    from derby.features.menu import menu_service
    from derby.features.pos.product_grid import ProductGrid

    owner_id = users_repo.create_user(db_conn, "Owner", users_repo.ROLE_OWNER, "1111")
    owner = users_repo.get_user(db_conn, owner_id)

    empty_category_id = categories_repo.create_category(db_conn, "قسم فارغ تمامًا")

    inactive_only_category_id = categories_repo.create_category(db_conn, "قسم غير نشط المنتج")
    inactive_product_id = products_repo.create_product(db_conn, inactive_only_category_id, "منتج غير نشط", "", 1000)
    products_repo.set_active(db_conn, inactive_product_id, False)

    archived_only_category_id = categories_repo.create_category(db_conn, "قسم منتجه محذوف")
    archived_product_id = products_repo.create_product(db_conn, archived_only_category_id, "منتج محذوف", "", 1000)
    menu_service.delete_product(db_conn, archived_product_id, owner)

    stocked_category_id = categories_repo.create_category(db_conn, "قسم فيه منتج")
    products_repo.create_product(db_conn, stocked_category_id, "منتج متاح", "", 1000)

    grid = ProductGrid(db_conn)

    chip_category_ids = {cid for cid in grid._chip_buttons.keys() if cid is not None}
    assert chip_category_ids == {stocked_category_id}
    for hidden_id in (empty_category_id, inactive_only_category_id, archived_only_category_id):
        assert hidden_id not in chip_category_ids


def test_product_grid_all_categories_chip_is_always_first(qapp, db_conn):
    """The "all categories" chip must stay the first widget added to the
    chip row no matter how many real categories exist or what their
    names/sort order are, since it anchors the RTL-mirrored row."""
    for index in range(5):
        category_id = categories_repo.create_category(db_conn, "قسم ترتيب {0}".format(index))
        products_repo.create_product(db_conn, category_id, "منتج {0}".format(index), "", 1000)
    from derby.features.pos.product_grid import ProductGrid

    grid = ProductGrid(db_conn)

    first_item = grid._chips_layout.itemAt(0)
    assert first_item.widget() is grid._chip_buttons[None]
    assert first_item.widget().text() == ar.MENU_ALL_CATEGORIES


# --- widget-sizing regression: the actual clipping bug -------------------


def test_product_grid_category_chips_are_not_vertically_clipped(qapp, db_conn):
    """Regression test for the real bug behind "only كل الأقسام is
    visible, the rest of the chips are missing/clipped": the chip row
    used to be a bare `setFixedHeight(48)`, which is taller than one
    chip button alone but SHORTER than a chip button plus the
    horizontal scrollbar QScrollArea reserves once there are enough
    categories that they no longer fit on one line -- so the viewport
    ended up shorter than the chips inside it and clipped their tops
    off. Forces that overflow with several long category names, then
    asserts every chip both has nonzero width (never laid out at zero
    size) and fits entirely inside the scroll area's own viewport
    height (never vertically clipped by it)."""
    long_names = [
        "مشروبات ساخنة وباردة طويلة الاسم جدًا للاختبار",
        "مأكولات شهية ومتنوعة لجميع الأذواق",
        "حلويات ومعجنات شرقية وغربية",
        "عصائر طبيعية طازجة يوميًا",
        "سناكس وبطاطس ومقرمشات",
        "مشروبات غازية باردة جدًا",
    ]
    for name in long_names:
        category_id = categories_repo.create_category(db_conn, name)
        products_repo.create_product(db_conn, category_id, name + " منتج", "", 1000)

    from derby.features.pos.product_grid import ProductGrid

    grid = ProductGrid(db_conn)
    grid.resize(900, 600)
    grid.show()
    for _ in range(10):
        qapp.processEvents()

    assert len(grid._chip_buttons) == len(long_names) + 1  # every category + "الكل"

    viewport_height = grid._chips_scroll.viewport().height()
    for category_id, button in grid._chip_buttons.items():
        assert button.width() > 0, "chip {0!r} laid out with zero width".format(button.text())
        assert button.isVisible(), "chip {0!r} is not visible".format(button.text())
        assert button.sizeHint().height() <= viewport_height, (
            "chip {0!r} (height {1}) does not fit inside the chip row's own "
            "viewport (height {2}) -- it would be clipped".format(
                button.text(), button.sizeHint().height(), viewport_height
            )
        )

    grid.close()
