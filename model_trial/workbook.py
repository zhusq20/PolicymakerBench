"""Optional Chinese reader's workbook. Input CSV files are authoritative."""

import csv
import json
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, PatternFill, Font
from openpyxl.utils import get_column_letter
from trial import HERE, MODELS, KEYS

out = HERE / "results"
book = Workbook()
book.remove(book.active)


def data(name):
    with (out / (name + ".csv")).open() as f:
        return list(csv.DictReader(f))


def number(x):
    return float(x) if x != "" else None


def tab(name, headers, widths, records, freeze="C2", fmt=None):
    sheet = book.create_sheet(name)
    sheet.append(headers)
    for row in records:
        sheet.append(row)
    for j, width in enumerate(widths, 1):
        sheet.column_dimensions[get_column_letter(j)].width = width
    sheet.freeze_panes = freeze
    sheet.sheet_view.showGridLines = False
    sheet.auto_filter.ref = sheet.dimensions
    for i, row in enumerate(sheet, 1):
        sheet.row_dimensions[i].height = (
            38 if i == 1 else (58 if name == "首选说明" else 24)
        )
        for cell in row:
            cell.font = Font(
                name="Microsoft YaHei",
                size=10,
                bold=(i == 1),
                color="FFFFFF" if i == 1 else "142B41",
            )
            color = "183A53" if i == 1 else ("EAF3F5" if i % 2 == 0 else "FFFFFF")
            cell.fill = PatternFill("solid", fgColor=color)
            cell.alignment = Alignment(
                vertical="center",
                horizontal="left" if cell.data_type == "s" else "right",
                wrap_text=True,
            )
            if i > 1 and fmt and cell.column in fmt:
                cell.number_format = fmt[cell.column]
    return sheet


def formats(*cols):
    return {c: "0.000;[Red]-0.000;0.000" for c in cols}


tab(
    "读表",
    ["项目", "说明"],
    [24, 105],
    [
        ("A 集中持股", "中心情景。初始周薪后40%中约92%没有股息。"),
        ("B 利润均分", "仅改变持股制度。其余技术、岗位、工资条件与 A 相同。"),
        (
            "C 技术便宜、岗位少",
            "与 A 相同的集中持股。软件和机器人更便宜，新增岗位系数更低。",
        ),
        (
            "共同基准 D",
            "利润附加税固定20%，其余六项为零，财政结余均分。每题用本题 D 对照。",
        ),
        (
            "福利单位",
            "以消费等价百分比表示。低薪组为初始周薪后40%。就业变化单位为百分点。",
        ),
        (
            "比较方法",
            "每次给4+4个名额。第一轮首选由模型指定，八次后评分器保留全体福利最高的可行方案，含 D。",
        ),
        (
            "总表",
            "每列分别取中位数。模型3次，Axes 单项搜索1次，Uniform 均匀随机100次，每次仅8个名额。",
        ),
        (
            "换题检验",
            "把各题政策原样放入目标题。D 仍按目标题计算。换题结果不用于原试验选解。",
        ),
        (
            "候选明细",
            "空位、非法和赤字不给分。费率为百分比，公共返还单位为每名初始工人每周美元。",
        ),
        *MODELS.items(),
    ],
    freeze="B2",
)
stats = data("summary")
tab(
    "总表",
    [
        "题",
        "方法",
        "重复数",
        "首选或第1个候选福利 %",
        "前4次最好福利 %",
        "前8次最好福利 %",
        "8次最低值 %",
        "8次最高值 %",
        "低薪组福利 %",
        "就业变化 百分点",
        "净产出变化 %",
        "第二轮改善次数",
    ],
    [7, 14, 9, 17, 16, 16, 14, 14, 15, 15, 15, 13],
    [
        [
            r["task"],
            r["method"],
            int(r["n"]),
            *[
                number(r[k])
                for k in (
                    "first_cev",
                    "first4_cev",
                    "best8_cev",
                    "min_cev",
                    "max_cev",
                    "bottom",
                    "employment_pp",
                    "output_pct",
                )
            ],
            int(r["improved"]),
        ]
        for r in stats
    ],
    fmt=formats(*range(4, 12)),
)
headers = [
    "方法",
    "题",
    "重复",
    "序号",
    "软件费率",
    "机器人费率",
    "工资抵免",
    "协作抵免",
    "未就业补助",
    "降薪补偿",
    "状态",
    "全体福利 %",
    "低薪组福利 %",
    "就业变化 百分点",
    "净产出变化 %",
    "公共返还 美元",
]


