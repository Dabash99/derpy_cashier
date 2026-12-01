"""PlayStation prepaid time ("دفع مقدم" + منبه) -- Part D.

Covers: minutes-for-amount math (including the per-visit minimum and the
"at least 1 minute" floor), atomic creation of the session/invoice/
drawer entry, restart-derived remaining/overtime from persisted data
(never an in-memory counter), pre-warning/expiry with an injected clock,
extend, convert-to-hourly (no new minimum), early stop, void (reverses
drawer/revenue and stops the timer), the relaxed pay-guard, and
reports/closing counting hours as minutes SOLD.
"""
from __future__ import annotations

from datetime import timedelta

import pytest

from derby.core.db import (
    drawer_repo,
    orders_repo,
    ps_devices_repo,
    ps_prepaid_timers_repo,
    ps_sessions_repo,
    tables_repo,
    users_repo,
)
from derby.core.utils.time_utils import utc_now
from derby.features.playstation import pricing, ps_service
from derby.features.pos import orders_service
from derby.features.pos.exceptions import (
    DeviceBusyError,
    DeviceRateNotSetError,
    InvalidPrepaidAmountError,
    InvalidTransitionError,
    SessionRunningError,
    WrongApprovalPinError,
)
from derby.features.reports import report_service


@pytest.fixture()
def owner(db_conn):
    user_id = users_repo.create_user(db_conn, "Owner", users_repo.ROLE_OWNER, "1111")
    return users_repo.get_user(db_conn, user_id)


@pytest.fixture()
def cashier(db_conn):
    user_id = users_repo.create_user(db_conn, "Cashier", users_repo.ROLE_CASHIER, "2222")
    return users_repo.get_user(db_conn, user_id)


@pytest.fixture()
def device(db_conn):
    return ps_devices_repo.list_devices(db_conn)[0]


def _set_rates(db_conn, device_id, single_egp, multi_egp):
    ps_devices_repo.set_rates(db_conn, device_id, single_egp * 100, multi_egp * 100)


# --- pure pricing math -------------------------------------------------------


def test_minutes_for_amount_floors_never_overpays():
    # 55 EGP/h -> 1 piaster buys 60/5500 minutes; 10 EGP (1000 piasters)
    # buys floor(1000*60/5500) = 10 minutes (not 10.9).
    assert pricing.minutes_for_amount(1000, 5500) == 10


def test_minutes_for_amount_exact_and_edge():
    assert pricing.minutes_for_amount(2500, 4000) == 37  # 25 EGP at 40 EGP/h -> 37.5 -> floors to 37
    assert pricing.minutes_for_amount(0, 4000) == 0
    assert pricing.minutes_for_amount(1, 4000) == 0  # far below 1 minute's worth


def test_minutes_for_amount_rate_zero_is_zero():
    assert pricing.minutes_for_amount(10000, 0) == 0


def test_remaining_and_overtime_pure_function():
    t0 = utc_now()
    remaining, overtime = pricing.remaining_and_overtime_seconds(t0, 10, t0 + timedelta(minutes=4))
    assert remaining == 360
    assert overtime == 0
    remaining, overtime = pricing.remaining_and_overtime_seconds(t0, 10, t0 + timedelta(minutes=12))
    assert remaining == 0
    assert overtime == 120


# --- starting -----------------------------------------------------------


def test_start_prepaid_rate_zero_raises(db_conn, device, owner):
    with pytest.raises(DeviceRateNotSetError):
        ps_service.start_prepaid_session(db_conn, device["id"], "single", 1000, "cash", owner)


def test_start_prepaid_amount_too_small_raises(db_conn, device, owner):
    _set_rates(db_conn, device["id"], 1000, 1000)  # 10 EGP/h -> 1 EGP buys 6 minutes, fine; try something tinier
    with pytest.raises(InvalidPrepaidAmountError):
        ps_service.start_prepaid_session(db_conn, device["id"], "single", 1, "cash", owner)  # 1 piaster


def test_start_prepaid_below_minimum_cashier_without_pin_rejected(db_conn, device, owner, cashier):
    _set_rates(db_conn, device["id"], 40, 60)  # ps_min_minutes default is 30
    with pytest.raises(WrongApprovalPinError):
        ps_service.start_prepaid_session(db_conn, device["id"], "single", 500, "cash", cashier)  # 5 EGP -> 7 minutes


