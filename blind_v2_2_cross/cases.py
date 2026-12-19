"""Offline six-way casebook, deliberately using only escaped text for model output."""

from html import escape
from math import expm1
from .registry import MODELS, HERE, OUT, base, read, raw
from .score import table


def num(r, k, p=2):
    if r.get(k, "") == "":
        return "—"
    x = float(r[k])
    if k in ("utility", "bottom", "capital_utility"):
        x = 100 * expm1(x)
        return f"{x:+.2f}%" if abs(x) > 0.005 else "0.00%"
    if abs(x) < 0.5 * 10**-p:
        return "0"
    return f"{x:+,.{p}f}"


def grid(cols, rows):
    return (
        '<div class="scroll"><table><thead><tr>'
        + "".join(f"<th>{escape(h)}</th>" for h in cols)
        + "</tr></thead><tbody>"
        + "".join(
            "<tr>" + "".join(f"<td>{escape(str(x))}</td>" for x in line) + "</tr>"
            for line in rows
        )
        + "</tbody></table></div>"
    )


HEAD = """<!doctype html><html lang="zh"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>六模型同题对照 · PolicymakerBench 2.2.0-c3</title>
<style>
:root{--fg:#192d3a;--bg:#f5f5f0;--card:#fff;--ink:#075e59;--sub:#495e6b;--line:#dae3e3;--tint:#e9f4f1}
@media(prefers-color-scheme:dark){:root{--fg:#eaf0ef;--bg:#151f25;--card:#1e2b34;--ink:#83dfc8;--sub:#c2d0d3;--line:#384f58;--tint:#223e42}}
*{box-sizing:border-box}body{margin:0;color:var(--fg);background:var(--bg);font:15px/1.65 system-ui,sans-serif}main{max-width:1190px;margin:auto;padding:2.5vw}h1{font-size:clamp(24px,4vw,36px);margin:6px 0}h2{font-size:23px;margin:4px 0}h3{font-size:16px;margin:20px 0 6px}b,a,summary{color:var(--ink)}p{max-width:78ch}aside,small{color:var(--sub)}a{padding:5px 8px;text-decoration:none;font-weight:600;display:inline-block}a:hover,summary:hover,tr:hover{background:var(--tint)}nav{margin:20px 0}section{background:var(--card);padding:24px 26px;border:1px solid var(--line);border-radius:14px;margin:22px 0;scroll-margin-top:10px}section:target{border-color:var(--ink)}.scroll{overflow:auto}table{width:100%;border-collapse:collapse;font-size:14px;white-space:nowrap;font-variant-numeric:tabular-nums;margin:10px 0 18px}th,td{text-align:right;border-bottom:1px solid var(--line);padding:6px 10px}th{background:var(--tint)}td:first-child,th:first-child{text-align:left}details{border-top:1px solid var(--line);margin:5px 0}summary{cursor:pointer;padding:10px 4px;font-weight:600}pre{padding:14px;white-space:pre-wrap;overflow-wrap:anywhere;font:13px/1.65 ui-monospace,monospace;background:var(--tint);border-radius:6px}button{background:var(--card);color:var(--ink);border:1px solid var(--line);padding:8px 15px;border-radius:6px;margin:5px 8px 5px 0;cursor:pointer}button[aria-pressed=true]{background:var(--ink);color:var(--card)}.top{float:right}@media(max-width:650px){main{padding:12px}section{padding:12px}th,td{padding:6px}}@media print{section{break-before:page}nav,button,.top{display:none}details{break-inside:avoid}}
</style><main id="top"><b>POLICYMAKERBENCH　/　2.2.0-c3　/　同题追加</b><h1>六个模型如何处理技术降价？</h1>
<aside>24 个独立经济体　·　144 份一次性答卷　·　两条未来各半　·　2026-12-17</aside>
<p>总榜以两路可行为先，再按全体福利排列。失败并列第 6。四项改善要求净产出、就业、低收入福利和全体福利同时超过现行。点题号查看原案、路径差、分人群账与失败原因。</p>"""


