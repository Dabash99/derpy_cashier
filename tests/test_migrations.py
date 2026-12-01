from __future__ import annotations

from derby.core.db import orders_repo, tables_repo, users_repo
from derby.core.db.connection import connect
from derby.core.db.migrations import (
    MIGRATIONS,
    _migration_0001_initial,
    _migration_0002_menu,
    _migration_0003_cashier,
    _migration_0004_playstation,
    _migration_0005_expenses,
    _migration_0006_closing,
    _migration_0007_supplies,
    _migration_0008_order_label,
    run_pending_migrations,
)


def _table_names(conn):
    rows = conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
    return {row["name"] for row in rows}


def _insert_order_pre_migration_8(conn, table_id, owner_id) -> int:
    """orders_repo.create_order() always targets the CURRENT schema (it
    now writes a label column added in migration 8) -- these tests
    simulate a database still on an older migration, before that
    column existed, so they insert directly instead."""
    from derby.core.utils.time_utils import to_utc_iso, utc_now

    cursor = conn.execute(
        """
        INSERT INTO orders (table_id, device_id, status, opened_at_utc, opened_by, subtotal_piasters, discount_piasters, total_piasters)
        VALUES (?, NULL, 'open', ?, ?, 0, 0, 0)
        """,
        (table_id, to_utc_iso(utc_now()), owner_id),
    )
    conn.commit()
    return cursor.lastrowid


def test_migrations_from_scratch_create_all_tables(tmp_path):
    conn = connect(tmp_path / "scratch.db")
    run_pending_migrations(conn)

    tables = _table_names(conn)
    assert {"users", "settings", "audit_log"}.issubset(tables)

    user_version = conn.execute("PRAGMA user_version").fetchone()[0]
    assert user_version == len(MIGRATIONS)
    conn.close()


def test_migrations_are_idempotent(tmp_path):
    db_path = tmp_path / "idempotent.db"
    conn = connect(db_path)
    run_pending_migrations(conn)
    run_pending_migrations(conn)  # should be a no-op, not an error
    conn.close()

    # Reopening and running again (simulating a second app launch) must
    # also be a safe no-op.
    conn2 = connect(db_path)
    run_pending_migrations(conn2)
    user_version = conn2.execute("PRAGMA user_version").fetchone()[0]
    assert user_version == len(MIGRATIONS)
    conn2.close()


