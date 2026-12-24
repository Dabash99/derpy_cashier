"""PlayStation device/session orchestration -- no UI code here, same split
as derby/features/pos/orders_service.py. Timers are always computed from a
UTC started_at read back from the DB (never a running in-memory counter),
so elapsed time survives an app restart or a PC reboot.
"""
from __future__ import annotations

import sqlite3
from datetime import time as time_of_day
from typing import List, Optional

from derby.core import audit_service
from derby.core.db import (
    audit_repo,
    drawer_repo,
    orders_repo,
    ps_devices_repo,
    ps_matches_repo,
    ps_prepaid_timers_repo,
    ps_sessions_repo,
    settings_repo,
    shifts_repo,
)
from derby.core.events import bus
from derby.core.i18n import ar
from derby.core.utils.business_date import business_date as compute_business_date
from derby.core.utils.money import format_egp
from derby.core.utils.time_utils import parse_utc_iso, to_cairo, to_utc_iso, utc_now
from derby.features.inventory import stock_service
from derby.features.playstation import pricing
from derby.features.pos import orders_service, owner_approval
from derby.features.pos.exceptions import (
    DeviceRateNotSetError,
    InvalidPrepaidAmountError,
    InvalidTransitionError,
    SessionRunningError,
)

MODE_SINGLE = "single"
MODE_MULTI = "multi"
_MODE_LABELS = {MODE_SINGLE: ar.PS_MODE_SINGLE_LABEL, MODE_MULTI: ar.PS_MODE_MULTI_LABEL}

PAYMENT_CASH = "cash"
PAYMENT_INSTAPAY = "instapay"
_PAYMENT_METHODS = (PAYMENT_CASH, PAYMENT_INSTAPAY)

PREPAID_EVENT_START = "start"
PREPAID_EVENT_EXTEND = "extend"


def _rate_for_mode(device: sqlite3.Row, mode: str) -> int:
    return device["single_rate_piasters_per_hour"] if mode == MODE_SINGLE else device["multi_rate_piasters_per_hour"]


def _min_minutes(conn: sqlite3.Connection) -> int:
    return int(settings_repo.get(conn, "ps_min_minutes", "30") or "30")


def min_minutes(conn: sqlite3.Connection) -> int:
    """Public read of settings.ps_min_minutes, for the prepaid dialog's
    live "below the minimum" hint -- the actual enforcement still lives
    in start_prepaid_session, this is display-only."""
    return _min_minutes(conn)


def _rounding_step_piasters(conn: sqlite3.Connection) -> int:
    return int(settings_repo.get(conn, "rounding_step_egp", "5") or "5") * 100


def rounding_step_piasters(conn: sqlite3.Connection) -> int:
    return _rounding_step_piasters(conn)


def device_busy_reason(conn: sqlite3.Connection, device_id: int) -> Optional[str]:
    """None if the device is free (nothing running, no prepaid timer, no
    bill with lines on it), otherwise a short English reason -- used as
    the transfer target check."""
    if ps_sessions_repo.get_running_session(conn, device_id) is not None:
        return "device {0} has a running session".format(device_id)
    if ps_prepaid_timers_repo.get_running_timer(conn, device_id) is not None:
        return "device {0} has a running prepaid timer".format(device_id)
    from derby.core.db import ps_match_rounds_repo  # local: keeps this module's import list unchanged

    if ps_match_rounds_repo.get_active_session(conn, device_id) is not None:
        return "device {0} has a running matches session".format(device_id)
    order = orders_repo.get_open_order_for_device(conn, device_id)
    if order is not None and orders_repo.list_order_items(conn, order["id"]):
        return "device {0} has an open bill".format(device_id)
    return None


def _long_session_seconds(conn: sqlite3.Connection) -> float:
    return float(settings_repo.get(conn, "ps_long_session_hours", "6") or "6") * 3600


def _close_time_setting(conn: sqlite3.Connection) -> time_of_day:
    text = settings_repo.get(conn, "business_close_time", "23:59") or "23:59"
    hour_str, minute_str = text.split(":")
    return time_of_day(int(hour_str), int(minute_str))


# --- starting / switching / stopping ----------------------------------------


def _prepaid_running_error(device_id: int) -> SessionRunningError:
    return SessionRunningError("device {0} has a running prepaid timer".format(device_id))


def start_session(conn: sqlite3.Connection, device_id: int, mode: str, user_id: int, now=None) -> sqlite3.Row:
    now = now if now is not None else utc_now()
    device = ps_devices_repo.get_device(conn, device_id)
    rate = _rate_for_mode(device, mode)
    if rate <= 0:
        raise DeviceRateNotSetError(ar.PS_ERROR_RATE_NOT_SET.format(mode=_MODE_LABELS[mode]))
    if ps_sessions_repo.get_running_session(conn, device_id) is not None:
        raise SessionRunningError("device {0} already has a running session".format(device_id))
    if ps_prepaid_timers_repo.get_running_timer(conn, device_id) is not None:
        # A running prepaid timer is its own, separate "device busy"
        # state (see ps_prepaid_timers' own one-running-per-device unique
        # index) -- the DB-level index alone cannot catch THIS cross-table
        # conflict, so it is checked here explicitly.
        raise _prepaid_running_error(device_id)

    order = orders_service.get_or_create_device_order(conn, device_id, user_id)
    session_id = _start_session_internal(conn, device, order["id"], mode, rate, now, user_id, minimum_waived=False)
    audit_repo.log(
        conn,
        "ps_session_started",
        user_id=user_id,
        details="device={0} order={1} mode={2}".format(device_id, order["id"], mode),
    )
    bus.notify()
    return ps_sessions_repo.get_session(conn, session_id)


