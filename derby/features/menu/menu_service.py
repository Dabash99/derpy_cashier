"""Owner-only delete/archive/restore for products, categories, add-on
groups, and add-ons.

An item that was ever sold, selected as an add-on, or given a recipe has
"history" -- it is archived (hidden from the cashier, the products
table, CSV export, and every picker, but its row kept so every
historical invoice/report keeps resolving real names through its
existing snapshot/join, see CLAUDE.md) rather than hard-deleted. An item
with no history at all is deleted outright, including its own on-disk/
linked leftovers (image file, add-on group links, recipe lines).

A "container" row (category for products, add-on group for add-ons) can
only be hard-deleted once nothing -- archived children included -- still
points at it via FK; otherwise it is archived too, same as a leaf item
with history, so old reports keep resolving its name.

UI widgets (menu_screen.py, categories_panel.py, addon_groups_panel.py)
must call only this module for any of these actions, never the *_repo
modules directly -- this is also where the owner-only check is enforced
a second time (the Menu screen itself is already owner-gated by
derby/features/shell/sidebar.py's `permissions.can_manage_menu`, but
CLAUDE.md requires the service layer to check too, in case a future
caller forgets the UI gate).
"""
from __future__ import annotations

import sqlite3
from typing import List, Optional

from derby.core import audit_service
from derby.core.db import addons_repo, categories_repo, orders_repo, products_repo, recipes_repo
from derby.core.events import bus
from derby.features.auth.permissions import can_manage_menu
from derby.features.menu import images

ARCHIVED = "archived"
DELETED = "deleted"

STRATEGY_MOVE = "move"
STRATEGY_DELETE_WITH_PRODUCTS = "delete_with_products"


class MenuPermissionDeniedError(Exception):
    """Raised when a non-owner reaches one of this module's functions."""


class CategoryHasProductsError(Exception):
    """delete_category was called with no strategy while the category
    still has non-archived products."""

    def __init__(self, category_id: int) -> None:
        super().__init__(category_id)
        self.category_id = category_id


class NameConflictError(Exception):
    """A restore, or a category-products-move, needs a name that's
    already taken by something else."""

    def __init__(self, name: str) -> None:
        super().__init__(name)
        self.name = name


def _require_owner(conn: sqlite3.Connection, user: Optional[sqlite3.Row]) -> None:
    if user is None or not can_manage_menu(user["role"]):
        audit_service.log(
            conn,
            "permission_denied",
            user=user,
            entity_type="menu",
            summary_ar="محاولة تعديل المنيو بدون صلاحية",
            severity=audit_service.SEVERITY_WARNING,
        )
        raise MenuPermissionDeniedError("only the owner can manage the menu")


# --- products ----------------------------------------------------------------


def product_has_history(conn: sqlite3.Connection, product_id: int) -> bool:
    return orders_repo.product_has_order_history(conn, product_id) or recipes_repo.has_recipe(
        conn, recipes_repo.OWNER_PRODUCT, product_id
    )


def _hard_delete_product(conn: sqlite3.Connection, product: sqlite3.Row) -> None:
    recipes_repo.set_recipe(conn, recipes_repo.OWNER_PRODUCT, product["id"], [])
    addons_repo.set_product_addon_groups(conn, product["id"], [])
    images.delete_product_image(product["image_file"])
    products_repo.delete_product(conn, product["id"])


def delete_product(conn: sqlite3.Connection, product_id: int, user: sqlite3.Row) -> str:
    """Archives or permanently deletes a product depending on
    product_has_history. Returns ARCHIVED or DELETED."""
    _require_owner(conn, user)
    product = products_repo.get_product(conn, product_id)
    if product is None:
        return DELETED
    if product_has_history(conn, product_id):
        products_repo.archive_product(conn, product_id)
        audit_service.log(
            conn, "product_archived", user=user, entity_type="product", entity_id=product_id,
            summary_ar="أرشفة منتج: {0}".format(product["name_ar"]),
        )
        bus.notify()
        return ARCHIVED
    _hard_delete_product(conn, product)
    audit_service.log(
        conn, "product_deleted", user=user, entity_type="product", entity_id=product_id,
        summary_ar="حذف منتج نهائيًا: {0}".format(product["name_ar"]),
    )
    bus.notify()
    return DELETED