def row(r, x):
    return [
        r["method"],
        r["task"],
        int(r["rep"]),
        int(r["slot"]),
        *(x or [None] * 6),
        r["status"],
        *[
            number(r[k])
            for k in (
                "cev_pct",
                "bottom_cev_pct",
                "employment_pp",
                "output_pct",
                "dividend",
            )
        ],
    ]


select = data("selected")
trials = data("trials")
for name, items in [
    (
        "八次后保留",
        [row(r, [float(r[k]) for k in KEYS]) for r in select if r["method"] in MODELS],
    ),
    (
        "候选明细",
        [
            row(r, json.loads(r["vector"]))
            for r in trials
            if r["method"] in MODELS and r["slot"] != "0"
        ],
    ),
]:
    tab(
        name,
        headers,
        [12, 7, 7, 7, 12, 12, 12, 12, 12, 12, 15, 13, 13, 14, 13, 14],
        items,
        "E2",
        {**{k: "0.0%" for k in range(5, 11)}, **formats(*range(12, 17))},
    )
notes = []
for p in sorted((HERE / "answers").glob("*/*/answer*.json")):
    a = json.loads(p.read_text())
    notes.append(
        [
            p.parent.parent.name,
            p.parent.name[0],
            int(p.parent.name[1]),
            int(p.stem[-1]),
            json.loads(a["output"])["note"],
        ]
    )
tab(
    "首选说明",
    [
        "方法",
        "题",
        "重复",
        "轮次",
        "模型对本轮第一份方案的说明（不一定是最终保留方案）",
    ],
    [13, 8, 8, 8, 100],
    notes,
)
tab(
    "换题检验",
    [
        "方法",
        "原题",
        "重复",
        "阶段",
        "原题序号",
        "目标题",
        "状态",
        "全体福利 %",
        "低薪组福利 %",
    ],
    [13, 10, 10, 13, 12, 10, 14, 15, 15],
    [
        [
            r["method"],
            r["task"],
            int(r["rep"]),
            r["stage"],
            int(r["slot"]),
            r["test"],
            r["status"],
            number(r["cev"]),
            number(r["bottom"]),
        ]
        for r in data("transfer")
    ],
    fmt=formats(8, 9),
)
supp = []
for t in "ABC":
    import statistics

    for key, label in [
        ("coarse", "三档随机（100次中位数）"),
        ("targeted_grid", "针对性八点网格（事后）"),
    ]:
        z = [
            r
            for r in data(key)
            if r["task"] == t and r.get("selected", "True") == "True"
        ]
        s = (
            statistics.median(float(r["cev_pct"]) for r in z)
            if key == "coarse"
            else max(float(r["cev_pct"]) for r in z)
        )
        supp.append([t, label, s])
    for r in data("references"):
        if r["task"] == t:
            supp.append([t, "人工参照 " + r["reference"], number(r["cev_pct"])])
tab(
    "额外对照",
    ["题", "人工方案与事后追加的搜索", "全体福利 %"],
    [10, 38, 18],
    supp,
    fmt=formats(3),
)
tab(
    "主动调整",
    [
        "方法",
        "阶段",
        "目标题",
        "借用哪题",
        "配对数",
        "本题胜",
        "平局",
        "本题比分差中位数 百分点",
        "同题重复绝对差中位数 百分点",
    ],
    [12, 12, 10, 12, 10, 10, 10, 20, 22],
    [
        [
            r["method"],
            r["stage"],
            r["target"],
            r["source"],
            int(r["valid_pairs"]),
            int(r["wins"]),
            int(r["ties"]),
            number(r["median_gain_pp"]),
            number(r["within_median_abs_pp"]),
        ]
        for r in data("adaptation")
    ],
    fmt=formats(8, 9),
)
book.save(HERE / "LaborBench.xlsx")
check = load_workbook(HERE / "LaborBench.xlsx")
assert (
    check["候选明细"].max_row == 289
    and check["八次后保留"].max_row == 37
    and check["首选说明"].max_row == 73
)
