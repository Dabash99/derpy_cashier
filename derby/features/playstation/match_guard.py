"""Rules that stop a device from being closed or moved to a table while
player tabs are open or matches still wait for a loser. Repo-level only
(no service imports) so orders_service can call it without an import
cycle with ps_match_service."""
from __future__ import annotations

import sqlite3
from typing import List, Optional

from derby.core.db import audit_repo, ps_match_rounds_repo
from derby.core.i18n import ar


class DeviceCloseBlockedError(Exception):
    """Carries the Arabic reasons the device cannot be closed yet."""

    def __init__(self, reasons: List[str]) -> None:
        super().__init__("\n".join(reasons))
        self.reasons = reasons


def close_blockers(conn: sqlite3.Connection, device_id: int, excluding_player_id: Optional[int] = None) -> List[str]:
    session = ps_match_rounds_repo.get_active_session(conn, device_id)
    if session is None:
        return []
    reasons = []
    players = [p for p in ps_match_rounds_repo.list_players(conn, session["id"]) if p["id"] != excluding_player_id]
    if players:
        reasons.append(ar.PS_BLOCK_OPEN_PLAYERS.format(names="، ".join(p["name"] for p in players)))
    pending = ps_match_rounds_repo.count_by_status(conn, session["id"]).get(ps_match_rounds_repo.STATUS_PENDING, 0)
    if pending:
        reasons.append(ar.PS_BLOCK_PENDING_MATCHES.format(count=pending))
    return reasons


def assert_can_close_device(conn: sqlite3.Connection, device_id: int) -> None:
    reasons = close_blockers(conn, device_id)
    if reasons:
        raise DeviceCloseBlockedError(reasons)


def end_active_session(conn: sqlite3.Connection, device_id: int, user_id: Optional[int], reason: str) -> None:
    """Stops the matches timer of a device whose bill was just paid or
    cancelled (the device is closed). No-op if matches mode is not on."""
    session = ps_match_rounds_repo.get_active_session(conn, device_id)
    if session is None:
        return
    ps_match_rounds_repo.end_session(conn, session["id"], user_id, commit=True)
    audit_repo.log(
        conn, "ps_matches_ended", user_id=user_id,
        details="device={0} session={1} reason={2}".format(device_id, session["id"], reason),
    )
