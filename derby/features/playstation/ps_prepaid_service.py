"""Prepaid-time extras: transfer a running prepaid timer to another free
device, and cancel a prepaid invoice with a full/partial refund.

Kept apart from ps_service.py (already large). Money rules:
- a refund never deletes anything: a fully refunded event order becomes
  'void' (so sales/payment-method/PS-hour reports drop it by their normal
  paid-only filter), a partially refunded one stays 'paid' but is reduced
  to what the customer actually paid for;
- cash refunds also write a negative drawer entry, InstaPay ones do not
  touch the drawer (same rule as every other InstaPay movement);
- the refund is taken from the newest event first (extensions before the
  original start), because time is consumed oldest-first.
"""
from __future__ import annotations

import sqlite3
from typing import Dict, List, Optional

from derby.core import audit_service
from derby.core.db import (
    drawer_repo,
    orders_repo,
    ps_devices_repo,
    ps_prepaid_timers_repo,
    shifts_repo,
)
from derby.core.events import bus
from derby.core.i18n import ar
from derby.core.utils.money import format_egp
from derby.core.utils.time_utils import parse_utc_iso, to_utc_iso, utc_now
from derby.features.inventory import stock_service
from derby.features.playstation import pricing, ps_service
from derby.features.pos import owner_approval
from derby.features.pos.exceptions import InvalidTransitionError

PAYMENT_CASH = "cash"


class RefundAmountError(Exception):
    """The refund is zero, negative, or more than what was paid."""


class TransferTargetBusyError(Exception):
    """The destination device is not free."""


# --- transfer ---------------------------------------------------------------


