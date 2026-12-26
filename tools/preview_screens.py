"""Dev-time ONLY visual check (Part A4). Builds each screen/dialog with
SYNTHETIC data (a throwaway temp SQLite DB seeded with fake Arabic rows
via the real repo/service layer -- same technique the GUI test suite
already uses, never real user data) under offscreen Qt, and saves a PNG
of each via widget.grab() to build/preview/ (gitignored). Not part of
the shipped app; never imports anything the shipped app doesn't already
use at runtime (no QtSvg here -- PNGs only).

Every path is explicit: a tmp directory this script creates itself, via
DERBY_DATA_DIR/DERBY_DOCS_DIR -- never %APPDATA%, never Documents\\Derby.

Usage:
    .venv\\Scripts\\python.exe tools\\preview_screens.py

Optional environment variables:
    PREVIEW_ONLY=auth_login_screen,shell_owner   only these labels
    PREVIEW_SIZE=1366x768                        window size for every grab
"""
from __future__ import annotations

import os
import sys
import tempfile
import traceback
from datetime import timedelta
from pathlib import Path

_work_dir = Path(tempfile.mkdtemp(prefix="derby_preview_"))
os.environ["DERBY_DATA_DIR"] = str(_work_dir / "appdata" / "Derby")
os.environ["DERBY_DOCS_DIR"] = str(_work_dir / "documents_derby" / "Derby")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

PROJECT_ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = PROJECT_ROOT / "build" / "preview"
sys.path.insert(0, str(PROJECT_ROOT))

from PySide2.QtCore import Qt  # noqa: E402
from PySide2.QtWidgets import QApplication  # noqa: E402

from derby.core.db import (  # noqa: E402
    addons_repo,
    categories_repo,
    expense_categories_repo,
    expenses_repo,
    orders_repo,
    products_repo,
    ps_devices_repo,
    settings_repo,
    tables_repo,
    users_repo,
)
from derby.core.db.connection import connect  # noqa: E402
from derby.core.db.migrations import run_pending_migrations  # noqa: E402
from derby.core.theme import dialog_style  # noqa: E402
from derby.core.theme.fonts import load_bundled_fonts  # noqa: E402
from derby.core.theme.stylesheet import build_stylesheet  # noqa: E402
from derby.features.audit.audit_log_screen import AuditLogScreen  # noqa: E402
from derby.features.auth.login_screen import LoginScreen  # noqa: E402
from derby.features.auth.setup_screen import SetupScreen  # noqa: E402
from derby.features.closing.closures_list_dialog import ClosuresListDialog  # noqa: E402
from derby.features.customers.customers_screen import CustomersScreen  # noqa: E402
from derby.features.dashboard.daily_stats_screen import DailyStatsScreen  # noqa: E402
from derby.features.expenses.expenses_screen import ExpensesScreen  # noqa: E402
from derby.features.expenses.expenses_service import today_business_date  # noqa: E402
from derby.features.inventory.drawer_screen import DrawerScreen  # noqa: E402
from derby.features.inventory.inventory_screen import InventoryScreen  # noqa: E402
from derby.features.menu.menu_screen import MenuScreen  # noqa: E402
from derby.features.playstation import ps_service  # noqa: E402
from derby.features.playstation.playstation_screen import PlaystationScreen  # noqa: E402
from derby.features.pos.addon_dialog import AddonDialog  # noqa: E402
from derby.features.pos.discount_dialog import DiscountDialog  # noqa: E402
from derby.features.pos.invoice_dialog import InvoiceDialog  # noqa: E402
from derby.features.pos.payment_dialog import PaymentDialog  # noqa: E402
from derby.features.pos.pos_screen import PosScreen  # noqa: E402
from derby.features.pos.sales_log_screen import SalesLogScreen  # noqa: E402
from derby.features.reports.reports_screen import ReportsScreen  # noqa: E402
from derby.features.settings.go_live_cleanup_dialog import GoLiveCleanupDialog  # noqa: E402
from derby.features.settings.settings_screen import SettingsScreen  # noqa: E402
from derby.features.shell.idle_filter import IdleTimer  # noqa: E402
from derby.features.shell.main_window import MainWindow  # noqa: E402
from derby.features.shifts.shifts_employees_screen import ShiftsEmployeesScreen  # noqa: E402
from derby.features.supplies.supplies_screen import SuppliesScreen  # noqa: E402
from derby.features.tables.move_order_dialog import MoveOrderDialog  # noqa: E402
from derby.features.tables.tables_screen import TablesScreen  # noqa: E402

