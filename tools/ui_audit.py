"""Dev-time ONLY layout audit. Builds the real MainWindow on a throwaway
database seeded with synthetic data (including a matches session with
players and a prepaid device), visits every screen at 1366x768, 1024x768
and 1920x1080 under offscreen Qt, saves a PNG of each to build/ui_audit/
and prints problems it can detect mechanically:
  CLIP    a label/button whose text needs more width than it was given
  SMALL   a button shorter than the touch-target minimum
  HSCROLL a scroll area that has to scroll sideways
  OFFSCR  a visible widget that sticks out of its window

Usage:  .venv\\Scripts\\python.exe tools\\ui_audit.py [--only drawer,playstation]
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import preview_screens as ps  # noqa: E402  (sets up temp dirs + offscreen Qt, seeds helpers)
from PySide2.QtWidgets import QAbstractButton, QApplication, QLabel, QScrollArea, QWidget  # noqa: E402

from derby.core.db import customers_repo, ps_devices_repo, users_repo  # noqa: E402
from derby.core.db.connection import connect  # noqa: E402
from derby.core.db.migrations import run_pending_migrations  # noqa: E402
from derby.core.theme.fonts import load_bundled_fonts  # noqa: E402
from derby.core.theme.stylesheet import build_stylesheet  # noqa: E402
from derby.features.inventory import drawer_service  # noqa: E402
from derby.features.playstation import ps_match_service as match_svc  # noqa: E402
from derby.features.playstation import ps_service
from derby.features.shell.main_window import MainWindow  # noqa: E402

SIZES = ((1366, 768), (1024, 768), (1920, 1080))
MIN_TOUCH_HEIGHT = 36
OUT = ps.PROJECT_ROOT / "build" / "ui_audit"


def _pump(app, n=40):
    for _ in range(n):
        app.processEvents()


def _problems(root: QWidget, label: str):
    found = []
    root_rect = root.rect()
    for widget in root.findChildren(QWidget):
        if not widget.isVisible() or widget.width() <= 0:
            continue
        name = "{0}({1!r})".format(type(widget).__name__, getattr(widget, "text", lambda: "")()[:30] if hasattr(widget, "text") else "")
        if isinstance(widget, QLabel) and widget.text() and not widget.wordWrap() and widget.pixmap() is None:
            if widget.sizeHint().width() > widget.width() + 3 and widget.minimumSizeHint().width() > widget.width() + 3:
                found.append("CLIP    {0} need {1} have {2}".format(name, widget.sizeHint().width(), widget.width()))
        if isinstance(widget, QAbstractButton) and widget.text():
            if widget.sizeHint().width() > widget.width() + 3 and widget.minimumSizeHint().width() > widget.width() + 3:
                found.append("CLIP    {0} need {1} have {2}".format(name, widget.sizeHint().width(), widget.width()))
            if widget.height() < MIN_TOUCH_HEIGHT and not widget.property("variant") == "chip":
                found.append("SMALL   {0} height {1}".format(name, widget.height()))
        if isinstance(widget, QScrollArea) and widget.horizontalScrollBar().isVisible():
            found.append("HSCROLL {0}".format(type(widget.widget()).__name__ if widget.widget() else "?"))
        top_left = widget.mapTo(root, widget.rect().topLeft())
        if top_left.x() + widget.width() > root_rect.width() + 4 or top_left.x() < -4:
            # widgets inside scroll areas legitimately extend; only flag direct window overflow
            parent = widget.parentWidget()
            inside_scroll = False
            while parent is not None:
                if isinstance(parent, QScrollArea):
                    inside_scroll = True
                    break
                parent = parent.parentWidget()
            if not inside_scroll:
                found.append("OFFSCR  {0} x={1} w={2} window={3}".format(name, top_left.x(), widget.width(), root_rect.width()))
    return ["[{0}] {1}".format(label, line) for line in dict.fromkeys(found)]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--only", default="")
    args = parser.parse_args()
    only = {k for k in args.only.split(",") if k}

    app = QApplication.instance() or QApplication([])
    load_bundled_fonts()
    app.setStyleSheet(build_stylesheet())
    db_path = ps._work_dir / "audit.db"
    conn = connect(db_path)
    run_pending_migrations(conn)
    ids = ps._seed(conn)
    owner = users_repo.get_user(conn, ids["owner_id"])

    drawer_service.open_drawer(conn, 50000, owner["id"])
    devices = ps_devices_repo.list_devices(conn)
    second = devices[1]
    ps_devices_repo.set_rates(conn, second["id"], 4000, 6000)
    ps_devices_repo.set_match_prices(conn, second["id"], 500, 800)
    third_id = ps_devices_repo.create_device(conn, "بلاي ستيشن 3", 4000, 6000)
    ps_service.start_prepaid_session(conn, third_id, "single", 3000, "cash", owner)
    match_svc.start_matches(conn, second["id"], "single", owner)
    for name in ("علي", "عمر", ""):
        match_svc.add_player(conn, second["id"], name, owner)
    match_svc.adjust_matches(conn, second["id"], +1, owner)
    customers_repo.create_customer(conn, "علي", None, None, None) if False else None

    OUT.mkdir(parents=True, exist_ok=True)
    problems = []
    for width, height in SIZES:
        mw = MainWindow(conn, owner, ps.IdleTimer(), db_path)
        mw.resize(width, height)
        mw.show()
        _pump(app)
        for key in list(mw._screens.keys()):
            if only and key not in only:
                continue
            mw._on_navigate(key)
            _pump(app)
            label = "{0}x{1} {2}".format(width, height, key)
            mw.grab().save(str(OUT / "{0}_{1}x{2}.png".format(key, width, height)), "PNG")
            problems.extend(_problems(mw, label))
        # dialogs
        from derby.features.playstation.ps_matches_dialog import PsMatchesDialog
        from derby.features.playstation.ps_player_dialogs import PsPlayerInvoiceDialog

        for dlabel, build in (
            ("matches_dialog", lambda: PsMatchesDialog(conn, second["id"], owner)),
            ("player_invoice", lambda: PsPlayerInvoiceDialog(conn, match_svc.get_state(conn, second["id"])["players"][0]["row"]["id"], owner)),
        ):
            if only and dlabel not in only:
                continue
            dialog = build()
            dialog.show()
            _pump(app)
            dialog.grab().save(str(OUT / "{0}_{1}x{2}.png".format(dlabel, width, height)), "PNG")
            problems.extend(_problems(dialog, "{0}x{1} {2}".format(width, height, dlabel)))
            dialog.close()
        mw.close()
    print("\n".join(problems) if problems else "no mechanical layout problems found")
    print("{0} findings; screenshots in {1}".format(len(problems), OUT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
