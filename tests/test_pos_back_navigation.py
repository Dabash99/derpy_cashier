"""Part E: back-arrow navigation. Before this, the Cashier (POS) working
page's "back" always returned to this screen's own chooser, no matter
where it was entered from. Now it remembers which screen (Tables,
PlayStation, the dashboard's open-orders cards, or this screen's own
chooser) it was navigated in FROM, and the arrow button / the existing
"رجوع" button / Esc all return there instead -- falling back to the POS
chooser if the remembered origin is no longer a screen MainWindow has
built.

Follows the real-MainWindow-wiring test pattern in
tests/test_new_invoice_flow.py (drive the actual signals Tables/
PlayStation/dashboard emit, rather than re-testing those screens' own
internal logic) instead of reaching into private navigation state where
a public entry point already exists.
"""
from __future__ import annotations

from PySide2.QtCore import QEvent, Qt
from PySide2.QtGui import QKeyEvent
from PySide2.QtWidgets import QApplication, QDialog, QLineEdit

from derby.core.db import orders_repo, ps_devices_repo, tables_repo, users_repo
from derby.features.shell.idle_filter import IdleTimer
from derby.features.shell.main_window import MainWindow


def _owner(db_conn):
    user_id = users_repo.create_user(db_conn, "Owner", users_repo.ROLE_OWNER, "1111")
    return users_repo.get_user(db_conn, user_id)


def _cashier(db_conn):
    user_id = users_repo.create_user(db_conn, "Cashier", users_repo.ROLE_CASHIER, "2222")
    return users_repo.get_user(db_conn, user_id)


def _press_escape(window) -> None:
    window.keyPressEvent(QKeyEvent(QEvent.KeyPress, Qt.Key_Escape, Qt.NoModifier))


# --- the arrow button is present, alongside (not instead of) "رجوع" --------


def test_pos_working_page_has_a_back_arrow_button_alongside_the_text_button(qapp, db_conn, tmp_path):
    owner = _owner(db_conn)
    window = MainWindow(db_conn, owner, IdleTimer(), tmp_path / "test_derby.db")
    pos_screen = window._screens["pos"]
    table = tables_repo.list_tables(db_conn)[0]

    pos_screen.open_table(table["id"])

    button = pos_screen._back_arrow_button
    # Icon-only (the old literal "→" text glyph was replaced by a
    # rendered icon asset, see derby/core/theme/icons.py) and square --
    # a bare-text QPushButton with no explicit width turns tall/narrow,
    # not a proper icon button.
    assert button.text() == ""
    assert not button.icon().isNull()
    assert button.property("variant") == "iconSquare"
    assert button.sizeHint().width() == button.sizeHint().height()
    assert button.toolTip() != ""


# --- each origin round-trips back to itself, owner and cashier alike -------


def test_back_from_tables_returns_to_tables_with_sidebar_highlighted(qapp, db_conn, tmp_path):
    owner = _owner(db_conn)
    window = MainWindow(db_conn, owner, IdleTimer(), tmp_path / "test_derby.db")
    table = tables_repo.list_tables(db_conn)[0]

    window._screens["tables"].table_selected.emit(table["id"])
    assert window._content_stack.currentWidget() is window._screens["pos"]

    window._screens["pos"].go_back()

    assert window._content_stack.currentWidget() is window._screens["tables"]
    assert window._sidebar._buttons["tables"].property("active") == "true"
    assert window._sidebar._buttons["pos"].property("active") == "false"


def test_back_from_an_existing_table_order_also_returns_to_tables(qapp, db_conn, tmp_path):
    owner = _owner(db_conn)
    window = MainWindow(db_conn, owner, IdleTimer(), tmp_path / "test_derby.db")
    table = tables_repo.list_tables(db_conn)[0]
    order_id = orders_repo.create_order(db_conn, table["id"], owner["id"])

    window._screens["tables"].order_opened.emit(order_id)
    assert window._content_stack.currentWidget() is window._screens["pos"]

    window._screens["pos"].go_back()

    assert window._content_stack.currentWidget() is window._screens["tables"]


def test_back_from_playstation_returns_to_playstation_with_sidebar_highlighted(qapp, db_conn, tmp_path):
    owner = _owner(db_conn)
    window = MainWindow(db_conn, owner, IdleTimer(), tmp_path / "test_derby.db")
    device = ps_devices_repo.list_devices(db_conn)[0]
    ps_devices_repo.set_rates(db_conn, device["id"], 4000, 6000)
    order_id = orders_repo.create_order(db_conn, None, owner["id"], device_id=device["id"])

    window._screens["playstation"].order_opened.emit(order_id)
    assert window._content_stack.currentWidget() is window._screens["pos"]

    window._screens["pos"].go_back()

    assert window._content_stack.currentWidget() is window._screens["playstation"]
    assert window._sidebar._buttons["playstation"].property("active") == "true"