def _start_session_internal(
    conn: sqlite3.Connection, device: sqlite3.Row, order_id: int, mode: str, rate: int, now, user_id: int, minimum_waived: bool
) -> int:
    return ps_sessions_repo.create_session(
        conn, device["id"], order_id, mode, to_utc_iso(now), rate, device["name"], user_id, minimum_waived=minimum_waived
    )


def switch_mode(conn: sqlite3.Connection, device_id: int, new_mode: str, user_id: int, now=None) -> sqlite3.Row:
    now = now if now is not None else utc_now()
    running = ps_sessions_repo.get_running_session(conn, device_id)
    if running is None:
        raise InvalidTransitionError("device {0} has no running session".format(device_id))
    if running["mode"] == new_mode:
        raise InvalidTransitionError("device {0} is already in mode {1}".format(device_id, new_mode))

    device = ps_devices_repo.get_device(conn, device_id)
    new_rate = _rate_for_mode(device, new_mode)
    if new_rate <= 0:
        raise DeviceRateNotSetError(ar.PS_ERROR_RATE_NOT_SET.format(mode=_MODE_LABELS[new_mode]))

    _stop_session_internal(conn, running, now, user_id, is_final=False)
    session_id = ps_sessions_repo.create_session(
        conn, device_id, running["order_id"], new_mode, to_utc_iso(now), new_rate, device["name"], user_id
    )
    audit_repo.log(
        conn,
        "ps_session_mode_changed",
        user_id=user_id,
        details="device={0} order={1} from={2} to={3}".format(device_id, running["order_id"], running["mode"], new_mode),
    )
    bus.notify()
    return ps_sessions_repo.get_session(conn, session_id)


def stop_session(conn: sqlite3.Connection, device_id: int, user_id: int, now=None) -> sqlite3.Row:
    now = now if now is not None else utc_now()
    running = ps_sessions_repo.get_running_session(conn, device_id)
    if running is None:
        raise InvalidTransitionError("device {0} has no running session".format(device_id))

    _stop_session_internal(conn, running, now, user_id, is_final=True)
    audit_repo.log(
        conn,
        "ps_session_stopped",
        user_id=user_id,
        details="device={0} order={1}".format(device_id, running["order_id"]),
    )
    bus.notify()
    return ps_sessions_repo.get_session(conn, running["id"])


def _billed_minutes_and_price(conn: sqlite3.Connection, session: sqlite3.Row, actual_minutes: int, is_final: bool):
    # minimum_waived (set only by convert_prepaid_to_hourly) means the
    # per-visit minimum was already satisfied by the prepaid part of this
    # visit -- min_minutes=0 makes billed_minutes_for_session always
    # return the plain actual_minutes, with no other branch needed.
    min_minutes = 0 if session["minimum_waived"] else _min_minutes(conn)
    prior_billed_total = ps_sessions_repo.sum_billed_minutes_for_order(conn, session["order_id"])
    billed_minutes = pricing.billed_minutes_for_session(prior_billed_total, actual_minutes, min_minutes, is_final)
    price = pricing.ps_price(session["rate_snapshot_piasters_per_hour"], billed_minutes, _rounding_step_piasters(conn))
    return billed_minutes, price


def _session_line_text(conn: sqlite3.Connection, session: sqlite3.Row, started_at, stopped_at, billed_minutes: int):
    mode_label = _MODE_LABELS[session["mode"]]
    note = ar.PS_LINE_NOTE.format(
        device=session["device_name_snapshot"],
        mode=mode_label,
        start=to_cairo(started_at).strftime("%H:%M"),
        stop=to_cairo(stopped_at).strftime("%H:%M"),
        minutes=billed_minutes,
    )
    name_snapshot = "{0} - {1}".format(session["device_name_snapshot"], mode_label)
    return name_snapshot, note


def _stop_session_internal(conn: sqlite3.Connection, session: sqlite3.Row, now, user_id: int, is_final: bool) -> None:
    started_at = parse_utc_iso(session["started_at_utc"])
    elapsed_seconds = max(0, int((now - started_at).total_seconds()))
    actual_minutes = pricing.actual_minutes_from_seconds(elapsed_seconds)
    billed_minutes, price = _billed_minutes_and_price(conn, session, actual_minutes, is_final)
    name_snapshot, note = _session_line_text(conn, session, started_at, now, billed_minutes)

    try:
        item_id = orders_repo.create_order_item(
            conn, session["order_id"], "ps_time", None, name_snapshot, price, 1, price, note,
            ps_session_id=session["id"], commit=False,
        )
        ps_sessions_repo.stop_session(
            conn, session["id"], to_utc_iso(now), actual_minutes, billed_minutes, price, item_id, is_final, user_id, commit=False
        )
        orders_service.recompute_totals(conn, session["order_id"], commit=False)
        conn.commit()
    except Exception:
        conn.rollback()
        raise


# --- matches (fixed price, no minimum, no rounding, zero minutes) ----------


def _match_price_for_mode(device: sqlite3.Row, mode: str) -> int:
    return device["single_match_price_piasters"] if mode == MODE_SINGLE else device["multi_match_price_piasters"]