def test_migration_2_preserves_phase_1_data(tmp_path):
    """A cafe already running Phase 1 must keep its users/settings when it
    upgrades to Phase 2 -- migrations only ever add, never touch past data."""
    db_path = tmp_path / "upgrade.db"
    conn = connect(db_path)
    conn.execute("BEGIN")
    _migration_0001_initial(conn)
    conn.execute("PRAGMA user_version = 1")
    conn.commit()

    owner_id = users_repo.create_user(conn, "Owner", users_repo.ROLE_OWNER, "1234")

    run_pending_migrations(conn)  # applies migration 2 on top

    assert conn.execute("PRAGMA user_version").fetchone()[0] == len(MIGRATIONS)
    owner = users_repo.get_user(conn, owner_id)
    assert owner is not None
    assert owner["name"] == "Owner"

    tables = {row["name"] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    assert {"categories", "products", "addon_groups", "addons", "product_addon_groups"}.issubset(tables)
    conn.close()


def test_migration_4_preserves_phase_3_data(tmp_path):
    """A cafe already running Phase 3 (tables/orders) must keep its data
    when it upgrades to Phase 4 (PlayStation)."""
    db_path = tmp_path / "upgrade34.db"
    conn = connect(db_path)
    conn.execute("BEGIN")
    _migration_0001_initial(conn)
    _migration_0002_menu(conn)
    _migration_0003_cashier(conn)
    conn.execute("PRAGMA user_version = 3")
    conn.commit()

    owner_id = users_repo.create_user(conn, "Owner", users_repo.ROLE_OWNER, "1234")
    table = tables_repo.list_tables(conn)[0]
    order_id = _insert_order_pre_migration_8(conn, table["id"], owner_id)

    run_pending_migrations(conn)  # applies migration 4 on top

    assert conn.execute("PRAGMA user_version").fetchone()[0] == len(MIGRATIONS)
    order = orders_repo.get_order(conn, order_id)
    assert order is not None
    assert order["table_id"] == table["id"]

    tables_in_db = {row["name"] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    assert {"ps_devices", "ps_sessions"}.issubset(tables_in_db)
    devices = conn.execute("SELECT * FROM ps_devices ORDER BY sort_order").fetchall()
    assert len(devices) == 2
    assert all(row["single_rate_piasters_per_hour"] == 0 for row in devices)
    conn.close()


def test_migration_5_preserves_phase_4_data(tmp_path):
    """A cafe already running Phase 4 (PlayStation) must keep its data
    when it upgrades to Phase 6 (expenses/reports)."""
    db_path = tmp_path / "upgrade45.db"
    conn = connect(db_path)
    conn.execute("BEGIN")
    _migration_0001_initial(conn)
    _migration_0002_menu(conn)
    _migration_0003_cashier(conn)
    _migration_0004_playstation(conn)
    conn.execute("PRAGMA user_version = 4")
    conn.commit()

    owner_id = users_repo.create_user(conn, "Owner", users_repo.ROLE_OWNER, "1234")
    table = tables_repo.list_tables(conn)[0]
    order_id = _insert_order_pre_migration_8(conn, table["id"], owner_id)

    run_pending_migrations(conn)  # applies migration 5 on top

    assert conn.execute("PRAGMA user_version").fetchone()[0] == len(MIGRATIONS)
    order = orders_repo.get_order(conn, order_id)
    assert order is not None
    assert order["table_id"] == table["id"]

    tables_in_db = {row["name"] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    assert {"expense_categories", "recurring_expenses", "expenses"}.issubset(tables_in_db)
    categories = conn.execute("SELECT name FROM expense_categories ORDER BY sort_order").fetchall()
    # Migration 9 (Phase 9) appends a "مشتريات" category on top of these.
    assert [row["name"] for row in categories][:6] == ["إيجار", "كهرباء", "مياه", "صيانة", "أدوات شغل", "أخرى"]
    conn.close()


def test_migration_6_preserves_phase_5_data(tmp_path):
    """A cafe already running Phase 6 (expenses/reports) must keep its data
    when it upgrades to Phase 7 (closing/backup/WhatsApp)."""
    db_path = tmp_path / "upgrade56.db"
    conn = connect(db_path)
    conn.execute("BEGIN")
    _migration_0001_initial(conn)
    _migration_0002_menu(conn)
    _migration_0003_cashier(conn)
    _migration_0004_playstation(conn)
    _migration_0005_expenses(conn)
    conn.execute("PRAGMA user_version = 5")
    conn.commit()

    owner_id = users_repo.create_user(conn, "Owner", users_repo.ROLE_OWNER, "1234")
    table = tables_repo.list_tables(conn)[0]
    order_id = _insert_order_pre_migration_8(conn, table["id"], owner_id)

    run_pending_migrations(conn)  # applies migration 6 on top

    assert conn.execute("PRAGMA user_version").fetchone()[0] == len(MIGRATIONS)
    order = orders_repo.get_order(conn, order_id)
    assert order is not None
    assert order["table_id"] == table["id"]

    tables_in_db = {row["name"] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    assert {"day_closures", "backup_log"}.issubset(tables_in_db)
    settings = {
        row["key"]: row["value"]
        for row in conn.execute("SELECT key, value FROM settings WHERE key IN ('closing_enabled', 'backup_keep_count')")
    }
    assert settings == {"closing_enabled": "1", "backup_keep_count": "30"}
    conn.close()


def test_migration_7_preserves_phase_6_data(tmp_path):
    """A cafe already running Phase 7 (closing/backup) must keep its data
    when it upgrades to the supplies list."""
    db_path = tmp_path / "upgrade67.db"
    conn = connect(db_path)
    conn.execute("BEGIN")
    _migration_0001_initial(conn)
    _migration_0002_menu(conn)
    _migration_0003_cashier(conn)
    _migration_0004_playstation(conn)
    _migration_0005_expenses(conn)
    _migration_0006_closing(conn)
    conn.execute("PRAGMA user_version = 6")
    conn.commit()

    owner_id = users_repo.create_user(conn, "Owner", users_repo.ROLE_OWNER, "1234")
    table = tables_repo.list_tables(conn)[0]
    order_id = _insert_order_pre_migration_8(conn, table["id"], owner_id)

    run_pending_migrations(conn)  # applies migration 7 on top

    assert conn.execute("PRAGMA user_version").fetchone()[0] == len(MIGRATIONS)
    order = orders_repo.get_order(conn, order_id)
    assert order is not None
    assert order["table_id"] == table["id"]

    tables_in_db = {row["name"] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    assert "supplies" in tables_in_db
    conn.close()


def test_migration_9_preserves_phase_8_data(tmp_path):
    """A cafe already running Phase 8 (order labels) must keep its data
    and its existing paid cash sales/expenses must be backfilled into
    the new drawer ledger when it upgrades to Phase 9 (inventory)."""
    db_path = tmp_path / "upgrade89.db"
    conn = connect(db_path)
    conn.execute("BEGIN")
    _migration_0001_initial(conn)
    _migration_0002_menu(conn)
    _migration_0003_cashier(conn)
    _migration_0004_playstation(conn)
    _migration_0005_expenses(conn)
    _migration_0006_closing(conn)
    _migration_0007_supplies(conn)
    _migration_0008_order_label(conn)
    conn.execute("PRAGMA user_version = 8")
    conn.commit()

    owner_id = users_repo.create_user(conn, "Owner", users_repo.ROLE_OWNER, "1234")
    table = tables_repo.list_tables(conn)[0]
    order_id = orders_repo.create_order(conn, table["id"], owner_id)
    conn.execute(
        "UPDATE orders SET status = 'paid', invoice_no = 1, paid_by = ?, paid_at_utc = '2026-01-01T10:00:00+00:00', "
        "business_date = '2026-01-01', payment_method = 'cash', total_piasters = 1000 WHERE id = ?",
        (owner_id, order_id),
    )
    category_id = conn.execute("SELECT id FROM expense_categories LIMIT 1").fetchone()[0]
    conn.execute(
        "INSERT INTO expenses (category_id, amount_piasters, expense_date, status, created_by, created_at_utc) "
        "VALUES (?, 300, '2026-01-01', 'active', ?, '2026-01-01T09:00:00+00:00')",
        (category_id, owner_id),
    )
    conn.commit()

    run_pending_migrations(conn)  # applies migration 9 on top

    assert conn.execute("PRAGMA user_version").fetchone()[0] == len(MIGRATIONS)
    order = orders_repo.get_order(conn, order_id)
    assert order is not None
    assert order["table_id"] == table["id"]

    tables_in_db = {row["name"] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    assert {
        "stock_items", "suppliers", "purchases", "purchase_lines", "recipe_lines",
        "stock_movements", "drawer_entries", "drawer_counts",
    }.issubset(tables_in_db)

    entries = conn.execute("SELECT entry_type, amount_delta_piasters FROM drawer_entries ORDER BY entry_type").fetchall()
    assert ("expense", -300) in [(row["entry_type"], row["amount_delta_piasters"]) for row in entries]
    assert ("sale_cash", 1000) in [(row["entry_type"], row["amount_delta_piasters"]) for row in entries]

    category_names = {row["name"] for row in conn.execute("SELECT name FROM expense_categories")}
    assert "مشتريات" in category_names
    conn.close()


def test_migration_9_backfill_is_idempotent_across_app_restarts(tmp_path):
    """Reopening the app (which calls run_pending_migrations again on an
    already-migrated database) must never re-run migration 9's backfill
    or duplicate any drawer_entries/expense_categories rows."""
    db_path = tmp_path / "idempotent89.db"
    conn = connect(db_path)
    conn.execute("BEGIN")
    _migration_0001_initial(conn)
    _migration_0002_menu(conn)
    _migration_0003_cashier(conn)
    _migration_0004_playstation(conn)
    _migration_0005_expenses(conn)
    _migration_0006_closing(conn)
    _migration_0007_supplies(conn)
    _migration_0008_order_label(conn)
    conn.execute("PRAGMA user_version = 8")
    conn.commit()

    owner_id = users_repo.create_user(conn, "Owner", users_repo.ROLE_OWNER, "1234")
    table = tables_repo.list_tables(conn)[0]
    order_id = orders_repo.create_order(conn, table["id"], owner_id)
    conn.execute(
        "UPDATE orders SET status = 'paid', invoice_no = 1, paid_by = ?, paid_at_utc = '2026-01-01T10:00:00+00:00', "
        "business_date = '2026-01-01', payment_method = 'cash', total_piasters = 1000 WHERE id = ?",
        (owner_id, order_id),
    )
    conn.commit()

    run_pending_migrations(conn)  # first "launch" after the upgrade
    conn.close()

    # Second app launch against the same file: must be a pure no-op.
    conn2 = connect(db_path)
    before_entries = conn2.execute("SELECT COUNT(*) AS c FROM drawer_entries").fetchone()["c"]
    before_categories = conn2.execute("SELECT COUNT(*) AS c FROM expense_categories").fetchone()["c"]
    before_total = conn2.execute("SELECT COALESCE(SUM(amount_delta_piasters), 0) AS t FROM drawer_entries").fetchone()["t"]

    run_pending_migrations(conn2)

    after_entries = conn2.execute("SELECT COUNT(*) AS c FROM drawer_entries").fetchone()["c"]
    after_categories = conn2.execute("SELECT COUNT(*) AS c FROM expense_categories").fetchone()["c"]
    after_total = conn2.execute("SELECT COALESCE(SUM(amount_delta_piasters), 0) AS t FROM drawer_entries").fetchone()["t"]

    assert after_entries == before_entries
    assert after_categories == before_categories
    assert after_total == before_total
    conn2.close()


def test_migration_18_preserves_existing_devices_and_order_items(tmp_path):
    """A cafe already on the previous schema must keep its ps_devices rows
    (with the two new match-price columns defaulting to 0) and its
    order_items rows (still readable, kind CHECK now widened) when it
    upgrades to the ماتشات migration."""
    from derby.core.db import ps_devices_repo
    from derby.core.utils.time_utils import to_utc_iso, utc_now

    db_path = tmp_path / "upgrade_ps_matches.db"
    conn = connect(db_path)
    conn.execute("BEGIN")
    for migration in MIGRATIONS[:17]:
        migration(conn)
    conn.execute("PRAGMA user_version = 17")
    conn.commit()

    owner_id = users_repo.create_user(conn, "Owner", users_repo.ROLE_OWNER, "1234")
    device = ps_devices_repo.list_devices(conn)[0]
    order_id = orders_repo.create_order(conn, None, owner_id, device_id=device["id"])
    # orders_repo.create_order_item always targets the CURRENT schema (it now
    # writes a ps_match_id column migration 18 adds) -- insert directly
    # against the pre-migration-18 schema instead, same reasoning as
    # _insert_order_pre_migration_8 above.
    item_id = conn.execute(
        "INSERT INTO order_items (order_id, kind, name_snapshot, unit_price_snapshot_piasters, qty, "
        "line_total_piasters, created_at_utc) VALUES (?, 'product', 'صنف', 1000, 1, 1000, ?)",
        (order_id, to_utc_iso(utc_now())),
    ).lastrowid
    conn.commit()

    run_pending_migrations(conn)  # applies migration 18 on top

    assert conn.execute("PRAGMA user_version").fetchone()[0] == len(MIGRATIONS)
    upgraded_device = ps_devices_repo.get_device(conn, device["id"])
    assert upgraded_device["single_match_price_piasters"] == 0
    assert upgraded_device["multi_match_price_piasters"] == 0

    item = orders_repo.get_order_item(conn, item_id)
    assert item is not None
    assert item["kind"] == "product"
    assert item["name_snapshot"] == "صنف"

    tables_in_db = {row["name"] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    assert "ps_matches" in tables_in_db

    # The widened CHECK now accepts 'ps_match'.
    conn.execute(
        "INSERT INTO order_items (order_id, kind, name_snapshot, unit_price_snapshot_piasters, qty, "
        "line_total_piasters, created_at_utc) VALUES (?, 'ps_match', 'ماتش فردي', 2000, 1, 2000, '2026-01-01T00:00:00+00:00')",
        (order_id,),
    )
    conn.commit()
    conn.close()


def test_migration_18_fresh_db_has_match_columns_and_table(tmp_path):
    conn = connect(tmp_path / "fresh_ps_matches.db")
    run_pending_migrations(conn)

    from derby.core.db import ps_devices_repo

    for device in ps_devices_repo.list_devices(conn):
        assert device["single_match_price_piasters"] == 0
        assert device["multi_match_price_piasters"] == 0

    tables_in_db = {row["name"] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    assert "ps_matches" in tables_in_db
    conn.close()


def test_migration_8_preserves_phase_7_data(tmp_path):
    """A cafe already running the supplies list must keep its data when
    it upgrades to orders.label."""
    db_path = tmp_path / "upgrade78.db"
    conn = connect(db_path)
    conn.execute("BEGIN")
    _migration_0001_initial(conn)
    _migration_0002_menu(conn)
    _migration_0003_cashier(conn)
    _migration_0004_playstation(conn)
    _migration_0005_expenses(conn)
    _migration_0006_closing(conn)
    _migration_0007_supplies(conn)
    conn.execute("PRAGMA user_version = 7")
    conn.commit()

    owner_id = users_repo.create_user(conn, "Owner", users_repo.ROLE_OWNER, "1234")
    table = tables_repo.list_tables(conn)[0]
    order_id = _insert_order_pre_migration_8(conn, table["id"], owner_id)

    run_pending_migrations(conn)  # applies migration 8 on top

    assert conn.execute("PRAGMA user_version").fetchone()[0] == len(MIGRATIONS)
    order = orders_repo.get_order(conn, order_id)
    assert order is not None
    assert order["table_id"] == table["id"]
    assert order["label"] is None
    conn.close()


def test_migration_19_preserves_devices_sessions_and_matches_from_18(tmp_path):
    """A cafe already on migration 18 (ماتشات) must keep its ps_devices,
    ps_sessions, and ps_matches rows untouched when it upgrades to the
    prepaid-time migration (19) -- the new columns on ps_sessions are
    nullable/defaulted, and ps_prepaid_timers is a brand new table."""
    from derby.core.db import ps_devices_repo, ps_matches_repo, ps_sessions_repo
    from derby.core.utils.time_utils import to_utc_iso, utc_now

    db_path = tmp_path / "upgrade_ps_prepaid.db"
    conn = connect(db_path)
    conn.execute("BEGIN")
    for migration in MIGRATIONS[:18]:
        migration(conn)
    conn.execute("PRAGMA user_version = 18")
    conn.commit()

    owner_id = users_repo.create_user(conn, "Owner", users_repo.ROLE_OWNER, "1234")
    device = ps_devices_repo.list_devices(conn)[0]
    ps_devices_repo.set_rates(conn, device["id"], 4000, 6000)
    order_id = orders_repo.create_order(conn, None, owner_id, device_id=device["id"])

    # ps_sessions_repo.create_session() always targets the CURRENT schema
    # (it now writes a minimum_waived column migration 19 adds) -- insert
    # directly against the pre-migration-19 schema instead, same
    # reasoning as _insert_order_pre_migration_8 above.
    session_id = conn.execute(
        "INSERT INTO ps_sessions (device_id, order_id, mode, started_at_utc, rate_snapshot_piasters_per_hour, "
        "device_name_snapshot, is_final, started_by) VALUES (?, ?, 'single', ?, 4000, ?, 0, ?)",
        (device["id"], order_id, to_utc_iso(utc_now()), device["name"], owner_id),
    ).lastrowid
    match_id = ps_matches_repo.create_match(conn, device["id"], order_id, "single", 2000, device["name"], owner_id)
    conn.commit()

    run_pending_migrations(conn)  # applies migration 19 on top

    assert conn.execute("PRAGMA user_version").fetchone()[0] == len(MIGRATIONS)
    tables_in_db = {row["name"] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    assert "ps_prepaid_timers" in tables_in_db

    upgraded_session = ps_sessions_repo.get_session(conn, session_id)
    assert upgraded_session is not None
    assert upgraded_session["mode"] == "single"
    assert upgraded_session["is_prepaid"] == 0
    assert upgraded_session["prepaid_timer_id"] is None
    assert upgraded_session["minimum_waived"] == 0

    kept_match = conn.execute("SELECT * FROM ps_matches WHERE id = ?", (match_id,)).fetchone()
    assert kept_match is not None
    assert kept_match["price_snapshot_piasters"] == 2000

    # A prepaid timer can now be created against the upgraded schema.
    from derby.core.db import ps_prepaid_timers_repo

    timer_id = ps_prepaid_timers_repo.create_timer(
        conn, device["id"], "single", device["name"], to_utc_iso(utc_now()), owner_id
    )
    assert ps_prepaid_timers_repo.get_timer(conn, timer_id)["status"] == "running"
    conn.close()


def test_migration_19_fresh_db_has_prepaid_table_and_settings(tmp_path):
    conn = connect(tmp_path / "fresh_ps_prepaid.db")
    run_pending_migrations(conn)

    from derby.core.db import settings_repo

    tables_in_db = {row["name"] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    assert "ps_prepaid_timers" in tables_in_db
    assert settings_repo.get(conn, "ps_alarm_sound_enabled") == "1"
    assert settings_repo.get(conn, "ps_prewarn_minutes") == "5"
    assert settings_repo.get(conn, "ps_alarm_repeat_seconds") == "10"
    conn.close()


def test_migration_20_preserves_products_categories_addons_from_19(tmp_path):
    """A cafe already on the previous schema must keep its categories,
    products, add-on groups, and add-ons exactly as they were (all
    is_archived = 0, archived_at_utc/archived_name(_ar) = NULL) when it
    upgrades to the delete/archive migration."""
    from derby.core.db import addons_repo, categories_repo, products_repo

    db_path = tmp_path / "upgrade_menu_archiving.db"
    conn = connect(db_path)
    conn.execute("BEGIN")
    for migration in MIGRATIONS[:19]:
        migration(conn)
    conn.execute("PRAGMA user_version = 19")
    conn.commit()

    category_id = categories_repo.create_category(conn, "مشروبات")
    product_id = products_repo.create_product(conn, category_id, "قهوة", "Coffee", 2500)
    group_id = addons_repo.create_group(conn, "الحجم")
    addon_id = addons_repo.create_addon(conn, group_id, "كبير", 500)

    run_pending_migrations(conn)  # applies migration 20 on top

    assert conn.execute("PRAGMA user_version").fetchone()[0] == len(MIGRATIONS)

    category = categories_repo.get_category(conn, category_id)
    assert category["name"] == "مشروبات"
    assert category["is_archived"] == 0
    assert category["archived_at_utc"] is None
    assert category["archived_name"] is None

    product = products_repo.get_product(conn, product_id)
    assert product["name_ar"] == "قهوة"
    assert product["is_archived"] == 0
    assert product["archived_at_utc"] is None
    assert product["archived_name_ar"] is None

    group = addons_repo.get_group(conn, group_id)
    assert group["name"] == "الحجم"
    assert group["is_archived"] == 0

    addon = addons_repo.get_addon(conn, addon_id)
    assert addon["name"] == "كبير"
    assert addon["is_archived"] == 0

    # The repo layer's default queries (which now filter is_archived = 0)
    # must still work against the upgraded schema.
    assert product_id in [p["id"] for p in products_repo.list_products(conn)]
    assert category_id in [c["id"] for c in categories_repo.list_categories(conn)]
    conn.close()


def test_migration_20_fresh_db_has_archive_columns(tmp_path):
    from derby.core.db import addons_repo, categories_repo, products_repo

    conn = connect(tmp_path / "fresh_menu_archiving.db")
    run_pending_migrations(conn)

    category_id = categories_repo.create_category(conn, "مشروبات")
    product_id = products_repo.create_product(conn, category_id, "قهوة", "", 2500)
    group_id = addons_repo.create_group(conn, "الحجم")
    addon_id = addons_repo.create_addon(conn, group_id, "كبير", 500)

    assert categories_repo.get_category(conn, category_id)["is_archived"] == 0
    assert products_repo.get_product(conn, product_id)["is_archived"] == 0
    assert addons_repo.get_group(conn, group_id)["is_archived"] == 0
    assert addons_repo.get_addon(conn, addon_id)["is_archived"] == 0
    conn.close()
