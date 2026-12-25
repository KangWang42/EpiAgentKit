#!/usr/bin/env python3
"""把整理好的数据写成一份供程序读取的 CSV 和一份供研究者审阅的 Excel。"""

from __future__ import annotations

import csv
from collections import Counter
from datetime import date, datetime
from itertools import groupby
from pathlib import Path
from statistics import median

from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.formatting.rule import Rule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.styles.differential import DifferentialStyle
from openpyxl.utils import get_column_letter


FIELDS = ("name", "label", "group", "unit", "note")
OVERVIEW_FROM = 31  # 变量达到此数时加入类别总览
COLORS = (
    "BDD7EE", "E2C48D", "FFE699", "F8CBAD", "C6E0B4", "D9C3EC", "FFB3B3", "A9E3DD",
    "F4E04D", "9DC3E6", "F4B183", "F7B6D2", "A9D18E", "FF9F9F", "FFD966", "B4C7F7",
    "D5B8A0", "8FD9F0", "E6E08A", "C5A3D9", "C9D3DC", "8CD6A8",
)
KEY_COLOR = "D9D9D9"
EMPTY_COLOR = "FF9F9F"  # 某一年全部为空
FONT = "微软雅黑"
EDGE = Border(*[Side(style="thin", color="BFBFBF")] * 4)


def write_research_data(data, dictionary, stem, keys, log=None, year=None, extra=None):
    """data 和 dictionary 为 DataFrame 或字典列表，stem 为不含扩展名的路径，keys 为编号列的英文名。

    dictionary 中 review_only 为真的变量只写入 Excel。
    log 为处理记录，每条规则一行：stage 环节、item 涉及内容、problem 发现的问题、action 处理方式、count 影响数量、
    unit 计数单位、before 和 after 处理前后的数量、change 不能用前后数量表示的变动、basis 依据。year 为年份列的英文名，用于列出分年有值比例。
    extra 为附加工作表：{工作表名: 表格}。
    """
    rows, about = _records(data), _records(dictionary)
    about = _arrange(rows, about, list(keys))
    stem = Path(stem)
    stem.parent.mkdir(parents=True, exist_ok=True)
    workbook_path, csv_path = (stem.with_name(stem.name + suffix) for suffix in (".xlsx", ".csv"))

    book = Workbook(write_only=True)
    colors = _colors(about)
    sheets = list(dict.fromkeys(v["sheet"] for v in about if v["name"] not in keys)) or ["数据"]
    if len(about) >= OVERVIEW_FROM:
        _overview(book, about, colors, len(sheets) > 1)
    _variables(book, about, colors, rows, len(sheets) > 1, keys)
    if log is not None and len(log):
        _log(book, _records(log))
    if year:
        _yearly(book, [v for v in about if v["name"] not in (*keys, year)], colors, rows, year)
    for sheet in sheets:
        _data(book, sheet, [v for v in about if v["name"] in keys or v["sheet"] == sheet], colors, rows, len(keys))
    for title, table in (extra or {}).items():
        _extra(book, title, _records(table))
    book.save(workbook_path)

    names = [v["name"] for v in about if not v.get("review_only")]
    with csv_path.open("w", encoding="utf-8-sig", newline="") as file:
        out = csv.writer(file, lineterminator="\n")
        out.writerow(names)
        out.writerows([_text(row[name]) for name in names] for row in rows)
    return csv_path, workbook_path


def _records(table):
    if not hasattr(table, "to_dict"):
        return [{k: _plain(v) for k, v in row.items()} for row in table]
    return [{k: _plain(v) for k, v in row.items()} for row in table.to_dict("records")]


def _plain(value):
    """统一缺失值，并把 pandas 和 numpy 的单个值转成 Python 类型。"""
    if value is None or type(value).__name__ in ("NAType", "NaTType") or value != value:
        return None
    if hasattr(value, "to_pydatetime"):
        return value.to_pydatetime()
    if hasattr(value, "item"):
        value = value.item()
    return int(value) if isinstance(value, bool) else None if value == "" else value


