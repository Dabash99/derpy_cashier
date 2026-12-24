"""Automatic matches timer + player tabs (no UI code).

How it fits together
- Tapping ماتش starts a *matches session* on the device. Match #1 is
  counted immediately, then one more every `interval` minutes. The count is
  always derived from the stored start time (see match_timer.py), so
  restarts/sleep/lag never lose or double a match: `sync()` simply
  materialises whichever rounds are due and not yet stored.
- Each match is a `ps_match_rounds` row that captures its own price at the
  moment it is created. With no open players it is charged straight to the
  device bill (same ps_match order line as the old one-tap button); with
  players it waits as "pending" until someone is marked as the loser.
- A player's invoice is a normal paid sale (orders_service.pay or
  customer_service.credit_sale), so drawer, reports, profits, stock and the
  daily close treat it like any other sale.
"""
from __future__ import annotations

import sqlite3
from collections import OrderedDict
from typing import Dict, List, Optional

from derby.core import audit_service
from derby.core.db import (
    customers_repo,
    orders_repo,
    ps_devices_repo,
    ps_matches_repo,
    ps_prepaid_timers_repo,
    ps_sessions_repo,
)
from derby.core.db import (
    ps_match_rounds_repo as rounds_repo,
)
from derby.core.events import bus
from derby.core.i18n import ar
from derby.core.utils.money import format_egp
from derby.core.utils.time_utils import parse_utc_iso, to_utc_iso, utc_now
from derby.features.playstation import match_guard, match_timer, ps_service
from derby.features.playstation.match_guard import DeviceCloseBlockedError
from derby.features.pos import orders_service, owner_approval
from derby.features.pos.exceptions import DeviceRateNotSetError, SessionRunningError

PAY_CASH = "cash"
PAY_INSTAPAY = "instapay"
PAY_CREDIT = "credit"

# Matches are priced "فردي" / "مشترك" (the cafe's own words), unlike timed
# sessions whose modes are labelled Single/Multi.
_MODE_LABELS = {ps_service.MODE_SINGLE: ar.PS_MATCH_MODE_SINGLE, ps_service.MODE_MULTI: ar.PS_MATCH_MODE_MULTI}


class MatchError(Exception):
    """A matches/players action that cannot be done in the current state."""


# --- helpers ---------------------------------------------------------------


def _price_for(device: sqlite3.Row, mode: str) -> int:
    return ps_service._match_price_for_mode(device, mode)


def _require_session(conn: sqlite3.Connection, device_id: int) -> sqlite3.Row:
    session = rounds_repo.get_active_session(conn, device_id)
    if session is None:
        raise MatchError(ar.PS_MATCHES_NOT_ACTIVE)
    return session


def _open_player_count(conn: sqlite3.Connection, session_id: int) -> int:
    return len(rounds_repo.list_players(conn, session_id))


def _create_round(
    conn: sqlite3.Connection, session: sqlite3.Row, device: sqlite3.Row, source: str, created_at_iso: str, user_id: int
) -> Optional[int]:
    """Stores one match at the device's CURRENT price for the session's
    price type (no commit). With open players it is pending, otherwise it
    goes straight onto the device bill. Returns None if no price is set."""
    mode = session["price_mode"]
    price = _price_for(device, mode)
    if price <= 0:
        return None
    if _open_player_count(conn, session["id"]) > 0:
        return rounds_repo.create_round(
            conn, session["id"], device["id"], source, mode, price, created_at_iso, rounds_repo.STATUS_PENDING
        )
    order = orders_service.get_or_create_device_order(conn, device["id"], user_id)
    _item_id, match_id = ps_service.add_match_line(conn, device, order["id"], mode, price, user_id)
    orders_service.recompute_totals(conn, order["id"], commit=False)
    return rounds_repo.create_round(
        conn, session["id"], device["id"], source, mode, price, created_at_iso, rounds_repo.STATUS_DEVICE, ps_match_id=match_id
    )


# --- timer -------------------------------------------------------------------


