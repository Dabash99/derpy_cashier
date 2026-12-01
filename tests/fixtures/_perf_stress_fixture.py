"""Builds a 1.2.0-schema database at cafe-years scale (tens of thousands
of orders/order_items) on top of the realistic small fixture in
legacy_1_2_0_fixture.py, for the upgrade performance investigation in the
upgrade-safety report. Not part of the regular pytest run -- see
tools/_perf_upgrade_benchmark.py, which is the thing to actually run.
"""
from __future__ import annotations

import sqlite3
from pathlib import Path

from tests.fixtures.legacy_1_2_0_fixture import build_legacy_db

PRODUCT_IDS = (1, 2, 3)
ADDON_IDS = (1, 2, 3)
PS_DEVICE_IDS = (1, 2)


def build_stress_db(db_path: Path, order_count: int = 30000, items_per_order: int = 3) -> None:
    """order_count orders x items_per_order order_items each (~order_count *
    items_per_order order_items total, e.g. 30000 x ~3.33 ~= 100000),
    with an order_item_addons row on every 3rd item and a ps_sessions row
    on every 10th order (mirrors a real cafe's PlayStation-to-drinks
    order ratio) -- on top of the existing small, hand-written fixture
    (ids 1-9ish), so this exercises the SAME schema/data shape the
    byte-identical-row tests already check, just at volume."""
    build_legacy_db(db_path)
    conn = sqlite3.connect(str(db_path))
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        next_order_id = 1000
        next_item_id = 10000
        next_addon_link_id = 10000
        next_session_id = 1000

        order_rows = []
        item_rows = []
        addon_link_rows = []
        session_rows = []

        for i in range(order_count):
            order_id = next_order_id + i
            business_date = "2026-{0:02d}-{1:02d}".format(((i // 25) % 12) + 1, (i % 27) + 1)
            opened_at = "{0}T{1:02d}:{2:02d}:00+00:00".format(business_date, 8 + (i % 12), i % 60)
            is_ps_order = i % 10 == 0
            device_id = PS_DEVICE_IDS[i % 2] if is_ps_order else None
            subtotal = 0
            item_ids_this_order = []

            if is_ps_order:
                item_id = next_item_id
                next_item_id += 1
                session_id = next_session_id
                next_session_id += 1
                price = 2000
                item_rows.append(
                    (
                        item_id, order_id, "ps_time", None, "بلاي ستيشن - فردي - 60 دقيقة", price, 1, price,
                        None, opened_at, session_id, None,
                    )
                )
                session_rows.append(
                    (
                        session_id, device_id, order_id, "single", opened_at, opened_at, price, "بلاي ستيشن", 60, 60,
                        price, item_id, 1, 2, 2, None, None,
                    )
                )
                subtotal += price
                item_ids_this_order.append(item_id)
                remaining_items = items_per_order - 1
            else:
                remaining_items = items_per_order

            for j in range(remaining_items):
                item_id = next_item_id
                next_item_id += 1
                product_id = PRODUCT_IDS[(i + j) % len(PRODUCT_IDS)]
                price = 1000 + product_id * 250
                item_rows.append(
                    (
                        item_id, order_id, "product", product_id, "منتج رقم {0}".format(product_id), price, 1,
                        price, None, opened_at, None, price // 4,
                    )
                )
                subtotal += price
                item_ids_this_order.append(item_id)
                if item_id % 3 == 0:
                    addon_link_rows.append(
                        (
                            next_addon_link_id, item_id, ADDON_IDS[item_id % len(ADDON_IDS)], "إضافة", 0,
                        )
                    )
                    next_addon_link_id += 1

            status = "paid" if i % 20 != 0 else ("void" if i % 40 == 0 else "cancelled")
            paid_at = opened_at if status == "paid" else None
            order_rows.append(
                (
                    order_id, order_id, None, device_id, status, opened_at, 2, paid_at, 2 if paid_at else None,
                    business_date, subtotal, 0, None, None, subtotal, "cash" if status == "paid" else None,
                    opened_at if status == "void" else None, 1 if status == "void" else None,
                    "اختبار أداء" if status == "void" else None, None, None,
                )
            )

        conn.execute("BEGIN")
        conn.executemany(
            "INSERT INTO orders (id, invoice_no, table_id, device_id, status, opened_at_utc, opened_by, "
            "paid_at_utc, paid_by, business_date, subtotal_piasters, discount_piasters, discount_reason, "
            "discount_approved_by, total_piasters, payment_method, voided_at_utc, voided_by, void_reason, "
            "note, label) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            order_rows,
        )
        conn.executemany(
            "INSERT INTO order_items (id, order_id, kind, product_id, name_snapshot, "
            "unit_price_snapshot_piasters, qty, line_total_piasters, note, created_at_utc, ps_session_id, "
            "cost_at_sale_piasters) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            item_rows,
        )
        conn.executemany(
            "INSERT INTO order_item_addons (id, order_item_id, addon_id, name_snapshot, "
            "price_delta_snapshot_piasters) VALUES (?, ?, ?, ?, ?)",
            addon_link_rows,
        )
        conn.executemany(
            "INSERT INTO ps_sessions (id, device_id, order_id, mode, started_at_utc, stopped_at_utc, "
            "rate_snapshot_piasters_per_hour, device_name_snapshot, actual_minutes, billed_minutes, "
            "price_piasters, order_item_id, is_final, started_by, stopped_by, voided_at_utc, voided_by) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            session_rows,
        )
        conn.commit()
    finally:
        conn.close()
