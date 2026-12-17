"""Assemble the reviewable workbook from the offline files."""

from openpyxl import load_workbook
from openpyxl.styles import Alignment, PatternFill
from analyze import OUT, HERE, read, ranking, ev
from pipeline import origin, text, target
from direct_trial import workbook as wb

ROUND = {
    "code": "上次 · 自写代码",
    "rates": "上次 · 七个比例",
    "first": "本次 · 首轮未追问",
    "automatic": "本次 · 自动含追问",
    "reviewed": "本次 · 逐份核对",
}
BOOK = HERE / "LaborBench-language.xlsx"
status = wb.STATUS


def wrap(sheet, cols, height):
    for i in range(5, sheet.max_row + 1):
        sheet.row_dimensions[i].height = height
        for j in cols:
            cell = sheet.cell(i, j)
            cell.alignment = Alignment(
                wrap_text=True, vertical="center", horizontal="left", indent=1
            )
            if cell.value is not None:
                cell.data_type = "s"


def main():
    wb.BOOK = BOOK
    ev.OUT = ranking.OUT = OUT
    wb.main()
    book = load_workbook(BOOK)
    book["模型排名"]["A2"] = (
        "自然语言政策经匿名核对后计分。共同可行要求四家在同一题都通过，本次没有这样的题目。可比较的金额见两两比较。"
    )
    sheet = book["模型排名"]
    for i in (1, 2):
        sheet.unmerge_cells(f"A{i}:O{i}")
        sheet.merge_cells(f"A{i}:K{i}")
        sheet.row_dimensions[i].height = 42
    sheet.delete_cols(12, 4)
    sheet.auto_filter.ref = "A4:K20"
    scores = read(OUT / "scores.csv")
    checks = read(OUT / "review.csv")
    pairs = read(OUT / "metrics.csv")
    rows = []
    for r in read(OUT / "rounds.csv"):
        rows.append(
            [
                ROUND[r["round"]],
                r["model"],
                r["feasible"],
                r["invalid"],
                r["deficit"],
                r["sole_first"],
                r["mean_rank"],
            ]
        )
    s = wb.add(
        book,
        "同题三种作答方式",
        "每组各有 18 题。首轮待澄清计未交付。后面三组共用同一批中文政策，逐份核对为最终结果。",
        [
            "作答方式",
            "模型",
            "可行",
            "无法执行或待澄清",
            "财政赤字",
            "独占第一",
            "平均名次",
        ],
        [26, 15, 12, 20, 14, 14, 14],
        rows,
        (7,),
    )
    for row in list(s.rows)[-4:]:
        for c in row:
            c.fill = PatternFill("solid", fgColor="D8F1E9")
    s = wb.add(
        book,
        "福利与就业",
        "限双方在同一题都可行。金额均为等价周消费或人均每周数。就业率为百分数，就业率差为百分点。",
        [
            "左方",
            "右方",
            "指标",
            "共同题数",
            "左方更高",
            "右方更高",
            "左方均值",
            "右方均值",
            "均值差（左减右）",
            "差值中位数",
        ],
        [13, 13, 22, 12, 12, 12, 15, 15, 19, 16],
        [
            [
                r["left"],
                r["right"],
                {
                    "welfare_usd": "全体福利（美元）",
                    "bottom_usd": "低薪组福利（美元）",
                    "employment_pct": "就业率（%）",
                    "net_output": "净产出（美元）",
                    "dividend": "财政返还（美元）",
                }[r["metric"]],
                *[r[k] for k in list(r)[3:]],
            ]
            for r in pairs
            if r["metric"] not in ["displaced", "rehired"]
        ],
        range(7, 11),
    )
    book.move_sheet(s, 2 - book.index(s))
    rows = []
    for r, c in zip(scores, checks, strict=True):
        k = r["key"]
        assert k == c["key"]
        steps = (c["question"] + "\n\n" + c["answer"]).strip()
        rows.append(
            [
                r["task"],
                r["model"],
                k,
                status[c["auto"]],
                status[r["status"]],
                text(origin(k)),
                steps,
                text(target(k, r["version"])),
                c["notes"],
            ]
        )
    s = wb.add(
        book,
        "法条与翻译",
        "每份法条独立匿名翻译。前四项是无人软件、无人机器人、辅助软件、辅助机器人的征费率。雇主和个人项正数为补贴，股息项正数为税。",
        [
            "题号",
            "模型",
            "匿名编号",
            "自动结果",
            "核对后",
            "设计者的原文",
            "一次追问和答复",
            "最终译文或无法执行原因",
            "译文核对记录",
        ],
        [10, 12, 12, 14, 14, 96, 86, 73, 65],
        rows,
        freeze="D5",
    )
    wrap(s, range(6, 10), 342)
    for i, r in enumerate(checks, 5):
        if not r["question"]:
            s.row_dimensions[i].height = 298
    rows = [
        [
            r["task"],
            r["model"],
            r["key"],
            status[r["auto"]],
            status[r["final"]],
            r["previous_welfare"],
            r["final_welfare"],
            r["reason"] or r["notes"] or r["question"],
        ]
        for r in checks
        if r["version"] != "first" or r["reason"]
    ]
    s = wb.add(
        book,
        "翻译核对",
        "只列触发澄清、复核或未能执行的政策。左列自动结果含翻译员自行提出的追问。两列福利只在各自可行时填写。",
        [
            "题号",
            "模型",
            "匿名编号",
            "自动结果",
            "核对后",
            "自动福利 $",
            "核对后福利 $",
            "执行障碍或核对依据",
        ],
        [10, 12, 12, 14, 14, 15, 17, 93],
        rows,
        (6, 7),
    )
    wrap(s, [8], 104)
    role = {
        "policies": "原始政策",
        "clarify": "原作者澄清",
        "translator_first": "初译",
        "translator_review": "重译",
        "translator_query": "复核歧义",
        "translator_second": "澄清后翻译",
        "pilot": "校验 · 入选",
        "pilot_low": "校验 · 低",
        "pilot_medium": "校验 · 中",
        "pilot_slots": "校验 · 分字段",
    }
    rows = [[role[r["role"]], *list(r.values())[1:]] for r in read(OUT / "usage.csv")]
    wb.add(
        book,
        "调用量",
        "输入包含已缓存部分。用量按各后端返回的 token 数列出，含题目及系统指令。表中没有对金额进行估计。",
        [
            "用途",
            "模型",
            "推理设置",
            "调用次数",
            "输入",
            "已缓存输入",
            "未缓存输入",
            "输出",
            "合计",
            "时长中位数（秒）",
        ],
        [21, 30, 14, 12, 14, 15, 15, 14, 14, 20],
        rows,
        (10,),
    )
    book.save(BOOK)
    final = load_workbook(BOOK)
    assert len(final.sheetnames) == 10
    assert not any(c.data_type == "f" for s in final for row in s for c in row)
    for i, r in enumerate(checks, 5):
        assert final["法条与翻译"].cell(i, 6).value == text(origin(r["key"]))
        assert final["法条与翻译"].cell(i, 8).value == text(
            target(r["key"], r["version"])
        )
    print("Checked workbook:", final.sheetnames)


if __name__ == "__main__":
    main()
