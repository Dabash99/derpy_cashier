"""Regression tests for the "SQLite objects created in a thread can only
be used in that thread" bug: a screen's csv_fn/xlsx_fn closure read
self._conn directly, so the moment ExportPanel ran it on ExportWorker's
background QThread, sqlite3 raised a cross-thread ProgrammingError.

Every test here drives the REAL screen -> the REAL ExportPanel -> the
REAL ExportWorker QThread, against a real on-disk db_conn created on the
main (pytest) thread -- exactly the shape of the original bug report, not
just a call into export_service with already-plain data (see
tests/test_export_service.py and tests/test_phase9_export.py for that
narrower kind of test). Under the pre-fix code, each of these would have
failed: the export file is never created in time (or at all) and the
panel's status label shows ar.EXPORT_FAILED after the worker's
finished_error fires, because the sqlite3.Connection object used inside
the lambda belongs to the main thread, not the worker thread it actually
ran on.
"""
from __future__ import annotations

from pathlib import Path

import pytest
from PySide2.QtWidgets import QApplication, QFileDialog

from derby.core.db import users_repo
from derby.core.i18n import ar
from derby.core.utils import error_log
from derby.features.audit.audit_log_screen import AuditLogScreen
from derby.features.employees.payroll_panel import PayrollPanel
from derby.features.expenses.expenses_screen import ExpensesScreen
from derby.features.inventory import drawer_service, stock_service
from derby.features.inventory.drawer_screen import DrawerScreen
from derby.features.inventory.inventory_screen import InventoryScreen
from derby.features.reports.reports_screen import ReportsScreen


@pytest.fixture(autouse=True)
def _reset_error_logger():
    error_log.reset_logger_for_tests()
    yield
    error_log.reset_logger_for_tests()


def _flush_events(times=20):
    for _ in range(times):
        QApplication.processEvents()


def _owner(db_conn):
    user_id = users_repo.create_user(db_conn, "Owner", users_repo.ROLE_OWNER, "1111")
    return users_repo.get_user(db_conn, user_id)


def _export_and_wait(panel, extension: str, target: Path, monkeypatch) -> None:
    monkeypatch.setattr(QFileDialog, "getSaveFileName", staticmethod(lambda *a, **k: (str(target), "")))
    panel._on_export_clicked(extension)
    if panel._worker is not None:
        assert panel._worker.wait(5000), "export worker did not finish in time"
    _flush_events()


def _assert_export_succeeded(panel, target: Path) -> None:
    status = panel._status_label.text()
    assert status != ar.EXPORT_FAILED, "export failed on its own worker thread: {0}".format(status)
    assert ar.EXPORT_SUCCESS.format(path="").split("{path}")[0] in status or "تم التصدير" in status
    assert target.exists() and target.stat().st_size > 0


# --- Reports (daily/monthly/custom) -----------------------------------------


def test_reports_screen_csv_and_xlsx_export_via_real_worker(qapp, db_conn, tmp_path, monkeypatch):
    owner = _owner(db_conn)
    screen = ReportsScreen(db_conn, owner)
    screen._daily_input.setText("2026-01-10")
    screen.reload()

    csv_target = tmp_path / "report.csv"
    _export_and_wait(screen._export_panel, "csv", csv_target, monkeypatch)
    _assert_export_succeeded(screen._export_panel, csv_target)

    xlsx_target = tmp_path / "report.xlsx"
    _export_and_wait(screen._export_panel, "xlsx", xlsx_target, monkeypatch)
    _assert_export_succeeded(screen._export_panel, xlsx_target)


def test_reports_screen_pdf_export_reads_self_conn_safely_on_gui_thread(qapp, db_conn, tmp_path, monkeypatch):
    # _export_pdf reads self._conn (settings_repo.get for the cafe name) --
    # only safe because ExportPanel runs pdf_fn synchronously on the main
    # thread, never on ExportWorker's background QThread.
    owner = _owner(db_conn)
    screen = ReportsScreen(db_conn, owner)
    screen._daily_input.setText("2026-01-10")
    screen.reload()

    pdf_target = tmp_path / "report.pdf"
    _export_and_wait(screen._export_panel, "pdf", pdf_target, monkeypatch)
    assert screen._export_panel._worker is None  # pdf never touches the worker thread
    _assert_export_succeeded(screen._export_panel, pdf_target)
    assert pdf_target.read_bytes().startswith(b"%PDF")


# --- Expenses ----------------------------------------------------------------


def test_expenses_screen_export_via_real_worker(qapp, db_conn, tmp_path, monkeypatch):
    from derby.core.db import expense_categories_repo, expenses_repo

    owner = _owner(db_conn)
    category_id = expense_categories_repo.list_categories(db_conn)[0]["id"]
    expenses_repo.create_expense(db_conn, category_id, 2000, "2026-01-10", "فاتورة كهرباء", owner["id"])

    screen = ExpensesScreen(db_conn, owner)
    screen._month_input.setText("2026-01")
    screen.reload()

    csv_target = tmp_path / "expenses.csv"
    _export_and_wait(screen._export_panel, "csv", csv_target, monkeypatch)
    _assert_export_succeeded(screen._export_panel, csv_target)
    assert "فاتورة كهرباء" in csv_target.read_text(encoding="utf-8-sig")

    xlsx_target = tmp_path / "expenses.xlsx"
    _export_and_wait(screen._export_panel, "xlsx", xlsx_target, monkeypatch)
    _assert_export_succeeded(screen._export_panel, xlsx_target)