FAILURES = []
ATTEMPTED = []


def _seed(conn) -> dict:
    settings_repo.ensure_defaults(conn)
    settings_repo.set_value(conn, "cafe_name", "ديربي")

    owner_id = users_repo.create_user(conn, "محمد المالك", users_repo.ROLE_OWNER, "1111")
    cashier_id = users_repo.create_user(conn, "أحمد الكاشير", users_repo.ROLE_CASHIER, "2222")

    drinks_id = categories_repo.create_category(conn, "مشروبات ساخنة")
    categories_repo.create_category(conn, "مشروبات باردة")
    coffee_id = products_repo.create_product(conn, drinks_id, "قهوة تركي", "", 2500)
    products_repo.create_product(conn, drinks_id, "كابتشينو", "", 3500)
    products_repo.create_product(conn, drinks_id, "اسم منتج طويل جدًا جدًا يتجاوز العرض المتاح للبطاقة", "", 4000)
    longest_id = products_repo.create_product(conn, drinks_id, "آيس أمريكان كوفي حليب", "Iced American Coffee Milk", 4500)
    conn.execute("UPDATE products SET needs_price_review = 1 WHERE id = ?", (longest_id,))
    conn.commit()
    addon_group = addons_repo.create_group(conn, "الحجم")
    addons_repo.create_addon(conn, addon_group, "كبير", 500)
    addons_repo.set_product_addon_groups(conn, coffee_id, [addon_group])

    # A busy table: open an order on the first table (tables themselves
    # are already seeded by migrations).
    table = tables_repo.list_tables(conn, active_only=True)[0]
    busy_order_id = orders_repo.create_order(conn, table["id"], cashier_id)
    orders_repo.create_order_item(conn, busy_order_id, "product", coffee_id, "قهوة تركي", 2500, 2, 5000)
    orders_repo.update_order_totals(conn, busy_order_id, 5000, 0, 5000)

    # A paid order, for sales log / reports / invoice preview.
    paid_order_id = orders_repo.create_order(conn, None, cashier_id)
    orders_repo.create_order_item(conn, paid_order_id, "product", coffee_id, "قهوة تركي", 2500, 1, 2500)
    orders_repo.update_order_totals(conn, paid_order_id, 2500, 0, 2500)
    invoice_no = orders_repo.next_invoice_no(conn)
    today = today_business_date(conn).isoformat()
    orders_repo.mark_order_paid(conn, paid_order_id, invoice_no, owner_id, today, "cash")

    # A running PlayStation session.
    device = ps_devices_repo.list_devices(conn)[0]
    ps_devices_repo.set_rates(conn, device["id"], 4000, 6000)
    ps_service.start_session(conn, device["id"], "single", owner_id)

    expense_category = expense_categories_repo.list_categories(conn)[0]
    expenses_repo.create_expense(conn, expense_category["id"], 15000, today, "فاتورة كهرباء", owner_id)

    from derby.features.supplies import supplies_service

    supplies_service.add_supply(conn, "سكر", "كيلوجرامين", supplies_service.PRIORITY_URGENT, None, owner_id)
    bought = supplies_service.add_supply(conn, "فناجين قهوة", "٢٤ قطعة", supplies_service.PRIORITY_NORMAL, None, owner_id)
    supplies_service.mark_bought(conn, bought["id"], owner_id)

    from derby.core.db import day_closures_repo

    # Only the last one stays unsent -- several unsent rows at once would
    # make the ClosingBannerWidget preview (and every screen under it,
    # since it sits above the sidebar/content) unrealistically tall; the
    # closures-list dialog still gets all 4 as history.
    for day_index in range(4):
        closure_id = day_closures_repo.create_closure(
            conn, "2026-01-0{0}".format(day_index + 1), "auto", "تقرير تجريبي", 3, 5000, 1000, 4000, 0, 0
        )
        if day_index < 3:
            day_closures_repo.mark_sent(conn, closure_id, owner_id)

    from derby.features.inventory import drawer_service

    drawer_service.open_drawer(conn, 50000, owner_id)
    drawer_service.record_deposit(conn, 20000, "إيداع تجريبي", owner_id)
    drawer_service.record_withdrawal(conn, 5000, "سحب تجريبي", owner_id)

    return {
        "owner_id": owner_id,
        "cashier_id": cashier_id,
        "paid_order_id": paid_order_id,
        "busy_order_id": busy_order_id,
        "table_id": table["id"],
        "coffee_id": coffee_id,
    }