def _arrange(rows, about, keys):
    """核对变量说明，编号列在最前，同一工作表内同类变量相邻。"""
    if not rows:
        raise ValueError("数据没有记录")
    for v in about:
        for field in FIELDS:
            v.setdefault(field, None)
        v["sheet"] = v.get("sheet") or "数据"
        if not (v["name"] and v["label"] and v["group"]):
            raise ValueError(f"变量说明缺少英文列名、中文名或类别：{v['name'] or v['label']}")
    names, columns = [v["name"] for v in about], list(rows[0])
    if len(set(names)) < len(names):
        raise ValueError(f"英文列名重复：{sorted({n for n in names if names.count(n) > 1})}")
    if set(names) != set(columns):
        raise ValueError(f"数据与变量说明不一致：{sorted(set(names) ^ set(columns))}")
    if missing := set(keys) - set(names):
        raise ValueError(f"编号列不存在：{sorted(missing)}")
    if all(v.get("review_only") for v in about if v["name"] in keys):
        raise ValueError("至少一个编号列须写入 CSV，才能与 Excel 对应")
    labels = [(None if v["name"] in keys else v["sheet"], v["label"]) for v in about]
    if len(set(labels)) < len(labels):
        raise ValueError(f"中文变量名重复：{sorted({b for a, b in labels if labels.count((a, b)) > 1})}")
    order = {}
    for v in about:
        order.setdefault((v["sheet"], v["group"]), len(order))
    sheets = list(dict.fromkeys(v["sheet"] for v in about))
    by_name = {v["name"]: v for v in about}
    others = [v for v in about if v["name"] not in keys]
    others.sort(key=lambda v: (sheets.index(v["sheet"]), order[v["sheet"], v["group"]]))
    for k in keys:
        by_name[k]["sheet"] = "各数据表" if len({v["sheet"] for v in others}) > 1 else "数据"
    return [by_name[k] for k in keys] + others


def _colors(about):
    groups = list(dict.fromkeys(v["group"] for v in about))
    first = about[0]["group"]
    rest = [g for g in groups if g != first]
    return {first: KEY_COLOR} | {g: COLORS[i % len(COLORS)] for i, g in enumerate(rest)}


def _cell(sheet, value, color=None, bold=False, center=False, form=None):
    cell = WriteOnlyCell(sheet, value)
    if isinstance(value, str):
        cell.data_type = "s"  # 以等号开头的文字不作公式
    cell.font, cell.border = Font(name=FONT, size=10, bold=bold), EDGE
    cell.alignment = Alignment(horizontal="center" if center else None, vertical="center", wrap_text=True)
    if color:
        cell.fill = PatternFill("solid", start_color=color)
    if form:
        cell.number_format = form
    return cell


def _widths(sheet, widths):
    for i, width in enumerate(widths, 1):
        sheet.column_dimensions[get_column_letter(i)].width = width


def _overview(book, about, colors, show_sheet):
    sheet = book.create_sheet("类别总览")
    _widths(sheet, [16] * show_sheet + [27, 9, 110])
    heads = ["所在表"] * show_sheet + ["类别", "变量数", "包含的变量"]
    sheet.append([_cell(sheet, h, bold=True, center=True) for h in heads])
    for (table, group), members in groupby(about, key=lambda v: (v["sheet"], v["group"])):
        labels, color = [v["label"] for v in members], colors[group]
        sheet.append([_cell(sheet, table, color, center=True)] * show_sheet + [
            _cell(sheet, group, color, bold=True), _cell(sheet, len(labels), color, center=True),
            _cell(sheet, "、".join(labels[:12]) + (f" 等 {len(labels)} 个" if len(labels) > 12 else ""), color)])


