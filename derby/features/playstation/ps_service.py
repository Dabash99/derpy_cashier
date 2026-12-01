"""PlayStation device/session orchestration -- no UI code here, same split
as derby/features/pos/orders_service.py. Timers are always computed from a
UTC started_at read back from the DB (never a running in-memory counter),
so elapsed time survives an app restart or a PC reboot.
"""
from __future__ import annotations

import sqlite3
from typing import Optional

from derby.core import audit_service
from derby.core.db import (
    audit_repo,
    orders_repo,
    ps_devices_repo,
    ps_matches_repo,
    ps_sessions_repo,
    settings_repo,
)
from derby.core.events import bus
from derby.core.i18n import ar
from derby.core.utils.time_utils import parse_utc_iso, to_cairo, to_utc_iso, utc_now
from derby.features.playstation import pricing
from derby.features.pos import orders_service, owner_approval
from derby.features.pos.exceptions import DeviceRateNotSetError, InvalidTransitionError, SessionRunningError

MODE_SINGLE = "single"
MODE_MULTI = "multi"
_MODE_LABELS = {MODE_SINGLE: ar.PS_MODE_SINGLE_LABEL, MODE_MULTI: ar.PS_MODE_MULTI_LABEL}


def _rate_for_mode(device: sqlite3.Row, mode: str) -> int:
    return device["single_rate_piasters_per_hour"] if mode == MODE_SINGLE else device["multi_rate_piasters_per_hour"]


def _min_minutes(conn: sqlite3.Connection) -> int:
    return int(settings_repo.get(conn, "ps_min_minutes", "30") or "30")


def _rounding_step_piasters(conn: sqlite3.Connection) -> int:
    return int(settings_repo.get(conn, "rounding_step_egp", "5") or "5") * 100


def _long_session_seconds(conn: sqlite3.Connection) -> float:
    return float(settings_repo.get(conn, "ps_long_session_hours", "6") or "6") * 3600


# --- starting / switching / stopping ----------------------------------------


def start_session(conn: sqlite3.Connection, device_id: int, mode: str, user_id: int, now=None) -> sqlite3.Row:
    now = now if now is not None else utc_now()
    device = ps_devices_repo.get_device(conn, device_id)
    rate = _rate_for_mode(device, mode)
    if rate <= 0:
        raise DeviceRateNotSetError(ar.PS_ERROR_RATE_NOT_SET.format(mode=_MODE_LABELS[mode]))
    if ps_sessions_repo.get_running_session(conn, device_id) is not None:
        raise SessionRunningError("device {0} already has a running session".format(device_id))

    order = orders_service.get_or_create_device_order(conn, device_id, user_id)
    session_id = ps_sessions_repo.create_session(
        conn, device_id, order["id"], mode, to_utc_iso(now), rate, device["name"], user_id
    )
    audit_repo.log(
        conn,
        "ps_session_started",
        user_id=user_id,
        details="device={0} order={1} mode={2}".format(device_id, order["id"], mode),
    )
    bus.notify()
    return ps_sessions_repo.get_session(conn, session_id)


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
    prior_billed_total = ps_sessions_repo.sum_billed_minutes_for_order(conn, session["order_id"])
    billed_minutes = pricing.billed_minutes_for_session(prior_billed_total, actual_minutes, _min_minutes(conn), is_final)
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
        existing = ps_matches_repo.find_active_line(conn, order["id"], device_id, mode, price)
        if existing is not None and existing["order_item_id"] is not None:
            item = orders_repo.get_order_item(conn, existing["order_item_id"])
            new_qty = item["qty"] + 1
            orders_repo.update_item_qty(conn, item["id"], new_qty, price * new_qty, commit=False)
            item_id = item["id"]
        else:
            match_id = ps_matches_repo.create_match(
                conn, device_id, order["id"], mode, price, device["name"], user_id, commit=False
            )
            item_id = orders_repo.create_order_item(
                conn, order["id"], "ps_match", None, _match_line_name(device["name"], mode), price, 1, price,
                ps_match_id=match_id, commit=False,
            )
            ps_matches_repo.link_order_item(conn, match_id, item_id, commit=False)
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
    return state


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


def set_device_active(conn: sqlite3.Connection, device_id: int, is_active: bool, user_id: int) -> None:
    if not is_active:
        if orders_repo.get_open_order_for_device(conn, device_id) is not None:
            raise SessionRunningError("device {0} has an open order".format(device_id))
        if ps_sessions_repo.get_running_session(conn, device_id) is not None:
            raise SessionRunningError("device {0} has a running session".format(device_id))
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