def _wanted(label: str) -> bool:
    only = os.environ.get("PREVIEW_ONLY", "").strip()
    return not only or label in [item.strip() for item in only.split(",")]


def _size_override(default):
    text = os.environ.get("PREVIEW_SIZE", "").strip()
    if not text:
        return default
    width, height = text.lower().split("x")
    return (int(width), int(height))


def _save(widget, name: str, size=(1100, 720)) -> None:
    size = _size_override(size)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    widget.resize(*size)
    widget.show()
    app = QApplication.instance()
    for _ in range(50):
        app.processEvents()
    widget.repaint()
    for _ in range(20):
        app.processEvents()
    pixmap = widget.grab()
    path = OUT_DIR / "{0}.png".format(name)
    pixmap.save(str(path), "PNG")
    print("wrote {0} ({1}x{2})".format(path.relative_to(PROJECT_ROOT), pixmap.width(), pixmap.height()))
    widget.close()


def _ps_prepaid_pages(conn, owner):
    """PlayStation screen with a running prepaid timer on the second device,
    then (after back-dating the timer) an expired one."""
    from derby.core.utils.time_utils import utc_now

    device = ps_devices_repo.list_devices(conn)[1]
    ps_devices_repo.set_rates(conn, device["id"], 4000, 6000)
    ps_service.start_prepaid_session(conn, device["id"], "single", 3000, "cash", owner)
    _save(PlaystationScreen(conn, owner), "playstation_prepaid_running", size=(1126, 768))
    long_ago = (utc_now() - timedelta(hours=3)).strftime("%Y-%m-%dT%H:%M:%S.%f+00:00")
    conn.execute("UPDATE ps_prepaid_timers SET started_at_utc = ? WHERE device_id = ?", (long_ago, device["id"]))
    conn.commit()
    return PlaystationScreen(conn, owner)


def _pos_working_page(conn, user, ids):
    screen = PosScreen(conn, user)
    screen.open_order(ids["busy_order_id"])
    return screen


def _states_gallery():
    """Loading skeleton + error banner + empty state + toast (Figma S/ states)."""
    from PySide2.QtWidgets import QVBoxLayout, QWidget

    from derby.core.components.banner import TONE_ERROR, Banner
    from derby.core.components.empty_state import EmptyState
    from derby.core.components.skeleton import LoadingSkeleton
    from derby.core.components.toast import Toast

    page = QWidget()
    layout = QVBoxLayout(page)
    layout.setContentsMargins(24, 24, 24, 24)
    layout.setSpacing(16)
    error = Banner("تعذّر تحميل البيانات", TONE_ERROR)
    error.add_action("إعادة المحاولة", lambda: None)
    layout.addWidget(error)
    layout.addWidget(LoadingSkeleton(), 1)
    layout.addWidget(EmptyState("لا توجد بيانات"))
    page.toast = Toast(page)
    page.toast.show_message("تم حفظ الطلب", duration_ms=60000)
    return page