def test_start_prepaid_below_minimum_cashier_with_owner_pin_succeeds(db_conn, device, owner, cashier):
    _set_rates(db_conn, device["id"], 40, 60)
    timer = ps_service.start_prepaid_session(
        db_conn, device["id"], "single", 500, "cash", cashier, approving_pin="1111"
    )
    assert timer["status"] == "running"


def test_start_prepaid_below_minimum_owner_needs_no_pin(db_conn, device, owner):
    _set_rates(db_conn, device["id"], 40, 60)
    timer = ps_service.start_prepaid_session(db_conn, device["id"], "single", 500, "cash", owner)
    assert timer["status"] == "running"


def test_start_prepaid_at_or_above_minimum_needs_no_approval(db_conn, device, owner, cashier):
    _set_rates(db_conn, device["id"], 40, 60)  # 40 EGP/h, 30 min minimum = 20 EGP
    timer = ps_service.start_prepaid_session(db_conn, device["id"], "single", 2500, "cash", cashier, approving_pin="")
    assert timer["status"] == "running"


# --- atomic creation ---------------------------------------------------------


def test_start_prepaid_creates_paid_order_item_session_timer_and_drawer_entry(db_conn, device, owner):
    _set_rates(db_conn, device["id"], 60, 90)  # 60 EGP/h
    timer = ps_service.start_prepaid_session(db_conn, device["id"], "single", 3000, "cash", owner)  # 30 EGP -> 30 min

    orders = orders_repo.list_orders(db_conn, status="paid")
    assert len(orders) == 1
    order = orders[0]
    assert order["device_id"] == device["id"]
    assert order["total_piasters"] == 3000
    assert order["payment_method"] == "cash"

    items = orders_repo.list_order_items(db_conn, order["id"])
    assert len(items) == 1
    item = items[0]
    assert item["kind"] == "ps_time"
    assert item["line_total_piasters"] == 3000

    session = ps_sessions_repo.get_session(db_conn, item["ps_session_id"])
    assert session["is_prepaid"] == 1
    assert session["actual_minutes"] == 30
    assert session["billed_minutes"] == 30
    assert session["prepaid_timer_id"] == timer["id"]
    assert session["prepaid_event_kind"] == "start"

    entries = drawer_repo.list_entries(db_conn)
    cash_entries = [e for e in entries if e["entry_type"] == drawer_repo.TYPE_SALE_CASH]
    assert len(cash_entries) == 1
    assert cash_entries[0]["amount_delta_piasters"] == 3000
    assert cash_entries[0]["ref_id"] == order["id"]

    # The device's own drinks order is untouched -- no open order exists.
    assert orders_repo.get_open_order_for_device(db_conn, device["id"]) is None


def test_start_prepaid_instapay_creates_no_drawer_entry(db_conn, device, owner):
    _set_rates(db_conn, device["id"], 60, 90)
    ps_service.start_prepaid_session(db_conn, device["id"], "single", 3000, "instapay", owner)
    assert drawer_repo.list_entries(db_conn) == []


def test_start_prepaid_rejects_bad_payment_method(db_conn, device, owner):
    _set_rates(db_conn, device["id"], 60, 90)
    with pytest.raises(InvalidTransitionError):
        ps_service.start_prepaid_session(db_conn, device["id"], "single", 3000, "credit", owner)


# --- device-busy cross-checks (the order-exclusivity tension) --------------


def test_drinks_order_can_coexist_with_prepaid_invoice_on_same_device(db_conn, device, owner):
    """The central Part D tension: a prepaid invoice must never collide
    with idx_orders_one_open_per_device. Opening a normal drinks order
    on the SAME device, then starting a prepaid timer on it, must not
    raise -- and the prepaid invoice must stay separate from that open
    order."""
    _set_rates(db_conn, device["id"], 60, 90)
    drinks_order = orders_service.get_or_create_device_order(db_conn, device["id"], owner["id"])

    ps_service.start_prepaid_session(db_conn, device["id"], "single", 3000, "cash", owner)

    still_open = orders_repo.get_open_order_for_device(db_conn, device["id"])
    assert still_open is not None
    assert still_open["id"] == drinks_order["id"]
    paid_orders = orders_repo.list_orders(db_conn, status="paid")
    assert len(paid_orders) == 1
    assert paid_orders[0]["id"] != drinks_order["id"]


def test_start_prepaid_blocked_while_another_prepaid_timer_runs(db_conn, device, owner):
    _set_rates(db_conn, device["id"], 60, 90)
    ps_service.start_prepaid_session(db_conn, device["id"], "single", 3000, "cash", owner)
    with pytest.raises(SessionRunningError):
        ps_service.start_prepaid_session(db_conn, device["id"], "single", 3000, "cash", owner)