def sync(conn: sqlite3.Connection, device_id: int, user_id: Optional[int] = None, now=None, notify: bool = True) -> int:
    """Materialises every automatic match that fell due since the last
    call. Idempotent and cheap (one query when nothing is due). Returns how
    many new matches were created -- the UI shows a small notice for > 0.
    The card/dialog that polls this every second pass notify=False (they
    refresh themselves; a bus notification would rebuild the whole screen)."""
    now = now if now is not None else utc_now()
    session = rounds_repo.get_active_session(conn, device_id)
    if session is None:
        return 0
    started = parse_utc_iso(session["started_at_utc"])
    due = match_timer.due_auto_matches(started, session["interval_minutes"], now)
    missing = due - session["auto_generated"]
    if missing <= 0:
        return 0
    device = ps_devices_repo.get_device(conn, device_id)
    actor = user_id if user_id is not None else session["started_by"]
    created = 0
    try:
        for index in range(session["auto_generated"], due):
            when = match_timer.scheduled_time(started, session["interval_minutes"], index)
            if _create_round(conn, session, device, "auto", to_utc_iso(when), actor) is None:
                break
            created += 1
        rounds_repo.set_auto_generated(conn, session["id"], session["auto_generated"] + created)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    if created and notify:
        bus.notify()
    return created


def sync_all(conn: sqlite3.Connection, now=None) -> int:
    return sum(sync(conn, s["device_id"], now=now) for s in rounds_repo.list_active_sessions(conn))


def get_state(conn: sqlite3.Connection, device_id: int, now=None) -> Optional[Dict]:
    now = now if now is not None else utc_now()
    session = rounds_repo.get_active_session(conn, device_id)
    if session is None:
        return None
    started = parse_utc_iso(session["started_at_utc"])
    counts = rounds_repo.count_by_status(conn, session["id"])
    totals = rounds_repo.player_totals(conn, session["id"])
    players = []
    for player in rounds_repo.list_players(conn, session["id"]):
        parts = totals.get(player["id"], {"matches_count": 0, "matches": 0, "orders": 0})
        players.append({"row": player, "matches_count": parts["matches_count"], "total_piasters": parts["matches"] + parts["orders"]})
    return {
        "session": session,
        "mode": session["price_mode"],
        "interval_minutes": session["interval_minutes"],
        "count": rounds_repo.count_live_rounds(conn, session["id"]),
        "seconds_to_next": match_timer.seconds_to_next_match(started, session["interval_minutes"], now),
        "pending_count": counts.get(rounds_repo.STATUS_PENDING, 0),
        "pending_rounds": rounds_repo.list_rounds(conn, session["id"], rounds_repo.STATUS_PENDING),
        "players": players,
    }