def _match_line_name(device_name: str, mode: str) -> str:
    template = ar.PS_MATCH_SINGLE_LINE_NAME if mode == MODE_SINGLE else ar.PS_MATCH_MULTI_LINE_NAME
    return template.format(device=device_name)


def match_counts_for_order(conn: sqlite3.Connection, order_id: int) -> dict:
    """Live "ماتشات: فردي N — مشترك M" counts for the device card --
    summed over each active line's order_items.qty (not a row count: a
    repeated press at the same price merges into one line's qty)."""
    counts = {MODE_SINGLE: 0, MODE_MULTI: 0}
    for match in ps_matches_repo.list_active_matches_for_order(conn, order_id):
        if match["order_item_id"] is None:
            continue
        item = orders_repo.get_order_item(conn, match["order_item_id"])
        if item is not None:
            counts[match["mode"]] += item["qty"]
    return counts


def add_match_line(
    conn: sqlite3.Connection, device: sqlite3.Row, order_id: int, mode: str, price: int, user_id: int
):
    """Adds ONE match at `price` to the order's matching ps_match line
    (bumping its qty, or creating the line), without committing and without
    recomputing totals -- the caller owns the transaction. Returns
    (order_item_id, ps_match_id). Shared by add_match (the old one-tap
    path) and the automatic matches engine (ps_match_service)."""
    existing = ps_matches_repo.find_active_line(conn, order_id, device["id"], mode, price)
    if existing is not None and existing["order_item_id"] is not None:
        item = orders_repo.get_order_item(conn, existing["order_item_id"])
        new_qty = item["qty"] + 1
        orders_repo.update_item_qty(conn, item["id"], new_qty, price * new_qty, commit=False)
        return item["id"], existing["id"]
    match_id = ps_matches_repo.create_match(
        conn, device["id"], order_id, mode, price, device["name"], user_id, commit=False
    )
    item_id = orders_repo.create_order_item(
        conn, order_id, "ps_match", None, _match_line_name(device["name"], mode), price, 1, price,
        ps_match_id=match_id, commit=False,
    )
    ps_matches_repo.link_order_item(conn, match_id, item_id, commit=False)
    return item_id, match_id


def shrink_match_line(conn: sqlite3.Connection, ps_match_id: int, user_id: int) -> None:
    """Takes one unit off a match line (no commit); the last unit voids the
    ps_matches row and deletes the line, exactly like remove_match."""
    match = ps_matches_repo.get_match(conn, ps_match_id)
    if match is None or match["order_item_id"] is None:
        return
    item = orders_repo.get_order_item(conn, match["order_item_id"])
    if item["qty"] <= 1:
        ps_matches_repo.mark_voided(conn, ps_match_id, user_id, commit=False)
        orders_repo.delete_order_item(conn, item["id"], commit=False)
    else:
        orders_repo.update_item_qty(
            conn, item["id"], item["qty"] - 1, item["unit_price_snapshot_piasters"] * (item["qty"] - 1), commit=False
        )
    orders_service.recompute_totals(conn, match["order_id"], commit=False)


def add_match(conn: sqlite3.Connection, device_id: int, mode: str, user_id: int) -> sqlite3.Row:
    """Adds exactly one ماتش (fixed-price match) of `mode` to this
    device's current order, at the device's CURRENT match price snapshot
    -- a later price change never alters an already-added line (same
    snapshot discipline as a ps_time session's rate_snapshot_piasters_
    per_hour). A repeated press at the same price merges into the
    existing line's qty instead of creating a new line; a press after
    the price changed starts a separate new line (see
    ps_matches_repo.find_active_line and its unique index). Never
    triggers the per-visit minimum and never rounds -- it is not a
    session, so pricing.py's billed-minutes rules never apply to it.

    Commits exactly once (or rolls back everything), same as
    _stop_session_internal above, so rapid repeated presses are each a
    clean, independent, atomic action.
    """
    device = ps_devices_repo.get_device(conn, device_id)
    price = _match_price_for_mode(device, mode)
    if price <= 0:
        raise DeviceRateNotSetError(ar.PS_ERROR_MATCH_PRICE_NOT_SET.format(mode=_MODE_LABELS[mode]))

    order = orders_service.get_or_create_device_order(conn, device_id, user_id)

    try:
        item_id, _match_id = add_match_line(conn, device, order["id"], mode, price, user_id)
        orders_service.recompute_totals(conn, order["id"], commit=False)
        conn.commit()
    except Exception:
        conn.rollback()
        raise

    audit_repo.log(
        conn,
        "ps_match_added",
        user_id=user_id,
        details="device={0} order={1} mode={2} price={3}".format(device_id, order["id"], mode, price),
    )
    bus.notify()
    return orders_repo.get_order_item(conn, item_id)


