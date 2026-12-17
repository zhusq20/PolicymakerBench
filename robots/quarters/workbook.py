"""Build a standalone, filterable local workbook from the scored CSVs."""

from pathlib import Path
import pandas as pd
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, Alignment, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.table import Table, TableStyleInfo

ROOT = Path(__file__).resolve().parent


def read(src):
    return pd.read_csv(ROOT / (src + ".csv"))


def fill(c):
    return PatternFill("solid", fgColor=c)


def export(path):
    w = Workbook()
    w.remove(w.active)

    def sheet(name, note, x, keys, labels, widths):
        s = w.create_sheet(name)
        s.sheet_view.showGridLines = False
        s.sheet_view.zoomScale = 85
        keys = keys.split()
        heads = labels.split()
        assert len(keys) == len(widths) == len(heads)
        for i, (k, hd, width) in enumerate(zip(keys, heads, widths), 1):
            s.column_dimensions[get_column_letter(i)].width = width
            s.cell(4, i, hd)
        for row, text, col, fs in [
            (1, name + "   /   Ponsse  ·  Wärtsilä", "13364B", 14),
            (2, note, "E3F2F1", 11),
        ]:
            s.merge_cells(
                start_row=row,
                end_row=row,
                start_column=1,
                end_column=min(len(heads), 8),
            )
            c = s.cell(row, 1, text)
            c.fill = fill(col)
            c.font = Font(
                name="Microsoft YaHei",
                size=fs,
                bold=row == 1,
                color="FFFFFF" if row == 1 else "184650",
            )
            c.alignment = Alignment(wrap_text=True, vertical="center", indent=1)
            s.row_dimensions[row].height = 33 if row == 1 else 43
        s.row_dimensions[3].height = 6
        s.row_dimensions[4].height = 27
        for i, row in enumerate(x[keys].itertuples(index=False, name=None), 5):
            s.row_dimensions[i].height = 48 if "note_zh" in keys else 23
            for j, (k, v) in enumerate(zip(keys, row), 1):
                if pd.isna(v):
                    continue
                if isinstance(v, bool):
                    v = "是" if v else "否"
                if v == "Wartsila":
                    v = "Wärtsilä"
                link = isinstance(v, str) and v.startswith("https:")
                c = s.cell(i, j, "查看原文 ↗" if link else v)
                if link:
                    c.hyperlink = v
                c.font = Font(
                    name="Microsoft YaHei",
                    size=10,
                    color="006D92" if link else "17354B",
                    underline="single" if link else None,
                )
                c.alignment = Alignment(vertical="center", wrap_text=True)
                if k.endswith("_yoy") or k == "rate":
                    c.number_format = "0.0%;[Red]-0.0%;0.0%"
                elif k in ("intake", "backlog", "sales"):
                    c.number_format = "#,##0.0"
                elif k == "mae_pct":
                    c.number_format = '0.00"%"'
                elif isinstance(v, (float, int)):
                    c.number_format = "#,##0;[Red]-#,##0;0"
        t = Table(
            displayName="Series" + str(len(w.worksheets)),
            ref=f"A4:{get_column_letter(len(keys))}{len(x) + 4}",
        )
        t.tableStyleInfo = TableStyleInfo(name="TableStyleMedium2", showRowStripes=True)
        s.add_table(t)
        s.freeze_panes = "C5"
        s.sheet_properties.pageSetUpPr.fitToPage = True
        s.sheet_properties.tabColor = "137A83"
        s.print_title_rows = "1:4"

    source = read("data/sources")
    panel = read("results/panel").merge(
        source[["id", "url"]], on="id", validate="one_to_one"
    )
    ev = read("data/events")
    a = read("results/event_windows")
    f = read("results/direction_forecasts")
    names = {"down": "净减员", "joint_up": "销售增且增员", "other": "其他"}
    f["obs"] = f.obs.map(names)
    for x in (a, f):
        x["decision"] = x.decision.map(names)
    tables = []
    for kind, title in [("summary", "主检验"), ("direction_summary", "方向补充检验")]:
        d = read("results/" + kind)
        if "scope" in d:
            d = d[d.scope == "all"]
        d = d[
            (d.firm == "both")
            & d.model.isin(
                ["selected", "prior", "without_orders", "direct", "seasonal"]
            )
        ].copy()
        d["task"] = title
        d["model"] = d.model.map(
            {
                "selected": "所选动态规则",
                "prior": "原月度规则",
                "without_orders": "所选规则去掉订单",
                "direct": "直接回归",
                "seasonal": "历史同季",
            }
        )
        tables.append(d)
    sheet(
        "回测成绩",
        "2018Q2–2026Q3，每个期限两家企业各 34 次。1 期为公告所在季末，2 期为再下一季末。方向检验在看到主结果后追加。员工净减少不能直接判为解雇。",
        pd.concat(tables),
        "task model h n correct net_down detected missed false_alarm joint_up found_joint mae_pct",
        "检验 模型 期限（季） 季度数 三类判对 实际减员 识别减员 漏报减员 误报减员 销售增且增员 成功识别该类 人数误差",
        [20, 25, 14, 13, 15, 15, 15, 15, 15, 19, 19, 16],
    )
    sheet(
        "企业季度",
        "金额为百万欧元。订单和销售均为当季流量，人数和在手订单为季末存量。口径标记包括并购、业务调整和统计定义变化，列出的事件非穷尽。",
        panel,
        "firm quarter published staff intake backlog sales intake_yoy backlog_yoy staff_yoy break_flag url",
        "集团 季度 公告日 期末人数 新订单 在手订单 销售额 接单同比 在手同比 人数同比 口径标记 报表来源",
        [17, 14, 17, 15, 16, 16, 16, 15, 15, 15, 15, 18],
    )
    sheet(
        "事件证据",
        "36 条公开记录。区分计划、决定和执行。时间精度为 publication 时只知报道日期。空白表示未查到对应数值。不同记录可能指向同一调整，禁止简单求和。",
        ev,
        "event_id firm time precision scope note_zh url released event status count unit",
        "编号 企业 时间 时间精度 范围 公开记录 来源 披露日期 事件代码 进度代码 数量 单位",
        [11, 16, 16, 16, 25, 60, 17, 17, 26, 21, 12, 13],
    )
    sheet(
        "事件前后",
        "每项事件前一季、当季、后一季的相对季度依次为 −1、0、1。公开事件可能仅涉及某厂，金额和人数均为集团口径。人员模拟列来自延续等待的追加规则。",
        a,
        "event_id firm relative_quarter quarter note_zh staff delta_staff intake backlog sales forecast_date decision sim_hires sim_exits sim_releases url",
        "编号 集团 相对季度 季度 事件记录 期末人数 人数环比增减 新订单 在手订单 销售额 一期预测日 预测类别 模拟招聘 模拟自然离职 模拟主动减员 来源",
        [12, 17, 15, 14, 60, 15, 19, 15, 15, 15, 17, 19, 15, 19, 19, 16],
    )
    sheet(
        "逐季预测",
        "方向补充检验。两种期限均相对最新披露的季末人数比较。销售增加使用名义欧元，不能直接等同于实物增产。",
        f,
        "firm origin date target h initial staff actual decision obs at_release",
        "集团 起点 预测日 目标季度 期限（季） 初始人数 预测人数 实际人数 预测类别 实际类别 实测披露日",
        [17, 14, 17, 15, 15, 15, 15, 15, 21, 21, 17],
    )
    sheet(
        "年度人员",
        "Wärtsilä 集团 GRI 表。2015–2018 年校准，2019–2023 年检验。未解释差额包含人员范围和其他流动差异，不能解释为裁员。",
        read("results/flows"),
        "year open close hires resigned unexplained prior_resignations calibrated_resignations source",
        "年份 年初人数 年末人数 招聘 辞职 未解释差额 原辞职估算 校准辞职估算 年报来源",
        [14, 17, 17, 16, 16, 17, 19, 20, 16],
    )
    w.save(path)
    book = load_workbook(path)
    assert [s.max_row - 4 for s in book] == [20, 166, 36, 90, 136, 9]
    assert book["企业季度"]["L5"].hyperlink.target.startswith("https://")


if __name__ == "__main__":
    export(ROOT / "quarters.xlsx")
