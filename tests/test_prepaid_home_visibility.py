"""A2: a prepaid device must look busy on its card and appear on the home
screen's open-orders list (it has no *open* order, only a paid one plus a
running timer)."""
from __future__ import annotations

import pytest

from derby.core.db import ps_devices_repo, users_repo
from derby.features.dashboard import open_orders_service
from derby.features.playstation import ps_service
from derby.features.playstation.playstation_screen import _DeviceCard
from derby.features.pos.exceptions import SessionRunningError


@pytest.fixture()
def owner(db_conn):
    return users_repo.get_user(db_conn, users_repo.create_user(db_conn, "Owner", users_repo.ROLE_OWNER, "1111"))


@pytest.fixture()
def device(db_conn):
    device = ps_devices_repo.list_devices(db_conn)[0]
    ps_devices_repo.set_rates(db_conn, device["id"], 6000, 8000)
    return ps_devices_repo.get_device(db_conn, device["id"])


def test_prepaid_device_is_listed_on_home_with_amount_and_countdown(db_conn, owner, device):
    ps_service.start_prepaid_session(db_conn, device["id"], "single", 3000, "cash", owner)

    cards = open_orders_service.list_open_order_cards(db_conn)
    prepaid = [c for c in cards if c.is_prepaid]

    assert len(prepaid) == 1
    assert prepaid[0].name == device["name"]
    assert prepaid[0].total_piasters == 3000
    assert 0 < prepaid[0].prepaid_remaining_seconds <= 30 * 60


def test_prepaid_device_card_is_busy_and_cannot_start_another_session(qapp, db_conn, owner, device):
    ps_service.start_prepaid_session(db_conn, device["id"], "single", 3000, "cash", owner)

    card = _DeviceCard(db_conn, device["id"], owner)

    # Figma: the header badge reads "دفع مقدم (Single)" while a prepaid timer runs.
    assert card._state_label.text().startswith("دفع مقدم")
    assert card._start_single_button.isHidden()
    assert card._prepaid_start_button.isHidden()
    with pytest.raises(SessionRunningError):
        ps_service.start_session(db_conn, device["id"], "single", owner["id"])
