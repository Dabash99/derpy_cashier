"""Data access for the `ps_prepaid_timers` table (PlayStation "دفع مقدم"
countdown timers). Pure CRUD/queries only -- the money math, minimum-visit
rule, and alarm orchestration live in derby/features/playstation/ps_service.py.

A timer is never deleted: stopping it (early, by conversion, or by voiding
its invoice) marks it stopped with a reason instead, same discipline as
ps_sessions_repo.mark_voided.
"""
from __future__ import annotations

import sqlite3
from typing import List, Optional

from derby.core.utils.time_utils import to_utc_iso, utc_now

ENDED_STOPPED_EARLY = "stopped_early"
ENDED_CONVERTED = "converted"
ENDED_VOIDED = "voided"


def create_timer(
    conn: sqlite3.Connection,
    device_id: int,
    mode: str,
    device_name_snapshot: str,
    started_at_utc: str,
    started_by: int,
    commit: bool = True,
) -> int:
    cursor = conn.execute(
        """
        INSERT INTO ps_prepaid_timers (
            device_id, mode, device_name_snapshot, started_at_utc, status, started_by, created_at_utc
        ) VALUES (?, ?, ?, ?, 'running', ?, ?)
        """,
        (device_id, mode, device_name_snapshot, started_at_utc, started_by, to_utc_iso(utc_now())),
    )
    if commit:
        conn.commit()
    return cursor.lastrowid


def get_timer(conn: sqlite3.Connection, timer_id: int) -> Optional[sqlite3.Row]:
    return conn.execute("SELECT * FROM ps_prepaid_timers WHERE id = ?", (timer_id,)).fetchone()


def get_running_timer(conn: sqlite3.Connection, device_id: int) -> Optional[sqlite3.Row]:
    return conn.execute(
        "SELECT * FROM ps_prepaid_timers WHERE device_id = ? AND status = 'running'", (device_id,)
    ).fetchone()


def list_running_timers(conn: sqlite3.Connection) -> List[sqlite3.Row]:
    """Every currently-running prepaid timer across all devices -- used by
    the app-level 1-second scheduler (refreshed on bus.changed/startup,
    never polled per tick) and by reports/closing's "running timers"
    warning, kept separate from ps_sessions' own running-hourly-session
    count."""
    return conn.execute("SELECT * FROM ps_prepaid_timers WHERE status = 'running' ORDER BY started_at_utc").fetchall()


def count_running_timers(conn: sqlite3.Connection) -> int:
    row = conn.execute("SELECT COUNT(*) AS n FROM ps_prepaid_timers WHERE status = 'running'").fetchone()
    return row["n"]


def mark_stopped(
    conn: sqlite3.Connection,
    timer_id: int,
    ended_reason: str,
    stopped_by: Optional[int],
    at_utc: Optional[str] = None,
    commit: bool = True,
) -> None:
    conn.execute(
        "UPDATE ps_prepaid_timers SET status = 'stopped', ended_reason = ?, stopped_at_utc = ?, stopped_by = ? WHERE id = ?",
        (ended_reason, at_utc or to_utc_iso(utc_now()), stopped_by, timer_id),
    )
    if commit:
        conn.commit()


def mark_prewarned(conn: sqlite3.Connection, timer_id: int, at_utc: str, commit: bool = True) -> None:
    conn.execute("UPDATE ps_prepaid_timers SET prewarned_at_utc = ? WHERE id = ?", (at_utc, timer_id))
    if commit:
        conn.commit()


def acknowledge_alarm(conn: sqlite3.Connection, timer_id: int, at_utc: str, commit: bool = True) -> None:
    conn.execute("UPDATE ps_prepaid_timers SET alarm_acknowledged_at_utc = ? WHERE id = ?", (at_utc, timer_id))
    if commit:
        conn.commit()


def clear_alarm_state(conn: sqlite3.Connection, timer_id: int, commit: bool = True) -> None:
    """Called on every extension ("تمديد بمبلغ"): the countdown now has
    fresh remaining time, so any earlier pre-warning/acknowledgement no
    longer applies."""
    conn.execute(
        "UPDATE ps_prepaid_timers SET prewarned_at_utc = NULL, alarm_acknowledged_at_utc = NULL WHERE id = ?",
        (timer_id,),
    )
    if commit:
        conn.commit()