def remove_match(
    conn: sqlite3.Connection,
    order_id: int,
    item_id: int,
    requesting_user: sqlite3.Row,
    approving_pin: Optional[str] = None,
    qty_to_remove: int = 1,
) -> sqlite3.Row:
    """Removes `qty_to_remove` units from a ماتش line before payment (owner
    approval required for a cashier, same mechanism as remove_ps_item).
    Removing the line's last unit voids its ps_matches row (kept forever,
    never deleted) and deletes the order_items row, exactly like a ps_time
    line's removal; removing fewer than the full qty just shrinks it,
    following the cart's existing qty pattern.
    """
    order = orders_repo.get_order(conn, order_id)
    if order["status"] != "open":
        raise InvalidTransitionError("order {0} is not open (status={1})".format(order_id, order["status"]))
    item = orders_repo.get_order_item(conn, item_id)
    if item is None or item["kind"] != "ps_match":
        raise InvalidTransitionError("item {0} is not a ps_match line".format(item_id))
    if qty_to_remove < 1 or qty_to_remove > item["qty"]:
        raise InvalidTransitionError("qty_to_remove must be between 1 and the line's qty")

    approver_id = owner_approval.resolve_approver(conn, requesting_user, approving_pin)
    match = ps_matches_repo.get_match_for_order_item(conn, item_id)

    try:
        remaining_qty = item["qty"] - qty_to_remove
        if remaining_qty <= 0:
            if match is not None:
                ps_matches_repo.mark_voided(conn, match["id"], requesting_user["id"], commit=False)
            orders_repo.delete_order_item(conn, item_id, commit=False)
        else:
            unit_price = item["unit_price_snapshot_piasters"]
            orders_repo.update_item_qty(conn, item_id, remaining_qty, unit_price * remaining_qty, commit=False)
        if match is not None:
            # Keep the matches engine's per-match rows in step with the line.
            from derby.core.db import ps_match_rounds_repo  # local: avoids a wider import at module load

            for round_row in ps_match_rounds_repo.device_rounds_for_match_line(conn, match["id"])[:qty_to_remove]:
                ps_match_rounds_repo.set_round_status(conn, round_row["id"], ps_match_rounds_repo.STATUS_VOID)
        orders_service.recompute_totals(conn, order_id, commit=False)
        audit_repo.log(
            conn,
            "ps_match_removed",
            user_id=requesting_user["id"],
            details="order={0} item={1} qty_removed={2} approved_by={3}".format(
                order_id, item_id, qty_to_remove, approver_id
            ),
        )
    except Exception:
        conn.rollback()
        raise
    bus.notify()
    return orders_repo.get_order(conn, order_id)


# --- live state (for the PlayStation screen cards) --------------------------


def current_state(conn: sqlite3.Connection, device_id: int, now=None) -> dict:
    now = now if now is not None else utc_now()
    device = ps_devices_repo.get_device(conn, device_id)
    running = ps_sessions_repo.get_running_session(conn, device_id)
    order = orders_repo.get_open_order_for_device(conn, device_id)

    state = {
        "device": device,
        "order": order,
        "running_session": running,
        "elapsed_seconds": 0,
        "provisional_minutes": 0,
        "provisional_price_piasters": 0,
        "is_long_session": False,
        "is_previous_day": False,
        "prepaid_timer": None,
    }
    if running is not None:
        started_at = parse_utc_iso(running["started_at_utc"])
        elapsed_seconds = max(0, int((now - started_at).total_seconds()))
        state["elapsed_seconds"] = elapsed_seconds
        actual_minutes = pricing.actual_minutes_from_seconds(elapsed_seconds)
        # Preview assumes "stop now would be final" -- the real stop may pick
        # a different is_final (e.g. the cashier switches mode instead).
        billed_minutes, price = _billed_minutes_and_price(conn, running, actual_minutes, True)
        state["provisional_minutes"] = billed_minutes
        state["provisional_price_piasters"] = price
        state["is_long_session"] = elapsed_seconds >= _long_session_seconds(conn)
    if order is not None:
        state["is_previous_day"] = orders_service.is_from_previous_business_day(conn, order)

    prepaid_timer = ps_prepaid_timers_repo.get_running_timer(conn, device_id)
    if prepaid_timer is not None:
        state["prepaid_timer"] = prepaid_timer_state(conn, prepaid_timer, now)
    return state


# --- prepaid time ("دفع مقدم") + alarm --------------------------------------


def get_running_prepaid_timer(conn: sqlite3.Connection, device_id: int) -> Optional[sqlite3.Row]:
    return ps_prepaid_timers_repo.get_running_timer(conn, device_id)


def prepaid_minutes_preview(conn: sqlite3.Connection, device_id: int, mode: str, amount_piasters: int):
    """Returns (minutes, rate_piasters_per_hour) for the dialog's live
    "= N دقيقة (rate/ساعة)" preview -- raises DeviceRateNotSetError if
    that mode has no rate configured on this device."""
    device = ps_devices_repo.get_device(conn, device_id)
    rate = _rate_for_mode(device, mode)
    if rate <= 0:
        raise DeviceRateNotSetError(ar.PS_ERROR_RATE_NOT_SET.format(mode=_MODE_LABELS[mode]))
    return pricing.minutes_for_amount(amount_piasters, rate), rate


