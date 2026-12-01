"""Owner-only delete/archive/restore for products, categories, add-on
groups, and add-ons -- see derby/features/menu/menu_service.py.
"""
from __future__ import annotations

import pytest

from derby.core.db import (
    addons_repo,
    categories_repo,
    orders_repo,
    products_repo,
    recipes_repo,
    stock_items_repo,
    users_repo,
)
from derby.features.menu import menu_service


def _owner(conn):
    user_id = users_repo.create_user(conn, "Owner", users_repo.ROLE_OWNER, "1111")
    return users_repo.get_user(conn, user_id)


def _cashier(conn):
    user_id = users_repo.create_user(conn, "Cashier", users_repo.ROLE_CASHIER, "2222")
    return users_repo.get_user(conn, user_id)


def _paid_order_with_product(conn, product_id, user_id, name="قهوة", price=2500):
    order_id = orders_repo.create_order(conn, None, user_id)
    orders_repo.create_order_item(conn, order_id, "product", product_id, name, price, 1, price)
    orders_repo.update_order_totals(conn, order_id, price, 0, price)
    orders_repo.mark_order_paid(conn, order_id, orders_repo.next_invoice_no(conn), user_id, "2026-01-01", "cash")
    return order_id


# --- products: permanent delete vs archive ----------------------------------


def test_delete_product_with_no_history_is_permanent(db_conn):
    owner = _owner(db_conn)
    category_id = categories_repo.create_category(db_conn, "مشروبات")
    product_id = products_repo.create_product(db_conn, category_id, "قهوة", "", 2500)

    result = menu_service.delete_product(db_conn, product_id, owner)

    assert result == menu_service.DELETED
    assert products_repo.get_product(db_conn, product_id) is None


def test_delete_product_with_order_history_is_archived(db_conn):
    owner = _owner(db_conn)
    category_id = categories_repo.create_category(db_conn, "مشروبات")
    product_id = products_repo.create_product(db_conn, category_id, "قهوة", "", 2500)
    _paid_order_with_product(db_conn, product_id, owner["id"])

    result = menu_service.delete_product(db_conn, product_id, owner)

    assert result == menu_service.ARCHIVED
    product = products_repo.get_product(db_conn, product_id)
    assert product is not None
    assert product["is_archived"] == 1
    assert product["is_active"] == 0
    assert product["archived_name_ar"] == "قهوة"
    assert product["name_ar"] == "قهوة (محذوف #{0})".format(product_id)


def test_delete_product_with_recipe_history_is_archived(db_conn):
    owner = _owner(db_conn)
    category_id = categories_repo.create_category(db_conn, "مشروبات")
    product_id = products_repo.create_product(db_conn, category_id, "قهوة", "", 2500)
    stock_item_id = stock_items_repo.create_stock_item(db_conn, "بن", "kg")
    recipes_repo.set_recipe(
        db_conn, recipes_repo.OWNER_PRODUCT, product_id, [{"stock_item_id": stock_item_id, "qty_per_unit": 0.02}]
    )

    result = menu_service.delete_product(db_conn, product_id, owner)

    assert result == menu_service.ARCHIVED
    assert products_repo.get_product(db_conn, product_id)["is_archived"] == 1


def test_delete_product_also_removes_addon_group_links_and_image(db_conn):
    owner = _owner(db_conn)
    category_id = categories_repo.create_category(db_conn, "مشروبات")
    product_id = products_repo.create_product(db_conn, category_id, "قهوة", "", 2500)
    group_id = addons_repo.create_group(db_conn, "الحجم")
    addons_repo.set_product_addon_groups(db_conn, product_id, [group_id])

    menu_service.delete_product(db_conn, product_id, owner)

    assert addons_repo.get_product_group_ids(db_conn, product_id) == []


def test_permission_denied_for_cashier(db_conn):
    cashier = _cashier(db_conn)
    category_id = categories_repo.create_category(db_conn, "مشروبات")
    product_id = products_repo.create_product(db_conn, category_id, "قهوة", "", 2500)

    with pytest.raises(menu_service.MenuPermissionDeniedError):
        menu_service.delete_product(db_conn, product_id, cashier)

    # Nothing happened -- the product is untouched.
    assert products_repo.get_product(db_conn, product_id)["is_archived"] == 0