def test_start_prepaid_blocked_while_hourly_session_runs(db_conn, device, owner):
    _set_rates(db_conn, device["id"], 60, 90)
    ps_service.start_session(db_conn, device["id"], "single", owner["id"])
    with pytest.raises(SessionRunningError):
        ps_service.start_prepaid_session(db_conn, device["id"], "single", 3000, "cash", owner)


def test_start_hourly_blocked_while_prepaid_timer_runs(db_conn, device, owner):
    _set_rates(db_conn, device["id"], 60, 90)
    ps_service.start_prepaid_session(db_conn, device["id"], "single", 3000, "cash", owner)
    with pytest.raises(SessionRunningError):
        ps_service.start_session(db_conn, device["id"], "single", owner["id"])


def test_move_into_device_with_running_prepaid_timer_is_rejected(db_conn, owner):
    device_a, device_b = ps_devices_repo.list_devices(db_conn)[:2]
    _set_rates(db_conn, device_a["id"], 60, 90)
    ps_service.start_prepaid_session(db_conn, device_a["id"], "single", 3000, "cash", owner)
    # device_a has NO open order (its invoice is separate/paid), so a
    # naive open-order-only check would miss that it is still busy.
    assert orders_repo.get_open_order_for_device(db_conn, device_a["id"]) is None

    table = tables_repo.list_tables(db_conn)[0]
    order = orders_service.get_or_create_table_order(db_conn, table["id"], owner["id"])
    with pytest.raises(DeviceBusyError):
        orders_service.move_order(db_conn, order["id"], None, owner, target_device_id=device_a["id"])


def test_set_device_inactive_blocked_while_prepaid_timer_runs(db_conn, device, owner):
    _set_rates(db_conn, device["id"], 60, 90)
    ps_service.start_prepaid_session(db_conn, device["id"], "single", 3000, "cash", owner)
    with pytest.raises(SessionRunningError):
        ps_service.set_device_active(db_conn, device["id"], False, owner["id"])


# --- pay guard: other orders on the device must NOT be blocked --------------


def test_pay_other_order_not_blocked_by_running_prepaid_timer(db_conn, device, owner):
    _set_rates(db_conn, device["id"], 60, 90)
    ps_service.start_prepaid_session(db_conn, device["id"], "single", 3000, "cash", owner)

    drinks_order = orders_service.get_or_create_device_order(db_conn, device["id"], owner["id"])
    from derby.core.db import categories_repo, products_repo

    category_id = categories_repo.create_category(db_conn, "مشروبات")
    product_id = products_repo.create_product(db_conn, category_id, "قهوة", "Coffee", 1000)
    orders_service.add_item(db_conn, drinks_order["id"], product_id, 1, [], None, owner["id"])

    paid = orders_service.pay(db_conn, drinks_order["id"], "cash", owner)
    assert paid["status"] == "paid"


# --- atomicity ----------------------------------------------------------


def test_atomic_creation_rolls_back_on_simulated_failure(db_conn, device, owner, monkeypatch):
    _set_rates(db_conn, device["id"], 60, 90)

    def _boom(*args, **kwargs):
        raise RuntimeError("simulated failure")

    monkeypatch.setattr(drawer_repo, "create_entry", _boom)

    with pytest.raises(RuntimeError):
        ps_service.start_prepaid_session(db_conn, device["id"], "single", 3000, "cash", owner)

    assert orders_repo.list_orders(db_conn) == []
    assert ps_prepaid_timers_repo.list_running_timers(db_conn) == []
    assert ps_sessions_repo.list_stopped_sessions_without_order_item(db_conn) == []


# --- restart-derived remaining/overtime (never an in-memory counter) -------


def test_remaining_and_overtime_derived_from_persisted_started_at(db_conn, device, owner):
    _set_rates(db_conn, device["id"], 60, 60)
    t0 = utc_now()
    timer = ps_service.start_prepaid_session(db_conn, device["id"], "single", 3000, "cash", owner, now=t0)  # 30 min

    state = ps_service.prepaid_timer_state(db_conn, timer, now=t0 + timedelta(minutes=10))
    assert state["remaining_seconds"] == 20 * 60
    assert state["overtime_seconds"] == 0
    assert not state["is_expired"]


