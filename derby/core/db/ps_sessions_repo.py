"""Data access for the `ps_sessions` table (timed PlayStation sessions).

Pure CRUD/queries only -- the pricing/minimum-visit rules and the
start/switch/stop orchestration live in derby/features/playstation/ps_service.py.
A session is never deleted: removing its order line marks it voided
(voided_at_utc/voided_by) instead, per the spec.
"""
from __future__ import annotations

import sqlite3
from typing import List, Optional

from derby.core.utils.time_utils import to_utc_iso, utc_now


def create_session(
    conn: sqlite3.Connection,
    device_id: int,
    order_id: int,
    mode: str,
    started_at_utc: str,
    rate_snapshot_piasters_per_hour: int,
    device_name_snapshot: str,
    started_by: int,
    minimum_waived: bool = False,
    commit: bool = True,
) -> int:
    cursor = conn.execute(
        """
        INSERT INTO ps_sessions (
            device_id, order_id, mode, started_at_utc, rate_snapshot_piasters_per_hour,
            device_name_snapshot, is_final, started_by, minimum_waived
        ) VALUES (?, ?, ?, ?, ?, ?, 0, ?, ?)
        """,
        (
            device_id, order_id, mode, started_at_utc, rate_snapshot_piasters_per_hour, device_name_snapshot,
            started_by, 1 if minimum_waived else 0,
        ),
    )
    if commit:
        conn.commit()
    return cursor.lastrowid


def create_prepaid_event(
    conn: sqlite3.Connection,
    device_id: int,
    order_id: int,
    mode: str,
    at_utc: str,
    rate_snapshot_piasters_per_hour: int,
    device_name_snapshot: str,
    minutes: int,
    price_piasters: int,
    order_item_id: int,
    user_id: int,
    prepaid_timer_id: int,
    prepaid_event_kind: str,
    commit: bool = True,
) -> int:
    """A prepaid "دفع مقدم" billing event (the initial start, or a later
    extension): a terminal ps_sessions row -- started_at_utc == stopped_
    at_utc == `at_utc`, is_final=1, actual_minutes == billed_minutes ==
    exactly the minutes this one event bought -- so every existing
    ps_time reports/cost query (keyed off actual_minutes/billed_minutes
    per ROW) picks it up correctly with no changes, and summing several
    events for the same timer never double-counts (see migration 19's
    docstring)."""
    cursor = conn.execute(
        """
        INSERT INTO ps_sessions (
            device_id, order_id, mode, started_at_utc, stopped_at_utc, rate_snapshot_piasters_per_hour,
            device_name_snapshot, actual_minutes, billed_minutes, price_piasters, order_item_id, is_final,
            started_by, stopped_by, is_prepaid, prepaid_timer_id, prepaid_event_kind
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?, 1, ?, ?)
        """,
        (
            device_id, order_id, mode, at_utc, at_utc, rate_snapshot_piasters_per_hour, device_name_snapshot,
            minutes, minutes, price_piasters, order_item_id, user_id, user_id, prepaid_timer_id, prepaid_event_kind,
        ),
    )
    if commit:
        conn.commit()
    return cursor.lastrowid


def sum_minutes_for_prepaid_timer(conn: sqlite3.Connection, prepaid_timer_id: int) -> int:
    row = conn.execute(
        "SELECT COALESCE(SUM(actual_minutes), 0) AS total FROM ps_sessions WHERE prepaid_timer_id = ?",
        (prepaid_timer_id,),
    ).fetchone()
    return row["total"]


def sum_amount_for_prepaid_timer(conn: sqlite3.Connection, prepaid_timer_id: int) -> int:
    row = conn.execute(
        "SELECT COALESCE(SUM(price_piasters), 0) AS total FROM ps_sessions WHERE prepaid_timer_id = ?",
        (prepaid_timer_id,),
    ).fetchone()
    return row["total"]


def get_prepaid_timer_for_session(conn: sqlite3.Connection, session_id: int) -> Optional[int]:
    row = conn.execute("SELECT prepaid_timer_id FROM ps_sessions WHERE id = ?", (session_id,)).fetchone()
    return row["prepaid_timer_id"] if row is not None else None


def get_session(conn: sqlite3.Connection, session_id: int) -> Optional[sqlite3.Row]:
    return conn.execute("SELECT * FROM ps_sessions WHERE id = ?", (session_id,)).fetchone()


