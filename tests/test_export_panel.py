"""Drives the real ExportPanel widget, including its background
QThread -- waited for explicitly (worker.wait()) and then flushed with
processEvents() instead of running a real event loop."""
from __future__ import annotations

from pathlib import Path

import pytest
from PySide2.QtWidgets import QApplication, QFileDialog

from derby.core.i18n import ar
from derby.core.utils import error_log
from derby.features.reports.export_panel import ExportPanel


@pytest.fixture(autouse=True)
def _reset_error_logger():
    # Export failures now log the real traceback via error_log (see
    # export_worker.py/export_panel.py); its logger is cached globally, so
    # reset it per test the same way tests/test_error_log.py does, or a
    # later test's assertions could see an earlier test's log file.
    error_log.reset_logger_for_tests()
    yield
    error_log.reset_logger_for_tests()


def _flush_events(times=20):
    for _ in range(times):
        QApplication.processEvents()


def test_csv_export_succeeds_and_shows_open_folder_button(qapp, tmp_path, monkeypatch):
    target = tmp_path / "out.csv"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", staticmethod(lambda *a, **k: (str(target), "")))

    written = []

    def _csv_fn(path: Path) -> None:
        path.write_text("hello", encoding="utf-8")
        written.append(path)

    panel = ExportPanel(lambda: "تقرير")
    panel.set_exporters(csv_fn=_csv_fn)
    panel._on_export_clicked("csv")

    assert panel._worker is not None
    panel._worker.wait(2000)
    _flush_events()

    assert written == [target]
    assert target.read_text(encoding="utf-8") == "hello"
    assert panel._open_folder_button.isHidden() is False
    assert "تم التصدير" in panel._status_label.text()


def test_export_failure_shows_friendly_arabic_message_and_logs_the_real_error(qapp, tmp_path, monkeypatch):
    # The status label must never show a raw (often English) exception
    # message -- e.g. the sqlite cross-thread error this bug was about --
    # only a friendly Arabic message, with the real detail logged instead.
    target = tmp_path / "out.csv"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", staticmethod(lambda *a, **k: (str(target), "")))

    def _failing_fn(path: Path) -> None:
        raise ValueError("some raw technical detail, e.g. SQLite objects created in a thread")

    panel = ExportPanel(lambda: "تقرير")
    panel.set_exporters(csv_fn=_failing_fn)
    panel._on_export_clicked("csv")
    panel._worker.wait(2000)
    _flush_events()

    assert panel._status_label.text() == ar.EXPORT_FAILED
    assert "SQLite objects created in a thread" not in panel._status_label.text()
    assert panel._csv_button.isEnabled() is True

    logged = error_log.log_path().read_text(encoding="utf-8")
    assert "ValueError" in logged
    assert "some raw technical detail, e.g. SQLite objects created in a thread" in logged


def test_cancelling_the_file_dialog_does_nothing(qapp, tmp_path, monkeypatch):
    monkeypatch.setattr(QFileDialog, "getSaveFileName", staticmethod(lambda *a, **k: ("", "")))
    panel = ExportPanel(lambda: "تقرير")
    panel.set_exporters(csv_fn=lambda path: path.write_text("x"))
    panel._on_export_clicked("csv")
    assert panel._worker is None


def test_pdf_export_runs_on_the_gui_thread_not_the_worker(qapp, tmp_path, monkeypatch):
    # PDF rendering (QTextDocument/QPdfWriter/QFont) is not run on
    # ExportWorker's background QThread -- see export_panel.py's module
    # docstring -- so a pdf_fn export must never spin up panel._worker.
    import threading

    target = tmp_path / "out.pdf"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", staticmethod(lambda *a, **k: (str(target), "")))

    seen_thread_ids = []

    def _pdf_fn(path: Path) -> None:
        seen_thread_ids.append(threading.get_ident())
        path.write_bytes(b"%PDF-fake")

    panel = ExportPanel(lambda: "تقرير")
    panel.set_exporters(pdf_fn=_pdf_fn)
    panel._on_export_clicked("pdf")
    _flush_events()

    assert panel._worker is None  # no background QThread was ever created
    assert seen_thread_ids == [threading.get_ident()]  # ran on THIS (main) thread
    assert target.read_bytes() == b"%PDF-fake"
    assert "تم التصدير" in panel._status_label.text()


def test_pdf_export_failure_shows_friendly_message_and_logs_the_real_error(qapp, tmp_path, monkeypatch):
    target = tmp_path / "out.pdf"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", staticmethod(lambda *a, **k: (str(target), "")))

    def _failing_pdf_fn(path: Path) -> None:
        raise RuntimeError("some raw technical pdf rendering detail")

    panel = ExportPanel(lambda: "تقرير")
    panel.set_exporters(pdf_fn=_failing_pdf_fn)
    panel._on_export_clicked("pdf")
    _flush_events()

    assert panel._worker is None
    assert panel._status_label.text() == ar.EXPORT_FAILED
    assert panel._pdf_button.isEnabled() is True
    assert target.exists() is False

    logged = error_log.log_path().read_text(encoding="utf-8")
    assert "RuntimeError" in logged
    assert "some raw technical pdf rendering detail" in logged