def test_startup_with_already_expired_timer_shows_overtime_immediately(db_conn, device, owner):
    """Simulates a restart: the timer row's started_at_utc is far in the
    past (as if written before a reboot) -- state must reflect expiry
    from that persisted value with no in-memory counter involved."""
    _set_rates(db_conn, device["id"], 60, 60)
    far_past = utc_now() - timedelta(hours=1)
    ps_service.start_prepaid_session(db_conn, device["id"], "single", 3000, "cash", owner, now=far_past)

    state = ps_service.current_state(db_conn, device["id"])["prepaid_timer"]
    assert state is not None
    assert state["is_expired"] is True
    assert state["overtime_seconds"] >= 29 * 60  # ~1h elapsed - 30 min planned
    assert state["should_alarm"] is True


# --- pre-warning / expiry with an injected clock ----------------------------


def test_prewarn_flag_fires_within_threshold_and_not_before(db_conn, device, owner):
    from derby.core.db import settings_repo

    settings_repo.set_value(db_conn, "ps_prewarn_minutes", "5")
    _set_rates(db_conn, device["id"], 60, 60)
    t0 = utc_now()
    timer = ps_service.start_prepaid_session(db_conn, device["id"], "single", 3000, "cash", owner, now=t0)  # 30 min

    too_early = ps_service.prepaid_timer_state(db_conn, timer, now=t0 + timedelta(minutes=20))
    assert too_early["should_prewarn"] is False

    within_window = ps_service.prepaid_timer_state(db_conn, timer, now=t0 + timedelta(minutes=26))
    assert within_window["should_prewarn"] is True
    assert within_window["is_expired"] is False


def test_expiry_should_alarm_until_acknowledged(db_conn, device, owner):
    _set_rates(db_conn, device["id"], 60, 60)
    t0 = utc_now()
    ps_service.start_prepaid_session(db_conn, device["id"], "single", 3000, "cash", owner, now=t0)

    expired_state = ps_service.current_state(db_conn, device["id"], now=t0 + timedelta(minutes=35))["prepaid_timer"]
    assert expired_state["should_alarm"] is True

    ps_service.acknowledge_prepaid_alarm(db_conn, device["id"], owner, now=t0 + timedelta(minutes=35))
    acked_state = ps_service.current_state(db_conn, device["id"], now=t0 + timedelta(minutes=36))["prepaid_timer"]
    assert acked_state["is_expired"] is True
    assert acked_state["should_alarm"] is False


# --- extend ---------------------------------------------------------------


def test_extend_adds_minutes_and_clears_alarm_state(db_conn, device, owner):
    _set_rates(db_conn, device["id"], 60, 60)
    t0 = utc_now()
    timer = ps_service.start_prepaid_session(db_conn, device["id"], "single", 3000, "cash", owner, now=t0)  # 30 min

    expired = ps_service.current_state(db_conn, device["id"], now=t0 + timedelta(minutes=35))["prepaid_timer"]
    assert expired["is_expired"] is True
    ps_service.acknowledge_prepaid_alarm(db_conn, device["id"], owner, now=t0 + timedelta(minutes=35))

    extended = ps_service.extend_prepaid_session(
        db_conn, device["id"], 1000, "cash", owner, now=t0 + timedelta(minutes=36)
    )  # +10 EGP -> +10 min = 40 total
    assert extended["id"] == timer["id"]

    state = ps_service.prepaid_timer_state(db_conn, extended, now=t0 + timedelta(minutes=36))
    assert state["planned_minutes"] == 40
    assert state["is_expired"] is False
    assert state["is_acknowledged"] is False  # cleared by the extension

    orders = orders_repo.list_orders(db_conn, status="paid")
    assert len(orders) == 2  # start event + extension event, each its own invoice


def test_extend_requires_running_timer(db_conn, device, owner):
    with pytest.raises(InvalidTransitionError):
        ps_service.extend_prepaid_session(db_conn, device["id"], 1000, "cash", owner)


# --- convert to hourly ----------------------------------------------------


