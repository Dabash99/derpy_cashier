"""B: prepaid transfer and cancel/refund."""
from __future__ import annotations

from datetime import timedelta

import pytest

from derby.core.db import (
    audit_repo,
    drawer_repo,
    orders_repo,
    ps_devices_repo,
    ps_prepaid_timers_repo,
    users_repo,
)
from derby.core.utils.time_utils import utc_now
from derby.features.inventory import drawer_service
from derby.features.playstation import pricing, ps_prepaid_service, ps_service
from derby.features.pos.exceptions import WrongApprovalPinError
from derby.features.reports import report_service


@pytest.fixture()
def owner(db_conn):
    return users_repo.get_user(db_conn, users_repo.create_user(db_conn, "Owner", users_repo.ROLE_OWNER, "1111"))


@pytest.fixture()
def cashier(db_conn):
    return users_repo.get_user(db_conn, users_repo.create_user(db_conn, "Cashier", users_repo.ROLE_CASHIER, "2222"))


@pytest.fixture()
def devices(db_conn):
    first, second = ps_devices_repo.list_devices(db_conn)[:2]
    ps_devices_repo.set_rates(db_conn, first["id"], 6000, 8000)       # 60 EGP/h
    ps_devices_repo.set_rates(db_conn, second["id"], 12000, 16000)    # different rate on purpose
    return first, second


def _report(db_conn):
    today = report_service.today_business_date(db_conn)
    return report_service.build_report(db_conn, today, today)


def _drawer_total(db_conn):
    return drawer_service.expected_cash_piasters(db_conn)


# --- pure math -----------------------------------------------------------


def test_prepaid_used_price_uses_hourly_rules_and_never_exceeds_paid():
    # 60 EGP/h, 20 min used, minimum 30 min -> billed 30 min = 30 EGP
    assert pricing.prepaid_used_price(6000, 20, 30, 500, 5000) == 3000
    # 45 min used = 45 EGP, capped at the 40 EGP paid
    assert pricing.prepaid_used_price(6000, 45, 30, 500, 4000) == 4000


# --- transfer --------------------------------------------------------------


def test_transfer_keeps_amount_and_remaining_time_without_repricing(db_conn, owner, devices):
    first, second = devices
    ps_service.start_prepaid_session(db_conn, first["id"], "single", 3000, "cash", owner)  # 30 min
    before = ps_service.prepaid_timer_state(db_conn, ps_prepaid_timers_repo.get_running_timer(db_conn, first["id"]))

    ps_prepaid_service.transfer_prepaid_timer(db_conn, first["id"], second["id"], owner)

    assert ps_prepaid_timers_repo.get_running_timer(db_conn, first["id"]) is None
    moved = ps_prepaid_timers_repo.get_running_timer(db_conn, second["id"])
    after = ps_service.prepaid_timer_state(db_conn, moved)
    assert after["planned_minutes"] == before["planned_minutes"] == 30
    assert after["amount_total_piasters"] == 3000
    assert abs(after["remaining_seconds"] - before["remaining_seconds"]) <= 2
    assert after["device_name"] == second["name"]
    assert ps_service.device_busy_reason(db_conn, first["id"]) is None
    assert ps_service.device_busy_reason(db_conn, second["id"]) is not None
    assert any(row["action"] == "ps_prepaid_transferred" for row in audit_repo.list_entries(db_conn))


def test_transfer_to_busy_device_is_refused(db_conn, owner, devices):
    first, second = devices
    ps_service.start_prepaid_session(db_conn, first["id"], "single", 3000, "cash", owner)
    ps_service.start_session(db_conn, second["id"], "single", owner["id"])
    with pytest.raises(ps_prepaid_service.TransferTargetBusyError):
        ps_prepaid_service.transfer_prepaid_timer(db_conn, first["id"], second["id"], owner)


# --- cancel / refund ---------------------------------------------------------


def test_full_cash_refund_voids_invoice_zeroes_drawer_and_frees_device(db_conn, owner, devices):
    first, _ = devices
    drawer_service.open_drawer(db_conn, 10000, owner["id"])
    ps_service.start_prepaid_session(db_conn, first["id"], "single", 3000, "cash", owner)
    assert _drawer_total(db_conn) == 13000
    assert _report(db_conn).net_sales_piasters == 3000

    ps_prepaid_service.cancel_prepaid_invoice(db_conn, first["id"], 3000, "العميل مشي", owner)

    assert _drawer_total(db_conn) == 10000
    report = _report(db_conn)
    assert report.net_sales_piasters == 0
    assert report.payment_methods["cash"].total_piasters == 0
    assert ps_prepaid_timers_repo.get_running_timer(db_conn, first["id"]) is None
    assert ps_service.device_busy_reason(db_conn, first["id"]) is None
    statuses = [row["status"] for row in db_conn.execute("SELECT status FROM orders").fetchall()]
    assert statuses == ["void"]  # never deleted
    assert db_conn.execute("SELECT COUNT(*) FROM ps_prepaid_refunds").fetchone()[0] == 1
    entry = drawer_repo.list_entries(db_conn)[-1]
    assert entry["entry_type"] == "refund" and entry["amount_delta_piasters"] == -3000
    assert any(row["action"] == "ps_prepaid_cancelled_refunded" for row in audit_repo.list_entries(db_conn))