# --- restore + name reuse ----------------------------------------------------


def test_restore_product_puts_the_original_name_back(db_conn):
    owner = _owner(db_conn)
    category_id = categories_repo.create_category(db_conn, "مشروبات")
    product_id = products_repo.create_product(db_conn, category_id, "قهوة", "", 2500)
    _paid_order_with_product(db_conn, product_id, owner["id"])
    menu_service.delete_product(db_conn, product_id, owner)

    menu_service.restore_product(db_conn, product_id, owner)

    product = products_repo.get_product(db_conn, product_id)
    assert product["is_archived"] == 0
    assert product["is_active"] == 1
    assert product["name_ar"] == "قهوة"
    assert product["archived_name_ar"] is None


def test_name_reuse_after_archive_is_not_blocked_by_unique_constraint(db_conn):
    owner = _owner(db_conn)
    category_id = categories_repo.create_category(db_conn, "مشروبات")
    product_id = products_repo.create_product(db_conn, category_id, "قهوة", "", 2500)
    _paid_order_with_product(db_conn, product_id, owner["id"])
    menu_service.delete_product(db_conn, product_id, owner)  # archived -- same name_ar should be free again

    new_product_id = products_repo.create_product(db_conn, category_id, "قهوة", "", 2000)

    assert new_product_id != product_id
    assert products_repo.get_product(db_conn, new_product_id)["name_ar"] == "قهوة"


def test_restore_product_name_conflict_asks_for_a_new_name(db_conn):
    owner = _owner(db_conn)
    category_id = categories_repo.create_category(db_conn, "مشروبات")
    product_id = products_repo.create_product(db_conn, category_id, "قهوة", "", 2500)
    _paid_order_with_product(db_conn, product_id, owner["id"])
    menu_service.delete_product(db_conn, product_id, owner)
    products_repo.create_product(db_conn, category_id, "قهوة", "", 2000)  # takes the original name

    with pytest.raises(menu_service.NameConflictError):
        menu_service.restore_product(db_conn, product_id, owner)

    menu_service.restore_product(db_conn, product_id, owner, new_name_ar="قهوة كبيرة")
    assert products_repo.get_product(db_conn, product_id)["name_ar"] == "قهوة كبيرة"


def test_permanently_delete_archived_product_requires_no_history(db_conn):
    owner = _owner(db_conn)
    category_id = categories_repo.create_category(db_conn, "مشروبات")
    product_id = products_repo.create_product(db_conn, category_id, "قهوة", "", 2500)
    _paid_order_with_product(db_conn, product_id, owner["id"])
    menu_service.delete_product(db_conn, product_id, owner)  # archived -- has order history

    with pytest.raises(ValueError):
        menu_service.permanently_delete_archived_product(db_conn, product_id, owner)
    assert products_repo.get_product(db_conn, product_id) is not None


def test_permanently_delete_archived_product_with_history_now_gone(db_conn):
    """Archived for a recipe, then the recipe was cleared -- now eligible."""
    owner = _owner(db_conn)
    category_id = categories_repo.create_category(db_conn, "مشروبات")
    product_id = products_repo.create_product(db_conn, category_id, "قهوة", "", 2500)
    stock_item_id = stock_items_repo.create_stock_item(db_conn, "بن", "kg")
    recipes_repo.set_recipe(
        db_conn, recipes_repo.OWNER_PRODUCT, product_id, [{"stock_item_id": stock_item_id, "qty_per_unit": 0.02}]
    )
    menu_service.delete_product(db_conn, product_id, owner)  # archived (recipe counts as history)
    recipes_repo.set_recipe(db_conn, recipes_repo.OWNER_PRODUCT, product_id, [])  # recipe cleared

    menu_service.permanently_delete_archived_product(db_conn, product_id, owner)

    assert products_repo.get_product(db_conn, product_id) is None


# --- categories ----------------------------------------------------------------