def start_matches(conn: sqlite3.Connection, device_id: int, mode: str, user: sqlite3.Row, now=None) -> sqlite3.Row:
    """ماتش فردي / ماتش مشترك: starts matches mode (match #1 counted at
    once), or - if it is already running - only switches the price type,
    which applies to matches created from now on."""
    now = now if now is not None else utc_now()
    device = ps_devices_repo.get_device(conn, device_id)
    if _price_for(device, mode) <= 0:
        raise DeviceRateNotSetError(ar.PS_ERROR_MATCH_PRICE_NOT_SET.format(mode=_MODE_LABELS[mode]))
    session = rounds_repo.get_active_session(conn, device_id)
    if session is not None:
        sync(conn, device_id, user["id"], now)  # matches due so far keep the OLD price type
        session = rounds_repo.get_active_session(conn, device_id)
        if session["price_mode"] != mode:
            rounds_repo.set_price_mode(conn, session["id"], mode, commit=True)
            audit_service.log(
                conn, "ps_match_price_type_changed", user=user, entity_type="ps_device", entity_id=device_id,
                summary_ar="تغيير نوع سعر الماتش على {0} إلى {1}".format(device["name"], _MODE_LABELS[mode]),
                details={"device_id": device_id, "mode": mode},
            )
            bus.notify()
        return rounds_repo.get_active_session(conn, device_id)
    if ps_prepaid_timers_repo.get_running_timer(conn, device_id) is not None:
        raise SessionRunningError(ar.PS_MATCHES_START_ERROR_BUSY)
    try:
        session_id = rounds_repo.create_session(
            conn, device_id, to_utc_iso(now), device["match_interval_minutes"], mode, user["id"]
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    sync(conn, device_id, user["id"], now)
    audit_service.log(
        conn, "ps_matches_started", user=user, entity_type="ps_device", entity_id=device_id,
        summary_ar="بدء وضع الماتشات على {0} ({1})".format(device["name"], _MODE_LABELS[mode]),
        details={"device_id": device_id, "session_id": session_id, "mode": mode,
                 "interval_minutes": device["match_interval_minutes"]},
    )
    bus.notify()
    return rounds_repo.get_session(conn, session_id)


def adjust_matches(
    conn: sqlite3.Connection, device_id: int, delta: int, user: sqlite3.Row, approving_pin: Optional[str] = None, now=None
) -> None:
    """Manual +/- correction. Never touches the timer: the automatic
    count keeps going from the stored start time. A "-" removes the newest
    pending match, else the newest one already charged to the device bill
    (which needs owner approval for a cashier, like any removal of a
    billed line)."""
    now = now if now is not None else utc_now()
    sync(conn, device_id, user["id"], now)
    session = _require_session(conn, device_id)
    device = ps_devices_repo.get_device(conn, device_id)
    if delta > 0:
        try:
            if _create_round(conn, session, device, "manual", to_utc_iso(now), user["id"]) is None:
                raise DeviceRateNotSetError(ar.PS_ERROR_MATCH_PRICE_NOT_SET.format(mode=_MODE_LABELS[session["price_mode"]]))
            conn.commit()
        except Exception:
            conn.rollback()
            raise
    else:
        target = rounds_repo.newest_round_with_status(conn, session["id"], rounds_repo.STATUS_PENDING)
        if target is None:
            target = rounds_repo.newest_round_with_status(conn, session["id"], rounds_repo.STATUS_DEVICE)
            if target is not None:
                owner_approval.resolve_approver(conn, user, approving_pin)
        if target is None:
            raise MatchError(ar.PS_MATCHES_NOTHING_TO_REMOVE)
        try:
            if target["status"] == rounds_repo.STATUS_DEVICE and target["ps_match_id"] is not None:
                ps_service.shrink_match_line(conn, target["ps_match_id"], user["id"])
            rounds_repo.set_round_status(conn, target["id"], rounds_repo.STATUS_VOID)
            conn.commit()
        except Exception:
            conn.rollback()
            raise
    bus.notify()
    audit_service.log(
        conn, "ps_match_adjusted", user=user, entity_type="ps_device", entity_id=device_id,
        summary_ar="تعديل يدوي للماتشات على {0}: {1:+d}".format(device["name"], delta),
        details={"device_id": device_id, "delta": delta},
    )


# --- players ---------------------------------------------------------------------


def find_customer_by_name(conn: sqlite3.Connection, name: str) -> Optional[sqlite3.Row]:
    wanted = (name or "").strip().casefold()
    if not wanted:
        return None
    for customer in customers_repo.list_customers(conn, active_only=True):
        if customer["name"].strip().casefold() == wanted:
            return customer
    return None


def add_player(conn: sqlite3.Connection, device_id: int, name: str, user: sqlite3.Row) -> sqlite3.Row:
    session = _require_session(conn, device_id)
    name = (name or "").strip()
    if not name:
        name = ar.PS_PLAYER_DEFAULT_NAME.format(n=rounds_repo.count_players(conn, session["id"]) + 1)
    customer = find_customer_by_name(conn, name)
    try:
        player_id = rounds_repo.create_player(
            conn, session["id"], device_id, name, customer["id"] if customer is not None else None, user["id"]
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    bus.notify()
    audit_service.log(
        conn, "ps_player_added", user=user, entity_type="ps_player", entity_id=player_id,
        summary_ar="إضافة لاعب {0} على الجهاز #{1}".format(name, device_id),
        details={"device_id": device_id, "player_id": player_id, "name": name},
    )
    return rounds_repo.get_player(conn, player_id)


def rename_player(conn: sqlite3.Connection, player_id: int, name: str, user: sqlite3.Row) -> None:
    player = rounds_repo.get_player(conn, player_id)
    name = (name or "").strip()
    if player is None or player["closed_at_utc"] is not None or not name:
        raise MatchError(ar.PS_PLAYER_ERROR_CLOSED)
    customer = find_customer_by_name(conn, name)
    rounds_repo.rename_player(conn, player_id, name, customer["id"] if customer is not None else None)
    conn.commit()
    bus.notify()
    audit_service.log(
        conn, "ps_player_renamed", user=user, entity_type="ps_player", entity_id=player_id,
        summary_ar="تعديل اسم لاعب من {0} إلى {1}".format(player["name"], name),
        details={"player_id": player_id, "old": player["name"], "new": name},
    )


def autocomplete_names(conn: sqlite3.Connection) -> List[str]:
    """Previous player names first, then customer names (no duplicates)."""
    names = list(OrderedDict.fromkeys(rounds_repo.previous_player_names(conn)))
    for customer in customers_repo.list_customers(conn, active_only=True):
        if customer["name"] not in names:
            names.append(customer["name"])
    return names


# --- assigning matches to losers ---------------------------------------------------


def assign_to_player(
    conn: sqlite3.Connection, device_id: int, player_id: int, user: sqlite3.Row, round_id: Optional[int] = None, now=None
) -> sqlite3.Row:
    """"خسر: <name>": the OLDEST pending match (or `round_id`) is charged
    to the player at the price stored on that match."""
    sync(conn, device_id, user["id"], now)
    session = _require_session(conn, device_id)
    player = rounds_repo.get_player(conn, player_id)
    if player is None or player["match_session_id"] != session["id"] or player["closed_at_utc"] is not None:
        raise MatchError(ar.PS_PLAYER_ERROR_CLOSED)
    if round_id is None:
        pending = rounds_repo.list_rounds(conn, session["id"], rounds_repo.STATUS_PENDING)
        if not pending:
            raise MatchError(ar.PS_MATCHES_NO_PENDING)
        target = pending[0]
    else:
        target = rounds_repo.get_round(conn, round_id)
        if target is None or target["status"] != rounds_repo.STATUS_PENDING or target["match_session_id"] != session["id"]:
            raise MatchError(ar.PS_MATCHES_NO_PENDING)
    rounds_repo.set_round_status(conn, target["id"], rounds_repo.STATUS_ASSIGNED, player_id=player_id)
    conn.commit()
    bus.notify()
    audit_service.log(
        conn, "ps_match_assigned", user=user, entity_type="ps_match_round", entity_id=target["id"],
        summary_ar="إسناد ماتش #{0} ({1}) إلى {2}".format(target["seq"], format_egp(target["price_piasters"]), player["name"]),
        details={"round_id": target["id"], "player_id": player_id, "price_piasters": target["price_piasters"]},
    )
    return rounds_repo.get_round(conn, target["id"])


def mark_no_loser(conn: sqlite3.Connection, device_id: int, round_id: int, user: sqlite3.Row) -> None:
    """"بدون خسران": a draw / interrupted / replayed match leaves billing."""
    session = _require_session(conn, device_id)
    target = rounds_repo.get_round(conn, round_id)
    if target is None or target["status"] != rounds_repo.STATUS_PENDING or target["match_session_id"] != session["id"]:
        raise MatchError(ar.PS_MATCHES_NO_PENDING)
    rounds_repo.set_round_status(conn, round_id, rounds_repo.STATUS_DRAW)
    conn.commit()
    bus.notify()
    audit_service.log(
        conn, "ps_match_voided", user=user, entity_type="ps_match_round", entity_id=round_id,
        summary_ar="ماتش #{0} بدون خسران".format(target["seq"]),
        details={"round_id": round_id, "price_piasters": target["price_piasters"]},
    )


def undo_last(conn: sqlite3.Connection, device_id: int, user: sqlite3.Row) -> Optional[sqlite3.Row]:
    """"تراجع": the last assignment (or بدون خسران) goes back to pending."""
    session = _require_session(conn, device_id)
    last = rounds_repo.last_resolved_round(conn, session["id"])
    if last is None:
        return None
    previous_player = last["player_id"]
    conn.execute(
        "UPDATE ps_match_rounds SET status = 'pending', player_id = NULL, resolved_at_utc = NULL WHERE id = ?", (last["id"],)
    )
    conn.commit()
    bus.notify()
    audit_service.log(
        conn, "ps_match_undone", user=user, entity_type="ps_match_round", entity_id=last["id"],
        summary_ar="تراجع عن إسناد ماتش #{0}".format(last["seq"]),
        details={"round_id": last["id"], "was_status": last["status"], "was_player_id": previous_player},
    )
    return rounds_repo.get_round(conn, last["id"])


# --- a player's invoice -------------------------------------------------------------


def player_tab(conn: sqlite3.Connection, player_id: int) -> Dict:
    player = rounds_repo.get_player(conn, player_id)
    groups: "OrderedDict" = OrderedDict()
    for round_row in rounds_repo.list_player_rounds(conn, player_id):
        key = (round_row["mode"], round_row["price_piasters"])
        groups[key] = groups.get(key, 0) + 1
    match_groups = [
        {"mode": mode, "price_piasters": price, "count": count, "total_piasters": price * count}
        for (mode, price), count in groups.items()
    ]
    items = [
        item for item in conn.execute(
            "SELECT oi.* FROM order_items oi JOIN orders o ON o.id = oi.order_id "
            "WHERE oi.player_id = ? AND o.status = 'open' ORDER BY oi.id", (player_id,)
        ).fetchall()
    ]
    matches_total = sum(g["total_piasters"] for g in match_groups)
    orders_total = sum(item["line_total_piasters"] for item in items)
    return {
        "player": player, "match_groups": match_groups, "items": items,
        "matches_total_piasters": matches_total, "orders_total_piasters": orders_total,
        "total_piasters": matches_total + orders_total,
    }


def is_last_open_player(conn: sqlite3.Connection, player_id: int) -> bool:
    player = rounds_repo.get_player(conn, player_id)
    open_players = rounds_repo.list_players(conn, player["match_session_id"])
    return len(open_players) == 1 and open_players[0]["id"] == player_id


def close_player_invoice(
    conn: sqlite3.Connection,
    player_id: int,
    payment_method: str,
    user: sqlite3.Row,
    customer_id: Optional[int] = None,
    approving_pin: Optional[str] = None,
    finish_device: bool = False,
    now=None,
) -> Dict:
    """Closes one player's tab as a normal paid sale while everyone else
    keeps playing. With finish_device=True (the UI sets it after the
    confirmation for the LAST open player) the device's matches session is
    ended in the same transaction and any hourly device time on its bill is
    moved onto this last invoice as a separate "وقت الجهاز" line."""
    player = rounds_repo.get_player(conn, player_id)
    if player is None or player["closed_at_utc"] is not None:
        raise MatchError(ar.PS_PLAYER_ERROR_CLOSED)
    if payment_method == PAY_CREDIT and customer_id is None:
        raise MatchError(ar.CUSTOMERS_SELECT_CUSTOMER_LABEL)
    device_id = player["device_id"]
    sync(conn, device_id, user["id"], now)
    session = rounds_repo.get_session(conn, player["match_session_id"])
    device = ps_devices_repo.get_device(conn, device_id)
    if finish_device:
        reasons = match_guard.close_blockers(conn, device_id, excluding_player_id=player_id)
        if reasons:
            raise DeviceCloseBlockedError(reasons)

    tab = player_tab(conn, player_id)
    rounds = rounds_repo.list_player_rounds(conn, player_id)
    device_order = orders_repo.get_open_order_for_device(conn, device_id)
    order_id = None
    try:
        if tab["total_piasters"] > 0:
            label = ar.PS_PLAYER_INVOICE_LABEL.format(device=device["name"], player=player["name"])
            order_id = orders_repo.create_order(conn, None, user["id"], label=label, commit=False)
            by_key: "OrderedDict" = OrderedDict()
            for round_row in rounds:
                by_key.setdefault((round_row["mode"], round_row["price_piasters"]), []).append(round_row)
            for (mode, price), group in by_key.items():
                match_id = ps_matches_repo.create_match(
                    conn, device_id, order_id, mode, price, device["name"], user["id"], commit=False
                )
                item_id = orders_repo.create_order_item(
                    conn, order_id, "ps_match", None, ps_service._match_line_name(device["name"], mode), price,
                    len(group), price * len(group), player["name"], ps_match_id=match_id, commit=False,
                    player_id=player_id,
                )
                ps_matches_repo.link_order_item(conn, match_id, item_id, commit=False)
            rounds_repo.mark_rounds_paid(conn, [r["id"] for r in rounds], order_id)
            if device_order is not None:
                conn.execute(
                    "UPDATE order_items SET order_id = ? WHERE order_id = ? AND player_id = ?",
                    (order_id, device_order["id"], player_id),
                )
        device_time_moved = 0
        if finish_device and device_order is not None and order_id is not None:
            if ps_sessions_repo.get_running_session(conn, device_id) is None:
                for item in orders_repo.list_order_items(conn, device_order["id"]):
                    if item["kind"] == "ps_time":
                        conn.execute(
                            "UPDATE order_items SET order_id = ?, name_snapshot = ? WHERE id = ?",
                            (order_id, ar.PS_DEVICE_TIME_LINE, item["id"]),
                        )
                        device_time_moved += 1
        if order_id is not None:
            orders_service.recompute_totals(conn, order_id, commit=False)
        if device_order is not None:
            orders_service.recompute_totals(conn, device_order["id"], commit=False)
            if finish_device and not orders_repo.list_order_items(conn, device_order["id"]):
                orders_repo.mark_order_cancelled(conn, device_order["id"], commit=False)
        rounds_repo.close_player(conn, player_id, order_id)
        if finish_device:
            rounds_repo.end_session(conn, session["id"], user["id"])

        paid_order = None
        if order_id is not None:
            if payment_method == PAY_CREDIT:
                from derby.features.customers import (
                    customer_service,  # local: avoids a cross-feature import at load
                )

                paid_order = customer_service.credit_sale(conn, order_id, customer_id, user, approving_pin=approving_pin)
            else:
                paid_order = orders_service.pay(conn, order_id, payment_method, user)
        else:
            conn.commit()
    except Exception:
        conn.rollback()
        raise
    bus.notify()
    audit_service.log(
        conn, "ps_player_invoice_closed", user=user, entity_type="ps_player", entity_id=player_id,
        summary_ar="قفل فاتورة {0} على {1}: {2}".format(player["name"], device["name"], format_egp(tab["total_piasters"])),
        details={
            "player_id": player_id, "order_id": order_id, "total_piasters": tab["total_piasters"],
            "matches": len(rounds), "payment_method": payment_method, "customer_id": customer_id,
            "device_closed": bool(finish_device), "device_time_lines": device_time_moved,
        },
        severity=audit_service.SEVERITY_WARNING if payment_method == PAY_CREDIT else audit_service.SEVERITY_INFO,
    )
    if finish_device:
        audit_service.log(
            conn, "ps_matches_ended", user=user, entity_type="ps_device", entity_id=device_id,
            summary_ar="إنهاء وضع الماتشات على {0} (آخر لاعب)".format(device["name"]),
            details={"device_id": device_id, "session_id": session["id"], "reason": "last_player_closed"},
        )
    return {"order": paid_order, "device_closed": bool(finish_device)}


# --- ending the device ------------------------------------------------------------------


def end_matches(conn: sqlite3.Connection, device_id: int, user: sqlite3.Row, now=None) -> None:
    """Stops the matches timer. Refused (with the Arabic reasons) while
    player tabs are open or matches still wait for a loser."""
    sync(conn, device_id, user["id"], now)
    session = _require_session(conn, device_id)
    match_guard.assert_can_close_device(conn, device_id)
    rounds_repo.end_session(conn, session["id"], user["id"], commit=True)
    bus.notify()
    device = ps_devices_repo.get_device(conn, device_id)
    audit_service.log(
        conn, "ps_matches_ended", user=user, entity_type="ps_device", entity_id=device_id,
        summary_ar="إنهاء وضع الماتشات على {0}".format(device["name"]),
        details={"device_id": device_id, "session_id": session["id"], "reason": "manual"},
    )
