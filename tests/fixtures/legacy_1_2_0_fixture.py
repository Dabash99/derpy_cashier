"""Builds a realistic Derby database as it would exist at release 1.2.0
(commit 93aae94, before any migration added since then -- see
tests/fixtures/_legacy_1_2_0_migrations.py and
tests/test_upgrade_safety.py). Every INSERT below uses the EXACT 1.2.0
column set via plain SQL (never the current repo layer, which already
assumes columns that migrations 17-21 add) so the resulting file is a
faithful stand-in for a real cafe's database the day before an upgrade.

Tables ps_matches, ps_prepaid_timers and the menu is_archived/archived_*
columns do not exist at 1.2.0 -- there is deliberately no data for them
here; test_upgrade_safety.py checks that the upgrade *adds* them instead.
"""
from __future__ import annotations

import sqlite3
from pathlib import Path

from tests.fixtures._legacy_1_2_0_migrations import run_pending_migrations as run_legacy_migrations

OWNER_PIN_HASH = b"\x01" * 32
OWNER_PIN_SALT = b"\x02" * 16
CASHIER_PIN_HASH = b"\x03" * 32
CASHIER_PIN_SALT = b"\x04" * 16


def build_legacy_db(db_path: Path) -> None:
    """Creates db_path from scratch: 1.2.0 schema (via the frozen
    migrations list) + a realistic data set in every table that existed
    at 1.2.0."""
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        run_legacy_migrations(conn)  # applies 0001..0016, seeds tables/ps_devices/settings/expense_categories
        _fill_users(conn)
        _fill_menu(conn)
        _fill_ps_devices(conn)
        _fill_orders_and_items(conn)
        _fill_expenses(conn)
        _fill_closing(conn)
        _fill_supplies(conn)
        _fill_inventory(conn)
        _fill_drawer(conn)
        _fill_shifts_employees_payroll(conn)
        _fill_customers(conn)
        _fill_extras(conn)
        _fill_audit_log(conn)
        conn.commit()
    finally:
        conn.close()


def _fill_users(conn: sqlite3.Connection) -> None:
    conn.execute(
        "INSERT INTO users (id, name, role, pin_hash, pin_salt, is_active, failed_attempts, locked_until_utc, created_at_utc) "
        "VALUES (1, 'أحمد (المالك)', 'owner', ?, ?, 1, 0, NULL, '2026-01-01T08:00:00+00:00')",
        (OWNER_PIN_HASH, OWNER_PIN_SALT),
    )
    conn.execute(
        "INSERT INTO users (id, name, role, pin_hash, pin_salt, is_active, failed_attempts, locked_until_utc, created_at_utc) "
        "VALUES (2, 'محمد (كاشير)', 'cashier', ?, ?, 1, 0, NULL, '2026-01-02T08:00:00+00:00')",
        (CASHIER_PIN_HASH, CASHIER_PIN_SALT),
    )
    conn.execute(
        "INSERT INTO users (id, name, role, pin_hash, pin_salt, is_active, failed_attempts, locked_until_utc, created_at_utc) "
        "VALUES (3, 'كاشير سابق (معطل)', 'cashier', ?, ?, 0, 2, NULL, '2026-01-03T08:00:00+00:00')",
        (CASHIER_PIN_HASH, CASHIER_PIN_SALT),
    )
    conn.execute("UPDATE settings SET value = 'ديربي كافيه' WHERE key = 'cafe_name'")


