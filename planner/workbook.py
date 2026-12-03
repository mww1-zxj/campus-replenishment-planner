"""Generate a supplier-facing weekly plan and its exception / KPI work sheets."""
from datetime import date, timedelta
from io import BytesIO

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from planner.simulation import POLICIES, SCENARIOS, Result, Settings

FILL = PatternFill("solid", fgColor="163545")
TEAL = "087D71"
GREEN = PatternFill("solid", fgColor="EAF5F3")
RED = PatternFill("solid", fgColor="FCE8E6")
GOLD = PatternFill("solid", fgColor="FFF2D5")
NUMBER_FORMATS = {
    "date": "yyyy-mm-dd",
    "money": '"¥"#,##0.00',
    "percent": '0.00%;[Red]-0.00%;0.00%',
    "decimal": "0.00",
}
ISSUES = frozenset({"今日预计缺货", "预测缺货", "到货改期", "预算限配", "高库存预警"})


def section(sheet, row, headers, widths, rows, formats):
    """Add a typed, striped table and keep user-controlled labels as text."""
    for col, (label, width) in enumerate(zip(headers, widths, strict=True), 1):
        sheet.column_dimensions[get_column_letter(col)].width = width
        cell = sheet.cell(row, col, label)
        cell.fill, cell.font = FILL, Font(name="Arial", color="FFFFFF", bold=True, size=10)
        cell.alignment = Alignment(vertical="center", wrap_text=True)
    sheet.row_dimensions[row].height = 24
    for index, values in enumerate(rows, row + 1):
        for col, value in enumerate(values, 1):
            cell = sheet.cell(index, col, value)
            if isinstance(value, str):
                cell.data_type = "s"
            cell.font = Font(name="Arial", size=10, color="163545")
            cell.alignment = Alignment(vertical="center")
            if index % 2 == 0:
                cell.fill = GREEN
            if col in formats:
                cell.number_format = NUMBER_FORMATS[formats[col]]
        sheet.row_dimensions[index].height = 17
    return f"A{row}:{get_column_letter(len(headers))}{row + len(rows)}"


def heading(sheet, title, note, width):
    for row, text in ((2, title), (3, note)):
        sheet.merge_cells(start_row=row, start_column=1, end_row=row, end_column=width)
        cell = sheet.cell(row, 1, text)
        cell.font = Font(name="Arial", size=14 if row == 2 else 10, bold=row == 2, color=TEAL)
        cell.alignment = Alignment(vertical="center", wrap_text=True)
        sheet.row_dimensions[row].height = 24 if row == 2 else 30
    sheet.sheet_view.showGridLines = False
    sheet.sheet_view.zoomScale = 90
    sheet.print_options.horizontalCentered = True
    sheet.page_setup.orientation = "landscape"
    sheet.page_setup.fitToWidth = 1


