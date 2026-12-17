"""Local audit workbook built only from frozen requests, outputs and score tables."""

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, PatternFill
from roles import HERE, record
from measure import OUT, readcsv
from direct_trial.workbook import add, STATUS
from collections import Counter
from itertools import groupby

BOOK = HERE / "LaborBench-verified.xlsx"
ROUND = {
    "old_auto": "上轮自动",
    "old_review": "上轮核对",
    "initial": "本轮初译",
    "final": "本轮验证后",
}


def data(key):
    return readcsv(OUT / (key + ".csv"))


def wrap(sheet, cols, h):
    for i in range(5, sheet.max_row + 1):
        sheet.row_dimensions[i].height = h
        for j in cols:
            cell = sheet.cell(i, j)
            cell.alignment = Alignment(
                wrap_text=True, vertical="center", horizontal="left", indent=1
            )
            if cell.value:
                cell.data_type = "s"


def main():
    book = Workbook()
    book.remove(book.active)
    cases = data("cases")
    unresolved = Counter(r["model"] for r in cases if r["resolved"] == "0")

    def state(r, version):
        if version == "final" and r["resolved"] == "0":
            return "待裁定"
        return STATUS[r[version + "_status"]]

    def winnerrow(r):
        m = r["model"]
        return [
            m,
            r["sole_first"],
            r["mean_rank"],
            r["feasible"],
            r["deficit"],
            int(r["invalid"]) - unresolved[m],
            unresolved[m],
            sum(x["passes_first"] == "0" for x in cases if x["model"] == m),
        ]

    top = [winnerrow(r) for r in data("summary") if r["group"] == "all"]
    add(
        book,
        "最终排名",
        "同一批 72 份中文原案与已有澄清。每个模型共 18 题。待裁定的译稿计未交付，另列整题排除后的排名。",
        [
            "模型",
            "独占第一",
            "平均名次",
            "可行",
            "财政赤字",
            "确认无法执行",
            "待裁定",
            "初译被退回",
        ],
        [16, 14, 15, 13, 16, 18, 14, 17],
        top,
        (3,),
        freeze="B5",
    )
    add(
        book,
        "排除争议情景",
        "一题中任一方译稿待裁定，就将该情景四份答卷一同排除。此表只检验结论对处理方式的敏感性。",
        ["模型", "题数", "独占第一", "平均名次", "可行", "财政赤字", "无法执行"],
        [16, 14, 16, 17, 13, 16, 18],
        [
            [
                r[k]
                for k in [
                    "model",
                    "n",
                    "sole_first",
                    "mean_rank",
                    "feasible",
                    "deficit",
                    "invalid",
                ]
            ]
            for r in data("without_disputes")
        ],
        (4,),
        freeze="B5",
    )
    add(
        book,
        "两两比较",
        "两家都失败计平。相对福利增幅只在双方都可行的情景计算。左方相对右方的等价周消费越高，增幅越大。",
        [
            "左方",
            "右方",
            "左胜",
            "平",
            "右胜",
            "双方可行",
            "可行题左胜",
            "可行题平",
            "可行题右胜",
            "左方增幅中位数 %",
            "左方平均增幅 %",
        ],
        [14, 14, 10, 10, 10, 15, 15, 13, 15, 18, 18],
        [list(r.values()) for r in data("pairwise")],
        (10, 11),
    )
    rows = [
        [
            ROUND[r["stage"]],
            *[
                r[k]
                for k in (
                    "model",
                    "n",
                    "sole_first",
                    "mean_rank",
                    "feasible",
                    "invalid",
                    "deficit",
                )
            ],
        ]
        for r in data("rounds")
    ]
    sh = add(
        book,
        "流程对照",
        "各阶段独立算分。同一批法条。上轮使用 Terra，本轮使用 Sol 翻译、Astra 验证。无法执行栏含待裁定和解析失败。",
        ["流程", "模型", "题数", "独占第一", "平均名次", "可行", "无法执行", "赤字"],
        [19, 16, 13, 15, 14, 13, 15, 12],
        rows,
        (5,),
    )
    for row in list(sh.rows)[-4:]:
        for c in row:
            c.fill = PatternFill("solid", fgColor="D8F1E9")
    add(
        book,
        "逐题冠军",
        "四种流程均使用同一套社会福利标准。最后一列的变动涵盖所有名次。",
        ["情景", "上轮自动", "上轮核对", "本轮初译", "本轮验证后", "本轮有名次变动"],
        [12, 17, 17, 17, 17, 22],
        [
            [*list(r.values())[:-1], "有" if r["changed_order"] == "1" else "无"]
            for r in data("winners")
        ],
    )
    sh = add(
        book,
        "逐份核算",
        "金额为人均每周美元。福利按等价周消费表示。负结余代表财政赤字。待裁定的翻译分歧与已确认的不可执行分开显示。",
        [
            "情景",
            "模型",
            "编号",
            "初译状态",
            "最终状态",
            "初译福利",
            "最终福利",
            "初译结余",
            "最终结余",
            "核验次数",
            "需注意的条文或争议",
        ],
        [11, 12, 11, 15, 15, 14, 14, 14, 14, 13, 72],
        [
            [
                r["task"],
                r["model"],
                r["key"],
                state(r, "initial"),
                state(r, "final"),
                r["initial_welfare"],
                r["final_welfare"],
                r["initial_balance"],
                r["final_balance"],
                r["checks"],
                r["final_reason"],
            ]
            for r in cases
        ],
        range(6, 10),
    )
    wrap(sh, [11], 86)
    ledger = {k: list(g) for k, g in groupby(data("ledger"), lambda r: r["key"])}
    rows = []
    for r in cases:
        k = r["key"]
        src = record(k)
        hist = ledger[k]
        rows.append(
            [
                r["task"],
                r["model"],
                k,
                src["原案"],
                "\n".join(list(src.values())[1:]),
                hist[0]["draft"],
                "\n".join(f"{int(x['step']) + 1}. {x['verdict']}" for x in hist),
                hist[-1]["draft"],
                state(r, "final"),
            ]
        )
    sh = add(
        book,
        "原文及验证",
        "验证员只读匿名译稿和原案。PASS 表示接受译稿或不能执行的判定。待裁定时，最后一稿没有进入正式结算。",
        [
            "情景",
            "模型",
            "编号",
            "原法条",
            "上轮已有追问与答复",
            "初译",
            "历次核验",
            "最后一稿",
            "计分状态",
        ],
        [10, 12, 11, 95, 90, 78, 67, 78, 16],
        rows,
        freeze="D5",
    )
    wrap(sh, range(4, 9), 350)
    sh = add(
        book,
        "数值一致性",
        "前五个结果栏比较同一组交易。后四栏比较经济核算，两版未交付未计入数值相同。全表统计单位为政策份数。",
        [
            "左侧流程",
            "右侧流程",
            "模型",
            "总数",
            "均判不可执行",
            "交易值相同",
            "交易值变化",
            "可执行性变化",
            "待裁定",
            "状态变化",
            "状态未变数值变化",
            "均无结果",
            "数值相同",
        ],
        [16, 16, 13, 10, 16, 15, 15, 16, 11, 13, 19, 12, 13],
        [
            [ROUND[r["left"]], ROUND[r["right"]], *list(r.values())[2:]]
            for r in data("reliability")
        ],
    )
    sh = add(
        book,
        "已知答案测试",
        "8 道另拟题。两位译员使用相同新提示。合格译文和有意写错的译文由验证员在不同会话中判断。",
        [
            "编号",
            "原案",
            "Terra 翻译",
            "Sol 翻译",
            "应通过稿",
            "应退回稿",
            "对通过稿的判定",
            "对错误稿的判定",
        ],
        [10, 72, 16, 16, 15, 15, 49, 64],
        [
            [
                int(r["test"]) + 1,
                r["policy"],
                *[
                    "正确" if r[k + "_correct"] == "1" else "错误"
                    for k in ["terra", "sol", "pass", "reject"]
                ],
                r["pass"],
                r["reject"],
            ]
            for r in data("controls")
        ],
    )
    wrap(sh, [2, 7, 8], 105)
    sh = add(
        book,
        "定点检查",
        "上轮能执行的 56 份，每份至多 10 项。原周薪 1000，复工周薪 700，留用软件发票 200，股息 500。无译文则单列。",
        ["流程", "情景", "模型", "编号", "字段", "按原文计算", "实际结果", "检查"],
        [16, 11, 13, 11, 19, 19, 20, 14],
        [
            [
                ROUND[r["stage"]],
                r["task"],
                r["model"],
                r["key"],
                r["field"],
                r["expected"],
                r["actual"],
                {"match": "相符", "mismatch": "不符", "unavailable": "无译文"}[
                    r["status"]
                ],
            ]
            for r in data("spot_checks")
        ],
        (6, 7),
    )
    add(
        book,
        "调用量",
        "输入包括缓存。辅助测试与正式 72 份答卷分开记录。用量单位为 token，包含模型系统指令。",
        [
            "环节",
            "模型",
            "推理档",
            "调用次数",
            "输入",
            "缓存输入",
            "未缓存输入",
            "输出",
            "总计",
            "耗时中位数（秒）",
        ],
        [26, 23, 13, 11, 14, 14, 15, 14, 14, 19],
        [list(r.values()) for r in data("usage")],
        (10,),
    )
    book.save(BOOK)
    final = load_workbook(BOOK)
    assert len(final.worksheets) == 11 and final["原文及验证"].max_row == 76
    assert not any(c.data_type == "f" for sh in final for row in sh for c in row)
    for i, r in enumerate(cases, 5):
        assert final["原文及验证"].cell(i, 4).value == record(r["key"])["原案"]
    print(BOOK.name, final.sheetnames)


if __name__ == "__main__":
    main()