def _fill_menu(conn: sqlite3.Connection) -> None:
    conn.execute("UPDATE categories SET sort_order = 1 WHERE id = (SELECT MIN(id) FROM categories)") if False else None
    conn.execute(
        "INSERT INTO categories (id, name, sort_order, is_active, created_at_utc) VALUES "
        "(1, 'مشروبات ساخنة', 1, 1, '2026-01-01T08:05:00+00:00'),"
        "(2, 'مشروبات بارده', 2, 1, '2026-01-01T08:05:00+00:00'),"
        "(3, 'شيشة', 3, 0, '2026-01-01T08:05:00+00:00')"
    )
    conn.execute(
        "INSERT INTO products (id, category_id, name_ar, name_en, price_piasters, image_file, is_active, sort_order, "
        "needs_price_review, created_at_utc, updated_at_utc) VALUES "
        "(1, 1, 'شاي', 'Tea', 1000, 'products/tea.png', 1, 1, 0, '2026-01-01T08:10:00+00:00', '2026-01-01T08:10:00+00:00'),"
        "(2, 1, 'قهوة تركي', 'Turkish Coffee', 1500, 'products/coffee.png', 1, 2, 0, '2026-01-01T08:10:00+00:00', '2026-01-10T09:00:00+00:00'),"
        "(3, 2, 'عصير مانجو', 'Mango Juice', 2500, NULL, 1, 1, 1, '2026-01-01T08:10:00+00:00', '2026-01-01T08:10:00+00:00'),"
        "(4, 3, 'شيشة معسل', NULL, 5000, NULL, 0, 1, 0, '2026-01-01T08:10:00+00:00', '2026-01-01T08:10:00+00:00')"
    )
    conn.execute(
        "INSERT INTO addon_groups (id, name, min_select, max_select, sort_order, is_active) VALUES "
        "(1, 'سكر', 0, 1, 1, 1), (2, 'إضافات العصير', 0, 2, 2, 1)"
    )
    conn.execute(
        "INSERT INTO addons (id, group_id, name, price_delta_piasters, sort_order, is_active) VALUES "
        "(1, 1, 'بدون سكر', 0, 1, 1), (2, 1, 'سكر زيادة', 0, 2, 1), (3, 2, 'كريمة', 500, 1, 1)"
    )
    conn.execute(
        "INSERT INTO product_addon_groups (product_id, group_id) VALUES (1, 1), (2, 1), (3, 2)"
    )


def _fill_ps_devices(conn: sqlite3.Connection) -> None:
    conn.execute(
        "UPDATE ps_devices SET single_rate_piasters_per_hour = 2000, multi_rate_piasters_per_hour = 3000, "
        "hourly_cost_piasters = 150 WHERE id = 1"
    )
    conn.execute(
        "UPDATE ps_devices SET single_rate_piasters_per_hour = 2000, multi_rate_piasters_per_hour = 3000, "
        "hourly_cost_piasters = 150, is_active = 0 WHERE id = 2"
    )