def weekly_pack(result: Result, strategies: list[Result], settings: Settings,
                week_start: date | None = None) -> bytes:
    first, last = result.days[0]["day"], result.days[-1]["day"]
    start = week_start or max(first, last - timedelta(days=6))
    if not first <= start <= last:
        raise ValueError(f"周起始日必须在评估范围 {first} 至 {last} 内。")
    end = min(last, start + timedelta(days=6))
    by_item = {(item["day"], item["sku"]): item for item in result.items}
    orders, exceptions = [], []
    for order in result.orders:
        if start <= order["day"] <= end:
            item = by_item[order["day"], order["sku"]]
            orders.append([
                item["supplier"], order["day"], order["sku"], item["name"], item["abc_xyz"],
                order["mode"], order["quantity"] // item["pack"], order["quantity"],
                order["cost_yuan"], order["original_eta"],
            ])
    orders.sort(key=lambda row: (row[0], row[1], row[2], row[5]))
    totals = {}
    for supplier, _, _, _, _, _, boxes, units, yuan, _ in orders:
        count, box_total, unit_total, cents = totals.get(supplier, (0, 0, 0, 0))
        totals[supplier] = count + 1, box_total + boxes, unit_total + units, cents + round(yuan * 100)
    summary = [[supplier, lines, boxes, units, cents / 100]
               for supplier, (lines, boxes, units, cents) in totals.items()]
    out = Workbook()
    po = out.active
    po.title = "PO_建议单"
    exception = out.create_sheet("异常预警清单")
    kpi = out.create_sheet("策略复盘KPI")

    caption = f"{start} 至 {end}  |  {SCENARIOS[result.scenario]} · {POLICIES.get(result.policy, "风险分层 / 无备用金")}"
    heading(po, "周度采购建议单", caption + "  |  逐日历史建议，ETA 为下单时承诺日期。", 10)
    section(po, 5, ["供应商汇总", "订单行数", "合计箱数", "合计件数", "采购额（元）"],
            [20, 14, 14, 14, 15], summary, {5: "money"})
    detail = 7 + len(summary)
    po.auto_filter.ref = section(
        po, detail, ["供应商", "建议下单日", "SKU", "商品", "ABC-XYZ", "采购方式",
                     "箱数", "件数", "采购额（元）", "承诺到货日"],
        [20, 15, 13, 14, 15, 13, 10, 10, 16, 16], orders,
        {2: "date", 9: "money", 10: "date"},
    )
    po.freeze_panes = f"C{detail + 1}"

    for item in result.items:
        codes = ISSUES.intersection(item["alerts"].split(" / "))
        if start <= item["day"] <= end and codes:
            exceptions.append([
                item["day"], item["supplier"], item["sku"], item["name"], item["abc_xyz"],
                item["alerts"], item["stock_open"], item["coverage_days"],
                item["first_shortage_in_days"], item["regular_units"], item["rush_units"],
            ])
    exceptions.sort(key=lambda row: (row[0], row[8] is None, row[8] or 0, row[1], row[2]))
    heading(exception, "周度异常预警清单",
            caption + f"  |  高库存门槛 > {settings.overflow_days} 天。", 11)
    exception.auto_filter.ref = section(
        exception, 5, ["日期", "供应商", "SKU", "商品", "ABC-XYZ", "异常或行动",
                       "期初现货", "前瞻覆盖天数", "预计短缺（天后）", "常规件数", "加急件数"],
        [15, 19, 13, 14, 14, 46, 13, 16, 18, 13, 13], exceptions,
        {1: "date", 8: "decimal"},
    )
    exception.freeze_panes = "D6"
    for i, row in enumerate(exceptions, 6):
        signal = row[5]
        if "缺货" in signal:
            exception.cell(i, 6).fill = RED
        elif "高库存" in signal:
            exception.cell(i, 6).fill = GOLD

    rows = []
    for strategy in strategies:
        metrics = strategy.metrics()
        rows.append([
            POLICIES.get(strategy.policy, "风险分层 / 无备用金"),
            metrics["fill_rate"], metrics["critical_fill_rate"], metrics["forecast_wape"],
            metrics["forecast_bias"], metrics["doh"], metrics["avg_inventory_yuan"],
            metrics["lost_units"], metrics["stockout_sku_days"], metrics["high_inventory_sku_days"],
            metrics["buy_yuan"], metrics["rush_yuan"],
        ])
    heading(kpi, "策略复盘 KPI",
            f"{first} 至 {last} 完整评估期  |  {SCENARIOS[result.scenario]}  |  "
            f"每周期 ¥{settings.budget_cents / 100:,.0f}，其中 ¥{settings.reserve_cents / 100:,.0f} 为加急。", 12)
    kpi.auto_filter.ref = section(
        kpi, 5, ["策略", "数量满足率", "关键 SKU 满足率", "WAPE", "Forecast Bias", "DOH（天）",
                 "平均库存金额", "失销件数", "缺货 SKU 日", "高库存 SKU 日", "采购总额", "加急采购额"],
        [24, 15, 19, 13, 17, 14, 17, 13, 15, 16, 15, 16], rows,
        {2: "percent", 3: "percent", 4: "percent", 5: "percent", 6: "decimal", 7: "money",
         11: "money", 12: "money"},
    )
    kpi.freeze_panes = "B6"
    buffer = BytesIO()
    out.save(buffer)
    return buffer.getvalue()