def test_delete_category_direct_when_empty(db_conn):
    owner = _owner(db_conn)
    category_id = categories_repo.create_category(db_conn, "فاضي")

    result = menu_service.delete_category(db_conn, category_id, owner)

    assert result == menu_service.DELETED
    assert categories_repo.get_category(db_conn, category_id) is None


def test_delete_category_with_products_requires_a_strategy(db_conn):
    owner = _owner(db_conn)
    category_id = categories_repo.create_category(db_conn, "مشروبات")
    products_repo.create_product(db_conn, category_id, "قهوة", "", 2500)

    with pytest.raises(menu_service.CategoryHasProductsError):
        menu_service.delete_category(db_conn, category_id, owner)


def test_delete_category_move_strategy_relocates_products_then_deletes(db_conn):
    owner = _owner(db_conn)
    source_id = categories_repo.create_category(db_conn, "مشروبات")
    target_id = categories_repo.create_category(db_conn, "أخرى")
    product_id = products_repo.create_product(db_conn, source_id, "قهوة", "", 2500)

    result = menu_service.delete_category(
        db_conn, source_id, owner, strategy=menu_service.STRATEGY_MOVE, target_category_id=target_id
    )

    assert result == menu_service.DELETED
    assert categories_repo.get_category(db_conn, source_id) is None
    assert products_repo.get_product(db_conn, product_id)["category_id"] == target_id


def test_delete_category_delete_with_products_strategy_follows_product_rule(db_conn):
    owner = _owner(db_conn)
    category_id = categories_repo.create_category(db_conn, "مشروبات")
    no_history_product = products_repo.create_product(db_conn, category_id, "قهوة", "", 2500)
    has_history_product = products_repo.create_product(db_conn, category_id, "شاي", "", 1500)
    _paid_order_with_product(db_conn, has_history_product, owner["id"], name="شاي", price=1500)

    result = menu_service.delete_category(db_conn, category_id, owner, strategy=menu_service.STRATEGY_DELETE_WITH_PRODUCTS)

    # The category itself still has one archived product pointing at it
    # (the one with history), so it must be ARCHIVED, not hard-deleted --
    # hard-deleting it would orphan that archived product's category_id FK.
    assert result == menu_service.ARCHIVED
    category = categories_repo.get_category(db_conn, category_id)
    assert category is not None
    assert category["is_archived"] == 1
    assert products_repo.get_product(db_conn, no_history_product) is None
    archived_product = products_repo.get_product(db_conn, has_history_product)
    assert archived_product["is_archived"] == 1
    assert archived_product["category_id"] == category_id


def test_category_with_only_hard_deletable_products_is_hard_deleted(db_conn):
    owner = _owner(db_conn)
    category_id = categories_repo.create_category(db_conn, "مشروبات")
    products_repo.create_product(db_conn, category_id, "قهوة", "", 2500)

    result = menu_service.delete_category(db_conn, category_id, owner, strategy=menu_service.STRATEGY_DELETE_WITH_PRODUCTS)

    assert result == menu_service.DELETED
    assert categories_repo.get_category(db_conn, category_id) is None


def test_restore_category_and_name_reuse(db_conn):
    owner = _owner(db_conn)
    category_id = categories_repo.create_category(db_conn, "مشروبات")
    product_id = products_repo.create_product(db_conn, category_id, "قهوة", "", 2500)
    _paid_order_with_product(db_conn, product_id, owner["id"])
    menu_service.delete_product(db_conn, product_id, owner)  # archive the only product -> category becomes archivable
    menu_service.delete_category(db_conn, category_id, owner)

    category = categories_repo.get_category(db_conn, category_id)
    assert category["is_archived"] == 1

    new_category_id = categories_repo.create_category(db_conn, "مشروبات")  # name reuse right away
    assert new_category_id != category_id

    menu_service.restore_category(db_conn, category_id, owner, new_name="مشروبات قديمة")
    assert categories_repo.get_category(db_conn, category_id)["name"] == "مشروبات قديمة"


# --- add-on groups & add-ons ---------------------------------------------------