def test_back_from_a_dashboard_open_order_card_returns_to_dashboard(qapp, db_conn, tmp_path):
    owner = _owner(db_conn)
    window = MainWindow(db_conn, owner, IdleTimer(), tmp_path / "test_derby.db")
    table = tables_repo.list_tables(db_conn)[0]
    order_id = orders_repo.create_order(db_conn, table["id"], owner["id"])

    window._screens["daily_stats"].order_opened.emit(order_id)
    assert window._content_stack.currentWidget() is window._screens["pos"]

    window._screens["pos"].go_back()

    assert window._content_stack.currentWidget() is window._screens["daily_stats"]
    assert window._sidebar._buttons["daily_stats"].property("active") == "true"


def test_back_from_a_dashboard_new_takeaway_also_returns_to_dashboard(qapp, db_conn, tmp_path):
    owner = _owner(db_conn)
    window = MainWindow(db_conn, owner, IdleTimer(), tmp_path / "test_derby.db")

    window._screens["daily_stats"].takeaway_requested.emit("")
    assert window._content_stack.currentWidget() is window._screens["pos"]

    window._screens["pos"].go_back()

    assert window._content_stack.currentWidget() is window._screens["daily_stats"]


def test_back_behaviour_is_identical_for_cashier_role(qapp, db_conn, tmp_path):
    _owner(db_conn)  # tables/devices are seeded regardless of who creates the window
    cashier = _cashier(db_conn)
    window = MainWindow(db_conn, cashier, IdleTimer(), tmp_path / "test_derby.db")
    table = tables_repo.list_tables(db_conn)[0]

    window._screens["tables"].table_selected.emit(table["id"])
    window._screens["pos"].go_back()

    assert window._content_stack.currentWidget() is window._screens["tables"]
    assert window._sidebar._buttons["tables"].property("active") == "true"


def test_back_from_pos_own_chooser_stays_on_the_pos_chooser(qapp, db_conn, tmp_path):
    """Entered directly from the sidebar, with no remembered origin --
    the pre-existing behaviour this feature must not change."""
    owner = _owner(db_conn)
    window = MainWindow(db_conn, owner, IdleTimer(), tmp_path / "test_derby.db")
    window._on_navigate("pos")
    pos_screen = window._screens["pos"]
    table = tables_repo.list_tables(db_conn)[0]

    pos_screen._on_start_table(table["id"])  # the chooser grid's own click handler
    pos_screen.go_back()

    assert window._content_stack.currentWidget() is pos_screen
    assert pos_screen._stack.currentWidget() is pos_screen._chooser_page


# --- origin-stack fallback ---------------------------------------------------


def test_back_falls_back_to_pos_chooser_when_the_remembered_origin_is_gone(qapp, db_conn, tmp_path):
    """Simulates the origin screen having become invalid (e.g. the table/
    device it pointed at was deleted or deactivated and MainWindow no
    longer has that section built) -- back must not crash or strand the
    user on a blank/wrong screen, it must fall back to the POS chooser,
    which PosScreen has already shown itself by construction."""
    owner = _owner(db_conn)
    window = MainWindow(db_conn, owner, IdleTimer(), tmp_path / "test_derby.db")
    table = tables_repo.list_tables(db_conn)[0]
    pos_screen = window._screens["pos"]

    pos_screen.open_table(table["id"], came_from="tables")
    window._on_navigate("pos")
    # Simulate the remembered origin screen no longer existing.
    del window._screens["tables"]

    pos_screen.go_back()

    assert window._content_stack.currentWidget() is pos_screen
    assert pos_screen._stack.currentWidget() is pos_screen._chooser_page


def test_back_clears_the_remembered_origin_so_it_does_not_leak_into_the_next_visit(qapp, db_conn, tmp_path):
    owner = _owner(db_conn)
    window = MainWindow(db_conn, owner, IdleTimer(), tmp_path / "test_derby.db")
    pos_screen = window._screens["pos"]
    table = tables_repo.list_tables(db_conn)[0]

    pos_screen.open_table(table["id"], came_from="tables")
    assert pos_screen._came_from == "tables"

    pos_screen.go_back()
    assert pos_screen._came_from is None

    # Re-entering through this screen's own chooser (no came_from) must
    # not resurrect the previous visit's remembered origin.
    pos_screen._on_start_table(table["id"])
    assert pos_screen._came_from is None