def transfer_prepaid_timer(
    conn: sqlite3.Connection, from_device_id: int, to_device_id: int, requesting_user: sqlite3.Row
) -> sqlite3.Row:
    """Moves the running prepaid timer to another FREE device. Nothing is
    re-priced: the paid amount and the planned minutes live on the timer's
    own event rows, which are not touched, and remaining time is always
    derived from started_at + planned minutes -- so the countdown and the
    alarm simply continue on the new device."""
    timer = ps_prepaid_timers_repo.get_running_timer(conn, from_device_id)
    if timer is None:
        raise InvalidTransitionError("device {0} has no running prepaid timer".format(from_device_id))
    if to_device_id == from_device_id:
        raise InvalidTransitionError("target device is the same device")
    target = ps_devices_repo.get_device(conn, to_device_id)
    if target is None or not target["is_active"]:
        raise InvalidTransitionError("target device is not available")
    busy_reason = ps_service.device_busy_reason(conn, to_device_id)
    if busy_reason is not None:
        raise TransferTargetBusyError(busy_reason)

    source = ps_devices_repo.get_device(conn, from_device_id)
    try:
        conn.execute(
            "UPDATE ps_prepaid_timers SET device_id = ?, device_name_snapshot = ? WHERE id = ?",
            (to_device_id, target["name"], timer["id"]),
        )
        conn.execute(
            "INSERT INTO ps_prepaid_transfers (timer_id, from_device_id, to_device_id, user_id, created_at_utc) "
            "VALUES (?, ?, ?, ?, ?)",
            (timer["id"], from_device_id, to_device_id, requesting_user["id"], to_utc_iso(utc_now())),
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    bus.notify()
    audit_service.log(
        conn, "ps_prepaid_transferred", user=requesting_user, entity_type="ps_prepaid_timer", entity_id=timer["id"],
        summary_ar="نقل دفع مقدم من {0} إلى {1}".format(source["name"], target["name"]),
        details={"timer_id": timer["id"], "from_device_id": from_device_id, "to_device_id": to_device_id},
        severity=audit_service.SEVERITY_WARNING,
    )
    return ps_prepaid_timers_repo.get_timer(conn, timer["id"])


# --- cancel + refund ----------------------------------------------------------


def _timer_events(conn: sqlite3.Connection, timer_id: int) -> List[sqlite3.Row]:
    """Every billing event of the timer (oldest first) with its order's
    status/payment method -- only still-paid ones can be refunded."""
    return conn.execute(
        """
        SELECT s.id AS session_id, s.order_id, s.price_piasters, s.actual_minutes, s.rate_snapshot_piasters_per_hour,
               s.order_item_id, o.payment_method, o.shift_id
        FROM ps_sessions s JOIN orders o ON o.id = s.order_id
        WHERE s.prepaid_timer_id = ? AND o.status = 'paid'
        ORDER BY s.id
        """,
        (timer_id,),
    ).fetchall()


def refund_suggestion(conn: sqlite3.Connection, device_id: int, now=None) -> Dict[str, int]:
    """Numbers for the dialog: what was paid, how much time was used so
    far, what that time costs under the normal pricing rules, and the two
    standard refund choices (full, or paid minus used)."""
    now = now if now is not None else utc_now()
    timer = ps_prepaid_timers_repo.get_running_timer(conn, device_id)
    if timer is None:
        raise InvalidTransitionError("device {0} has no running prepaid timer".format(device_id))
    events = _timer_events(conn, timer["id"])
    paid = sum(event["price_piasters"] for event in events)
    planned = sum(event["actual_minutes"] for event in events)
    elapsed = max(0, int((now - parse_utc_iso(timer["started_at_utc"])).total_seconds()))
    used_minutes = min(planned, pricing.actual_minutes_from_seconds(elapsed)) if elapsed > 0 else 0
    rate = events[-1]["rate_snapshot_piasters_per_hour"] if events else 0
    used_price = pricing.prepaid_used_price(
        rate, used_minutes, ps_service.min_minutes(conn), ps_service.rounding_step_piasters(conn), paid
    ) if used_minutes > 0 else 0
    return {
        "paid_piasters": paid,
        "used_minutes": used_minutes,
        "used_price_piasters": used_price,
        "full_refund_piasters": paid,
        "partial_refund_piasters": max(0, paid - used_price),
    }


def cancel_prepaid_invoice(
    conn: sqlite3.Connection,
    device_id: int,
    refund_piasters: int,
    reason: Optional[str],
    requesting_user: sqlite3.Row,
    approving_pin: Optional[str] = None,
    now=None,
) -> int:
    """Cancels the running prepaid timer and refunds `refund_piasters`
    (== amount paid for a full refund; less for a partial one). Needs
    owner approval, same as every other sensitive action. Returns the
    ps_prepaid_refunds id."""
    now = now if now is not None else utc_now()
    timer = ps_prepaid_timers_repo.get_running_timer(conn, device_id)
    if timer is None:
        raise InvalidTransitionError("device {0} has no running prepaid timer".format(device_id))
    suggestion = refund_suggestion(conn, device_id, now)
    paid = suggestion["paid_piasters"]
    if refund_piasters <= 0 or refund_piasters > paid:
        raise RefundAmountError(ar.PS_PREPAID_REFUND_ERROR_AMOUNT)
    approver_id = owner_approval.resolve_approver(conn, requesting_user, approving_pin)
    reason = (reason or "").strip() or None
    is_full = refund_piasters == paid
    user_id = requesting_user["id"]
    open_shift = shifts_repo.get_open_shift(conn)
    shift_id = open_shift["id"] if open_shift is not None else None

    events = _timer_events(conn, timer["id"])
    remaining_refund = refund_piasters
    plan = []  # (event, refund_for_event) newest first
    for event in reversed(events):
        if remaining_refund <= 0:
            break
        take = min(remaining_refund, event["price_piasters"])
        plan.append((event, take))
        remaining_refund -= take

    note = ar.PS_PREPAID_REFUND_DRAWER_NOTE + (": " + reason if reason else "")
    try:
        cursor = conn.execute(
            "INSERT INTO ps_prepaid_refunds (timer_id, device_id, device_name_snapshot, paid_total_piasters, "
            "refund_total_piasters, used_minutes, is_full, reason, user_id, approved_by, created_at_utc) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (timer["id"], device_id, timer["device_name_snapshot"], paid, refund_piasters,
             suggestion["used_minutes"], 1 if is_full else 0, reason, user_id, approver_id, to_utc_iso(now)),
        )
        refund_id = cursor.lastrowid
        for event, take in plan:
            original = event["price_piasters"]
            retained = original - take
            conn.execute(
                "INSERT INTO ps_prepaid_refund_lines (refund_id, order_id, payment_method, original_piasters, refund_piasters) "
                "VALUES (?, ?, ?, ?, ?)",
                (refund_id, event["order_id"], event["payment_method"], original, take),
            )
            if retained == 0:
                stock_service.reverse_sale_deductions(conn, event["order_id"], user_id)
                orders_repo.mark_order_void(
                    conn, event["order_id"], user_id, ar.PS_PREPAID_REFUND_VOID_REASON + (": " + reason if reason else ""),
                    commit=False,
                )
            else:
                new_minutes = max(1, (event["actual_minutes"] * retained) // original)
                conn.execute(
                    "UPDATE orders SET subtotal_piasters = ?, total_piasters = ? WHERE id = ?",
                    (retained, retained, event["order_id"]),
                )
                conn.execute(
                    "UPDATE order_items SET unit_price_snapshot_piasters = ?, line_total_piasters = ? WHERE id = ?",
                    (retained, retained, event["order_item_id"]),
                )
                conn.execute(
                    "UPDATE ps_sessions SET price_piasters = ?, actual_minutes = ?, billed_minutes = ? WHERE id = ?",
                    (retained, new_minutes, new_minutes, event["session_id"]),
                )
            if event["payment_method"] == PAYMENT_CASH:
                drawer_repo.create_entry(
                    conn, drawer_repo.TYPE_REFUND, -take, ref_type="order", ref_id=event["order_id"],
                    user_id=user_id, note=note, shift_id=shift_id, commit=False,
                )
        ps_prepaid_timers_repo.mark_stopped(
            conn, timer["id"], ps_prepaid_timers_repo.ENDED_VOIDED, user_id, to_utc_iso(now), commit=False
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    bus.notify()
    audit_service.log(
        conn, "ps_prepaid_cancelled_refunded", user=requesting_user, entity_type="ps_prepaid_timer", entity_id=timer["id"],
        summary_ar="إلغاء دفع مقدم {0} واسترجاع {1}{2}".format(
            timer["device_name_snapshot"], format_egp(refund_piasters), "" if is_full else " (جزئي)"
        ),
        details={
            "timer_id": timer["id"], "refund_id": refund_id, "paid_piasters": paid,
            "refund_piasters": refund_piasters, "is_full": is_full, "reason": reason, "approved_by": approver_id,
            "lines": [
                {"order_id": event["order_id"], "payment_method": event["payment_method"], "refund_piasters": take}
                for event, take in plan
            ],
        },
        severity=audit_service.SEVERITY_CRITICAL,
    )
    return refund_id