def _fill_orders_and_items(conn: sqlite3.Connection) -> None:
    # 1: paid, cash, dine-in table, with addons + discount
    conn.execute(
        "INSERT INTO orders (id, invoice_no, table_id, device_id, status, opened_at_utc, opened_by, paid_at_utc, "
        "paid_by, business_date, subtotal_piasters, discount_piasters, discount_reason, discount_approved_by, "
        "total_piasters, payment_method, voided_at_utc, voided_by, void_reason, note, label) VALUES "
        "(1, 1, 1, NULL, 'paid', '2026-02-10T10:00:00+00:00', 2, '2026-02-10T10:20:00+00:00', 2, '2026-02-10', "
        "2500, 200, 'عرض زبون دائم', 1, 2300, 'cash', NULL, NULL, NULL, NULL, NULL)"
    )
    conn.execute(
        "INSERT INTO order_items (id, order_id, kind, product_id, name_snapshot, unit_price_snapshot_piasters, "
        "qty, line_total_piasters, note, created_at_utc, ps_session_id, cost_at_sale_piasters) VALUES "
        "(1, 1, 'product', 1, 'شاي', 1000, 1, 1000, NULL, '2026-02-10T10:05:00+00:00', NULL, 150),"
        "(2, 1, 'product', 2, 'قهوة تركي', 1500, 1, 1500, 'بدون سكر', '2026-02-10T10:06:00+00:00', NULL, 300)"
    )
    conn.execute(
        "INSERT INTO order_item_addons (id, order_item_id, addon_id, name_snapshot, price_delta_snapshot_piasters) "
        "VALUES (1, 2, 1, 'بدون سكر', 0)"
    )

    # 2: paid, instapay, takeaway with label
    conn.execute(
        "INSERT INTO orders (id, invoice_no, table_id, device_id, status, opened_at_utc, opened_by, paid_at_utc, "
        "paid_by, business_date, subtotal_piasters, discount_piasters, discount_reason, discount_approved_by, "
        "total_piasters, payment_method, voided_at_utc, voided_by, void_reason, note, label) VALUES "
        "(2, 2, NULL, NULL, 'paid', '2026-02-10T12:00:00+00:00', 2, '2026-02-10T12:05:00+00:00', 2, '2026-02-10', "
        "2500, 0, NULL, NULL, 2500, 'instapay', NULL, NULL, NULL, NULL, 'تيك أواي - سارة')"
    )
    conn.execute(
        "INSERT INTO order_items (id, order_id, kind, product_id, name_snapshot, unit_price_snapshot_piasters, "
        "qty, line_total_piasters, note, created_at_utc, ps_session_id, cost_at_sale_piasters) VALUES "
        "(3, 2, 'product', 3, 'عصير مانجو', 2500, 1, 2500, NULL, '2026-02-10T12:02:00+00:00', NULL, 800)"
    )

    # 3: paid, PlayStation session (device 1), cash
    conn.execute(
        "INSERT INTO orders (id, invoice_no, table_id, device_id, status, opened_at_utc, opened_by, paid_at_utc, "
        "paid_by, business_date, subtotal_piasters, discount_piasters, discount_reason, discount_approved_by, "
        "total_piasters, payment_method, voided_at_utc, voided_by, void_reason, note, label) VALUES "
        "(3, 3, NULL, 1, 'paid', '2026-02-10T14:00:00+00:00', 2, '2026-02-10T15:00:00+00:00', 2, '2026-02-10', "
        "2000, 0, NULL, NULL, 2000, 'cash', NULL, NULL, NULL, NULL, NULL)"
    )
    conn.execute(
        "INSERT INTO order_items (id, order_id, kind, product_id, name_snapshot, unit_price_snapshot_piasters, "
        "qty, line_total_piasters, note, created_at_utc, ps_session_id, cost_at_sale_piasters) VALUES "
        "(4, 3, 'ps_time', NULL, 'بلاي ستيشن 1 - فردي - 60 دقيقة', 2000, 1, 2000, NULL, '2026-02-10T15:00:00+00:00', 1, NULL)"
    )
    conn.execute(
        "INSERT INTO ps_sessions (id, device_id, order_id, mode, started_at_utc, stopped_at_utc, "
        "rate_snapshot_piasters_per_hour, device_name_snapshot, actual_minutes, billed_minutes, price_piasters, "
        "order_item_id, is_final, started_by, stopped_by, voided_at_utc, voided_by) VALUES "
        "(1, 1, 3, 'single', '2026-02-10T14:00:00+00:00', '2026-02-10T15:00:00+00:00', 2000, 'بلاي ستيشن 1', "
        "60, 60, 2000, 4, 1, 2, 2, NULL, NULL)"
    )

    # 4: cancelled order (never paid)
    conn.execute(
        "INSERT INTO orders (id, invoice_no, table_id, device_id, status, opened_at_utc, opened_by, paid_at_utc, "
        "paid_by, business_date, subtotal_piasters, discount_piasters, discount_reason, discount_approved_by, "
        "total_piasters, payment_method, voided_at_utc, voided_by, void_reason, note, label) VALUES "
        "(4, NULL, 2, NULL, 'cancelled', '2026-02-10T16:00:00+00:00', 2, NULL, NULL, '2026-02-10', "
        "1000, 0, NULL, NULL, 1000, NULL, NULL, NULL, NULL, NULL, NULL)"
    )
    conn.execute(
        "INSERT INTO order_items (id, order_id, kind, product_id, name_snapshot, unit_price_snapshot_piasters, "
        "qty, line_total_piasters, note, created_at_utc, ps_session_id, cost_at_sale_piasters) VALUES "
        "(5, 4, 'product', 1, 'شاي', 1000, 1, 1000, NULL, '2026-02-10T16:01:00+00:00', NULL, 150)"
    )

    # 5: void order (was paid, then voided)
    conn.execute(
        "INSERT INTO orders (id, invoice_no, table_id, device_id, status, opened_at_utc, opened_by, paid_at_utc, "
        "paid_by, business_date, subtotal_piasters, discount_piasters, discount_reason, discount_approved_by, "
        "total_piasters, payment_method, voided_at_utc, voided_by, void_reason, note, label) VALUES "
        "(5, 4, NULL, NULL, 'void', '2026-02-10T17:00:00+00:00', 2, '2026-02-10T17:05:00+00:00', 2, '2026-02-10', "
        "1500, 0, NULL, NULL, 1500, 'cash', '2026-02-10T17:30:00+00:00', 1, 'طلب خاطئ', NULL, 'أوردر مرتجع')"
    )
    conn.execute(
        "INSERT INTO order_items (id, order_id, kind, product_id, name_snapshot, unit_price_snapshot_piasters, "
        "qty, line_total_piasters, note, created_at_utc, ps_session_id, cost_at_sale_piasters) VALUES "
        "(6, 5, 'product', 2, 'قهوة تركي', 1500, 1, 1500, NULL, '2026-02-10T17:02:00+00:00', NULL, 300)"
    )

    # 6: still open (today)
    conn.execute(
        "INSERT INTO orders (id, invoice_no, table_id, device_id, status, opened_at_utc, opened_by, paid_at_utc, "
        "paid_by, business_date, subtotal_piasters, discount_piasters, discount_reason, discount_approved_by, "
        "total_piasters, payment_method, voided_at_utc, voided_by, void_reason, note, label) VALUES "
        "(6, NULL, 3, NULL, 'open', '2026-02-11T09:00:00+00:00', 2, NULL, NULL, '2026-02-11', "
        "1000, 0, NULL, NULL, 1000, NULL, NULL, NULL, NULL, NULL, NULL)"
    )
    conn.execute(
        "INSERT INTO order_items (id, order_id, kind, product_id, name_snapshot, unit_price_snapshot_piasters, "
        "qty, line_total_piasters, note, created_at_utc, ps_session_id, cost_at_sale_piasters) VALUES "
        "(7, 6, 'product', 1, 'شاي', 1000, 1, 1000, NULL, '2026-02-11T09:01:00+00:00', NULL, 150)"
    )

    # 7: paid on credit (customer_id set below in _fill_customers, payment_method NULL)
    conn.execute(
        "INSERT INTO orders (id, invoice_no, table_id, device_id, status, opened_at_utc, opened_by, paid_at_utc, "
        "paid_by, business_date, subtotal_piasters, discount_piasters, discount_reason, discount_approved_by, "
        "total_piasters, payment_method, voided_at_utc, voided_by, void_reason, note, label) VALUES "
        "(7, 5, NULL, NULL, 'paid', '2026-02-11T11:00:00+00:00', 2, '2026-02-11T11:10:00+00:00', 2, '2026-02-11', "
        "3000, 0, NULL, NULL, 3000, NULL, NULL, NULL, NULL, NULL, 'آجل - كريم')"
    )
    conn.execute(
        "INSERT INTO order_items (id, order_id, kind, product_id, name_snapshot, unit_price_snapshot_piasters, "
        "qty, line_total_piasters, note, created_at_utc, ps_session_id, cost_at_sale_piasters) VALUES "
        "(8, 7, 'product', 3, 'عصير مانجو', 2500, 1, 2500, NULL, '2026-02-11T11:03:00+00:00', NULL, 800),"
        "(9, 7, 'product', 1, 'شاي', 500, 1, 500, 'نص كوب - سعر خاص', '2026-02-11T11:04:00+00:00', NULL, 75)"
    )

    conn.execute("UPDATE settings SET value = '6' WHERE key = 'next_invoice_no'")