def test_partial_cash_refund_keeps_only_the_used_time_as_sale(db_conn, owner, devices):
    first, _ = devices
    drawer_service.open_drawer(db_conn, 0, owner["id"])
    ps_service.start_prepaid_session(db_conn, first["id"], "single", 3000, "cash", owner)

    ps_prepaid_service.cancel_prepaid_invoice(db_conn, first["id"], 1200, None, owner)

    report = _report(db_conn)
    assert report.net_sales_piasters == 1800
    assert report.payment_methods["cash"].total_piasters == 1800
    assert _drawer_total(db_conn) == 1800  # sale 3000 - refund 1200
    order = db_conn.execute("SELECT * FROM orders").fetchone()
    assert order["status"] == "paid" and order["total_piasters"] == 1800
    item = orders_repo.list_order_items(db_conn, order["id"])[0]
    assert item["line_total_piasters"] == 1800
    minutes = db_conn.execute("SELECT actual_minutes FROM ps_sessions").fetchone()[0]
    assert minutes == 18  # 30 min * 1800/3000


def test_instapay_refund_never_touches_the_drawer(db_conn, owner, devices):
    first, _ = devices
    drawer_service.open_drawer(db_conn, 5000, owner["id"])
    ps_service.start_prepaid_session(db_conn, first["id"], "single", 3000, "instapay", owner)

    ps_prepaid_service.cancel_prepaid_invoice(db_conn, first["id"], 3000, None, owner)

    assert _drawer_total(db_conn) == 5000
    assert _report(db_conn).payment_methods["instapay"].total_piasters == 0


def test_refund_is_taken_from_newest_extension_first(db_conn, owner, devices):
    first, _ = devices
    drawer_service.open_drawer(db_conn, 0, owner["id"])
    ps_service.start_prepaid_session(db_conn, first["id"], "single", 3000, "cash", owner)
    ps_service.extend_prepaid_session(db_conn, first["id"], 2000, "cash", owner)

    ps_prepaid_service.cancel_prepaid_invoice(db_conn, first["id"], 2500, None, owner)

    rows = db_conn.execute("SELECT status, total_piasters FROM orders ORDER BY id").fetchall()
    assert (rows[0]["status"], rows[0]["total_piasters"]) == ("paid", 2500)
    assert rows[1]["status"] == "void"
    assert _report(db_conn).net_sales_piasters == 2500


def test_refund_amount_validation_and_suggestion(db_conn, owner, devices):
    first, _ = devices
    ps_service.start_prepaid_session(db_conn, first["id"], "single", 3000, "cash", owner)
    now = utc_now() + timedelta(minutes=5)
    info = ps_prepaid_service.refund_suggestion(db_conn, first["id"], now)
    assert info["paid_piasters"] == 3000
    assert info["used_minutes"] in (5, 6)
    assert info["used_price_piasters"] == 3000  # minimum visit = 30 min -> same as paid
    assert info["partial_refund_piasters"] == 0
    with pytest.raises(ps_prepaid_service.RefundAmountError):
        ps_prepaid_service.cancel_prepaid_invoice(db_conn, first["id"], 3500, None, owner)
    with pytest.raises(ps_prepaid_service.RefundAmountError):
        ps_prepaid_service.cancel_prepaid_invoice(db_conn, first["id"], 0, None, owner)


def test_cashier_needs_the_owner_pin(db_conn, owner, cashier, devices):
    first, _ = devices
    ps_service.start_prepaid_session(db_conn, first["id"], "single", 3000, "cash", owner)
    with pytest.raises(WrongApprovalPinError):
        ps_prepaid_service.cancel_prepaid_invoice(db_conn, first["id"], 3000, None, cashier, approving_pin="0000")
    assert ps_prepaid_timers_repo.get_running_timer(db_conn, first["id"]) is not None
    ps_prepaid_service.cancel_prepaid_invoice(db_conn, first["id"], 3000, None, cashier, approving_pin="1111")
    assert ps_prepaid_timers_repo.get_running_timer(db_conn, first["id"]) is None
