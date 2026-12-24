"""Pure PlayStation pricing math -- no DB, no Qt, so every rule has a
plain unit test. Everything is integer math on piasters/minutes/seconds.
"""
from __future__ import annotations

from datetime import timedelta

from derby.core.utils.money import ps_session_price_piasters


def actual_minutes_from_seconds(elapsed_seconds: int) -> int:
    """ceil(elapsed_seconds / 60), at least 1. A negative elapsed (clock
    moved backwards) is treated as 0 by the caller before this is reached."""
    elapsed_seconds = max(0, elapsed_seconds)
    minutes = (elapsed_seconds + 59) // 60
    return max(1, minutes)


def billed_minutes_for_session(prior_billed_total: int, this_actual_minutes: int, min_minutes: int, is_final: bool) -> int:
    """The per-visit minimum (settings.ps_min_minutes) is applied once per
    order, only at a FINAL stop, by topping up the billed minutes of that
    one final session so the visit's cumulative billed total reaches the
    minimum. A mode switch never applies it (billed = actual). Once a
    previous final stop already reached the minimum, prior_billed_total
    alone satisfies the first branch below, so it is never reapplied."""
    if not is_final:
        return this_actual_minutes
    if prior_billed_total + this_actual_minutes >= min_minutes:
        return this_actual_minutes
    return min_minutes - prior_billed_total


def ps_price(hourly_rate_piasters: int, billed_minutes: int, step_piasters: int) -> int:
    """price = hourly_rate x billed_minutes / 60, rounded to the nearest step."""
    return ps_session_price_piasters(hourly_rate_piasters, billed_minutes, step_piasters)


def minutes_for_amount(amount_piasters: int, hourly_rate_piasters: int) -> int:
    """PlayStation prepaid time: floor(amount_piasters x 60 / hourly_rate)
    whole minutes -- pure integer math, so the customer is never given
    more time than they paid for. The price billed stays exactly the
    amount entered; this never rounds to rounding_step_egp (that only
    applies to a normal hourly session's bill). 0 if the rate is unset
    (the caller rejects that mode before this is reached)."""
    if hourly_rate_piasters <= 0:
        return 0
    return (amount_piasters * 60) // hourly_rate_piasters


def remaining_and_overtime_seconds(started_at, planned_minutes: int, now):
    """Pure, DB-free countdown math shared by ps_service.prepaid_timer_state
    (one-off, exact) and the app-level 1-second scheduler (app.py's
    AppController, which re-derives this every tick from a cached
    started_at/planned_minutes with NO new database query). Always
    derived from the fixed `started_at` + total planned minutes, never
    an in-memory running counter, so it is correct right after a restart
    too -- including an already-expired timer."""
    end_at = started_at + timedelta(minutes=planned_minutes)
    remaining = int((end_at - now).total_seconds())
    return max(0, remaining), max(0, -remaining)


def prepaid_used_price(
    hourly_rate_piasters: int, used_minutes: int, min_minutes: int, step_piasters: int, paid_piasters: int
) -> int:
    """Price of the prepaid time already consumed, using the normal hourly
    rules (per-visit minimum, rounding step) and never more than what was
    paid. The cancel/refund dialog suggests `paid - this` as the partial
    refund; the cashier may still edit it."""
    billed = billed_minutes_for_session(0, max(1, used_minutes), min_minutes, True)
    return min(paid_piasters, ps_price(hourly_rate_piasters, billed, step_piasters))
