"""Offscreen, multi-resolution/DPI screenshot harness for every
top-level screen and the app's main dialogs -- a visual-QA aid, not an
automated test: it writes PNGs under snapshots/ for a human (or Claude)
to actually look at and judge. Never touches the real database:
DERBY_DATA_DIR is pointed at a fresh temporary directory, seeded with
synthetic data, for the lifetime of each worker process.

Qt reads QT_QPA_PLATFORM and QT_SCALE_FACTOR once, when the platform
plugin loads -- before any QApplication exists -- so a single process
cannot render more than one DPI. This script is its own driver: with no
--_worker-dpi flag it just spawns itself once per --dpi value (each
with its own QT_SCALE_FACTOR env var) and each spawned worker renders
every --sizes value for every screen/dialog under that one DPI.

File name: <screen>_<w>x<h>_<dpi>.png (dpi written as e.g. "100",
"125", "150"). Console output is English, per tools/*.py convention.

Usage:
    .venv\\Scripts\\python.exe tools\\ui_snapshots.py
    .venv\\Scripts\\python.exe tools\\ui_snapshots.py --only pos,tables --sizes 1366x768 --dpi 1.0
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

DEFAULT_SIZES = ["1024x768", "1366x768", "1600x900", "1920x1080"]
DEFAULT_DPIS = ["1.0", "1.25", "1.5"]


def _parse_size(text: str):
    width, height = text.lower().split("x")
    return int(width), int(height)


def _dpi_label(dpi_text: str) -> str:
    return str(int(round(float(dpi_text) * 100)))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sizes", default=",".join(DEFAULT_SIZES), help="comma-separated WxH list")
    parser.add_argument("--dpi", default=",".join(DEFAULT_DPIS), help="comma-separated scale-factor list")
    parser.add_argument("--out", default=str(ROOT / "snapshots"), help="output directory")
    parser.add_argument("--only", default="", help="comma-separated screen/dialog names to limit to")
    parser.add_argument("--_worker-dpi", dest="worker_dpi", default=None, help=argparse.SUPPRESS)
    args = parser.parse_args()

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    if args.worker_dpi is None:
        dpis = [item.strip() for item in args.dpi.split(",") if item.strip()]
        for dpi in dpis:
            env = dict(os.environ)
            env["QT_QPA_PLATFORM"] = "offscreen"
            env["QT_SCALE_FACTOR"] = dpi
            print("Rendering at DPI {0}% ...".format(_dpi_label(dpi)))
            cmd = [
                sys.executable, str(Path(__file__).resolve()),
                "--sizes", args.sizes, "--out", args.out, "--only", args.only,
                "--_worker-dpi", dpi,
            ]
            result = subprocess.run(cmd, env=env)
            if result.returncode != 0:
                print("Failed at DPI {0}% (exit code {1})".format(_dpi_label(dpi), result.returncode))
                return result.returncode
        print("All done. Images written to {0}".format(out_dir))
        return 0

    return _run_worker(args, out_dir)


def _run_worker(args, out_dir: Path) -> int:
    sizes = [_parse_size(item.strip()) for item in args.sizes.split(",") if item.strip()]
    only = {item.strip() for item in args.only.split(",") if item.strip()}
    dpi_label = _dpi_label(args.worker_dpi)

    tmp_data_dir = Path(tempfile.mkdtemp(prefix="derby_snapshots_"))
    os.environ["DERBY_DATA_DIR"] = str(tmp_data_dir)

    from PySide2.QtCore import Qt
    from PySide2.QtGui import QFont
    from PySide2.QtWidgets import QApplication

    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)
    app = QApplication([sys.argv[0]])
    app.setLayoutDirection(Qt.RightToLeft)

    from derby.core.theme.fonts import CAIRO_FAMILY, load_bundled_fonts
    from derby.core.theme.stylesheet import build_stylesheet

    load_bundled_fonts()
    app.setFont(QFont(CAIRO_FAMILY, 10))
    app.setStyleSheet(build_stylesheet())

    from derby.core.db import settings_repo
    from derby.core.db.connection import connect
    from derby.core.db.migrations import run_pending_migrations
    from derby.core.utils.paths import database_path

    db_path = database_path()
    conn = connect(db_path)
    run_pending_migrations(conn)
    settings_repo.ensure_defaults(conn)

    owner, _cashier = _seed_everything(conn)

    count = 0
    count += _snapshot_main_screens(app, conn, db_path, owner, sizes, out_dir, dpi_label, only)
    count += _snapshot_dialogs(app, conn, db_path, owner, sizes, out_dir, dpi_label, only)
    print("DPI {0}%: wrote {1} images".format(dpi_label, count))
    return 0


# --- synthetic data, broad enough to populate every screen -----------------

def _seed_everything(conn):
    from derby.core.db import (
        addons_repo,
        categories_repo,
        customers_repo,
        employees_repo,
        expense_categories_repo,
        orders_repo,
        products_repo,
        ps_devices_repo,
        stock_items_repo,
        users_repo,
    )
    from derby.features.expenses import expenses_service
    from derby.features.inventory import stock_service
    from derby.features.supplies import supplies_service

    owner_id = users_repo.create_user(conn, "صاحب المحل", users_repo.ROLE_OWNER, "1111")
    cashier_id = users_repo.create_user(conn, "كاشير تجربة", users_repo.ROLE_CASHIER, "2222")
    owner = users_repo.get_user(conn, owner_id)
    cashier = users_repo.get_user(conn, cashier_id)

    category_id = categories_repo.create_category(conn, "مشروبات")
    categories_repo.create_category(conn, "مأكولات")
    product_id = products_repo.create_product(conn, category_id, "قهوة عربي طويلة الاسم جدًا للاختبار", "Arabic Coffee", 2500)
    group_id = addons_repo.create_group(conn, "الحجم", min_select=1, max_select=1)
    addons_repo.create_addon(conn, group_id, "كبير", 500)
    addons_repo.set_product_addon_groups(conn, product_id, [group_id])
    product_ids = [product_id]
    for name in ("كابتشينو", "شاي", "عصير برتقال", "كرواسون", "ساندويتش جبنة", "كيك شوكولاتة"):
        product_ids.append(products_repo.create_product(conn, category_id, name, "", 1500))

    for device in ps_devices_repo.list_devices(conn):
        ps_devices_repo.set_rates(conn, device["id"], 4000, 6000)

    from derby.core.db import tables_repo
    tables_repo.create_table(conn, "ترابيزة إضافية ١")
    tables_repo.create_table(conn, "ترابيزة إضافية طويلة الاسم ٢")

    expense_category = expense_categories_repo.list_categories(conn)[0]
    today = expenses_service.today_business_date(conn)
    for description in ("فاتورة كهرباء طويلة النص جدًا للاختبار", "صيانة ماكينة القهوة", "شراء أكواب ورقية"):
        expenses_service.create_expense(conn, expense_category["id"], 15000, today, description, owner_id)

    stock_item_id = stock_items_repo.create_stock_item(conn, "سكر أبيض ناعم", "kg", min_qty=5)
    stock_service.record_purchase(
        conn, None, today.isoformat(), [{"stock_item_id": stock_item_id, "qty": 2.0, "unit_cost_piasters": 2500}],
        True, owner_id,
    )
    supplies_service.add_supply(conn, "فلاتر قهوة", "علبتين", supplies_service.PRIORITY_URGENT, "ملاحظة تجريبية", owner_id)

    for index in range(6):
        order_id = orders_repo.create_order(conn, None, owner_id)
        pid = product_ids[index % len(product_ids)]
        orders_repo.create_order_item(conn, order_id, "product", pid, "منتج تجربة", 2500, 1, 2500)
        orders_repo.update_order_totals(conn, order_id, 2500, 0, 2500)
        orders_repo.mark_order_paid(
            conn, order_id, orders_repo.next_invoice_no(conn), owner_id, today.isoformat(),
            "cash" if index % 2 == 0 else "instapay",
        )

    open_order_id = orders_repo.create_order(conn, None, owner_id)
    orders_repo.create_order_item(conn, open_order_id, "product", product_ids[0], "منتج تجربة", 2500, 1, 2500)
    orders_repo.update_order_totals(conn, open_order_id, 2500, 0, 2500)

    customers_repo.create_customer(conn, "عميل دائم طويل الاسم للاختبار", "01012345678", "ملاحظة", 50000)
    customers_repo.create_customer(conn, "عميل آخر", "01098765432", None, None)

    employees_repo.create_employee(conn, "موظف تجربة طويل الاسم", "01011112222", "كاشير", employees_repo.PAY_TYPE_DAILY, 15000)

    from derby.core import audit_service
    audit_service.log(conn, "settings_changed", user=owner, entity_type="settings", summary_ar="تغيير تجريبي للمراجعة البصرية")

    return owner, cashier


# --- main-window screens -----------------------------------------------------

def _settle(app, cycles: int = 20) -> None:
    for _ in range(cycles):
        app.processEvents()


def _grab(widget, path: Path) -> None:
    pixmap = widget.grab()
    pixmap.save(str(path), "PNG")


def _snapshot_main_screens(app, conn, db_path, owner, sizes, out_dir, dpi_label, only) -> int:
    from derby.features.shell.idle_filter import IdleTimer
    from derby.features.shell.main_window import MainWindow

    count = 0
    for width, height in sizes:
        mw = MainWindow(conn, owner, IdleTimer(), db_path)
        mw.resize(width, height)
        mw.show()
        _settle(app)
        for key, _widget in mw._screens.items():
            if only and key not in only:
                continue
            mw._on_navigate(key)
            _settle(app)
            name = "{0}_{1}x{2}_{3}.png".format(key, width, height, dpi_label)
            _grab(mw, out_dir / name)
            count += 1
        mw.close()
        mw.deleteLater()
        _settle(app)
    return count


# --- standalone dialogs ------------------------------------------------------

def _build_dialogs(conn, user, db_path):
    """Returns {name: factory} -- each factory takes no args and
    returns a freshly-constructed dialog, built lazily so a dialog that
    needs a specific row (e.g. the first product) can look it up at
    call time, after _seed_everything() has already run."""
    from derby.core.db import day_closures_repo, products_repo

    dialogs = {}

    def _audit_detail():
        from derby.core.db import audit_repo
        from derby.features.audit.audit_detail_dialog import AuditDetailDialog
        entry = audit_repo.list_entries(conn, page_size=1)[0]
        return AuditDetailDialog(entry)

    def _backups_list():
        from derby.features.closing.backups_list_dialog import BackupsListDialog
        return BackupsListDialog(conn, user)

    def _customer_statement():
        from derby.core.db import customers_repo
        from derby.features.customers.customer_statement_dialog import CustomerStatementDialog
        customer_id = customers_repo.list_customers(conn)[0]["id"]
        return CustomerStatementDialog(conn, customer_id)

    def _reorder_list():
        from derby.features.inventory.reorder_list_dialog import ReorderListDialog
        return ReorderListDialog(conn)

    def _import_dialog():
        from derby.features.menu.import_dialog import ImportDialog
        return ImportDialog(conn, user["id"])

    def _product_dialog():
        from derby.core.db import categories_repo
        from derby.features.menu.product_dialog import ProductDialog
        category_id = categories_repo.list_categories(conn)[0]["id"]
        return ProductDialog(conn, user["id"], default_category_id=category_id)

    def _closures_list():
        from derby.features.closing.closures_list_dialog import ClosuresListDialog
        if not day_closures_repo.list_closures(conn):
            day_closures_repo.create_closure(conn, "2026-01-01", "auto", "تقرير تجريبي", 3, 5000, 1000, 4000, 0, 0)
        return ClosuresListDialog(conn, user, db_path)

    def _expense_dialog():
        from derby.features.expenses.expense_dialog import ExpenseDialog
        return ExpenseDialog(conn, user)

    def _addon_dialog():
        from derby.features.pos.addon_dialog import AddonDialog
        product = products_repo.list_products(conn)[0]
        return AddonDialog(conn, product["id"], product["name_ar"])

    def _owner_pin_prompt():
        from derby.features.pos.owner_pin_prompt import OwnerPinPrompt
        return OwnerPinPrompt()

    def _recipe_editor():
        from derby.features.inventory.recipe_editor_dialog import RecipeEditorDialog
        product = products_repo.list_products(conn)[0]
        return RecipeEditorDialog(conn, "product", product["id"], product["name_ar"], product["price_piasters"])

    def _move_order():
        from derby.core.db import orders_repo
        from derby.features.tables.move_order_dialog import MoveOrderDialog
        orders = orders_repo.list_orders(conn, status="open")
        if not orders:
            return None
        return MoveOrderDialog(conn, orders[0]["id"], user)

    dialogs["audit_detail"] = _audit_detail
    dialogs["backups_list"] = _backups_list
    dialogs["customer_statement"] = _customer_statement
    dialogs["reorder_list"] = _reorder_list
    dialogs["import_dialog"] = _import_dialog
    dialogs["product_dialog"] = _product_dialog
    dialogs["closures_list"] = _closures_list
    dialogs["expense_dialog"] = _expense_dialog
    dialogs["addon_dialog"] = _addon_dialog
    dialogs["owner_pin_prompt"] = _owner_pin_prompt
    dialogs["recipe_editor"] = _recipe_editor
    dialogs["move_order"] = _move_order
    return dialogs


def _snapshot_dialogs(app, conn, db_path, owner, sizes, out_dir, dpi_label, only) -> int:
    dialogs = _build_dialogs(conn, owner, db_path)
    count = 0
    for name, factory in dialogs.items():
        if only and name not in only:
            continue
        for width, height in sizes:
            try:
                dialog = factory()
            except Exception as error:  # noqa: BLE001 -- reported, not swallowed
                print("Skipping dialog {0!r}: {1}".format(name, error))
                break
            if dialog is None:
                break
            dialog.resize(width, height)
            dialog.show()
            _settle(app)
            file_name = "{0}_{1}x{2}_{3}.png".format(name, width, height, dpi_label)
            _grab(dialog, out_dir / file_name)
            dialog.close()
            dialog.deleteLater()
            _settle(app)
            count += 1
    return count


if __name__ == "__main__":
    sys.exit(main())