def test_back_after_a_successful_pay_also_returns_to_the_remembered_origin(qapp, db_conn, tmp_path):
    """_on_pay_requested()/_on_cancel_requested() fall through to the same
    _on_back_to_chooser() an explicit back press uses -- this is what
    "clear it correctly after pay/cancel" means: paying/cancelling an
    order opened from Tables returns to Tables, not always to the POS
    chooser like before."""
    owner = _owner(db_conn)
    window = MainWindow(db_conn, owner, IdleTimer(), tmp_path / "test_derby.db")
    table = tables_repo.list_tables(db_conn)[0]
    pos_screen = window._screens["pos"]

    window._screens["tables"].table_selected.emit(table["id"])
    assert pos_screen._came_from == "tables"

    # Exercises the exact method _on_pay_requested()/_on_cancel_requested()
    # call on success, without driving the full PaymentDialog UI.
    pos_screen._on_back_to_chooser()

    assert window._content_stack.currentWidget() is window._screens["tables"]
    assert pos_screen._came_from is None


# --- leave_screen()'s empty-pending-order sweep is unchanged ---------------


def test_go_back_still_sweeps_an_empty_pending_order_like_before(qapp, db_conn, tmp_path):
    owner = _owner(db_conn)
    window = MainWindow(db_conn, owner, IdleTimer(), tmp_path / "test_derby.db")
    pos_screen = window._screens["pos"]

    pos_screen.start_takeaway_pending("مسودة فاضية", came_from="tables")
    order_id = pos_screen._materialize_pending_order()
    assert orders_repo.get_order(db_conn, order_id) is not None

    pos_screen.go_back()

    assert orders_repo.list_open_takeaway_orders(db_conn) == []
    assert window._content_stack.currentWidget() is window._screens["tables"]


# --- Esc = back, with the stated guards --------------------------------------


def test_escape_triggers_back_from_the_pos_working_page(qapp, db_conn, tmp_path):
    owner = _owner(db_conn)
    window = MainWindow(db_conn, owner, IdleTimer(), tmp_path / "test_derby.db")
    table = tables_repo.list_tables(db_conn)[0]

    window._screens["tables"].table_selected.emit(table["id"])
    assert window._content_stack.currentWidget() is window._screens["pos"]

    _press_escape(window)

    assert window._content_stack.currentWidget() is window._screens["tables"]


def test_escape_does_nothing_on_the_pos_chooser_page_itself(qapp, db_conn, tmp_path):
    owner = _owner(db_conn)
    window = MainWindow(db_conn, owner, IdleTimer(), tmp_path / "test_derby.db")
    window._on_navigate("pos")

    _press_escape(window)

    assert window._content_stack.currentWidget() is window._screens["pos"]
    assert window._screens["pos"]._stack.currentWidget() is window._screens["pos"]._chooser_page


def test_escape_does_nothing_on_other_screens(qapp, db_conn, tmp_path):
    owner = _owner(db_conn)
    window = MainWindow(db_conn, owner, IdleTimer(), tmp_path / "test_derby.db")
    window._on_navigate("tables")

    _press_escape(window)

    assert window._content_stack.currentWidget() is window._screens["tables"]


def test_escape_does_not_fire_while_a_modal_dialog_is_open(qapp, db_conn, tmp_path):
    """Must not steal Esc from an open QDialog's own cancel behaviour."""
    owner = _owner(db_conn)
    window = MainWindow(db_conn, owner, IdleTimer(), tmp_path / "test_derby.db")
    table = tables_repo.list_tables(db_conn)[0]
    window._screens["tables"].table_selected.emit(table["id"])

    dialog = QDialog(window)
    dialog.setModal(True)
    dialog.show()
    qapp.processEvents()
    try:
        assert QApplication.activeModalWidget() is dialog
        _press_escape(window)
        assert window._content_stack.currentWidget() is window._screens["pos"]
    finally:
        dialog.close()
        qapp.processEvents()


def test_escape_does_not_fire_while_a_text_field_has_focus(qapp, db_conn, tmp_path, monkeypatch):
    """Must not steal Esc from a text field being edited."""
    owner = _owner(db_conn)
    window = MainWindow(db_conn, owner, IdleTimer(), tmp_path / "test_derby.db")
    table = tables_repo.list_tables(db_conn)[0]
    window._screens["tables"].table_selected.emit(table["id"])

    # QApplication.focusWidget() does not reflect setFocus() under the
    # offscreen platform used for tests (no window manager ever marks any
    # window "active") -- monkeypatch it directly to exercise the guard
    # rather than relying on real focus plumbing that can't be driven here.
    field = QLineEdit()
    monkeypatch.setattr(QApplication, "focusWidget", staticmethod(lambda: field))

    _press_escape(window)

    assert window._content_stack.currentWidget() is window._screens["pos"]