def _fill_expenses(conn: sqlite3.Connection) -> None:
    conn.execute(
        "INSERT INTO recurring_expenses (id, category_id, name, amount_piasters, day_of_month, is_active, "
        "last_generated_month, created_at_utc) VALUES "
        "(1, 1, 'إيجار المحل', 500000, 1, 1, '2026-02', '2026-01-01T08:00:00+00:00')"
    )
    conn.execute(
        "INSERT INTO expenses (id, category_id, amount_piasters, expense_date, description, receipt_file, "
        "recurring_id, status, void_reason, voided_by, voided_at_utc, replaced_by_id, created_by, created_at_utc) VALUES "
        "(1, 1, 500000, '2026-02-01', 'إيجار فبراير', 'receipts/rent_feb.jpg', 1, 'active', NULL, NULL, NULL, NULL, 1, '2026-02-01T08:00:00+00:00'),"
        "(2, 2, 15000, '2026-02-05', 'فاتورة كهرباء', NULL, NULL, 'active', NULL, NULL, NULL, NULL, 1, '2026-02-05T09:00:00+00:00'),"
        "(3, 4, 8000, '2026-02-06', 'صيانة ماكينة قهوة', NULL, NULL, 'void', 'تسجيل مكرر', 1, '2026-02-06T10:00:00+00:00', NULL, 2, '2026-02-06T09:30:00+00:00')"
    )