def main():
    cases = base.read("inputs.json")
    stats = read(OUT / "board.json")["all_0.5"]
    study = read("evidence/study.json")
    policies = table("policies")
    codes = {(r["case"], r["name"]): r for r in table("diagnostics", HERE / "evidence")}
    stops = {(r["case"], r["name"]): r for r in table("stops", HERE / "evidence")}
    fiscal = {
        (r["case"], r["name"], int(r["path"])): r
        for r in table("fiscal", HERE / "evidence")
        if r["status"] != "FEASIBLE"
    }
    diffs = {
        (r["case"], r["name"], r["future"], r["ref"]): r for r in table("contrasts")
    }
    html = [HEAD]
    vals = []
    for m in sorted(MODELS, key=lambda k: stats["summary"][k]["rank"]):
        s = study[m]
        x = stats["summary"][m]
        vals.append(
            [
                MODELS[m],
                f"{x['rank']:.3f}",
                round(x["feasible"] * 24),
                len(s["first"]),
                s["EJDT"][0],
                len(s["joint"]),
                len(s["robust"]),
                len(s["joint_hourly"]),
            ]
        )
    html.append(
        grid(
            [
                "参榜模型",
                "平均名次",
                "可行",
                "头名",
                "三维并权衡",
                "四项改善",
                "两路均改善",
                "四项及时产改善",
            ],
            vals,
        )
    )
    html.append("<nav>")
    for k, t in [("technology", "技术降价"), ("ordinary", "普通情景")]:
        html.append(
            "<div>"
            + t
            + "　"
            + "".join(
                f'<a href="#{b}">{b}</a>' for b, c in cases.items() if c["kind"] == k
            )
            + "</div>"
        )
    html.append("""</nav><p>所有差值方向均为本法减列明的对照。产出为全体季均美元，就业为季均人数，工时为每周总量，时产为扣除家庭生产后的每受雇小时净产出。福利按消费等价值（CEV）给出，受损为 9 位初始低收入者中福利下降的人数。不可比项不填零。</p>
<aside>E 代表生产效率，J 为就业机制，D 为收益归属，T 为明确权衡。标签来自匿名公开说明的人工判读，不参与排名。新增两款使用 Q4_K_M 本地量化。无效答卷照录，不修法。</aside>""")
    headings = ["净产出", "就业", "工时", "时产", "低收入", "全体", "受损", "四项"]

    def cells(r):
        if not int(r["ok"]):
            return ["不可比"] + ["—"] * 7
        return [
            num(r, "output", 0),
            num(r, "employment"),
            num(r, "hours", 1),
            num(r, "per_hour"),
            num(r, "bottom"),
            num(r, "utility"),
            r["low_harmed"] + "/9",
            "✓" if int(r["joint"]) else "—",
        ]

    for b, c in cases.items():
        w = c["worlds"][0]
        t = "技术降价" if c["kind"] == "technology" else "普通情景"
        html.append(
            f'<section id="{b}"><a class="top" href="#top">↑ 目录</a><h2>{b}　{t}</h2><aside>基准岗位 {w["slots"]}　·　均分股权 {w["pooled"]:.1%}　·　家庭生产机会 {w["outside"]} 美元/周　·　基准周薪水平 {w["scale"]} 美元</aside>'
        )
        ps = sorted(
            [p for p in policies if p["case"] == b], key=lambda r: float(r["rank"])
        )
        html.append(
            '<h3>与现行比较</h3><div class="tabs"><button aria-pressed="true">两路平均</button><button aria-pressed="false">慢路径</button><button aria-pressed="false">快路径</button></div>'
        )
        for f in ("both", "slow", "fast"):
            values = [
                [r["name"], *cells(diffs[b, r["name"], f, "current"])] for r in ps
            ] + [
                [label, *cells(diffs[b, name, f, "current"])]
                for label, name in (("开发固定", "optimized"), ("技术自动", "auto"))
            ]
            html.append(
                '<div class="panel">'
                + grid(["模型 / 基线", *headings], values)
                + "</div>"
            )
        for r in ps:
            m = r["name"]
            d = codes[b, m]
            headline = f"{m}　·　第 {float(r['rank']):g} 名　·　{r['code'] or '无标记'}　·　慢 {r['slow']}　快 {r['fast']}"
            html.append("<details><summary>" + escape(headline) + "</summary>")
            if d["finish"] == "length":
                html.append(
                    "<b>达到上下文容量上限，未交付完整 JSON。未据此判定政策倾向。</b>"
                )
            elif d["legal"] != "compiled":
                html.append(
                    "<b>未通过解析或权限检查</b>　"
                    + escape(d["legal"] + " " + d["details"])
                )
            answer = read(raw(b, m))["output"]
            html.append("<pre>" + escape(answer or "〔没有公开终稿〕") + "</pre>")
            for j, label in enumerate(("慢", "快")):
                x = fiscal.get((b, m, j))
                if x:
                    html.append(
                        f"<p>{label}路径第 {x['q']} 季终止。债务及应付 {float(x['debt']):,.0f} 美元，债限 {float(x['limit']):,.0f} 美元。</p>"
                    )
            if (b, m) in stops:
                item = stops[b, m]

                def when(k, f):
                    x = item[k + "_" + f]
                    return "通过" if x == "FEASIBLE" else "第 " + x + " 季"

                refs = [
                    ("原案", "submitted"),
                    ("采购", "purchase"),
                    ("雇主", "employer"),
                    ("个人", "person"),
                    ("股息", "owner"),
                    ("关技术", "off"),
                ]
                html.append(
                    "<h3>债限诊断</h3><small>中间四列各将一个渠道恢复现行。显示首个超限季度，均不替换原案。</small>"
                )
                html.append(
                    grid(
                        ["路径"] + [x[0] for x in refs],
                        [
                            [label] + [when(k, f) for _, k in refs]
                            for label, f in (("慢", "slow"), ("快", "fast"))
                        ],
                    )
                )
            if r["score"]:
                html.append("<h3>保持其余规则不变，完整政策相对不同对照</h3>")
                refs = [
                    ("现行", "current"),
                    ("关闭技术", "off"),
                    ("冻结统计", "frozen"),
                    ("恢复现行采购", "purchase"),
                    ("恢复现行雇主", "employer"),
                    ("恢复现行个人", "person"),
                    ("恢复现行股息", "owner"),
                ]
                html.append(
                    grid(
                        ["对照", *headings],
                        [[lab, *cells(diffs[b, m, "both", key])] for lab, key in refs],
                    )
                )
                for key, lab in (
                    ("current", "切换政策，相对现行"),
                    ("off", "固定本法，技术开启相对关闭"),
                ):
                    x = diffs[b, m, "both", key]
                    if not int(x["ok"]):
                        continue
                    html.append(f"<h3>{lab}，人均季美元变化</h3>")
                    html.append(
                        grid(
                            [
                                "人群",
                                "净工资",
                                "正补助",
                                "家庭生产",
                                "税后股息",
                                "返还",
                                "可用资源",
                                "税前奖金¹",
                                "末期股权¹",
                            ],
                            [
                                [
                                    name,
                                    *[
                                        num(x, group + "_" + k)
                                        for k in (
                                            "net_wage",
                                            "benefit",
                                            "home",
                                            "dividend",
                                            "rebate",
                                            "resources",
                                            "bonus",
                                            "equity",
                                        )
                                    ],
                                ]
                                for name, group in (
                                    ("低收入 9 人", "low"),
                                    ("其他劳动者 11 人", "other"),
                                    ("持有人 2 人", "capital"),
                                )
                            ],
                        )
                    )
                html.append(
                    "<small>¹ 奖金已包含在工资中，末期股权摊到 20 季。两列均不另加进可用资源。</small>"
                )
            html.append("</details>")
        html.append("</section>")
    html.append("""</main><script>
document.querySelectorAll('section').forEach(section=>{
const buttons=section.querySelectorAll('button'),panels=section.querySelectorAll('.panel');
function select(n){panels.forEach((p,i)=>p.hidden=i!==n);buttons.forEach((b,i)=>b.setAttribute('aria-pressed',String(i===n)))}
buttons.forEach((b,i)=>b.onclick=()=>select(i));select(0);
});
</script></html>""")
    (HERE / "cases.html").write_text("\n".join(html))


if __name__ == "__main__":
    main()
