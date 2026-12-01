"""Exporting a report, an expenses list, or a sales-log list to CSV,
Excel (.xlsx via openpyxl, imported lazily so it never slows down app
startup), or PDF (Qt-only: QPdfWriter + QTextDocument). No Qt widgets
here -- this module only writes files, so it is usable from a worker
thread (see derby/features/reports/export_worker.py) without touching
the UI thread.
"""
from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import List, Sequence, Tuple

from derby.core.theme import tokens
from derby.core.theme.fonts import CAIRO_FAMILY, load_bundled_fonts
from derby.core.utils.money import piasters_to_egp_float, piasters_to_plain_text
from derby.core.utils.resource_path import resource_path
from derby.features.reports.report_service import ReportResult

_SHEET_NAME_FORBIDDEN = re.compile(r'[\\/*?:\[\]]')


@dataclass
class ExportSection:
    title: str
    headers: List[str]
    rows: List[List] = field(default_factory=list)
    money_columns: Tuple[int, ...] = ()


# --- building sections from domain data -------------------------------------


def _hours_minutes(minutes: int) -> str:
    return "{0:02d}:{1:02d}".format(minutes // 60, minutes % 60)


def report_sections(report: ReportResult) -> List[ExportSection]:
    # Split in two: invoice count is a plain integer, while every other
    # summary figure is money -- keeping them in separate sections lets
    # money_columns stay a simple per-SECTION tuple (every row in the
    # money section really is money, so no per-row exception is needed).
    invoice_count = ExportSection("عدد الفواتير", ["عدد الفواتير"], [[report.invoice_count]])
    summary = ExportSection(
        "الملخص المالي",
        ["البيان", "القيمة (ج.م)"],
        [
            ["إجمالي المبيعات", report.net_sales_piasters],
            ["إجمالي الخصومات", report.discount_total_piasters],
            ["متوسط الفاتورة", report.average_invoice_piasters],
            ["متوسط اليوم", report.average_per_day_piasters],
            ["إجمالي المصروفات", report.expenses_total_piasters],
            ["الربح", report.profit_piasters],
            ["تكلفة البضاعة المباعة", report.cogs_piasters],
            ["الربح الإجمالي", report.gross_profit_piasters],
            ["المصروفات التشغيلية", report.operating_expenses_piasters],
            ["الربح الصافي", report.net_profit_piasters],
            ["إيرادات الكافيه", report.food_drinks_revenue_piasters],
            ["إيرادات البلايستيشن", report.ps_total_revenue_piasters],
            ["إيرادات الماتشات (ضمن إيرادات البلايستيشن)", report.match_revenue_total_piasters],
            ["تكلفة الهالك", report.waste_cost_piasters],
        ],
        money_columns=(1,),
    )

    payment_methods = ExportSection(
        "طرق الدفع",
        ["الطريقة", "العدد", "الإجمالي (ج.م)"],
        [
            ["نقدي", report.payment_methods["cash"].count, report.payment_methods["cash"].total_piasters],
            ["إنستاباي", report.payment_methods["instapay"].count, report.payment_methods["instapay"].total_piasters],
            ["آجل", report.payment_methods["credit"].count, report.payment_methods["credit"].total_piasters],
        ],
        money_columns=(2,),
    )

    top_by_qty = ExportSection(
        "الأصناف الأكثر طلبًا (الكمية)",
        ["الصنف", "الكمية", "الإيراد (ج.م)"],
        [[item.name, item.qty, item.revenue_piasters] for item in report.top_items_by_qty],
        money_columns=(2,),
    )
    top_by_revenue = ExportSection(
        "الأصناف الأكثر إيرادًا",
        ["الصنف", "الكمية", "الإيراد (ج.م)"],
        [[item.name, item.qty, item.revenue_piasters] for item in report.top_items_by_revenue],
        money_columns=(2,),
    )
    sales_by_category = ExportSection(
        "المبيعات حسب القسم",
        ["القسم", "الإيراد (ج.م)"],
        [[c.category, c.total_piasters] for c in report.sales_by_category],
        money_columns=(1,),
    )
    ps_devices = ExportSection(
        "البلاي ستيشن",
        [
            "الجهاز", "الإيراد (ج.م)", "عدد الساعات",
            "ماتش فردي (عدد)", "ماتش فردي (ج.م)", "ماتش مشترك (عدد)", "ماتش مشترك (ج.م)",
        ],
        [
            [
                d.device_name, d.revenue_piasters, _hours_minutes(d.minutes),
                d.single_match_count, d.single_match_revenue_piasters,
                d.multi_match_count, d.multi_match_revenue_piasters,
            ]
            for d in report.ps_devices
        ],
        money_columns=(1, 4, 6),
    )
    expenses_by_category = ExportSection(
        "المصروفات حسب النوع",
        ["النوع", "الإجمالي (ج.م)"],
        [[c.category, c.total_piasters] for c in report.expenses_by_category],
        money_columns=(1,),
    )
    per_day = ExportSection(
        "تفاصيل الأيام",
        ["التاريخ", "عدد الفواتير", "المبيعات (ج.م)", "المصروفات (ج.م)", "الربح (ج.م)"],
        [
            [d.day.isoformat(), d.invoice_count, d.net_sales_piasters, d.expenses_piasters, d.profit_piasters]
            for d in report.per_day
        ],
        money_columns=(2, 3, 4),
    )

    top_by_profit = ExportSection(
        "الأصناف الأكثر ربحًا",
        ["الصنف", "الإيراد (ج.م)", "الربح (ج.م)"],
        [[item.name, item.revenue_piasters, item.profit_piasters] for item in report.top_items_by_profit],
        money_columns=(1, 2),
    )
    low_margin = ExportSection(
        "هامش منخفض أو سالب",
        ["الصنف", "الإيراد (ج.م)", "الربح (ج.م)"],
        [[item.name, item.revenue_piasters, item.profit_piasters] for item in report.low_margin_items],
        money_columns=(1, 2),
    )

    return [
        invoice_count, summary, payment_methods, top_by_qty, top_by_revenue, top_by_profit, low_margin,
        sales_by_category, ps_devices, expenses_by_category, per_day,
    ]


def expenses_sections(expense_rows, category_name_by_id) -> List[ExportSection]:
    rows = [
        [
            expense["expense_date"],
            category_name_by_id.get(expense["category_id"], ""),
            expense["description"] or "",
            expense["amount_piasters"],
            "ملغي" if expense["status"] == "void" else "فعّال",
        ]
        for expense in expense_rows
    ]
    section = ExportSection("المصروفات", ["التاريخ", "النوع", "الوصف", "المبلغ (ج.م)", "الحالة"], rows, money_columns=(3,))
    return [section]


def sales_log_sections(order_rows, table_text_by_order, cashier_name_by_order) -> List[ExportSection]:
    _method_labels = {"cash": "نقدي", "instapay": "إنستاباي"}
    _status_labels = {"paid": "مدفوعة", "void": "باطلة"}
    rows = [
        [
            order["invoice_no"] or "",
            table_text_by_order.get(order["id"], ""),
            order["total_piasters"],
            _method_labels.get(order["payment_method"], order["payment_method"] or ""),
            cashier_name_by_order.get(order["id"], ""),
            _status_labels.get(order["status"], order["status"]),
        ]
        for order in order_rows
    ]
    section = ExportSection(
        "سجل المبيعات",
        ["رقم الفاتورة", "الترابيزة/الجهاز", "الإجمالي (ج.م)", "طريقة الدفع", "الكاشير", "الحالة"],
        rows,
        money_columns=(2,),
    )
    return [section]


def stock_sections(stock_items) -> List[ExportSection]:
    rows = [
        [
            item["name"], item["unit"], item["current_qty"], item["min_qty"],
            int(round(item["avg_cost_piasters"])),
            int(round(item["current_qty"] * item["avg_cost_piasters"])),
        ]
        for item in stock_items
    ]
    section = ExportSection(
        "المخزون", ["الاسم", "الوحدة", "الكمية", "الحد الأدنى", "متوسط التكلفة (ج.م)", "القيمة (ج.م)"],
        rows, money_columns=(4, 5),
    )
    return [section]


def purchases_sections(purchases, supplier_name_by_id) -> List[ExportSection]:
    rows = [
        [
            purchase["purchase_date"], supplier_name_by_id.get(purchase["supplier_id"], "—"),
            purchase["total_cost_piasters"], "مدفوع" if purchase["is_paid"] else "غير مدفوع",
        ]
        for purchase in purchases
    ]
    section = ExportSection(
        "المشتريات", ["التاريخ", "المورد", "الإجمالي (ج.م)", "الحالة"], rows, money_columns=(2,)
    )
    return [section]


def audit_log_sections(entries) -> List[ExportSection]:
    from derby.features.audit.action_labels import (
        label_for_action,  # local import: audit is a separate feature
    )

    rows = [
        [
            entry["at_utc"][:16].replace("T", " "),
            entry["business_date"] or "",
            entry["user_name"] or "",
            label_for_action(entry["action"]),
            "{0} #{1}".format(entry["entity_type"], entry["entity_id"]) if entry["entity_type"] else "",
            entry["summary_ar"] or entry["details"] or "",
            entry["severity"],
        ]
        for entry in entries
    ]
    section = ExportSection(
        "سجل العمليات",
        ["الوقت (UTC)", "يوم العمل", "المستخدم", "العملية", "العنصر", "الوصف", "الخطورة"],
        rows,
    )
    return [section]


def drawer_sections(entries, counts) -> List[ExportSection]:
    entry_rows = [
        [entry["created_at_utc"][:16].replace("T", " "), entry["entry_type"], entry["amount_delta_piasters"], entry["note"] or ""]
        for entry in entries
    ]
    entries_section = ExportSection(
        "سجل الحركة", ["الوقت", "النوع", "المبلغ (ج.م)", "ملاحظة"], entry_rows, money_columns=(2,)
    )
    count_rows = [
        [count["created_at_utc"][:16].replace("T", " "), count["expected_piasters"], count["counted_piasters"], count["difference_piasters"]]
        for count in counts
    ]
    counts_section = ExportSection(
        "سجل الجرد", ["الوقت", "المتوقع (ج.م)", "المعدود (ج.م)", "الفرق (ج.م)"], count_rows, money_columns=(1, 2, 3)
    )
    return [entries_section, counts_section]


# --- CSV ---------------------------------------------------------------------


def write_csv_sections(sections: Sequence[ExportSection], path: Path) -> None:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\r\n")
    for section in sections:
        writer.writerow([section.title])
        writer.writerow(section.headers)
        for row in section.rows:
            rendered = [
                piasters_to_plain_text(value) if index in section.money_columns else value
                for index, value in enumerate(row)
            ]
            writer.writerow(rendered)
        writer.writerow([])
    path.write_text(buffer.getvalue(), encoding="utf-8-sig")


# --- Excel (.xlsx) -----------------------------------------------------------


def _safe_sheet_name(title: str, used_names) -> str:
    cleaned = _SHEET_NAME_FORBIDDEN.sub("", title)[:31] or "ورقة"
    name = cleaned
    suffix = 2
    while name in used_names:
        name = "{0}{1}".format(cleaned[: 31 - len(str(suffix)) - 1], suffix)
        suffix += 1
    used_names.add(name)
    return name


def write_xlsx_sections(sections: Sequence[ExportSection], path: Path) -> None:
    import openpyxl  # lazy import -- keeps app startup free of this cost
    from openpyxl.styles import Font, PatternFill

    header_fill = PatternFill(start_color=tokens.AMBER_500.lstrip("#"), end_color=tokens.AMBER_500.lstrip("#"), fill_type="solid")
    header_font = Font(color=tokens.JET_BLACK.lstrip("#"), bold=True)

    workbook = openpyxl.Workbook()
    workbook.remove(workbook.active)
    used_names = set()

    for section in sections:
        sheet = workbook.create_sheet(title=_safe_sheet_name(section.title, used_names))
        sheet.sheet_view.rightToLeft = True
        sheet.append(section.headers)
        for cell in sheet[1]:
            cell.fill = header_fill
            cell.font = header_font
        for row in section.rows:
            rendered = [
                piasters_to_egp_float(value) if index in section.money_columns else value
                for index, value in enumerate(row)
            ]
            sheet.append(rendered)
        for money_index in section.money_columns:
            column_letter = sheet.cell(row=1, column=money_index + 1).column_letter
            for cell in sheet[column_letter][1:]:
                cell.number_format = "0.00"
        for column_index, header in enumerate(section.headers, start=1):
            column_letter = sheet.cell(row=1, column=column_index).column_letter
            sheet.column_dimensions[column_letter].width = max(12, len(str(header)) + 4)

    workbook.save(str(path))


# --- PDF ---------------------------------------------------------------------


def _html_table(section: ExportSection) -> str:
    header_cells = "".join(
        "<th style='background-color:{bg}; color:{fg}; border:1px solid {border};'>{text}</th>".format(
            bg=tokens.AMBER_100, fg=tokens.TEXT_ON_AMBER, border=tokens.SURFACE_BORDER, text=h
        )
        for h in section.headers
    )
    body_rows = []
    for row in section.rows:
        cells = []
        for index, value in enumerate(row):
            text = piasters_to_plain_text(value) if index in section.money_columns else str(value)
            cells.append("<td style='border:1px solid {0};'>{1}</td>".format(tokens.SURFACE_BORDER, text))
        body_rows.append("<tr>{0}</tr>".format("".join(cells)))
    return (
        "<h3 style='color:{title_color};'>{title}</h3>"
        "<table border='0' cellspacing='0' cellpadding='4' width='100%'>"
        "<tr>{header}</tr>{body}</table><br/>"
    ).format(title_color=tokens.TEXT_PRIMARY, title=section.title, header=header_cells, body="".join(body_rows))


def _logo_header_html() -> str:
    # Printer-friendly: white background, black mark (not amber -- amber
    # ink is expensive/inconsistent on a typical office printer), a thin
    # amber accent rule underneath instead of a filled band.
    logo_path = resource_path("assets", "brand", "icon-mark-mono-black-128.png")
    if not logo_path.exists():
        return ""
    return (
        "<table border='0' cellspacing='0' cellpadding='0' width='100%'>"
        "<tr><td width='64'><img src='{src}' height='48'/></td>"
        "<td style='font-size:16pt; font-weight:bold;'>DERBY</td></tr></table>"
        "<hr style='border:none; border-top:3px solid {amber}; margin:4px 0 10px 0;'/>"
    ).format(src=logo_path.resolve().as_uri(), amber=tokens.AMBER_500)


def build_report_html(sections: Sequence[ExportSection], cafe_name: str, period_text: str, generated_text: str) -> str:
    tables_html = "".join(_html_table(section) for section in sections)
    return (
        "<html><body dir='rtl' style='font-family: {font}; font-size: 11pt; color:{text};'>"
        "{logo_header}"
        "<h1>{cafe}</h1>"
        "<p>{period}</p>"
        "<p>{generated}</p>"
        "{tables}"
        "</body></html>"
    ).format(
        font=CAIRO_FAMILY,
        text=tokens.TEXT_PRIMARY,
        logo_header=_logo_header_html(),
        cafe=cafe_name,
        period=period_text,
        generated=generated_text,
        tables=tables_html,
    )


def render_html_to_pdf(html: str, path: Path) -> None:
    load_bundled_fonts()
    # Imported here (not at module top) so a headless worker thread never
    # pays for Qt GUI classes unless a PDF export is actually requested.
    from PySide2.QtCore import QMarginsF, QRectF, Qt
    from PySide2.QtGui import QFont, QPagedPaintDevice, QPageLayout, QPainter, QPdfWriter, QTextDocument

    writer = QPdfWriter(str(path))
    writer.setPageSize(QPagedPaintDevice.A4)
    writer.setPageMargins(QMarginsF(12, 12, 12, 16), QPageLayout.Millimeter)
    writer.setResolution(150)

    document = QTextDocument()
    document.setDefaultFont(QFont(CAIRO_FAMILY, 10))
    document.setHtml(html)

    page_width = writer.width()
    footer_height = writer.height() * 0.04
    page_height = writer.height() - footer_height
    document.setPageSize(QRectF(0, 0, page_width, page_height).size())

    painter = QPainter(writer)
    painter.setLayoutDirection(Qt.RightToLeft)
    page_count = max(1, document.pageCount())
    for page_index in range(page_count):
        if page_index > 0:
            writer.newPage()
        clip_rect = QRectF(0, page_index * page_height, page_width, page_height)
        painter.save()
        painter.translate(0, -clip_rect.top())
        document.drawContents(painter, clip_rect)
        painter.restore()
        footer_text = "صفحة {0} من {1}".format(page_index + 1, page_count)
        painter.drawText(QRectF(0, page_height, page_width, footer_height), Qt.AlignCenter, footer_text)
    painter.end()


def export_report_pdf(
    report: ReportResult, cafe_name: str, generated_at_cairo: datetime, path: Path
) -> None:
    period_text = "الفترة: {0} إلى {1}".format(report.start_date.isoformat(), report.end_date.isoformat())
    generated_text = "تم الإنشاء: {0}".format(generated_at_cairo.strftime("%Y-%m-%d %H:%M"))
    html = build_report_html(report_sections(report), cafe_name or "ديربي", period_text, generated_text)
    render_html_to_pdf(html, path)


# --- convenience top-level exports -------------------------------------------


def export_report_csv(report: ReportResult, path: Path) -> None:
    write_csv_sections(report_sections(report), path)


def export_report_xlsx(report: ReportResult, path: Path) -> None:
    write_xlsx_sections(report_sections(report), path)


def export_expenses_csv(expense_rows, category_name_by_id, path: Path) -> None:
    write_csv_sections(expenses_sections(expense_rows, category_name_by_id), path)


def export_expenses_xlsx(expense_rows, category_name_by_id, path: Path) -> None:
    write_xlsx_sections(expenses_sections(expense_rows, category_name_by_id), path)


def export_sales_log_csv(order_rows, table_text_by_order, cashier_name_by_order, path: Path) -> None:
    write_csv_sections(sales_log_sections(order_rows, table_text_by_order, cashier_name_by_order), path)


def export_sales_log_xlsx(order_rows, table_text_by_order, cashier_name_by_order, path: Path) -> None:
    write_xlsx_sections(sales_log_sections(order_rows, table_text_by_order, cashier_name_by_order), path)


def export_stock_csv(stock_items, path: Path) -> None:
    write_csv_sections(stock_sections(stock_items), path)


def export_stock_xlsx(stock_items, path: Path) -> None:
    write_xlsx_sections(stock_sections(stock_items), path)


def export_purchases_csv(purchases, supplier_name_by_id, path: Path) -> None:
    write_csv_sections(purchases_sections(purchases, supplier_name_by_id), path)


def export_purchases_xlsx(purchases, supplier_name_by_id, path: Path) -> None:
    write_xlsx_sections(purchases_sections(purchases, supplier_name_by_id), path)


def export_drawer_csv(entries, counts, path: Path) -> None:
    write_csv_sections(drawer_sections(entries, counts), path)


def export_drawer_xlsx(entries, counts, path: Path) -> None:
    write_xlsx_sections(drawer_sections(entries, counts), path)