def _fill_closing(conn: sqlite3.Connection) -> None:
    conn.execute(
        "INSERT INTO day_closures (id, business_date, revision, built_at_utc, trigger, report_text, "
        "invoice_count, net_sales_piasters, expenses_piasters, profit_piasters, open_orders_count, "
        "running_sessions_count, backup_file_name, backup_primary_status, backup_secondary_status, "
        "backup_message, sent_at_utc, sent_by, stale) VALUES "
        "(1, '2026-02-10', 1, '2026-02-10T23:59:30+00:00', 'auto', "
        "'*ديربي كافيه*\nتقرير يوم 10/02/2026 (الثلاثاء)\nصافي المبيعات: 68.00 جنيه', "
        "3, 6800, 15000, -8200, 0, 0, 'derby-2026-02-10.db', 'ok', 'ok', 'تم بنجاح', "
        "'2026-02-11T00:00:05+00:00', 1, 0)"
    )
    conn.execute(
        "INSERT INTO backup_log (id, at_utc, kind, target, path, size_bytes, sha256, verified, status, error) VALUES "
        "(1, '2026-02-10T23:59:30+00:00', 'daily', 'primary', 'C:\\Backups\\derby-2026-02-10.db', 204800, "
        "'abc123def456', 1, 'ok', NULL),"
        "(2, '2026-02-10T23:59:31+00:00', 'daily', 'secondary', NULL, NULL, NULL, 0, 'skipped', 'لا يوجد مجلد خارجي')"
    )


def _fill_supplies(conn: sqlite3.Connection) -> None:
    conn.execute(
        "INSERT INTO supplies (id, name, quantity_note, priority, status, note, added_by, added_at_utc, "
        "bought_by, bought_at_utc, cost_piasters, expense_id) VALUES "
        "(1, 'أكواب ورق', '500 كوب', 'عادي', 'needed', NULL, 2, '2026-02-09T10:00:00+00:00', NULL, NULL, NULL, NULL),"
        "(2, 'سكر', '10 كيلو', 'مستعجل', 'bought', 'تم الشراء من السوبر ماركت', 2, '2026-02-08T10:00:00+00:00', "
        "1, '2026-02-08T18:00:00+00:00', 25000, NULL)"
    )


def _fill_inventory(conn: sqlite3.Connection) -> None:
    conn.execute(
        "INSERT INTO stock_items (id, name, unit, current_qty, min_qty, avg_cost_piasters, is_active, created_at_utc) VALUES "
        "(1, 'بن قهوة', 'kg', 4.5, 2.0, 25000.0, 1, '2026-01-05T08:00:00+00:00'),"
        "(2, 'سكر', 'kg', 15.0, 5.0, 2000.0, 1, '2026-01-05T08:00:00+00:00'),"
        "(3, 'مانجو مصنعة', 'l', 3.2, 1.0, 8000.0, 1, '2026-01-05T08:00:00+00:00')"
    )
    conn.execute(
        "INSERT INTO suppliers (id, name, phone, notes, is_active, created_at_utc) VALUES "
        "(1, 'مورد البن المحلي', '01000000000', 'توريد أسبوعي', 1, '2026-01-05T08:00:00+00:00')"
    )
    conn.execute(
        "INSERT INTO purchases (id, supplier_id, purchase_date, total_cost_piasters, is_paid, expense_id, note, "
        "created_by, created_at_utc) VALUES "
        "(1, 1, '2026-02-03', 125000, 1, NULL, 'توريد شهري', 1, '2026-02-03T09:00:00+00:00')"
    )
    conn.execute(
        "INSERT INTO purchase_lines (id, purchase_id, stock_item_id, qty, unit_cost_piasters, total_cost_piasters) VALUES "
        "(1, 1, 1, 5.0, 25000.0, 125000)"
    )
    conn.execute(
        "INSERT INTO recipe_lines (id, owner_type, owner_id, stock_item_id, qty_per_unit) VALUES "
        "(1, 'product', 2, 1, 0.012),"  # قهوة تركي uses 12g coffee
        "(2, 'product', 3, 3, 0.1)"  # عصير مانجو uses 100ml mango
    )
    conn.execute(
        "INSERT INTO stock_movements (id, stock_item_id, movement_type, qty_delta, unit_cost_snapshot_piasters, "
        "ref_type, ref_id, user_id, note, created_at_utc, business_date) VALUES "
        "(1, 1, 'purchase', 5.0, 25000.0, 'purchase', 1, 1, NULL, '2026-02-03T09:00:00+00:00', '2026-02-03'),"
        "(2, 1, 'sale', -0.012, 25000.0, 'order_item', 2, 2, NULL, '2026-02-10T10:06:00+00:00', '2026-02-10'),"
        "(3, 3, 'waste', -0.3, 8000.0, 'waste', NULL, 1, 'تلف - صلاحية', '2026-02-09T12:00:00+00:00', '2026-02-09')"
    )


