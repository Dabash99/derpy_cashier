"""Data access for the `ps_matches` table (PlayStation "ماتشات" lines).

Pure CRUD/queries only -- the merge/add/remove orchestration lives in
derby/features/playstation/ps_service.py, same split as ps_sessions_repo/
ps_service. A match row is never deleted: removing its order line marks
it voided (voided_at_utc/voided_by) instead, per the spec, mirroring
ps_sessions_repo.mark_voided exactly.
"""
from __future__ import annotations

import sqlite3
from typing import List, Optional

from derby.core.utils.time_utils import to_utc_iso, utc_now


def create_match(
    conn: sqlite3.Connection,
    device_id: int,
    order_id: int,
    mode: str,
    price_snapshot_piasters: int,
    device_name_snapshot: str,
    created_by: int,
    commit: bool = True,
) -> int:
    cursor = conn.execute(
        """
        INSERT INTO ps_matches (
            device_id, order_id, mode, price_snapshot_piasters, device_name_snapshot, created_by, created_at_utc
        ) VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (device_id, order_id, mode, price_snapshot_piasters, device_name_snapshot, created_by, to_utc_iso(utc_now())),
    )
    if commit:
        conn.commit()
    return cursor.lastrowid


def get_match(conn: sqlite3.Connection, match_id: int) -> Optional[sqlite3.Row]:
    return conn.execute("SELECT * FROM ps_matches WHERE id = ?", (match_id,)).fetchone()


def get_match_for_order_item(conn: sqlite3.Connection, order_item_id: int) -> Optional[sqlite3.Row]:
    return conn.execute("SELECT * FROM ps_matches WHERE order_item_id = ?", (order_item_id,)).fetchone()


def find_active_line(
    conn: sqlite3.Connection, order_id: int, device_id: int, mode: str, price_snapshot_piasters: int
) -> Optional[sqlite3.Row]:
    """The one active (non-voided) match line for this order/device/mode/
    price combination, if any -- what add_match merges a repeated press
    of the same mode/price into (bumping its order_item's qty) instead of
    creating a second line. See the matching unique index in migrations.py."""
    return conn.execute(
        "SELECT * FROM ps_matches WHERE order_id = ? AND device_id = ? AND mode = ? AND price_snapshot_piasters = ? "
        "AND voided_at_utc IS NULL",
        (order_id, device_id, mode, price_snapshot_piasters),
    ).fetchone()


def list_active_matches_for_order(conn: sqlite3.Connection, order_id: int) -> List[sqlite3.Row]:
    """Every non-voided match line of this order -- used for the device
    card's live "ماتشات: فردي N — مشترك M" counts (summed with each
    line's order_items.qty, not just a row count)."""
    return conn.execute(
        "SELECT * FROM ps_matches WHERE order_id = ? AND voided_at_utc IS NULL ORDER BY id", (order_id,)
    ).fetchall()


def link_order_item(conn: sqlite3.Connection, match_id: int, order_item_id: int, commit: bool = True) -> None:
    conn.execute("UPDATE ps_matches SET order_item_id = ? WHERE id = ?", (order_item_id, match_id))
    if commit:
        conn.commit()


def mark_voided(conn: sqlite3.Connection, match_id: int, voided_by: int, commit: bool = True) -> None:
    # order_item_id is cleared too, same reason as ps_sessions_repo.mark_voided:
    # a fully-removed line's order_items row is about to be (or already) deleted,
    # and a dangling FK would block that delete.
    conn.execute(
        "UPDATE ps_matches SET voided_at_utc = ?, voided_by = ?, order_item_id = NULL WHERE id = ?",
        (to_utc_iso(utc_now()), voided_by, match_id),
    )
    if commit:
        conn.commit()