# --- Inventory (stock, purchases) -------------------------------------------


def test_inventory_stock_export_via_real_worker(qapp, db_conn, tmp_path, monkeypatch):
    from derby.core.db import stock_items_repo

    owner = _owner(db_conn)
    stock_items_repo.create_stock_item(db_conn, "دقيق", "g", min_qty=500)

    screen = InventoryScreen(db_conn, owner)

    csv_target = tmp_path / "stock.csv"
    _export_and_wait(screen._stock_export_panel, "csv", csv_target, monkeypatch)
    _assert_export_succeeded(screen._stock_export_panel, csv_target)
    assert "دقيق" in csv_target.read_text(encoding="utf-8-sig")

    xlsx_target = tmp_path / "stock.xlsx"
    _export_and_wait(screen._stock_export_panel, "xlsx", xlsx_target, monkeypatch)
    _assert_export_succeeded(screen._stock_export_panel, xlsx_target)


def test_inventory_purchases_export_via_real_worker(qapp, db_conn, tmp_path, monkeypatch):
    from derby.core.db import stock_items_repo, suppliers_repo

    owner = _owner(db_conn)
    supplier_id = suppliers_repo.create_supplier(db_conn, "مورد الدقيق", None, None)
    flour_id = stock_items_repo.create_stock_item(db_conn, "دقيق", "g")
    stock_service.record_purchase(
        db_conn, supplier_id, "2026-01-01", [{"stock_item_id": flour_id, "qty": 100, "unit_cost_piasters": 10}], True, owner["id"]
    )

    screen = InventoryScreen(db_conn, owner)

    csv_target = tmp_path / "purchases.csv"
    _export_and_wait(screen._purchases_export_panel, "csv", csv_target, monkeypatch)
    _assert_export_succeeded(screen._purchases_export_panel, csv_target)
    assert "مورد الدقيق" in csv_target.read_text(encoding="utf-8-sig")

    xlsx_target = tmp_path / "purchases.xlsx"
    _export_and_wait(screen._purchases_export_panel, "xlsx", xlsx_target, monkeypatch)
    _assert_export_succeeded(screen._purchases_export_panel, xlsx_target)


# --- Drawer (ledger and counts) ----------------------------------------------


def test_drawer_screen_export_via_real_worker(qapp, db_conn, tmp_path, monkeypatch):
    owner = _owner(db_conn)
    drawer_service.open_drawer(db_conn, 5000, owner["id"])
    drawer_service.record_count(db_conn, 5000, owner["id"])

    screen = DrawerScreen(db_conn, owner)

    csv_target = tmp_path / "drawer.csv"
    _export_and_wait(screen._export_panel, "csv", csv_target, monkeypatch)
    _assert_export_succeeded(screen._export_panel, csv_target)
    text = csv_target.read_text(encoding="utf-8-sig")
    assert "سجل الحركة" in text and "سجل الجرد" in text

    xlsx_target = tmp_path / "drawer.xlsx"
    _export_and_wait(screen._export_panel, "xlsx", xlsx_target, monkeypatch)
    _assert_export_succeeded(screen._export_panel, xlsx_target)


# --- Audit log -----------------------------------------------------------


def test_audit_log_screen_export_via_real_worker(qapp, db_conn, tmp_path, monkeypatch):
    from derby.core import audit_service

    owner = _owner(db_conn)
    audit_service.log(db_conn, "login", user=owner, entity_type="user", entity_id=owner["id"], summary_ar="تسجيل دخول")

    screen = AuditLogScreen(db_conn, owner)

    csv_target = tmp_path / "audit.csv"
    _export_and_wait(screen._export_panel, "csv", csv_target, monkeypatch)
    _assert_export_succeeded(screen._export_panel, csv_target)
    assert "تسجيل دخول" in csv_target.read_text(encoding="utf-8-sig")

    xlsx_target = tmp_path / "audit.xlsx"
    _export_and_wait(screen._export_panel, "xlsx", xlsx_target, monkeypatch)
    _assert_export_succeeded(screen._export_panel, xlsx_target)


# --- Payroll -----------------------------------------------------------


def test_payroll_panel_export_via_real_worker(qapp, db_conn, tmp_path, monkeypatch):
    from derby.features.employees import employee_service

    owner = _owner(db_conn)
    employee_service.create_employee(db_conn, "أحمد", None, None, "monthly", 500000, owner)

    panel = PayrollPanel(db_conn, owner)

    csv_target = tmp_path / "payroll.csv"
    _export_and_wait(panel._export_panel, "csv", csv_target, monkeypatch)
    _assert_export_succeeded(panel._export_panel, csv_target)
    assert "أحمد" in csv_target.read_text(encoding="utf-8-sig")

    xlsx_target = tmp_path / "payroll.xlsx"
    _export_and_wait(panel._export_panel, "xlsx", xlsx_target, monkeypatch)
    _assert_export_succeeded(panel._export_panel, xlsx_target)