def _fill_drawer(conn: sqlite3.Connection) -> None:
    conn.execute(
        "INSERT INTO drawer_entries (id, entry_type, amount_delta_piasters, ref_type, ref_id, user_id, note, "
        "is_historical, created_at_utc) VALUES "
        "(1, 'opening', 100000, NULL, NULL, 1, 'فتح الدرج', 0, '2026-02-10T08:00:00+00:00'),"
        "(2, 'sale_cash', 2300, 'order', 1, 2, NULL, 0, '2026-02-10T10:20:00+00:00'),"
        "(3, 'sale_cash', 2000, 'order', 3, 2, NULL, 0, '2026-02-10T15:00:00+00:00'),"
        "(4, 'expense', -15000, 'expense', 2, 1, NULL, 0, '2026-02-05T09:00:00+00:00'),"
        "(5, 'withdrawal', -5000, NULL, NULL, 1, 'مصاريف شخصية - مسحوبات', 0, '2026-02-10T20:00:00+00:00')"
    )
    conn.execute(
        "INSERT INTO drawer_counts (id, expected_piasters, counted_piasters, difference_piasters, "
        "denominations_json, user_id, created_at_utc) VALUES "
        "(1, 82300, 82200, -100, '{\"100\": 800, \"50\": 4}', 1, '2026-02-10T23:50:00+00:00')"
    )


def _fill_shifts_employees_payroll(conn: sqlite3.Connection) -> None:
    conn.execute(
        "INSERT INTO shifts (id, user_id, business_date, opened_at_utc, closed_at_utc, opening_cash_piasters, "
        "counted_cash_piasters, expected_cash_piasters, difference_piasters, notes, status, "
        "handed_over_to_user_id) VALUES "
        "(1, 2, '2026-02-10', '2026-02-10T08:00:00+00:00', '2026-02-10T20:00:00+00:00', 100000, 82200, 82300, "
        "-100, NULL, 'closed', NULL),"
        "(2, 2, '2026-02-11', '2026-02-11T08:00:00+00:00', NULL, 82200, NULL, NULL, NULL, NULL, 'open', NULL)"
    )
    conn.execute("UPDATE orders SET shift_id = 1 WHERE id IN (1, 2, 3, 4, 5)")
    conn.execute("UPDATE orders SET shift_id = 2 WHERE id IN (6, 7)")
    conn.execute("UPDATE drawer_entries SET shift_id = 1 WHERE id IN (1, 2, 3, 4, 5)")

    conn.execute(
        "INSERT INTO employees (id, name, phone, job_title, pay_type, base_amount_piasters, is_active, "
        "linked_user_id, created_at_utc) VALUES "
        "(1, 'محمد كاشير', '01011111111', 'كاشير', 'monthly', 350000, 1, 2, '2026-01-02T08:00:00+00:00'),"
        "(2, 'عامل نظافة', '01022222222', 'عامل', 'daily', 15000, 1, NULL, '2026-01-02T08:00:00+00:00')"
    )
    conn.execute(
        "INSERT INTO attendance (id, employee_id, business_date, clock_in_utc, clock_out_utc, note, "
        "corrected_by, correction_reason, created_at_utc) VALUES "
        "(1, 1, '2026-02-10', '2026-02-10T08:00:00+00:00', '2026-02-10T20:00:00+00:00', NULL, NULL, NULL, "
        "'2026-02-10T08:00:00+00:00'),"
        "(2, 1, '2026-02-11', '2026-02-11T07:50:00+00:00', NULL, NULL, 1, 'تصحيح وقت الحضور', "
        "'2026-02-11T07:50:00+00:00')"
    )
    conn.execute(
        "INSERT INTO payroll_lines (id, employee_id, kind, amount_piasters, line_date, note, "
        "applied_in_payment_id, created_by, created_at_utc) VALUES "
        "(1, 1, 'advance', 50000, '2026-02-05', 'سلفة', NULL, 1, '2026-02-05T10:00:00+00:00')"
    )
    conn.execute(
        "INSERT INTO payroll_payments (id, employee_id, year_month, base_piasters, bonuses_piasters, "
        "advances_piasters, deductions_piasters, net_piasters, payment_method, expense_id, created_by, "
        "created_at_utc) VALUES "
        "(1, 1, '2026-01', 350000, 0, 0, 0, 350000, 'cash', NULL, 1, '2026-01-31T18:00:00+00:00')"
    )