def prepaid_timer_state(conn: sqlite3.Connection, timer: sqlite3.Row, now=None) -> dict:
    """Remaining/overtime are always derived from started_at_utc (fixed)
    + the sum of every linked event's actual_minutes (fixed once
    written) -- never an in-memory counter -- so this is correct right
    after an app restart or a PC reboot, including an already-expired
    timer."""
    now = now if now is not None else utc_now()
    started_at = parse_utc_iso(timer["started_at_utc"])
    planned_minutes = ps_sessions_repo.sum_minutes_for_prepaid_timer(conn, timer["id"])
    amount_total_piasters = ps_sessions_repo.sum_amount_for_prepaid_timer(conn, timer["id"])
    remaining_seconds, overtime_seconds = pricing.remaining_and_overtime_seconds(started_at, planned_minutes, now)
    is_expired = remaining_seconds <= 0

    prewarn_minutes = int(settings_repo.get(conn, "ps_prewarn_minutes", "5") or "5")
    should_prewarn = (
        not is_expired
        and timer["prewarned_at_utc"] is None
        and prewarn_minutes > 0
        and remaining_seconds <= prewarn_minutes * 60
    )
    is_acknowledged = timer["alarm_acknowledged_at_utc"] is not None

    return {
        "timer": timer,
        "device_id": timer["device_id"],
        "device_name": timer["device_name_snapshot"],
        "mode": timer["mode"],
        "started_at": started_at,
        "planned_minutes": planned_minutes,
        "amount_total_piasters": amount_total_piasters,
        "remaining_seconds": remaining_seconds,
        "overtime_seconds": overtime_seconds,
        "is_expired": is_expired,
        "should_prewarn": should_prewarn,
        "is_acknowledged": is_acknowledged,
        "should_alarm": is_expired and not is_acknowledged,
    }


def mark_prepaid_prewarned(conn: sqlite3.Connection, timer_id: int, now=None) -> None:
    now = now if now is not None else utc_now()
    ps_prepaid_timers_repo.mark_prewarned(conn, timer_id, to_utc_iso(now))


def _create_prepaid_event(
    conn: sqlite3.Connection,
    device: sqlite3.Row,
    timer_id: Optional[int],
    mode: str,
    rate: int,
    minutes: int,
    amount_piasters: int,
    payment_method: str,
    requesting_user: sqlite3.Row,
    now,
    event_kind: str,
    line_name: str,
    line_note: str,
):
    """One atomic "money event" for a prepaid timer (the initial start or
    a later extension): a fully-paid, dedicated order (never 'open', see
    orders_repo.create_order_paid) with exactly one ps_time line, its own
    terminal ps_sessions row, a cash-drawer entry if paid in cash, and
    the stock/shift bookkeeping any other paid order gets -- all inside
    ONE transaction, so a crash/exception partway through can never leave
    a half-billed timer (verified by tests/test_ps_prepaid.py's
    simulated-failure case). When `timer_id` is None (the initial start,
    never an extension), the new ps_prepaid_timers row is created in this
    SAME transaction too -- a timer with no money event at all would
    otherwise be stuck "running" forever with nothing to show for it.
    Returns (order_id, timer_id)."""
    business_date = compute_business_date(now, _close_time_setting(conn)).isoformat()
    open_shift = shifts_repo.get_open_shift(conn)
    shift_id = open_shift["id"] if open_shift is not None else None

    try:
        if timer_id is None:
            timer_id = ps_prepaid_timers_repo.create_timer(
                conn, device["id"], mode, device["name"], to_utc_iso(now), requesting_user["id"], commit=False
            )
        invoice_no = orders_repo.next_invoice_no(conn)
        order_id = orders_repo.create_order_paid(
            conn, device["id"], requesting_user["id"], invoice_no, business_date, payment_method,
            amount_piasters, amount_piasters, label=ar.PS_PREPAID_ORDER_LABEL, commit=False,
        )
        item_id = orders_repo.create_order_item(
            conn, order_id, "ps_time", None, line_name, amount_piasters, 1, amount_piasters, line_note, commit=False,
        )
        session_id = ps_sessions_repo.create_prepaid_event(
            conn, device["id"], order_id, mode, to_utc_iso(now), rate, device["name"], minutes, amount_piasters,
            item_id, requesting_user["id"], timer_id, event_kind, commit=False,
        )
        # The item was created first (the session didn't exist yet to
        # reference) -- link it back now that the session has an id.
        orders_repo.link_ps_session(conn, item_id, session_id, commit=False)
        orders_repo.set_shift_id(conn, order_id, shift_id, commit=False)
        stock_service.apply_sale_deductions(conn, order_id, requesting_user["id"])
        if payment_method == PAYMENT_CASH:
            drawer_repo.create_entry(
                conn, drawer_repo.TYPE_SALE_CASH, amount_piasters, ref_type="order", ref_id=order_id,
                user_id=requesting_user["id"], shift_id=shift_id, commit=False,
            )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    # order_item_id is set in the very same INSERT above (unlike a normal
    # ps_time session, whose order_item is only created once it stops) --
    # no separate link_order_item() step is needed.
    return order_id, timer_id


