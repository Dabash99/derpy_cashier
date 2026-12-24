"""UI smoke tests for the matches card/dialogs (offscreen Qt)."""
from __future__ import annotations

import pytest
from PySide2.QtWidgets import QPushButton

from derby.core.db import ps_devices_repo, users_repo
from derby.core.db import ps_match_rounds_repo as rounds
from derby.features.playstation import ps_match_service as svc
from derby.features.playstation.playstation_screen import _DeviceCard
from derby.features.playstation.ps_matches_dialog import PsMatchesDialog
from derby.features.playstation.ps_player_dialogs import PlayerPickDialog, PsPlayerInvoiceDialog


@pytest.fixture()
def owner(db_conn):
    return users_repo.get_user(db_conn, users_repo.create_user(db_conn, "Owner", users_repo.ROLE_OWNER, "1111"))


@pytest.fixture()
def device(db_conn):
    d = ps_devices_repo.list_devices(db_conn)[0]
    ps_devices_repo.set_match_prices(db_conn, d["id"], 500, 800)
    return ps_devices_repo.get_device(db_conn, d["id"])


def test_card_match_button_starts_mode_and_shows_count_and_countdown(qapp, db_conn, owner, device):
    card = _DeviceCard(db_conn, device["id"], owner)
    card.show()
    card._on_add_match("single")
    assert "1" in card._match_status_label.text()
    assert card._match_status_label.isVisible()
    assert card._match_open_button.isVisible()


def test_matches_dialog_players_assign_and_close_flow(qapp, db_conn, owner, device):
    svc.start_matches(db_conn, device["id"], "single", owner)
    dialog = PsMatchesDialog(db_conn, device["id"], owner)
    dialog.show()
    svc.add_player(db_conn, device["id"], "علي", owner)
    svc.adjust_matches(db_conn, device["id"], +1, owner)       # pending
    dialog.refresh()
    labels = [b.text() for b in dialog.findChildren(type(dialog._mode_buttons["single"])) if b.text().startswith("خسر:")]
    assert labels == ["خسر: علي"]

    dialog._on_loss(svc.get_state(db_conn, device["id"])["players"][0]["row"]["id"])
    assert svc.get_state(db_conn, device["id"])["pending_count"] == 0

    player_id = svc.get_state(db_conn, device["id"])["players"][0]["row"]["id"]
    invoice = PsPlayerInvoiceDialog(db_conn, player_id, owner)
    assert invoice.windowTitle() == "فاتورة علي"
    dialog.close()


def test_player_pick_dialog_lists_default_first(qapp, db_conn, owner, device):
    svc.start_matches(db_conn, device["id"], "single", owner)
    a = svc.add_player(db_conn, device["id"], "أ", owner)
    b = svc.add_player(db_conn, device["id"], "ب", owner)
    dialog = PlayerPickDialog(rounds.list_players(db_conn, a["match_session_id"]), b["id"])
    buttons = [btn.text() for btn in dialog.findChildren(QPushButton)]
    assert buttons[0] == "ب"