def _tab_page(build_fn, index: int):
    """Screen with the given tab page selected (tab pages T/ and U/ in Figma)."""
    from PySide2.QtWidgets import QTabWidget

    screen = build_fn()
    tabs = screen.findChildren(QTabWidget)
    tabs[0].setCurrentIndex(index)
    return screen


def _try(label: str, build_fn) -> None:
    if not _wanted(label):
        return
    ATTEMPTED.append(label)
    try:
        widget = build_fn()
        if widget is not None:
            _save(widget, label)
    except Exception:
        FAILURES.append(label)
        print("FAILED: {0}".format(label))
        traceback.print_exc()


def _try_shell_chrome(label_prefix: str, conn, user, db_path) -> None:
    """Grabs the full MainWindow (header + sidebar + active screen). An
    earlier version of this function worked around header/sidebar text
    going missing in a full-window grab by saving those two sub-widgets
    separately instead, and assumed it was an offscreen-compositor
    limitation -- it was not: Header/Sidebar are plain QWidget containers
    styled only via QSS, and Qt never paints a plain QWidget's
    background-color unless Qt.WA_StyledBackground is set (see
    derby/core/theme/styled.py). Fixed at the source, so the whole
    window can be grabbed directly now."""
    if not _wanted(label_prefix):
        return
    ATTEMPTED.append(label_prefix)
    try:
        app = QApplication.instance()
        mw = MainWindow(conn, user, IdleTimer(), db_path)
        mw.resize(1100, 720)
        mw.show()
        for _ in range(30):
            app.processEvents()
        _save(mw, label_prefix, size=(1100, 720))
    except Exception:
        FAILURES.append(label_prefix)
        print("FAILED: {0}".format(label_prefix))
        traceback.print_exc()