def start_prepaid_session(
    conn: sqlite3.Connection,
    device_id: int,
    mode: str,
    amount_piasters: int,
    payment_method: str,
    requesting_user: sqlite3.Row,
    approving_pin: Optional[str] = None,
    now=None,
) -> sqlite3.Row:
    now = now if now is not None else utc_now()
    if payment_method not in _PAYMENT_METHODS:
        raise InvalidTransitionError("payment_method must be one of {0}".format(_PAYMENT_METHODS))
    device = ps_devices_repo.get_device(conn, device_id)
    rate = _rate_for_mode(device, mode)
    if rate <= 0:
        raise DeviceRateNotSetError(ar.PS_ERROR_RATE_NOT_SET.format(mode=_MODE_LABELS[mode]))
    if ps_sessions_repo.get_running_session(conn, device_id) is not None:
        raise SessionRunningError("device {0} already has a running session".format(device_id))
    if ps_prepaid_timers_repo.get_running_timer(conn, device_id) is not None:
        raise _prepaid_running_error(device_id)
    if amount_piasters <= 0:
        raise InvalidPrepaidAmountError(ar.PS_PREPAID_ERROR_TOO_SMALL)

    minutes = pricing.minutes_for_amount(amount_piasters, rate)
    if minutes < 1:
        raise InvalidPrepaidAmountError(ar.PS_PREPAID_ERROR_TOO_SMALL)
    min_minutes = _min_minutes(conn)
    approver_id = requesting_user["id"]
    if minutes < min_minutes:
        # Same owner-approval mechanism as a discount/cancel: the owner
        # acting on their own device needs no PIN, anyone else does.
        approver_id = owner_approval.resolve_approver(conn, requesting_user, approving_pin)

    mode_label = _MODE_LABELS[mode]
    line_name = ar.PS_PREPAID_LINE_NAME.format(device=device["name"], mode=mode_label)
    line_note = ar.PS_PREPAID_LINE_NOTE.format(
        device=device["name"], mode=mode_label, minutes=minutes, amount=format_egp(amount_piasters)
    )

    order_id, timer_id = _create_prepaid_event(
        conn, device, None, mode, rate, minutes, amount_piasters, payment_method, requesting_user, now,
        PREPAID_EVENT_START, line_name, line_note,
    )
    audit_repo.log(
        conn,
        "ps_prepaid_started",
        user_id=requesting_user["id"],
        details="device={0} order={1} mode={2} amount={3} minutes={4} method={5} approved_by={6}".format(
            device_id, order_id, mode, amount_piasters, minutes, payment_method, approver_id
        ),
    )
    bus.notify()
    return ps_prepaid_timers_repo.get_timer(conn, timer_id)


def extend_prepaid_session(
    conn: sqlite3.Connection,
    device_id: int,
    amount_piasters: int,
    payment_method: str,
    requesting_user: sqlite3.Row,
    now=None,
) -> sqlite3.Row:
    """"تمديد بمبلغ" on an existing (running OR already-expired) prepaid
    timer -- the mode stays whatever the timer already started with (the
    dialog reuses it, never asks again). No per-visit-minimum check here:
    that only ever applies once, to the very first money event of a
    visit."""
    now = now if now is not None else utc_now()
    if payment_method not in _PAYMENT_METHODS:
        raise InvalidTransitionError("payment_method must be one of {0}".format(_PAYMENT_METHODS))
    timer = ps_prepaid_timers_repo.get_running_timer(conn, device_id)
    if timer is None:
        raise InvalidTransitionError("device {0} has no running prepaid timer".format(device_id))
    device = ps_devices_repo.get_device(conn, device_id)
    rate = _rate_for_mode(device, timer["mode"])
    if rate <= 0:
        raise DeviceRateNotSetError(ar.PS_ERROR_RATE_NOT_SET.format(mode=_MODE_LABELS[timer["mode"]]))
    if amount_piasters <= 0:
        raise InvalidPrepaidAmountError(ar.PS_PREPAID_ERROR_TOO_SMALL)

    minutes = pricing.minutes_for_amount(amount_piasters, rate)
    if minutes < 1:
        raise InvalidPrepaidAmountError(ar.PS_PREPAID_ERROR_TOO_SMALL)

    mode_label = _MODE_LABELS[timer["mode"]]
    line_name = ar.PS_PREPAID_EXTEND_LINE_NAME.format(device=device["name"], mode=mode_label)
    line_note = ar.PS_PREPAID_EXTEND_LINE_NOTE.format(
        device=device["name"], mode=mode_label, minutes=minutes, amount=format_egp(amount_piasters)
    )

    order_id, _timer_id = _create_prepaid_event(
        conn, device, timer["id"], timer["mode"], rate, minutes, amount_piasters, payment_method, requesting_user,
        now, PREPAID_EVENT_EXTEND, line_name, line_note,
    )
    # The countdown now has fresh remaining time -- any earlier pre-
    # warning/acknowledgement no longer applies.
    ps_prepaid_timers_repo.clear_alarm_state(conn, timer["id"])
    audit_repo.log(
        conn,
        "ps_prepaid_extended",
        user_id=requesting_user["id"],
        details="device={0} order={1} amount={2} minutes={3} method={4}".format(
            device_id, order_id, amount_piasters, minutes, payment_method
        ),
    )
    bus.notify()
    return ps_prepaid_timers_repo.get_timer(conn, timer["id"])


def stop_prepaid_session(
    conn: sqlite3.Connection, device_id: int, requesting_user: sqlite3.Row, now=None
) -> sqlite3.Row:
    """Early stop: the price already paid stays as paid (no automatic
    refund) and the reported minutes stay the full planned/sold amount
    -- only the live countdown stops."""
    now = now if now is not None else utc_now()
    timer = ps_prepaid_timers_repo.get_running_timer(conn, device_id)
    if timer is None:
        raise InvalidTransitionError("device {0} has no running prepaid timer".format(device_id))
    ps_prepaid_timers_repo.mark_stopped(
        conn, timer["id"], ps_prepaid_timers_repo.ENDED_STOPPED_EARLY, requesting_user["id"], to_utc_iso(now)
    )
    audit_repo.log(
        conn, "ps_prepaid_stopped_early", user_id=requesting_user["id"],
        details="device={0} timer={1}".format(device_id, timer["id"]),
    )
    bus.notify()
    return ps_prepaid_timers_repo.get_timer(conn, timer["id"])


