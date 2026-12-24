"""Data access for the automatic-matches engine: ps_match_sessions (a
"matches mode" run on a device), ps_match_rounds (one row per single
match) and ps_players (player tabs). Plain CRUD/queries only -- timing
and billing rules live in derby/features/playstation/ps_match_service.py.
"""
from __future__ import annotations

import sqlite3
from typing import Dict, List, Optional

from derby.core.utils.time_utils import to_utc_iso, utc_now

STATUS_PENDING = "pending"
STATUS_ASSIGNED = "assigned"
STATUS_DEVICE = "device"
STATUS_DRAW = "draw"
STATUS_VOID = "void"
STATUS_PAID = "paid"


def _now() -> str:
    return to_utc_iso(utc_now())


# --- sessions ----------------------------------------------------------------


def create_session(
    conn: sqlite3.Connection, device_id: int, started_at_utc: str, interval_minutes: int, price_mode: str,
    started_by: int, commit: bool = False,
) -> int:
    cursor = conn.execute(
        "INSERT INTO ps_match_sessions (device_id, started_at_utc, interval_minutes, price_mode, started_by) "
        "VALUES (?, ?, ?, ?, ?)",
        (device_id, started_at_utc, interval_minutes, price_mode, started_by),
    )
    if commit:
        conn.commit()
    return cursor.lastrowid


def get_active_session(conn: sqlite3.Connection, device_id: int) -> Optional[sqlite3.Row]:
    return conn.execute(
        "SELECT * FROM ps_match_sessions WHERE device_id = ? AND ended_at_utc IS NULL", (device_id,)
    ).fetchone()


def get_session(conn: sqlite3.Connection, session_id: int) -> Optional[sqlite3.Row]:
    return conn.execute("SELECT * FROM ps_match_sessions WHERE id = ?", (session_id,)).fetchone()


def list_active_sessions(conn: sqlite3.Connection) -> List[sqlite3.Row]:
    return conn.execute("SELECT * FROM ps_match_sessions WHERE ended_at_utc IS NULL ORDER BY id").fetchall()


def set_price_mode(conn: sqlite3.Connection, session_id: int, mode: str, commit: bool = False) -> None:
    conn.execute("UPDATE ps_match_sessions SET price_mode = ? WHERE id = ?", (mode, session_id))
    if commit:
        conn.commit()


def set_auto_generated(conn: sqlite3.Connection, session_id: int, count: int, commit: bool = False) -> None:
    conn.execute("UPDATE ps_match_sessions SET auto_generated = ? WHERE id = ?", (count, session_id))
    if commit:
        conn.commit()


def end_session(conn: sqlite3.Connection, session_id: int, ended_by: Optional[int], at_utc: Optional[str] = None,
                commit: bool = False) -> None:
    conn.execute(
        "UPDATE ps_match_sessions SET ended_at_utc = ?, ended_by = ? WHERE id = ?",
        (at_utc or _now(), ended_by, session_id),
    )
    if commit:
        conn.commit()


# --- rounds --------------------------------------------------------------------


def next_seq(conn: sqlite3.Connection, session_id: int) -> int:
    row = conn.execute("SELECT COALESCE(MAX(seq), 0) AS m FROM ps_match_rounds WHERE match_session_id = ?", (session_id,)).fetchone()
    return row["m"] + 1


def create_round(
    conn: sqlite3.Connection, session_id: int, device_id: int, source: str, mode: str, price_piasters: int,
    created_at_utc: str, status: str, ps_match_id: Optional[int] = None,
) -> int:
    cursor = conn.execute(
        "INSERT INTO ps_match_rounds (match_session_id, device_id, seq, source, mode, price_piasters, created_at_utc, "
        "status, ps_match_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (session_id, device_id, next_seq(conn, session_id), source, mode, price_piasters, created_at_utc, status, ps_match_id),
    )
    return cursor.lastrowid


def get_round(conn: sqlite3.Connection, round_id: int) -> Optional[sqlite3.Row]:
    return conn.execute("SELECT * FROM ps_match_rounds WHERE id = ?", (round_id,)).fetchone()


def list_rounds(conn: sqlite3.Connection, session_id: int, status: Optional[str] = None) -> List[sqlite3.Row]:
    if status is None:
        return conn.execute("SELECT * FROM ps_match_rounds WHERE match_session_id = ? ORDER BY seq", (session_id,)).fetchall()
    return conn.execute(
        "SELECT * FROM ps_match_rounds WHERE match_session_id = ? AND status = ? ORDER BY seq", (session_id, status)
    ).fetchall()


def count_live_rounds(conn: sqlite3.Connection, session_id: int) -> int:
    """Matches that currently count (everything except voided ones)."""
    row = conn.execute(
        "SELECT COUNT(*) AS n FROM ps_match_rounds WHERE match_session_id = ? AND status != 'void'", (session_id,)
    ).fetchone()
    return row["n"]


def count_by_status(conn: sqlite3.Connection, session_id: int) -> Dict[str, int]:
    rows = conn.execute(
        "SELECT status, COUNT(*) AS n FROM ps_match_rounds WHERE match_session_id = ? GROUP BY status", (session_id,)
    ).fetchall()
    return {row["status"]: row["n"] for row in rows}


def set_round_status(
    conn: sqlite3.Connection, round_id: int, status: str, player_id: Optional[int] = None,
    resolved: bool = True, billed_order_id: Optional[int] = None,
) -> None:
    conn.execute(
        "UPDATE ps_match_rounds SET status = ?, player_id = ?, resolved_at_utc = ?, "
        "billed_order_id = COALESCE(?, billed_order_id) WHERE id = ?",
        (status, player_id, _now() if resolved else None, billed_order_id, round_id),
    )