def _describe(values, is_id):
    """返回变量的类型和取值范围。"""
    distinct = Counter(values)
    if not values:
        return None, "全部为空"
    if isinstance(values[0], date):
        return "日期", f"{min(values):%Y-%m-%d} 至 {max(values):%Y-%m-%d}"
    if is_id:
        return "编号", f"共 {len(distinct):,} 个"
    if not isinstance(values[0], str):
        if set(distinct) <= {0, 1}:
            return "是否", "0、1" if len(distinct) == 2 else f"仅有 {_number(values[0])}"
        return "数值", f"{_number(min(values))} 至 {_number(max(values))}，中位数 {_number(median(values))}"
    if len(distinct) <= 10 and max(map(len, distinct)) <= 20:
        return "分类", "、".join(sorted(distinct, key=lambda v: (-distinct[v], v)))
    return "文字", f"共 {len(distinct):,} 种"


def _number(value):
    if 0 < abs(value) < 0.01:
        return f"{value:.2g}"
    text = f"{value:.2f}"
    return text.rstrip("0").rstrip(".")


def _log(book, records):
    """处理记录：每条规则一行，写成可直接阅读的文字，同一环节用同一种颜色。"""
    sheet = book.create_sheet("处理记录")
    _widths(sheet, [16, 26, 44, 44, 20, 34, 40])
    sheet.freeze_panes = "A2"
    sheet.append([_cell(sheet, h, bold=True, center=True) for h in ("环节", "涉及内容", "发现的问题", "处理方式", "影响数量", "处理前后变动", "依据")])
    stages = list(dict.fromkeys(r["stage"] for r in records))
    for r in records:
        color, unit = COLORS[stages.index(r["stage"]) % len(COLORS)], r.get("unit") or "条"
        before, after, count = r.get("before"), r.get("after"), r.get("count")
        change = r.get("change")
        if before is not None and after is not None:
            count = abs(after - before) if count is None else count
            share = abs(after - before) / before if before else 0
            share = f" {share:.1%}" if share >= 0.001 else "不足 0.1%"
            change = "数量不变" if after == before else f"{before:,} → {after:,}（{'增加' if after > before else '减少'}{share}）"
        sheet.append([_cell(sheet, r["stage"], color, bold=True), _cell(sheet, r["item"], color), _cell(sheet, r["problem"]), _cell(sheet, r["action"]),
                      _cell(sheet, f"{count:,} {unit}", center=True), _cell(sheet, change, center=True), _cell(sheet, r.get("basis"))])


def _yearly(book, about, colors, rows, year):
    """分年有值比例：只列有缺失的变量，全部为空的年份标红，并用文字提示年度差异。"""
    years = sorted({row[year] for row in rows if row[year] is not None})
    sheet = book.create_sheet("分年有值比例")
    _widths(sheet, [27, 36] + [9] * (len(years) + 1) + [40])
    sheet.freeze_panes = "C2"
    sheet.append([_cell(sheet, h, bold=True, center=True) for h in ("类别", "变量", *map(str, years), "合计", "提示")])
    totals = Counter(row[year] for row in rows)
    count = 1
    for v in about:
        filled = Counter(row[year] for row in rows if row[v["name"]] is not None)
        if filled.total() == len(rows):
            continue
        shares = [filled[y] / totals[y] for y in years]
        empty = [i for i, share in enumerate(shares) if share == 0]
        gap = max(shares) - min(shares)
        hint = "各年全部为空" if len(empty) == len(years) else f"{_periods(years, empty)} 年全部为空" if empty else f"各年最多相差 {gap * 100:.0f} 个百分点" if gap >= 0.2 else None
        color = colors[v["group"]]
        sheet.append([_cell(sheet, v["group"], color), _cell(sheet, v["label"], color, bold=True)]
                     + [_cell(sheet, share, EMPTY_COLOR if share == 0 else None, center=True, form="0.0%") for share in shares]
                     + [_cell(sheet, filled.total() / len(rows), center=True, form="0.0%"), _cell(sheet, hint)])
        count += 1
    sheet.auto_filter.ref = f"A1:{get_column_letter(len(years) + 4)}{count}"