def convert_prepaid_to_hourly(conn: sqlite3.Connection, device_id: int, requesting_user: sqlite3.Row, now=None) -> sqlite3.Row:
    """"كمّل بالساعة": stops the prepaid timer (its sold minutes/price are
    untouched -- nothing to re-bill) and starts a normal, running hourly
    ps_time session in the SAME mode on the device's own open drinks
    order, with minimum_waived=True so the per-visit minimum is never
    re-applied on top of a visit that already satisfied it via the
    prepaid part."""
    now = now if now is not None else utc_now()
    timer = ps_prepaid_timers_repo.get_running_timer(conn, device_id)
    if timer is None:
        raise InvalidTransitionError("device {0} has no running prepaid timer".format(device_id))
    device = ps_devices_repo.get_device(conn, device_id)
    rate = _rate_for_mode(device, timer["mode"])
    if rate <= 0:
        raise DeviceRateNotSetError(ar.PS_ERROR_RATE_NOT_SET.format(mode=_MODE_LABELS[timer["mode"]]))
    if ps_sessions_repo.get_running_session(conn, device_id) is not None:
        raise SessionRunningError("device {0} already has a running session".format(device_id))

    ps_prepaid_timers_repo.mark_stopped(
        conn, timer["id"], ps_prepaid_timers_repo.ENDED_CONVERTED, requesting_user["id"], to_utc_iso(now)
    )

    order = orders_service.get_or_create_device_order(conn, device_id, requesting_user["id"])
    session_id = _start_session_internal(
        conn, device, order["id"], timer["mode"], rate, now, requesting_user["id"], minimum_waived=True
    )
    audit_repo.log(
        conn,
        "ps_prepaid_converted_to_hourly",
        user_id=requesting_user["id"],
        details="device={0} timer={1} order={2} mode={3}".format(device_id, timer["id"], order["id"], timer["mode"]),
    )
    bus.notify()
    return ps_sessions_repo.get_session(conn, session_id)


def acknowledge_prepaid_alarm(conn: sqlite3.Connection, device_id: int, requesting_user: sqlite3.Row, now=None) -> sqlite3.Row:
    """"تم": silences the repeating alarm sound/banner row. The session
    stays marked expired (still shown in red with its overtime) until it
    is stopped, extended, or converted."""
    now = now if now is not None else utc_now()
    timer = ps_prepaid_timers_repo.get_running_timer(conn, device_id)
    if timer is None:
        raise InvalidTransitionError("device {0} has no running prepaid timer".format(device_id))
    ps_prepaid_timers_repo.acknowledge_alarm(conn, timer["id"], to_utc_iso(now))
    audit_repo.log(
        conn, "ps_prepaid_alarm_acknowledged", user_id=requesting_user["id"],
        details="device={0} timer={1}".format(device_id, timer["id"]),
    )
    bus.notify()
    return ps_prepaid_timers_repo.get_timer(conn, timer["id"])


def list_running_prepaid_states(conn: sqlite3.Connection, now=None) -> List[dict]:
    """One prepaid_timer_state() dict per currently-running timer, for the
    app-level 1-second scheduler (see app.py's AppController) -- it
    refreshes this list only on startup / bus.changed, then ticks a
    plain QTimer against the cached list with no further DB query."""
    now = now if now is not None else utc_now()
    return [prepaid_timer_state(conn, timer, now) for timer in ps_prepaid_timers_repo.list_running_timers(conn)]


# --- removing a line / backdating a start (owner approval) ------------------


def adjust_session_start(
    conn: sqlite3.Connection,
    device_id: int,
    new_started_at_utc,
    requesting_user: sqlite3.Row,
    approving_pin: Optional[str] = None,
    now=None,
) -> sqlite3.Row:
    """"ضبط وقت البدء" on a RUNNING session -- the customer arrived earlier
    or the cashier forgot to start it. new_started_at_utc cannot be in the
    future nor more than 12 hours before now."""
    now = now if now is not None else utc_now()
    running = ps_sessions_repo.get_running_session(conn, device_id)
    if running is None:
        raise InvalidTransitionError("device {0} has no running session".format(device_id))
    if new_started_at_utc > now:
        raise InvalidTransitionError(ar.PS_ADJUST_START_ERROR_FUTURE)
    if (now - new_started_at_utc).total_seconds() > 12 * 3600:
        raise InvalidTransitionError(ar.PS_ADJUST_START_ERROR_TOO_OLD)

    approver_id = owner_approval.resolve_approver(conn, requesting_user, approving_pin)
    old_started_at_utc = running["started_at_utc"]
    ps_sessions_repo.update_start_time(conn, running["id"], to_utc_iso(new_started_at_utc))
    audit_repo.log(
        conn,
        "ps_session_start_adjusted",
        user_id=requesting_user["id"],
        details="session={0} old={1} new={2} approved_by={3}".format(
            running["id"], old_started_at_utc, to_utc_iso(new_started_at_utc), approver_id
        ),
    )
    return ps_sessions_repo.get_session(conn, running["id"])


# --- device management (owner only -- enforced by the UI/permissions) -------