def get_running_session(conn: sqlite3.Connection, device_id: int) -> Optional[sqlite3.Row]:
    return conn.execute(
        "SELECT * FROM ps_sessions WHERE device_id = ? AND stopped_at_utc IS NULL", (device_id,)
    ).fetchone()


def list_sessions_for_order(conn: sqlite3.Connection, order_id: int) -> List[sqlite3.Row]:
    return conn.execute("SELECT * FROM ps_sessions WHERE order_id = ? ORDER BY id", (order_id,)).fetchall()


def sum_billed_minutes_for_order(conn: sqlite3.Connection, order_id: int) -> int:
    """Total billed minutes of this visit's already-stopped, non-voided
    sessions -- used to apply the per-visit minimum only once."""
    row = conn.execute(
        "SELECT COALESCE(SUM(billed_minutes), 0) AS total FROM ps_sessions "
        "WHERE order_id = ? AND stopped_at_utc IS NOT NULL AND voided_at_utc IS NULL",
        (order_id,),
    ).fetchone()
    return row["total"]


def stop_session(
    conn: sqlite3.Connection,
    session_id: int,
    stopped_at_utc: str,
    actual_minutes: int,
    billed_minutes: int,
    price_piasters: int,
    order_item_id: int,
    is_final: bool,
    stopped_by: int,
    commit: bool = True,
) -> None:
    conn.execute(
        """
        UPDATE ps_sessions
        SET stopped_at_utc = ?, actual_minutes = ?, billed_minutes = ?, price_piasters = ?,
            order_item_id = ?, is_final = ?, stopped_by = ?
        WHERE id = ?
        """,
        (stopped_at_utc, actual_minutes, billed_minutes, price_piasters, order_item_id, 1 if is_final else 0, stopped_by, session_id),
    )
    if commit:
        conn.commit()


def link_order_item(conn: sqlite3.Connection, session_id: int, order_item_id: int, commit: bool = True) -> None:
    """Startup-repair path only: attaches the order line to a session that
    was stopped but never got one (e.g. a crash right after stop)."""
    conn.execute("UPDATE ps_sessions SET order_item_id = ? WHERE id = ?", (order_item_id, session_id))
    if commit:
        conn.commit()


def mark_voided(conn: sqlite3.Connection, session_id: int, voided_by: int, commit: bool = True) -> None:
    # order_item_id is cleared too: the line it pointed to is about to be
    # deleted, and a dangling FK would block that delete.
    conn.execute(
        "UPDATE ps_sessions SET voided_at_utc = ?, voided_by = ?, order_item_id = NULL WHERE id = ?",
        (to_utc_iso(utc_now()), voided_by, session_id),
    )
    if commit:
        conn.commit()


def update_start_time(conn: sqlite3.Connection, session_id: int, new_started_at_utc: str, commit: bool = True) -> None:
    conn.execute("UPDATE ps_sessions SET started_at_utc = ? WHERE id = ?", (new_started_at_utc, session_id))
    if commit:
        conn.commit()


def count_running_sessions(conn: sqlite3.Connection) -> int:
    row = conn.execute("SELECT COUNT(*) AS n FROM ps_sessions WHERE stopped_at_utc IS NULL").fetchone()
    return row["n"]


def list_running_sessions(conn: sqlite3.Connection) -> List[sqlite3.Row]:
    """Every currently-running session across all devices -- used by the
    الرئيسية alerts center's "long session" check, which needs each
    one's started_at_utc/device_name_snapshot, not just a count."""
    return conn.execute("SELECT * FROM ps_sessions WHERE stopped_at_utc IS NULL ORDER BY started_at_utc").fetchall()


def list_stopped_sessions_without_order_item(conn: sqlite3.Connection) -> List[sqlite3.Row]:
    # is_prepaid rows are excluded: they are always created with their
    # order_item_id set in the SAME atomic transaction as the row itself
    # (see ps_service._create_prepaid_event), so one can only ever appear
    # here from a situation this startup repair's own logic cannot
    # handle anyway (it would recompute a price via the hourly rate/
    # rounding step, not the flat amount the customer actually paid).
    return conn.execute(
        "SELECT * FROM ps_sessions WHERE stopped_at_utc IS NOT NULL AND order_item_id IS NULL AND is_prepaid = 0 ORDER BY id"
    ).fetchall()