def test_delete_addon_with_no_history_is_permanent(db_conn):
    owner = _owner(db_conn)
    group_id = addons_repo.create_group(db_conn, "الحجم")
    addon_id = addons_repo.create_addon(db_conn, group_id, "كبير", 500)

    result = menu_service.delete_addon(db_conn, addon_id, owner)

    assert result == menu_service.DELETED
    assert addons_repo.get_addon(db_conn, addon_id) is None


def test_delete_addon_used_in_an_order_is_archived(db_conn):
    owner = _owner(db_conn)
    category_id = categories_repo.create_category(db_conn, "مشروبات")
    product_id = products_repo.create_product(db_conn, category_id, "قهوة", "", 2500)
    group_id = addons_repo.create_group(db_conn, "الحجم")
    addon_id = addons_repo.create_addon(db_conn, group_id, "كبير", 500)

    order_id = orders_repo.create_order(db_conn, None, owner["id"])
    item_id = orders_repo.create_order_item(db_conn, order_id, "product", product_id, "قهوة", 2500, 1, 2500)
    orders_repo.create_item_addon(db_conn, item_id, addon_id, "كبير", 500)

    result = menu_service.delete_addon(db_conn, addon_id, owner)

    assert result == menu_service.ARCHIVED
    assert addons_repo.get_addon(db_conn, addon_id)["is_archived"] == 1


def test_delete_addon_group_cascades_to_its_addons_and_links(db_conn):
    owner = _owner(db_conn)
    category_id = categories_repo.create_category(db_conn, "مشروبات")
    product_id = products_repo.create_product(db_conn, category_id, "قهوة", "", 2500)
    group_id = addons_repo.create_group(db_conn, "الحجم")
    addons_repo.create_addon(db_conn, group_id, "كبير", 500)
    addons_repo.set_product_addon_groups(db_conn, product_id, [group_id])

    result = menu_service.delete_addon_group(db_conn, group_id, owner)

    assert result == menu_service.DELETED
    assert addons_repo.get_group(db_conn, group_id) is None
    assert addons_repo.get_product_group_ids(db_conn, product_id) == []


def test_delete_addon_group_with_used_addon_archives_the_group(db_conn):
    owner = _owner(db_conn)
    category_id = categories_repo.create_category(db_conn, "مشروبات")
    product_id = products_repo.create_product(db_conn, category_id, "قهوة", "", 2500)
    group_id = addons_repo.create_group(db_conn, "الحجم")
    addon_id = addons_repo.create_addon(db_conn, group_id, "كبير", 500)
    addons_repo.set_product_addon_groups(db_conn, product_id, [group_id])

    order_id = orders_repo.create_order(db_conn, None, owner["id"])
    item_id = orders_repo.create_order_item(db_conn, order_id, "product", product_id, "قهوة", 2500, 1, 2500)
    orders_repo.create_item_addon(db_conn, item_id, addon_id, "كبير", 500)

    result = menu_service.delete_addon_group(db_conn, group_id, owner)

    assert result == menu_service.ARCHIVED
    group = addons_repo.get_group(db_conn, group_id)
    assert group["is_archived"] == 1
    # The group's archived addon still points at it (FK) -- links to
    # products must still be gone, though.
    assert addons_repo.get_product_group_ids(db_conn, product_id) == []
    assert addons_repo.get_addon(db_conn, addon_id)["is_archived"] == 1


def test_restore_addon_group(db_conn):
    owner = _owner(db_conn)
    group_id = addons_repo.create_group(db_conn, "الحجم")
    addon_id = addons_repo.create_addon(db_conn, group_id, "كبير", 500)
    category_id = categories_repo.create_category(db_conn, "مشروبات")
    product_id = products_repo.create_product(db_conn, category_id, "قهوة", "", 2500)
    order_id = orders_repo.create_order(db_conn, None, owner["id"])
    item_id = orders_repo.create_order_item(db_conn, order_id, "product", product_id, "قهوة", 2500, 1, 2500)
    orders_repo.create_item_addon(db_conn, item_id, addon_id, "كبير", 500)

    menu_service.delete_addon_group(db_conn, group_id, owner)
    menu_service.restore_addon_group(db_conn, group_id, owner)

    group = addons_repo.get_group(db_conn, group_id)
    assert group["is_archived"] == 0
    assert group["name"] == "الحجم"
