"""A reusable CSV/Excel/PDF export row: QFileDialog to pick the target
file (defaulting to Documents\\Derby\\Exports), a background QThread so
a slow CSV/Excel write never freezes the UI, a progress label, and an
"open folder" button once the file is written. Shared by the Reports,
Expenses, Inventory, Drawer, Audit log, and Payroll screens so each one
only has to supply its own exporter callables.

PDF is the one exception: it does NOT run on ExportWorker's background
QThread. Rendering a PDF goes through QTextDocument/QPdfWriter/QFont,
and PySide2 5.15.2 does not document those as safe to use off the GUI
thread (QTextDocument's layout engine and the font database in
particular are known trouble spots for other Qt bindings when driven
from a worker thread) -- so unlike CSV/XLSX, a PDF is rendered right
here on the main thread, synchronously, in _export_pdf_on_gui_thread.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Callable

from PySide2.QtWidgets import QApplication, QFileDialog, QHBoxLayout, QLabel, QPushButton, QWidget

from derby.core.i18n import ar
from derby.core.theme import tokens
from derby.core.utils import error_log
from derby.core.utils.paths import default_export_dir
from derby.features.reports.export_worker import ExportWorker


class ExportPanel(QWidget):
    def __init__(self, default_filename_stem: Callable[[], str], parent: QWidget = None) -> None:
        super().__init__(parent)
        self._default_filename_stem = default_filename_stem
        self._exporters = {}  # extension -> (dialog_filter, export_fn(path))
        self._last_folder: Path = None
        self._worker: ExportWorker = None
        self._before_export_fn: Callable[[], None] = None
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(tokens.SPACE_3)
        self._csv_button = QPushButton(ar.EXPORT_CSV_BUTTON)
        self._csv_button.clicked.connect(lambda: self._on_export_clicked("csv"))
        layout.addWidget(self._csv_button)

        self._xlsx_button = QPushButton(ar.EXPORT_XLSX_BUTTON)
        self._xlsx_button.clicked.connect(lambda: self._on_export_clicked("xlsx"))
        layout.addWidget(self._xlsx_button)

        self._pdf_button = QPushButton(ar.EXPORT_PDF_BUTTON)
        self._pdf_button.clicked.connect(lambda: self._on_export_clicked("pdf"))
        layout.addWidget(self._pdf_button)

        self._status_label = QLabel("")
        layout.addWidget(self._status_label)

        self._open_folder_button = QPushButton(ar.EXPORT_OPEN_FOLDER_BUTTON)
        self._open_folder_button.setVisible(False)
        self._open_folder_button.clicked.connect(self._on_open_folder)
        layout.addWidget(self._open_folder_button)
        layout.addStretch(1)

    def set_exporters(self, csv_fn=None, xlsx_fn=None, pdf_fn=None, before_export_fn=None) -> None:
        """Each fn takes one argument (the destination Path) and writes the
        file. csv_fn/xlsx_fn run on ExportWorker's background QThread, so
        they must only touch plain in-memory data, never the sqlite3
        connection directly (see reports_screen.py: self._report is
        fetched on the main thread at reload() time, not inside
        _export_csv). pdf_fn runs synchronously on the MAIN thread instead
        (see the module docstring), so it MAY read self._conn directly.
        `before_export_fn`, if given, runs synchronously on the MAIN
        thread right before csv_fn/xlsx_fn/pdf_fn -- for a screen whose
        export set (e.g. "every row matching the current filters", not
        just the current page) must be queried fresh at export time
        rather than kept from reload().
        """
        self._exporters = {"csv": csv_fn, "xlsx": xlsx_fn, "pdf": pdf_fn}
        self._before_export_fn = before_export_fn

    def _on_export_clicked(self, extension: str) -> None:
        export_fn = self._exporters.get(extension)
        if export_fn is None:
            return
        if self._before_export_fn is not None:
            self._before_export_fn()
        export_dir = default_export_dir()
        export_dir.mkdir(parents=True, exist_ok=True)
        suggested = str(export_dir / "{0}.{1}".format(self._default_filename_stem(), extension))
        filters = {"csv": "CSV (*.csv)", "xlsx": "Excel (*.xlsx)", "pdf": "PDF (*.pdf)"}
        titles = {"csv": ar.EXPORT_CSV_BUTTON, "xlsx": ar.EXPORT_XLSX_BUTTON, "pdf": ar.EXPORT_PDF_BUTTON}
        file_path, _filter = QFileDialog.getSaveFileName(self, titles[extension], suggested, filters[extension])
        if not file_path:
            return
        path = Path(file_path)
        if extension == "pdf":
            self._export_pdf_on_gui_thread(export_fn, path)
        else:
            self._start_export(export_fn, path)

    def _start_export(self, export_fn, path: Path) -> None:
        self._set_buttons_enabled(False)
        self._open_folder_button.setVisible(False)
        self._status_label.setText(ar.EXPORT_IN_PROGRESS)

        def _run():
            export_fn(path)
            return path

        self._worker = ExportWorker(_run)
        self._worker.finished_ok.connect(self._on_export_done)
        self._worker.finished_error.connect(self._on_export_failed)
        self._worker.start()

    def _export_pdf_on_gui_thread(self, export_fn, path: Path) -> None:
        # See the module docstring: PDF rendering stays on the GUI thread,
        # unlike csv_fn/xlsx_fn above. processEvents() flushes the
        # "in progress" label/disabled buttons onto the screen before the
        # (normally sub-second, but blocking) render call runs, so the UI
        # still gives feedback instead of looking frozen with no reason.
        self._set_buttons_enabled(False)
        self._open_folder_button.setVisible(False)
        self._status_label.setText(ar.EXPORT_IN_PROGRESS)
        QApplication.processEvents()
        try:
            export_fn(path)
        except Exception:  # noqa: BLE001 -- the real detail goes to the log, not the UI
            error_log.log_exception(*sys.exc_info())
            self._on_export_failed(ar.EXPORT_FAILED)
            return
        self._on_export_done(str(path))

    def _set_buttons_enabled(self, enabled: bool) -> None:
        self._csv_button.setEnabled(enabled)
        self._xlsx_button.setEnabled(enabled)
        self._pdf_button.setEnabled(enabled)

    def _on_export_done(self, path_text: str) -> None:
        self._set_buttons_enabled(True)
        self._status_label.setText(ar.EXPORT_SUCCESS.format(path=path_text))
        self._last_folder = Path(path_text).parent
        self._open_folder_button.setVisible(True)

    def _on_export_failed(self, message: str) -> None:
        # `message` is already a friendly, final Arabic string (ExportWorker
        # and _export_pdf_on_gui_thread both log the real traceback and emit
        # ar.EXPORT_FAILED -- never the raw, often-English, exception text).
        self._set_buttons_enabled(True)
        self._status_label.setText(message)

    def _on_open_folder(self) -> None:
        if self._last_folder is not None and hasattr(os, "startfile"):
            os.startfile(str(self._last_folder))  # noqa: S606 -- opens Explorer on a local folder, Windows-only
