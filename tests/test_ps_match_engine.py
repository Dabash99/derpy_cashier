"""C + D: automatic matches timer and player tabs."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from derby.core.db import audit_repo, customer_ledger_repo, customers_repo, ps_devices_repo, users_repo
from derby.core.db import ps_match_rounds_repo as rounds
from derby.core.utils.time_utils import utc_now
from derby.features.customers import customer_service
from derby.features.inventory import drawer_service
from derby.features.playstation import match_guard, match_timer, ps_service
from derby.features.playstation import ps_match_service as svc
from derby.features.pos import orders_service
from derby.features.reports import report_service

START = datetime(2026, 1, 10, 12, 0, 0, tzinfo=timezone.utc)


def at(minutes: float):
    return START + timedelta(minutes=minutes)


@pytest.fixture()
def owner(db_conn):
    return users_repo.get_user(db_conn, users_repo.create_user(db_conn, "Owner", users_repo.ROLE_OWNER, "1111"))


@pytest.fixture()
def device(db_conn):
    d = ps_devices_repo.list_devices(db_conn)[0]
    ps_devices_repo.set_rates(db_conn, d["id"], 6000, 8000)
    ps_devices_repo.set_match_prices(db_conn, d["id"], 500, 800)   # single 5 EGP, multi 8 EGP
    return ps_devices_repo.get_device(db_conn, d["id"])


# --- pure timer math ------------------------------------------------------------


def test_match_one_is_due_at_once_then_one_per_interval():
    assert match_timer.due_auto_matches(START, 15, at(0)) == 1
    assert match_timer.due_auto_matches(START, 15, at(14.9)) == 1
    assert match_timer.due_auto_matches(START, 15, at(15)) == 2
    assert match_timer.due_auto_matches(START, 15, at(45)) == 4


def test_long_elapsed_time_and_clock_going_backwards():
    assert match_timer.due_auto_matches(START, 15, at(60 * 10)) == 41   # 10 hours
    assert match_timer.due_auto_matches(START, 15, at(-5)) == 1         # never below match #1


def test_seconds_to_next_match_and_custom_interval():
    assert match_timer.seconds_to_next_match(START, 15, at(0)) == 900
    assert match_timer.seconds_to_next_match(START, 15, at(14)) == 60
    assert match_timer.seconds_to_next_match(START, 10, at(25)) == 300


def test_manual_adjustment_is_additive_and_floored():
    assert match_timer.displayed_match_count(4, 2) == 6
    assert match_timer.displayed_match_count(1, -3) == 0


# --- engine: no players (behaves like today, just automatic) -----------------------


def test_start_counts_match_one_immediately_on_the_device_bill(db_conn, owner, device):
    svc.start_matches(db_conn, device["id"], "single", owner, now=at(0))

    state = svc.get_state(db_conn, device["id"], now=at(0))
    assert state["count"] == 1
    order = db_conn.execute("SELECT * FROM orders WHERE status='open'").fetchone()
    assert order["total_piasters"] == 500
    assert state["seconds_to_next"] == 900


def test_count_survives_restart_sleep_and_is_not_double_counted(db_conn, owner, device):
    svc.start_matches(db_conn, device["id"], "single", owner, now=at(0))

    # "PC slept / app was closed" for 47 minutes: one sync catches up exactly once
    assert svc.sync(db_conn, device["id"], now=at(47)) == 3
    assert svc.sync(db_conn, device["id"], now=at(47)) == 0
    assert svc.sync(db_conn, device["id"], now=at(47.5)) == 0
    assert svc.get_state(db_conn, device["id"], now=at(47))["count"] == 4
    assert db_conn.execute("SELECT total_piasters FROM orders WHERE status='open'").fetchone()[0] == 2000


def test_price_type_change_keeps_old_matches_at_their_price(db_conn, owner, device):
    svc.start_matches(db_conn, device["id"], "single", owner, now=at(0))
    svc.sync(db_conn, device["id"], now=at(20))                       # match 2 at single price
    svc.start_matches(db_conn, device["id"], "multi", owner, now=at(21))  # switch price type
    svc.sync(db_conn, device["id"], now=at(31))                       # match 3 at multi price

    prices = [(r["mode"], r["price_piasters"]) for r in rounds.list_rounds(db_conn, 1)]
    assert prices == [("single", 500), ("single", 500), ("multi", 800)]
    # even after the device's own price is edited later
    ps_devices_repo.set_match_prices(db_conn, device["id"], 900, 900)
    assert [r["price_piasters"] for r in rounds.list_rounds(db_conn, 1)] == [500, 500, 800]


def test_manual_plus_minus_never_resets_or_stops_the_timer(db_conn, owner, device):
    svc.start_matches(db_conn, device["id"], "single", owner, now=at(0))
    svc.adjust_matches(db_conn, device["id"], +1, owner, now=at(5))
    svc.adjust_matches(db_conn, device["id"], +1, owner, now=at(6))
    svc.adjust_matches(db_conn, device["id"], -1, owner, now=at(7))
    assert svc.get_state(db_conn, device["id"], now=at(7))["count"] == 2

    svc.sync(db_conn, device["id"], now=at(15))     # timer still fires on schedule
    assert svc.get_state(db_conn, device["id"], now=at(15))["count"] == 3


def test_removing_a_voided_automatic_match_is_not_recreated(db_conn, owner, device):
    svc.start_matches(db_conn, device["id"], "single", owner, now=at(0))
    svc.adjust_matches(db_conn, device["id"], -1, owner, now=at(1))
    svc.sync(db_conn, device["id"], now=at(2))
    assert svc.get_state(db_conn, device["id"], now=at(2))["count"] == 0


def test_cannot_start_matches_on_a_prepaid_device(db_conn, owner, device):
    ps_service.start_prepaid_session(db_conn, device["id"], "single", 3000, "cash", owner)
    from derby.features.pos.exceptions import SessionRunningError
    with pytest.raises(SessionRunningError):
        svc.start_matches(db_conn, device["id"], "single", owner)


def test_pay_of_device_bill_ends_the_timer_when_nothing_blocks(db_conn, owner, device):
    svc.start_matches(db_conn, device["id"], "single", owner, now=utc_now())
    order = db_conn.execute("SELECT id FROM orders WHERE status='open'").fetchone()
    orders_service.pay(db_conn, order["id"], "cash", owner)
    assert rounds.get_active_session(db_conn, device["id"]) is None


# --- players ---------------------------------------------------------------------------


def _two_players(db_conn, owner, device):
    svc.start_matches(db_conn, device["id"], "single", owner, now=at(0))
    ali = svc.add_player(db_conn, device["id"], "علي", owner)
    omar = svc.add_player(db_conn, device["id"], "", owner)
    return ali, omar


def test_blank_player_name_becomes_player_n(db_conn, owner, device):
    svc.start_matches(db_conn, device["id"], "single", owner, now=at(0))
    first = svc.add_player(db_conn, device["id"], "", owner)
    second = svc.add_player(db_conn, device["id"], "  ", owner)
    assert (first["name"], second["name"]) == ("لاعب 1", "لاعب 2")
    svc.rename_player(db_conn, second["id"], "حسن", owner)
    assert rounds.get_player(db_conn, second["id"])["name"] == "حسن"


def test_matches_become_pending_and_assignment_is_oldest_first(db_conn, owner, device):
    ali, omar = _two_players(db_conn, owner, device)
    svc.sync(db_conn, device["id"], now=at(31))      # matches 2 and 3 pending (match 1 was before players)
    state = svc.get_state(db_conn, device["id"], now=at(31))
    assert state["pending_count"] == 2

    svc.assign_to_player(db_conn, device["id"], ali["id"], owner, now=at(31))
    svc.assign_to_player(db_conn, device["id"], omar["id"], owner, now=at(31))
    assert svc.get_state(db_conn, device["id"], now=at(31))["pending_count"] == 0
    rows = rounds.list_rounds(db_conn, 1)
    assert [(r["seq"], r["player_id"]) for r in rows if r["status"] == "assigned"] == [(2, ali["id"]), (3, omar["id"])]


def test_assign_individually_void_and_undo(db_conn, owner, device):
    ali, omar = _two_players(db_conn, owner, device)
    svc.sync(db_conn, device["id"], now=at(46))      # rounds 2,3,4 pending
    pending = svc.get_state(db_conn, device["id"], now=at(46))["pending_rounds"]
    assert len(pending) == 3

    svc.assign_to_player(db_conn, device["id"], omar["id"], owner, round_id=pending[2]["id"], now=at(46))
    svc.mark_no_loser(db_conn, device["id"], pending[0]["id"], owner)
    state = svc.get_state(db_conn, device["id"], now=at(46))
    assert state["pending_count"] == 1
    tabs = {p["row"]["id"]: p["total_piasters"] for p in state["players"]}
    assert tabs[omar["id"]] == 500 and tabs[ali["id"]] == 0

    svc.undo_last(db_conn, device["id"], owner)       # last action was بدون خسران
    assert svc.get_state(db_conn, device["id"], now=at(46))["pending_count"] == 2
    svc.undo_last(db_conn, device["id"], owner)       # then the assignment to omar
    assert svc.get_state(db_conn, device["id"], now=at(46))["pending_count"] == 3


def test_player_orders_are_separate_and_counted(db_conn, owner, device):
    from derby.core.db import categories_repo, products_repo

    ali, omar = _two_players(db_conn, owner, device)
    category = categories_repo.create_category(db_conn, "x")
    product = products_repo.create_product(db_conn, category, "شاي", "Tea", 1000)
    order = orders_service.get_or_create_device_order(db_conn, device["id"], owner["id"])
    orders_service.add_item(db_conn, order["id"], product, 1, [], None, owner["id"], player_id=ali["id"])
    orders_service.add_item(db_conn, order["id"], product, 1, [], None, owner["id"], player_id=omar["id"])
    orders_service.add_item(db_conn, order["id"], product, 1, [], None, owner["id"], player_id=ali["id"])
    lines = db_conn.execute("SELECT player_id, qty FROM order_items WHERE kind='product' ORDER BY id").fetchall()
    assert [(row["player_id"], row["qty"]) for row in lines] == [(ali["id"], 2), (omar["id"], 1)]
    totals = {p["row"]["id"]: p["total_piasters"] for p in svc.get_state(db_conn, device["id"], now=at(0))["players"]}
    assert totals == {ali["id"]: 2000, omar["id"]: 1000}


# --- closing a player's invoice -----------------------------------------------------------


def test_close_one_player_while_the_other_keeps_playing(db_conn, owner, device):
    drawer_service.open_drawer(db_conn, 0, owner["id"])
    ali, omar = _two_players(db_conn, owner, device)
    svc.sync(db_conn, device["id"], now=at(31))
    svc.assign_to_player(db_conn, device["id"], ali["id"], owner, now=at(31))
    svc.assign_to_player(db_conn, device["id"], ali["id"], owner, now=at(31))

    tab = svc.player_tab(db_conn, ali["id"])
    assert tab["match_groups"] == [{"mode": "single", "price_piasters": 500, "count": 2, "total_piasters": 1000}]

    result = svc.close_player_invoice(db_conn, ali["id"], "cash", owner, now=at(31))
    assert result["device_closed"] is False
    assert result["order"]["status"] == "paid" and result["order"]["total_piasters"] == 1000
    assert drawer_service.expected_cash_piasters(db_conn) == 1000
    today = report_service.today_business_date(db_conn)
    assert report_service.build_report(db_conn, today, today).net_sales_piasters == 1000
    assert rounds.get_active_session(db_conn, device["id"]) is not None
    assert [p["row"]["name"] for p in svc.get_state(db_conn, device["id"], now=at(31))["players"]] == ["لاعب 2"]
    assert any(r["action"] == "ps_player_invoice_closed" for r in audit_repo.list_entries(db_conn))


def test_credit_close_links_to_the_customer_by_name(db_conn, owner, device):
    customer = customer_service.create_customer(db_conn, "علي", None, None, None, owner)
    svc.start_matches(db_conn, device["id"], "single", owner, now=at(0))
    player = svc.add_player(db_conn, device["id"], "علي", owner)
    assert player["customer_id"] == customer["id"]
    svc.sync(db_conn, device["id"], now=at(16))
    svc.assign_to_player(db_conn, device["id"], player["id"], owner, now=at(16))

    result = svc.close_player_invoice(db_conn, player["id"], "credit", owner, customer_id=customer["id"], now=at(16))

    assert result["order"]["customer_id"] == customer["id"]
    assert customer_ledger_repo.balance_for_customer(db_conn, customer["id"]) == 500
    assert customers_repo.get_customer(db_conn, customer["id"]) is not None


def test_device_cannot_close_or_move_while_tabs_open_or_matches_pending(db_conn, owner, device):
    ali, omar = _two_players(db_conn, owner, device)
    svc.sync(db_conn, device["id"], now=at(16))
    reasons = match_guard.close_blockers(db_conn, device["id"])
    assert len(reasons) == 2 and "علي" in reasons[0] and "1" in reasons[1]
    with pytest.raises(match_guard.DeviceCloseBlockedError):
        svc.end_matches(db_conn, device["id"], owner, now=at(16))
    order = orders_service.get_or_create_device_order(db_conn, device["id"], owner["id"])
    with pytest.raises(match_guard.DeviceCloseBlockedError):
        orders_service.pay(db_conn, order["id"], "cash", owner)
    with pytest.raises(match_guard.DeviceCloseBlockedError):
        orders_service.move_order(db_conn, order["id"], 1, owner)


def test_last_player_closes_device_with_device_time_line_and_stops_timer(db_conn, owner, device):
    drawer_service.open_drawer(db_conn, 0, owner["id"])
    svc.start_matches(db_conn, device["id"], "single", owner, now=utc_now() - timedelta(minutes=1))
    player = svc.add_player(db_conn, device["id"], "سامي", owner)
    # hourly time already on the device bill (a stopped session line)
    ps_service.start_session(db_conn, device["id"], "single", owner["id"], now=utc_now() - timedelta(hours=1))
    ps_service.stop_session(db_conn, device["id"], owner["id"])
    svc.sync(db_conn, device["id"], now=utc_now() + timedelta(minutes=16))
    svc.assign_to_player(db_conn, device["id"], player["id"], owner)
    # still one pending (start + 16min = 2 rounds before/after) -> resolve the rest
    for pending in svc.get_state(db_conn, device["id"])["pending_rounds"]:
        svc.mark_no_loser(db_conn, device["id"], pending["id"], owner)
    assert svc.is_last_open_player(db_conn, player["id"])

    result = svc.close_player_invoice(db_conn, player["id"], "cash", owner, finish_device=True)

    assert result["device_closed"]
    assert rounds.get_active_session(db_conn, device["id"]) is None
    names = [r["name_snapshot"] for r in db_conn.execute(
        "SELECT name_snapshot FROM order_items WHERE order_id = ?", (result["order"]["id"],)).fetchall()]
    assert "وقت الجهاز" in names
    # match #1 was counted before any player existed, so it stays on the
    # device's own bill (as today); the hourly time moved to the invoice.
    left = db_conn.execute(
        "SELECT kind FROM order_items oi JOIN orders o ON o.id = oi.order_id WHERE o.status = 'open'"
    ).fetchall()
    assert [row["kind"] for row in left] == ["ps_match"]


def test_last_player_with_pending_matches_cannot_finish_the_device(db_conn, owner, device):
    svc.start_matches(db_conn, device["id"], "single", owner, now=at(0))
    player = svc.add_player(db_conn, device["id"], "سامي", owner)
    svc.sync(db_conn, device["id"], now=at(16))       # one pending
    with pytest.raises(match_guard.DeviceCloseBlockedError):
        svc.close_player_invoice(db_conn, player["id"], "cash", owner, finish_device=True, now=at(16))
    assert rounds.get_active_session(db_conn, device["id"]) is not None