def restore_product(
    conn: sqlite3.Connection, product_id: int, user: sqlite3.Row, new_name_ar: Optional[str] = None
) -> None:
    _require_owner(conn, user)
    product = products_repo.get_product(conn, product_id)
    if product is None or not product["is_archived"]:
        return
    target_name = (new_name_ar or "").strip() or product["archived_name_ar"]
    if products_repo.is_name_duplicate(conn, product["category_id"], target_name):
        raise NameConflictError(target_name)
    products_repo.restore_product(conn, product_id, target_name)
    audit_service.log(
        conn, "product_restored", user=user, entity_type="product", entity_id=product_id,
        summary_ar="استعادة منتج: {0}".format(target_name),
    )
    bus.notify()


def permanently_delete_archived_product(conn: sqlite3.Connection, product_id: int, user: sqlite3.Row) -> None:
    """حذف نهائي for an item that was archived but has since lost its
    history (e.g. its recipe was cleared) -- raises if it still has any."""
    _require_owner(conn, user)
    product = products_repo.get_product(conn, product_id)
    if product is None:
        return
    if not product["is_archived"]:
        raise ValueError("product is not archived")
    if product_has_history(conn, product_id):
        raise ValueError("product still has history")
    label = product["archived_name_ar"] or product["name_ar"]
    _hard_delete_product(conn, product)
    audit_service.log(
        conn, "product_deleted", user=user, entity_type="product", entity_id=product_id,
        summary_ar="حذف نهائي لمنتج مؤرشف: {0}".format(label),
    )
    bus.notify()


# --- categories ----------------------------------------------------------------


def category_non_archived_products(conn: sqlite3.Connection, category_id: int) -> List[sqlite3.Row]:
    return products_repo.list_products(conn, category_id=category_id, include_archived=False)


def delete_category(
    conn: sqlite3.Connection,
    category_id: int,
    user: sqlite3.Row,
    strategy: Optional[str] = None,
    target_category_id: Optional[int] = None,
) -> str:
    """Direct delete/archive when the category has no non-archived
    products. Otherwise a strategy is required: STRATEGY_MOVE (moves
    every non-archived product to target_category_id) or
    STRATEGY_DELETE_WITH_PRODUCTS (each product follows delete_product's
    own archive-or-delete rule) -- raises CategoryHasProductsError if
    products exist and no strategy was given. Returns ARCHIVED or
    DELETED."""
    _require_owner(conn, user)
    category = categories_repo.get_category(conn, category_id)
    if category is None:
        return DELETED

    non_archived = category_non_archived_products(conn, category_id)
    if non_archived:
        if strategy == STRATEGY_MOVE:
            if target_category_id is None or target_category_id == category_id:
                raise ValueError("a different target category is required")
            for product in non_archived:
                if products_repo.is_name_duplicate(conn, target_category_id, product["name_ar"]):
                    raise NameConflictError(product["name_ar"])
            for product in non_archived:
                products_repo.move_to_category(conn, product["id"], target_category_id)
            audit_service.log(
                conn, "category_products_moved", user=user, entity_type="category", entity_id=category_id,
                summary_ar="نقل {0} منتج من {1} قبل حذف القسم".format(len(non_archived), category["name"]),
                details={
                    "product_ids": [product["id"] for product in non_archived],
                    "target_category_id": target_category_id,
                },
            )
        elif strategy == STRATEGY_DELETE_WITH_PRODUCTS:
            for product in non_archived:
                delete_product(conn, product["id"], user)
        else:
            raise CategoryHasProductsError(category_id)

    remaining_any = products_repo.list_products(conn, category_id=category_id, include_archived=True)
    if remaining_any:
        categories_repo.archive_category(conn, category_id)
        audit_service.log(
            conn, "category_archived", user=user, entity_type="category", entity_id=category_id,
            summary_ar="أرشفة قسم: {0}".format(category["name"]),
        )
        bus.notify()
        return ARCHIVED

    categories_repo.delete_category(conn, category_id)
    audit_service.log(
        conn, "category_deleted", user=user, entity_type="category", entity_id=category_id,
        summary_ar="حذف قسم نهائيًا: {0}".format(category["name"]),
    )
    bus.notify()
    return DELETED