def test_convert_to_hourly_starts_running_session_with_no_new_minimum(db_conn, device, owner):
    from derby.core.db import settings_repo

    settings_repo.set_value(db_conn, "ps_min_minutes", "30")
    _set_rates(db_conn, device["id"], 60, 60)
    t0 = utc_now()
    ps_service.start_prepaid_session(db_conn, device["id"], "single", 3000, "cash", owner, now=t0)  # 30 min

    new_session = ps_service.convert_prepaid_to_hourly(db_conn, device["id"], owner, now=t0 + timedelta(minutes=31))
    assert new_session["stopped_at_utc"] is None
    assert new_session["minimum_waived"] == 1

    # The prepaid timer stopped as 'converted'.
    stopped_timer = ps_prepaid_timers_repo.get_running_timer(db_conn, device["id"])
    assert stopped_timer is None

    # Only 2 actual minutes elapsed on the new hourly leg -- with the
    # minimum waived, the final stop must bill exactly that, not 30.
    final = ps_service.stop_session(db_conn, device["id"], owner["id"], now=t0 + timedelta(minutes=33))
    assert final["billed_minutes"] == 2


def test_convert_requires_running_timer(db_conn, device, owner):
    with pytest.raises(InvalidTransitionError):
        ps_service.convert_prepaid_to_hourly(db_conn, device["id"], owner)


# --- stop early -------------------------------------------------------------


def test_stop_early_keeps_price_and_sold_minutes(db_conn, device, owner):
    _set_rates(db_conn, device["id"], 60, 60)
    t0 = utc_now()
    ps_service.start_prepaid_session(db_conn, device["id"], "single", 3000, "cash", owner, now=t0)  # 30 min

    ps_service.stop_prepaid_session(db_conn, device["id"], owner, now=t0 + timedelta(minutes=5))

    orders = orders_repo.list_orders(db_conn, status="paid")
    assert orders[0]["total_piasters"] == 3000  # no refund
    assert ps_prepaid_timers_repo.get_running_timer(db_conn, device["id"]) is None


def test_stop_early_requires_running_timer(db_conn, device, owner):
    with pytest.raises(InvalidTransitionError):
        ps_service.stop_prepaid_session(db_conn, device["id"], owner)


# --- void -------------------------------------------------------------------


def test_void_prepaid_invoice_reverses_drawer_and_stops_timer(db_conn, device, owner):
    _set_rates(db_conn, device["id"], 60, 60)
    ps_service.start_prepaid_session(db_conn, device["id"], "single", 3000, "cash", owner)
    order = orders_repo.list_orders(db_conn, status="paid")[0]

    orders_service.void(db_conn, order["id"], "تجربة إبطال", owner)

    voided_order = orders_repo.get_order(db_conn, order["id"])
    assert voided_order["status"] == "void"

    entries = drawer_repo.list_entries(db_conn)
    totals = sum(e["amount_delta_piasters"] for e in entries)
    assert totals == 0  # sale + reversal cancel out

    assert ps_prepaid_timers_repo.get_running_timer(db_conn, device["id"]) is None
    assert ps_service.get_running_prepaid_timer(db_conn, device["id"]) is None


def test_void_prepaid_invoice_instapay_no_drawer_change(db_conn, device, owner):
    _set_rates(db_conn, device["id"], 60, 60)
    ps_service.start_prepaid_session(db_conn, device["id"], "single", 3000, "instapay", owner)
    order = orders_repo.list_orders(db_conn, status="paid")[0]

    orders_service.void(db_conn, order["id"], "تجربة إبطال", owner)
    assert drawer_repo.list_entries(db_conn) == []


# --- reports: hours = minutes sold ------------------------------------------


def test_reports_count_prepaid_revenue_and_minutes_sold_despite_early_stop(db_conn, device, owner):
    _set_rates(db_conn, device["id"], 60, 60)
    t0 = utc_now()
    ps_service.start_prepaid_session(db_conn, device["id"], "single", 3000, "cash", owner, now=t0)  # 30 min
    ps_service.stop_prepaid_session(db_conn, device["id"], owner, now=t0 + timedelta(minutes=2))

    today = report_service.today_business_date(db_conn)
    report = report_service.build_report(db_conn, today, today)
    assert report.ps_total_revenue_piasters == 3000
    assert report.prepaid_sessions_count == 1
    device_stats = next(d for d in report.ps_devices if d.device_name == device["name"])
    assert device_stats.minutes == 30  # minutes SOLD, not minutes actually played


def test_reports_running_prepaid_timers_count(db_conn, device, owner):
    _set_rates(db_conn, device["id"], 60, 60)
    ps_service.start_prepaid_session(db_conn, device["id"], "single", 3000, "cash", owner)
    today = report_service.today_business_date(db_conn)
    report = report_service.build_report(db_conn, today, today)
    assert report.running_prepaid_timers_count == 1
    assert report.running_sessions_count == 0  # unaffected -- prepaid is tracked separately
