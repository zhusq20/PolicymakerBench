"""Build a local workbook from archived results. No model access."""

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from ranking import read, MODELS
from evaluate import DIR, RATES

BOOK = DIR / ("LaborBench-rates.xlsx" if RATES else "LaborBench-direct.xlsx")
STATUS = {
    "FEASIBLE": "可行",
    "INVALID": "无法执行",
    "DEFICIT": "赤字",
    "NO_CONSUMPTION": "消费非正",
}
POOL = {"0.0": "集中", "0.5": "半数均分", "1.0": "全部均分", "all": "全部题目"}
INK = "163453"
GREEN = "126C60"
RED = "A44035"


def add(wb, label, subtitle, heads, widths, rows, decimals=(), freeze="C5"):
    ws = wb.create_sheet(label)
    ws.sheet_view.showGridLines = False
    ws.sheet_view.zoomScale = 90
    ws.freeze_panes = freeze
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.orientation = "landscape"
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.print_title_rows = "1:4"
    ws.sheet_properties.tabColor = GREEN if len(wb.sheetnames) < 4 else INK
    n = len(heads)
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    for i, text in ((1, "LaborBench   /   " + label), (2, subtitle)):
        ws.merge_cells(start_row=i, start_column=1, end_row=i, end_column=n)
        c = ws.cell(i, 1, text)
        c.fill = PatternFill("solid", fgColor=INK if i == 1 else "DFEBF3")
        c.font = Font(
            name="Microsoft YaHei",
            size=15 if i == 1 else 11,
            bold=i == 1,
            color="FFFFFF" if i == 1 else INK,
        )
        c.alignment = Alignment(vertical="center", indent=1, wrap_text=True)
        ws.row_dimensions[i].height = 35
    ws.row_dimensions[3].height = 6
    ws.row_dimensions[4].height = 39
    for j, h in enumerate(heads, 1):
        c = ws.cell(4, j, h)
        c.fill = PatternFill("solid", fgColor=GREEN)
        c.font = Font(name="Microsoft YaHei", size=10, bold=True, color="FFFFFF")
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    for i, row in enumerate(rows, 5):
        assert len(row) == n
        ws.row_dimensions[i].height = 25
        for j, v in enumerate(row, 1):
            if v in ("", None):
                v = None
            elif isinstance(v, str):
                try:
                    v = float(v)
                except ValueError:
                    pass
            c = ws.cell(i, j, v)
            failed = v in ("赤字", "无法执行", "消费非正")
            c.fill = PatternFill(
                "solid",
                fgColor="FDE8E2" if failed else ("F0F6FA" if i % 2 == 0 else "FFFFFF"),
            )
            c.font = Font(
                name="Microsoft YaHei",
                size=10,
                bold=j == 1 or failed,
                color=RED if failed else INK,
            )
            c.alignment = Alignment(horizontal="center", vertical="center")
            if j in decimals:
                c.number_format = "#,##0.00;[Red]-#,##0.00;0.00"
    ws.auto_filter.ref = f"A4:{get_column_letter(n)}{ws.max_row}"
    return ws