def restore_category(
    conn: sqlite3.Connection, category_id: int, user: sqlite3.Row, new_name: Optional[str] = None
) -> None:
    _require_owner(conn, user)
    category = categories_repo.get_category(conn, category_id)
    if category is None or not category["is_archived"]:
        return
    target_name = (new_name or "").strip() or category["archived_name"]
    if categories_repo.is_name_duplicate(conn, target_name):
        raise NameConflictError(target_name)
    categories_repo.restore_category(conn, category_id, target_name)
    audit_service.log(
        conn, "category_restored", user=user, entity_type="category", entity_id=category_id,
        summary_ar="استعادة قسم: {0}".format(target_name),
    )
    bus.notify()


def permanently_delete_archived_category(conn: sqlite3.Connection, category_id: int, user: sqlite3.Row) -> None:
    _require_owner(conn, user)
    category = categories_repo.get_category(conn, category_id)
    if category is None:
        return
    if not category["is_archived"]:
        raise ValueError("category is not archived")
    remaining_any = products_repo.list_products(conn, category_id=category_id, include_archived=True)
    if remaining_any:
        raise ValueError("category still has products referencing it")
    label = category["archived_name"] or category["name"]
    categories_repo.delete_category(conn, category_id)
    audit_service.log(
        conn, "category_deleted", user=user, entity_type="category", entity_id=category_id,
        summary_ar="حذف نهائي لقسم مؤرشف: {0}".format(label),
    )
    bus.notify()


# --- add-on groups & add-ons ---------------------------------------------------


def addon_has_history(conn: sqlite3.Connection, addon_id: int) -> bool:
    return orders_repo.addon_has_order_history(conn, addon_id) or recipes_repo.has_recipe(
        conn, recipes_repo.OWNER_ADDON, addon_id
    )


def _hard_delete_addon(conn: sqlite3.Connection, addon: sqlite3.Row) -> None:
    recipes_repo.set_recipe(conn, recipes_repo.OWNER_ADDON, addon["id"], [])
    addons_repo.delete_addon(conn, addon["id"])


def delete_addon(conn: sqlite3.Connection, addon_id: int, user: sqlite3.Row) -> str:
    _require_owner(conn, user)
    addon = addons_repo.get_addon(conn, addon_id)
    if addon is None:
        return DELETED
    if addon_has_history(conn, addon_id):
        addons_repo.archive_addon(conn, addon_id)
        audit_service.log(
            conn, "addon_archived", user=user, entity_type="addon", entity_id=addon_id,
            summary_ar="أرشفة إضافة: {0}".format(addon["name"]),
        )
        bus.notify()
        return ARCHIVED
    _hard_delete_addon(conn, addon)
    audit_service.log(
        conn, "addon_deleted", user=user, entity_type="addon", entity_id=addon_id,
        summary_ar="حذف إضافة نهائيًا: {0}".format(addon["name"]),
    )
    bus.notify()
    return DELETED