def _fill_customers(conn: sqlite3.Connection) -> None:
    conn.execute(
        "INSERT INTO customers (id, name, phone, notes, credit_limit_piasters, is_active, created_at_utc) VALUES "
        "(1, 'كريم أحمد', '01033333333', 'زبون دائم - آجل', 500000, 1, '2026-01-15T10:00:00+00:00'),"
        "(2, 'زبون قديم غير نشط', NULL, NULL, 0, 0, '2026-01-01T10:00:00+00:00')"
    )
    conn.execute("UPDATE orders SET customer_id = 1 WHERE id = 7")
    conn.execute(
        "INSERT INTO customer_ledger (id, customer_id, business_date, entry_type, amount_piasters, order_id, "
        "payment_method, user_id, note, created_at_utc) VALUES "
        "(1, 1, '2026-02-11', 'charge', 3000, 7, NULL, 2, NULL, '2026-02-11T11:10:00+00:00'),"
        "(2, 1, '2026-02-11', 'payment', -1000, NULL, 'cash', 1, 'دفعة جزئية', '2026-02-11T18:00:00+00:00')"
    )
    conn.execute(
        "INSERT INTO extra_drawer_entries (id, entry_type, amount_delta_piasters, ref_type, ref_id, shift_id, "
        "user_id, note, created_at_utc) VALUES "
        "(1, 'customer_payment_cash', 1000, 'customer_ledger', 2, 2, 1, NULL, '2026-02-11T18:00:00+00:00')"
    )


def _fill_extras(conn: sqlite3.Connection) -> None:
    conn.execute(
        "INSERT INTO discount_presets (id, name, kind, amount, is_active, sort_order, created_at_utc) VALUES "
        "(1, 'خصم موظفين', 'percent', 10, 1, 1, '2026-01-20T10:00:00+00:00'),"
        "(2, 'خصم ثابت', 'fixed', 500, 0, 2, '2026-01-20T10:00:00+00:00')"
    )
    conn.execute("UPDATE stock_items SET target_qty = 10.0 WHERE id = 1")


def _fill_audit_log(conn: sqlite3.Connection) -> None:
    conn.execute(
        "INSERT INTO audit_log (id, at_utc, user_id, action, details, business_date, user_name, entity_type, "
        "entity_id, summary_ar, details_json, severity) VALUES "
        "(1, '2026-02-10T08:00:00+00:00', 1, 'login_success', NULL, '2026-02-10', 'أحمد (المالك)', NULL, NULL, NULL, NULL, 'info'),"
        "(2, '2026-02-10T17:30:00+00:00', 1, 'order_voided', 'order=5 reason=طلب خاطئ', '2026-02-10', 'أحمد (المالك)', "
        "'order', 5, 'تم إلغاء الفاتورة رقم 4', NULL, 'warning'),"
        "(3, '2026-02-10T23:59:30+00:00', NULL, 'day_closed', 'business_date=2026-02-10 trigger=auto', "
        "'2026-02-10', NULL, NULL, NULL, NULL, NULL, 'info')"
    )