def add_device(conn: sqlite3.Connection, name: str, user_id: int) -> sqlite3.Row:
    device_id = ps_devices_repo.create_device(conn, name)
    audit_repo.log(conn, "ps_device_added", user_id=user_id, details="device={0} name={1}".format(device_id, name))
    return ps_devices_repo.get_device(conn, device_id)


def rename_device(conn: sqlite3.Connection, device_id: int, new_name: str, user_id: int) -> None:
    ps_devices_repo.rename_device(conn, device_id, new_name)
    audit_repo.log(conn, "ps_device_renamed", user_id=user_id, details="device={0} name={1}".format(device_id, new_name))


def move_device(conn: sqlite3.Connection, device_id: int, direction: int, user_id: int) -> None:
    ps_devices_repo.move_device(conn, device_id, direction)


def set_rates(
    conn: sqlite3.Connection, device_id: int, single_rate_piasters_per_hour: int, multi_rate_piasters_per_hour: int, user_id: int
) -> None:
    old = ps_devices_repo.get_device(conn, device_id)
    ps_devices_repo.set_rates(conn, device_id, single_rate_piasters_per_hour, multi_rate_piasters_per_hour)
    audit_repo.log(
        conn,
        "ps_device_rate_changed",
        user_id=user_id,
        details="device={0} single {1}->{2} multi {3}->{4}".format(
            device_id,
            old["single_rate_piasters_per_hour"],
            single_rate_piasters_per_hour,
            old["multi_rate_piasters_per_hour"],
            multi_rate_piasters_per_hour,
        ),
    )


def set_match_prices(
    conn: sqlite3.Connection, device_id: int, single_match_price_piasters: int, multi_match_price_piasters: int, user_id: int
) -> None:
    old = ps_devices_repo.get_device(conn, device_id)
    ps_devices_repo.set_match_prices(conn, device_id, single_match_price_piasters, multi_match_price_piasters)
    audit_service.log(
        conn,
        "ps_match_price_changed",
        user_id=user_id,
        entity_type="ps_device",
        entity_id=device_id,
        summary_ar="تغيير سعر الماتش لجهاز #{0}".format(device_id),
        details={
            "device_id": device_id,
            "single_match_price_before": old["single_match_price_piasters"],
            "single_match_price_after": single_match_price_piasters,
            "multi_match_price_before": old["multi_match_price_piasters"],
            "multi_match_price_after": multi_match_price_piasters,
        },
        severity=audit_service.SEVERITY_WARNING,
    )


def set_match_interval(conn: sqlite3.Connection, device_id: int, minutes: int, user_id: int) -> None:
    """Minutes between automatic matches for this device. Applies to the
    next matches session (a running one keeps the interval it started with
    so its count never jumps)."""
    minutes = max(1, min(240, int(minutes)))
    old = ps_devices_repo.get_device(conn, device_id)
    ps_devices_repo.set_match_interval(conn, device_id, minutes)
    audit_service.log(
        conn, "ps_match_interval_changed", user_id=user_id, entity_type="ps_device", entity_id=device_id,
        summary_ar="تغيير فاصل الماتش التلقائي لجهاز #{0} إلى {1} دقيقة".format(device_id, minutes),
        details={"device_id": device_id, "before": old["match_interval_minutes"], "after": minutes},
    )


def set_device_active(conn: sqlite3.Connection, device_id: int, is_active: bool, user_id: int) -> None:
    if not is_active:
        if orders_repo.get_open_order_for_device(conn, device_id) is not None:
            raise SessionRunningError("device {0} has an open order".format(device_id))
        if ps_sessions_repo.get_running_session(conn, device_id) is not None:
            raise SessionRunningError("device {0} has a running session".format(device_id))
        if ps_prepaid_timers_repo.get_running_timer(conn, device_id) is not None:
            raise _prepaid_running_error(device_id)
    ps_devices_repo.set_active(conn, device_id, is_active)


# --- startup consistency repair ---------------------------------------------


def run_startup_consistency_check(conn: sqlite3.Connection) -> int:
    """Any stopped session that never got an order line (e.g. a crash right
    after stop, before the commit) gets one created now. Returns the number
    of sessions repaired, each with its own audit_log entry."""
    orphans = ps_sessions_repo.list_stopped_sessions_without_order_item(conn)
    repaired = 0
    for session in orphans:
        actual_minutes = session["actual_minutes"] or 0
        billed_minutes = session["billed_minutes"] or actual_minutes
        price = session["price_piasters"]
        if price is None:
            price = pricing.ps_price(session["rate_snapshot_piasters_per_hour"], billed_minutes, _rounding_step_piasters(conn))
        started_at = parse_utc_iso(session["started_at_utc"])
        stopped_at = parse_utc_iso(session["stopped_at_utc"])
        name_snapshot, note = _session_line_text(conn, session, started_at, stopped_at, billed_minutes)
        try:
            item_id = orders_repo.create_order_item(
                conn, session["order_id"], "ps_time", None, name_snapshot, price, 1, price, note,
                ps_session_id=session["id"], commit=False,
            )
            ps_sessions_repo.link_order_item(conn, session["id"], item_id, commit=False)
            orders_service.recompute_totals(conn, session["order_id"], commit=False)
            audit_repo.log(
                conn, "ps_consistency_repair", details="session={0} order_item={1}".format(session["id"], item_id)
            )
        except Exception:
            conn.rollback()
            raise
        repaired += 1
    return repaired