def restore_addon(
    conn: sqlite3.Connection, addon_id: int, user: sqlite3.Row, new_name: Optional[str] = None
) -> None:
    _require_owner(conn, user)
    addon = addons_repo.get_addon(conn, addon_id)
    if addon is None or not addon["is_archived"]:
        return
    target_name = (new_name or "").strip() or addon["archived_name"]
    addons_repo.restore_addon(conn, addon_id, target_name)
    audit_service.log(
        conn, "addon_restored", user=user, entity_type="addon", entity_id=addon_id,
        summary_ar="استعادة إضافة: {0}".format(target_name),
    )
    bus.notify()


def permanently_delete_archived_addon(conn: sqlite3.Connection, addon_id: int, user: sqlite3.Row) -> None:
    _require_owner(conn, user)
    addon = addons_repo.get_addon(conn, addon_id)
    if addon is None:
        return
    if not addon["is_archived"]:
        raise ValueError("addon is not archived")
    if addon_has_history(conn, addon_id):
        raise ValueError("addon still has history")
    label = addon["archived_name"] or addon["name"]
    _hard_delete_addon(conn, addon)
    audit_service.log(
        conn, "addon_deleted", user=user, entity_type="addon", entity_id=addon_id,
        summary_ar="حذف نهائي لإضافة مؤرشفة: {0}".format(label),
    )
    bus.notify()


def delete_addon_group(conn: sqlite3.Connection, group_id: int, user: sqlite3.Row) -> str:
    """Each non-archived addon in the group follows delete_addon's own
    archive-or-delete rule, then the group itself is archived (if any
    addon -- archived included -- still references it) or hard-deleted."""
    _require_owner(conn, user)
    group = addons_repo.get_group(conn, group_id)
    if group is None:
        return DELETED

    non_archived_addons = addons_repo.list_addons(conn, group_id, include_archived=False)
    for addon in non_archived_addons:
        delete_addon(conn, addon["id"], user)
    addons_repo.remove_group_links(conn, group_id)

    remaining_any = addons_repo.list_addons(conn, group_id, include_archived=True)
    if remaining_any:
        addons_repo.archive_group(conn, group_id)
        audit_service.log(
            conn, "addon_group_archived", user=user, entity_type="addon_group", entity_id=group_id,
            summary_ar="أرشفة مجموعة إضافات: {0}".format(group["name"]),
        )
        bus.notify()
        return ARCHIVED

    addons_repo.delete_group(conn, group_id)
    audit_service.log(
        conn, "addon_group_deleted", user=user, entity_type="addon_group", entity_id=group_id,
        summary_ar="حذف مجموعة إضافات نهائيًا: {0}".format(group["name"]),
    )
    bus.notify()
    return DELETED


def restore_addon_group(
    conn: sqlite3.Connection, group_id: int, user: sqlite3.Row, new_name: Optional[str] = None
) -> None:
    _require_owner(conn, user)
    group = addons_repo.get_group(conn, group_id)
    if group is None or not group["is_archived"]:
        return
    target_name = (new_name or "").strip() or group["archived_name"]
    addons_repo.restore_group(conn, group_id, target_name)
    audit_service.log(
        conn, "addon_group_restored", user=user, entity_type="addon_group", entity_id=group_id,
        summary_ar="استعادة مجموعة إضافات: {0}".format(target_name),
    )
    bus.notify()


def permanently_delete_archived_addon_group(conn: sqlite3.Connection, group_id: int, user: sqlite3.Row) -> None:
    _require_owner(conn, user)
    group = addons_repo.get_group(conn, group_id)
    if group is None:
        return
    if not group["is_archived"]:
        raise ValueError("group is not archived")
    remaining_any = addons_repo.list_addons(conn, group_id, include_archived=True)
    if remaining_any:
        raise ValueError("group still has addons referencing it")
    label = group["archived_name"] or group["name"]
    addons_repo.delete_group(conn, group_id)
    audit_service.log(
        conn, "addon_group_deleted", user=user, entity_type="addon_group", entity_id=group_id,
        summary_ar="حذف نهائي لمجموعة إضافات مؤرشفة: {0}".format(label),
    )
    bus.notify()
