"""Data access for the categories table.

"is_active" only hides a category from selection while keeping it (and
its products) fully editable. Real removal (archive-or-hard-delete,
decided by whether it still has products -- archived or not -- pointing
at it) is a feature layer concern, derby/features/menu/menu_service.py,
which calls archive_category/delete_category below.
"""
from __future__ import annotations

import sqlite3
from typing import List, Optional

from derby.core.utils.time_utils import to_utc_iso, utc_now


def _next_sort_order(conn: sqlite3.Connection) -> int:
    row = conn.execute("SELECT MAX(sort_order) AS max_order FROM categories").fetchone()
    return (row["max_order"] or 0) + 1


def create_category(conn: sqlite3.Connection, name: str, commit: bool = True) -> int:
    sort_order = _next_sort_order(conn)
    cursor = conn.execute(
        "INSERT INTO categories (name, sort_order, is_active, created_at_utc) VALUES (?, ?, 1, ?)",
        (name, sort_order, to_utc_iso(utc_now())),
    )
    if commit:
        conn.commit()
    return cursor.lastrowid


def get_category(conn: sqlite3.Connection, category_id: int) -> Optional[sqlite3.Row]:
    return conn.execute("SELECT * FROM categories WHERE id = ?", (category_id,)).fetchone()


def get_category_by_name(
    conn: sqlite3.Connection, name: str, include_archived: bool = False
) -> Optional[sqlite3.Row]:
    """Used by the CSV importer to match/create a category. Archived rows
    are ignored by default -- CLAUDE.md: "CSV import must ignore archived
    rows when matching existing items"."""
    query = "SELECT * FROM categories WHERE name = ?"
    if not include_archived:
        query += " AND is_archived = 0"
    return conn.execute(query, (name,)).fetchone()


def list_categories(
    conn: sqlite3.Connection, active_only: bool = False, include_archived: bool = False
) -> List[sqlite3.Row]:
    clauses = []
    if active_only:
        clauses.append("is_active = 1")
    if not include_archived:
        clauses.append("is_archived = 0")
    where = " WHERE " + " AND ".join(clauses) if clauses else ""
    return conn.execute("SELECT * FROM categories" + where + " ORDER BY sort_order, id").fetchall()


def list_archived_categories(conn: sqlite3.Connection) -> List[sqlite3.Row]:
    """المحذوفة filter on the Menu screen."""
    return conn.execute(
        "SELECT * FROM categories WHERE is_archived = 1 ORDER BY sort_order, id"
    ).fetchall()


def is_name_duplicate(conn: sqlite3.Connection, name: str, exclude_id: Optional[int] = None) -> bool:
    row = conn.execute(
        "SELECT id FROM categories WHERE name = ? AND id != ? AND is_archived = 0",
        (name, exclude_id if exclude_id is not None else -1),
    ).fetchone()
    return row is not None


def rename_category(conn: sqlite3.Connection, category_id: int, new_name: str) -> None:
    conn.execute("UPDATE categories SET name = ? WHERE id = ?", (new_name, category_id))
    conn.commit()


def set_active(conn: sqlite3.Connection, category_id: int, is_active: bool) -> None:
    conn.execute(
        "UPDATE categories SET is_active = ? WHERE id = ?", (1 if is_active else 0, category_id)
    )
    conn.commit()


def archive_category(conn: sqlite3.Connection, category_id: int, commit: bool = True) -> None:
    """Hides the category everywhere while keeping its row (and any
    archived products that still point at it via category_id) intact.
    The visible name is mangled so a new category can reuse it right
    away; the original is stashed in archived_name for restore."""
    category = get_category(conn, category_id)
    if category is None:
        return
    mangled_name = "{0} (محذوف #{1})".format(category["name"], category_id)
    conn.execute(
        "UPDATE categories SET is_archived = 1, archived_at_utc = ?, archived_name = ?, name = ?, is_active = 0 "
        "WHERE id = ?",
        (to_utc_iso(utc_now()), category["name"], mangled_name, category_id),
    )
    if commit:
        conn.commit()


def restore_category(conn: sqlite3.Connection, category_id: int, name: str, commit: bool = True) -> None:
    conn.execute(
        "UPDATE categories SET is_archived = 0, archived_at_utc = NULL, archived_name = NULL, name = ?, "
        "is_active = 1 WHERE id = ?",
        (name, category_id),
    )
    if commit:
        conn.commit()


def delete_category(conn: sqlite3.Connection, category_id: int, commit: bool = True) -> None:
    """Hard delete -- only ever called by menu_service after confirming
    no product (archived or not) still references this category."""
    conn.execute("DELETE FROM categories WHERE id = ?", (category_id,))
    if commit:
        conn.commit()


def move_category(conn: sqlite3.Connection, category_id: int, direction: int) -> None:
    """Swap this category's sort_order with its neighbor. direction is -1 (up) or +1 (down)."""
    ordered = list_categories(conn)
    index = next((i for i, row in enumerate(ordered) if row["id"] == category_id), None)
    if index is None:
        return
    neighbor_index = index + direction
    if neighbor_index < 0 or neighbor_index >= len(ordered):
        return
    current_row = ordered[index]
    neighbor_row = ordered[neighbor_index]
    conn.execute("UPDATE categories SET sort_order = ? WHERE id = ?", (neighbor_row["sort_order"], current_row["id"]))
    conn.execute("UPDATE categories SET sort_order = ? WHERE id = ?", (current_row["sort_order"], neighbor_row["id"]))
    conn.commit()