def main() -> int:
    app = QApplication.instance() or QApplication([])
    load_bundled_fonts()
    app.setLayoutDirection(Qt.RightToLeft)
    app.setStyleSheet(build_stylesheet())
    app._dialog_spacing_filter = dialog_style.install(app)

    db_path = _work_dir / "preview.db"
    conn = connect(db_path)
    run_pending_migrations(conn)
    ids = _seed(conn)
    owner = users_repo.get_user(conn, ids["owner_id"])
    cashier = users_repo.get_user(conn, ids["cashier_id"])

    # Empty-db setup screen (first run) uses its own connection.
    empty_db_path = _work_dir / "empty.db"
    empty_conn = connect(empty_db_path)
    run_pending_migrations(empty_conn)
    settings_repo.ensure_defaults(empty_conn)
    _try("auth_setup_screen", lambda: SetupScreen(empty_conn))

    _try("auth_login_screen", lambda: LoginScreen(conn))
    _try_shell_chrome("shell_owner", conn, owner, db_path)
    _try_shell_chrome("shell_cashier", conn, cashier, db_path)
    _try("pos_screen", lambda: PosScreen(conn, cashier))
    _try("pos_working", lambda: _pos_working_page(conn, cashier, ids))
    _try("tables_screen", lambda: TablesScreen(conn, owner))
    _try("playstation_screen", lambda: PlaystationScreen(conn, owner))
    _try("playstation_prepaid_expired", lambda: _ps_prepaid_pages(conn, owner))
    # The artificial 60-character product (for the POS card preview) would
    # dominate the menu table widths; hide it for this one screen.
    conn.execute("UPDATE products SET is_active = 0 WHERE name_ar LIKE 'اسم منتج طويل%'")
    conn.commit()
    _try("menu_screen", lambda: MenuScreen(conn, owner))
    conn.execute("UPDATE products SET is_active = 1 WHERE name_ar LIKE 'اسم منتج طويل%'")
    conn.commit()
    _try("expenses_screen", lambda: ExpensesScreen(conn, owner))
    _try("reports_screen", lambda: ReportsScreen(conn, owner))
    _try("sales_log_screen", lambda: SalesLogScreen(conn, owner))
    _try("settings_screen", lambda: SettingsScreen(conn, owner, db_path))
    _try("drawer_screen_owner", lambda: DrawerScreen(conn, owner))
    _try("drawer_screen_cashier", lambda: DrawerScreen(conn, cashier))
    _try("customers_screen", lambda: CustomersScreen(conn, owner))
    _try("shifts_employees_screen", lambda: ShiftsEmployeesScreen(conn, owner))
    _try("inventory_screen", lambda: InventoryScreen(conn, owner))
    _try("audit_log_screen", lambda: AuditLogScreen(conn, owner))
    _try("supplies_screen", lambda: SuppliesScreen(conn, owner))
    _try("daily_stats_screen_owner", lambda: DailyStatsScreen(conn, owner))
    _try("daily_stats_screen_cashier", lambda: DailyStatsScreen(conn, cashier))
    _try("invoice_dialog", lambda: InvoiceDialog(conn, ids["paid_order_id"], is_copy=False))
    _try("payment_dialog", lambda: PaymentDialog(conn, orders_repo.get_order(conn, ids["paid_order_id"]), owner))
    _try("discount_dialog", lambda: DiscountDialog(conn, ids["busy_order_id"], owner))
    _try("addon_dialog", lambda: AddonDialog(conn, ids["coffee_id"], "قهوة تركي"))
    _try("move_order_dialog", lambda: MoveOrderDialog(conn, ids["busy_order_id"], owner))
    _try("go_live_cleanup_dialog", lambda: GoLiveCleanupDialog(conn, owner, db_path))
    _try("closures_list_dialog", lambda: ClosuresListDialog(conn, owner, db_path))

    from derby.features.expenses.expense_dialog import ExpenseDialog
    from derby.features.inventory.drawer_dialogs import DepositDialog

    _try("deposit_dialog", lambda: DepositDialog(conn, owner))
    _try("expense_dialog", lambda: ExpenseDialog(conn, owner))
    _try("states_gallery", _states_gallery)
    tab_pages = [
        ("tab_tables_manage", lambda: TablesScreen(conn, owner), 1),
        ("tab_ps_manage", lambda: PlaystationScreen(conn, owner), 1),
        ("tab_menu_addons", lambda: MenuScreen(conn, owner), 1),
        ("tab_expenses_types", lambda: ExpensesScreen(conn, owner), 1),
        ("tab_expenses_recurring", lambda: ExpensesScreen(conn, owner), 2),
        ("tab_inventory_purchases", lambda: InventoryScreen(conn, owner), 1),
        ("tab_inventory_suppliers", lambda: InventoryScreen(conn, owner), 2),
        ("tab_shifts_history", lambda: ShiftsEmployeesScreen(conn, owner), 1),
        ("tab_shifts_attendance", lambda: ShiftsEmployeesScreen(conn, owner), 2),
        ("tab_shifts_employees", lambda: ShiftsEmployeesScreen(conn, owner), 3),
        ("tab_shifts_payroll", lambda: ShiftsEmployeesScreen(conn, owner), 4),
        ("tab_settings_users", lambda: SettingsScreen(conn, owner, db_path), 1),
        ("tab_settings_updates", lambda: SettingsScreen(conn, owner, db_path), 2),
        ("tab_settings_backup", lambda: SettingsScreen(conn, owner, db_path), 3),
        ("tab_settings_extras", lambda: SettingsScreen(conn, owner, db_path), 4),
        ("tab_settings_about", lambda: SettingsScreen(conn, owner, db_path), 5),
        ("tab_settings_advanced", lambda: SettingsScreen(conn, owner, db_path), 6),
    ]
    for tab_label, factory, tab_index in tab_pages:
        _try(tab_label, lambda factory=factory, tab_index=tab_index: _tab_page(factory, tab_index))

    conn.close()
    empty_conn.close()

    print()
    print("Screens attempted: {0}, failed: {1}".format(len(ATTEMPTED), len(FAILURES)))
    if FAILURES:
        print("Failed: {0}".format(", ".join(FAILURES)))
    print("Preview dir: {0}".format(OUT_DIR))
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