def mark_rounds_paid(conn: sqlite3.Connection, round_ids: List[int], order_id: int) -> None:
    for round_id in round_ids:
        conn.execute(
            "UPDATE ps_match_rounds SET status = 'paid', billed_order_id = ? WHERE id = ?", (order_id, round_id)
        )


def list_player_rounds(conn: sqlite3.Connection, player_id: int) -> List[sqlite3.Row]:
    return conn.execute(
        "SELECT * FROM ps_match_rounds WHERE player_id = ? AND status = 'assigned' ORDER BY seq", (player_id,)
    ).fetchall()


def last_resolved_round(conn: sqlite3.Connection, session_id: int) -> Optional[sqlite3.Row]:
    """Most recently resolved round that can still be undone: assigned to
    a still-open player, or marked بدون خسران."""
    return conn.execute(
        "SELECT r.* FROM ps_match_rounds r LEFT JOIN ps_players p ON p.id = r.player_id "
        "WHERE r.match_session_id = ? AND r.resolved_at_utc IS NOT NULL "
        "AND ((r.status = 'assigned' AND p.closed_at_utc IS NULL) OR r.status = 'draw') "
        "ORDER BY r.resolved_at_utc DESC, r.id DESC LIMIT 1",
        (session_id,),
    ).fetchone()


def newest_round_with_status(conn: sqlite3.Connection, session_id: int, status: str) -> Optional[sqlite3.Row]:
    return conn.execute(
        "SELECT * FROM ps_match_rounds WHERE match_session_id = ? AND status = ? ORDER BY seq DESC LIMIT 1",
        (session_id, status),
    ).fetchone()


def device_rounds_for_match_line(conn: sqlite3.Connection, ps_match_id: int) -> List[sqlite3.Row]:
    return conn.execute(
        "SELECT * FROM ps_match_rounds WHERE ps_match_id = ? AND status = 'device' ORDER BY seq DESC", (ps_match_id,)
    ).fetchall()


# --- players --------------------------------------------------------------------


def create_player(
    conn: sqlite3.Connection, session_id: int, device_id: int, name: str, customer_id: Optional[int], created_by: int
) -> int:
    cursor = conn.execute(
        "INSERT INTO ps_players (match_session_id, device_id, name, customer_id, created_by, created_at_utc) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (session_id, device_id, name, customer_id, created_by, _now()),
    )
    return cursor.lastrowid


def get_player(conn: sqlite3.Connection, player_id: int) -> Optional[sqlite3.Row]:
    return conn.execute("SELECT * FROM ps_players WHERE id = ?", (player_id,)).fetchone()


def list_players(conn: sqlite3.Connection, session_id: int, open_only: bool = True) -> List[sqlite3.Row]:
    if open_only:
        return conn.execute(
            "SELECT * FROM ps_players WHERE match_session_id = ? AND closed_at_utc IS NULL ORDER BY id", (session_id,)
        ).fetchall()
    return conn.execute("SELECT * FROM ps_players WHERE match_session_id = ? ORDER BY id", (session_id,)).fetchall()


def count_players(conn: sqlite3.Connection, session_id: int) -> int:
    return conn.execute("SELECT COUNT(*) AS n FROM ps_players WHERE match_session_id = ?", (session_id,)).fetchone()["n"]


def rename_player(conn: sqlite3.Connection, player_id: int, name: str, customer_id: Optional[int] = None) -> None:
    conn.execute("UPDATE ps_players SET name = ?, customer_id = COALESCE(?, customer_id) WHERE id = ?", (name, customer_id, player_id))


def close_player(conn: sqlite3.Connection, player_id: int, order_id: Optional[int]) -> None:
    conn.execute("UPDATE ps_players SET closed_at_utc = ?, closed_order_id = ? WHERE id = ?", (_now(), order_id, player_id))


def previous_player_names(conn: sqlite3.Connection, limit: int = 200) -> List[str]:
    rows = conn.execute(
        "SELECT name FROM ps_players GROUP BY name ORDER BY MAX(id) DESC LIMIT ?", (limit,)
    ).fetchall()
    return [row["name"] for row in rows]


def player_totals(conn: sqlite3.Connection, session_id: int) -> Dict[int, Dict[str, int]]:
    """Running totals of every open player of the session in two grouped
    queries (matches + order lines) instead of one query per player."""
    totals: Dict[int, Dict[str, int]] = {}
    for player in list_players(conn, session_id):
        totals[player["id"]] = {"matches_count": 0, "matches": 0, "orders": 0}
    for row in conn.execute(
        "SELECT player_id, COUNT(*) AS n, COALESCE(SUM(price_piasters), 0) AS total FROM ps_match_rounds "
        "WHERE match_session_id = ? AND status = 'assigned' GROUP BY player_id",
        (session_id,),
    ):
        if row["player_id"] in totals:
            totals[row["player_id"]]["matches_count"] = row["n"]
            totals[row["player_id"]]["matches"] = row["total"]
    for row in conn.execute(
        "SELECT oi.player_id AS player_id, COALESCE(SUM(oi.line_total_piasters), 0) AS total FROM order_items oi "
        "JOIN ps_players p ON p.id = oi.player_id WHERE p.match_session_id = ? AND p.closed_at_utc IS NULL "
        "GROUP BY oi.player_id",
        (session_id,),
    ):
        if row["player_id"] in totals:
            totals[row["player_id"]]["orders"] = row["total"]
    return totals