def _periods(years, positions):
    """连续三年及以上写成起止年份。"""
    runs = []
    for i in positions:
        if runs and i == runs[-1][-1] + 1:
            runs[-1].append(i)
        else:
            runs.append([i])
    return "、".join(f"{years[r[0]]} 至 {years[r[-1]]}" if len(r) > 2 else "、".join(str(years[i]) for i in r) for r in runs)


def _variables(book, about, colors, rows, show_sheet, keys):
    sheet = book.create_sheet("变量说明")
    _widths(sheet, [16] * show_sheet + [27, 36, 30, 9, 13, 34, 72, 11, 13])
    sheet.freeze_panes = f"{get_column_letter(3 + show_sheet)}2"
    heads = ["所在表"] * show_sheet + ["类别", "变量", "英文列名", "类型", "单位", "取值范围", "说明", "有值比例", "取值为1的比例"]
    sheet.append([_cell(sheet, h, bold=True, center=True) for h in heads])
    for v in about:
        filled = [row[v["name"]] for row in rows if row[v["name"]] is not None]
        binary = filled and all(x in (0, 1) and not isinstance(x, str) for x in filled)
        kind, span = _describe(filled, v["name"] in keys or v.get("review_only"))
        color = colors[v["group"]]
        sheet.append([_cell(sheet, v["sheet"], color, center=True)] * show_sheet + [
            _cell(sheet, v["group"], color), _cell(sheet, v["label"], color, bold=True), _cell(sheet, "不写入 CSV" if v.get("review_only") else v["name"], color),
            _cell(sheet, kind, color, center=True), _cell(sheet, v["unit"], color, center=True), _cell(sheet, span, color), _cell(sheet, v["note"], color),
            _cell(sheet, len(filled) / len(rows), color, center=True, form="0.0%"),
            _cell(sheet, sum(filled) / len(filled) if binary else None, color, center=True, form="0.0%")])
    sheet.auto_filter.ref = f"A1:{get_column_letter(len(heads))}{len(about) + 1}"


def _data(book, title, about, colors, rows, key_count):
    sheet = book.create_sheet(title)
    last_row = len(rows) + 2
    sheet.freeze_panes = f"{get_column_letter(key_count + 1)}3"
    sheet.row_dimensions[1].height, sheet.row_dimensions[2].height = 32, 64
    _widths(sheet, [_width(v["name"], rows) for v in about])
    sheet.append([_cell(sheet, v["group"], colors[v["group"]], center=True) for v in about])
    sheet.append([_cell(sheet, v["label"] + (f"\n（{v['unit']}）" if v["unit"] else ""), colors[v["group"]],
                        bold=True, center=True) for v in about])
    for row in rows:
        sheet.append([_value(sheet, row[v["name"]]) for v in about])
    start = 1
    for group, members in groupby(about, key=lambda v: v["group"]):
        end = start + len(list(members)) - 1
        first = f"{get_column_letter(start)}3"
        style = DifferentialStyle(fill=PatternFill(bgColor=colors[group]))
        sheet.conditional_formatting.add(
            f"{first}:{get_column_letter(end)}{last_row}", Rule(type="expression", dxf=style, formula=[f"LEN({first})>0"]))
        start = end + 1
    sheet.auto_filter.ref = f"A2:{get_column_letter(len(about))}{last_row}"


def _extra(book, title, rows):
    """汇总、待核对记录等附加表，表头加粗，不着色。"""
    sheet = book.create_sheet(title)
    names = list(rows[0])
    _widths(sheet, [_width(name, rows) for name in names])
    sheet.freeze_panes = "A2"
    sheet.append([_cell(sheet, name, bold=True, center=True) for name in names])
    for row in rows:
        sheet.append([_cell(sheet, row[name]) for name in names])


def _width(name, rows):
    longest = max((len(_text(row[name])) for row in rows[:200]), default=0)
    return min(max(14, longest + 2), 30)


def _value(sheet, value):
    if isinstance(value, str) and value.startswith("="):
        cell = WriteOnlyCell(sheet, value)
        cell.data_type = "s"
        return cell
    return value


def _text(value):
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d %H:%M:%S")
    return value.isoformat() if isinstance(value, date) else str(value)