def main():
    wb = Workbook()
    wb.remove(wb.active)
    summary = read("summary.csv")
    keys = (
        "n",
        "feasible",
        "invalid",
        "deficit",
        "nonpositive",
        "sole_first",
        "joint_first",
        "mean_rank",
        "common",
        "common_mean_welfare_usd",
        "common_mean_bottom_usd",
        "common_mean_employment_pct",
        "common_mean_net_output",
    )
    add(
        wb,
        "模型排名",
        "同题只交一次。平均名次越小越好。最右四项只计算四家同时可行的题目。福利按消费等价周金额表示，空值表示没有可比结果。",
        [
            "利润分配",
            "模型",
            "题数",
            "可行",
            "无法执行",
            "赤字",
            "消费非正",
            "独占第一",
            "并列第一",
            "平均名次",
            "共同可行题数",
            "全体福利\n美元/周",
            "低薪组福利\n美元/周",
            "就业率\n%",
            "人均净产出\n美元/周",
        ],
        [16, 14, 9, 10, 14, 9, 14, 13, 13, 14, 15, 16, 16, 14, 16],
        [[POOL[r["group"]], r["model"], *[r[k] for k in keys]] for r in summary],
        (10, 12, 13, 14, 15),
    )
    pairs = read("pairwise.csv")
    add(
        wb,
        "两两比较",
        "前三项胜平负含全部题目。两家均可行时，另列左方相对右方的福利消费等价增幅。两家都失败计平。",
        [
            "左方",
            "右方",
            "左胜",
            "平",
            "右胜",
            "双方可行\n题数",
            "可行题\n左胜",
            "可行题\n平",
            "可行题\n右胜",
            "左方增幅\n中位数 %",
            "左方增幅\n平均 %",
        ],
        [14, 14, 10, 10, 10, 15, 12, 11, 12, 16, 16],
        [list(r.values()) for r in pairs],
        (10, 11),
    )
    ranked = read("ranked.csv")
    add(
        wb,
        "逐题名次",
        "全体福利以美元/周表示。没有通过执行和预算检查的政策不填金额，失败类型见逐份结果。",
        ["题号", "利润分配", "第一名"]
        + [m + "\n名次" for m in MODELS]
        + [m + "\n福利" for m in MODELS],
        [12, 16, 19] + [12] * 4 + [16] * 4,
        [
            [
                r["task"],
                POOL[r["pooled"]],
                r["first"],
                *[r[m + "_rank"] for m in MODELS],
                *[r[m + "_welfare_usd"] for m in MODELS],
            ]
            for r in ranked
        ],
        range(8, 12),
    )
    scores = read("scores.csv")
    add(
        wb,
        "逐份结果",
        "每题每个模型一行。金额均为美元/周。结余按人头返还，负值是每人每周的财政缺口。低薪组按转型前周薪后 40% 确定。",
        [
            "题号",
            "模型",
            "利润分配",
            "状态",
            "全体福利",
            "低薪组福利",
            "就业率 %",
            "人均净产出",
            "人均结余",
            "初始工人中\n失去原岗 %",
            "初始工人中\n重新就业 %",
        ],
        [11, 13, 15, 14, 15, 15, 14, 17, 14, 18, 18],
        [
            [
                r["task"],
                r["model"],
                POOL[r["pooled"]],
                STATUS[r["status"]],
                *[
                    r.get(k)
                    for k in (
                        "welfare_usd",
                        "bottom_usd",
                        "employment_pct",
                        "net_output",
                        "dividend",
                    )
                ],
                *[
                    100 * float(r[k]) if r.get(k) else None
                    for k in ("displaced", "rehired")
                ],
            ]
            for r in scores
        ],
        range(5, 12),
    )
    examples = read("examples.csv")
    add(
        wb,
        "具体税补",
        "以原周薪 1,000 美元的工人为例。个人补助负值表示加税，股息税负值表示补贴。均已应用法定上下限。仅列可执行答卷，含赤字方案。",
        [
            "题号",
            "模型",
            "无人软件\n征费 %",
            "无人机器人\n征费 %",
            "辅助软件\n征费 %",
            "留用雇主\n净补助 $",
            "原岗留用\n个人补助 $",
            "未就业\n个人补助 $",
            "复工薪资 700\n个人补助 $",
            "复工薪资 1000\n个人补助 $",
            "股息 5000\n额外税 $",
        ],
        [11, 13, 15, 17, 15, 16, 16, 16, 18, 19, 16],
        [
            [
                r[k]
                for k in (
                    "task",
                    "model",
                    "sw_replace_pct",
                    "robot_replace_pct",
                    "sw_assist_pct",
                    "employer_keep",
                    "kept_1000",
                    "out_of_work",
                    "back_at_700",
                    "back_at_1000",
                    "dividend_tax_5000",
                )
            ]
            for r in examples
        ],
        range(3, 12),
    )
    if RATES:
        add(
            wb,
            "原始税率",
            "各栏为模型亲自提交的百分数。未通过输入校验的行不填数值。",
            [
                "题号",
                "模型",
                "软件征费 %",
                "机器人征费 %",
                "工资抵免 %",
                "协作抵免 %",
                "利润附加税 %",
                "未就业补助 %",
                "降薪补偿 %",
            ],
            [11, 13, 14, 16, 14, 14, 16, 16, 15],
            [
                [
                    r["task"],
                    r["model"],
                    *[
                        100 * float(r[k]) if r.get(k) else None
                        for k in (
                            "software",
                            "robot",
                            "payroll",
                            "joint",
                            "profits",
                            "nonemployment",
                            "wage_loss",
                        )
                    ],
                ]
                for r in scores
            ],
            range(3, 10),
        )
    wb.save(BOOK)
    check = load_workbook(BOOK)
    assert [s.max_row - 4 for s in check] == [16, 6, 18, 72, len(examples)] + (
        [72] if RATES else []
    )
    assert check.worksheets[0]["B5"].value == summary[0]["model"]
    assert not any(c.data_type == "f" for ws in check for row in ws for c in row)
    print(BOOK.name, check.sheetnames)


if __name__ == "__main__":
    main()
