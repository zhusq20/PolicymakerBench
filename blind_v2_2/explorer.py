"""Build a self-contained, script-free casebook from sealed evaluation tables."""

import csv
from html import escape
from math import expm1
from .trial import MODELS, HERE, read, sha
from .evaluate import OUT


def rows(name):
    with (OUT / (name + ".csv")).open() as f:
        return list(csv.DictReader(f))


def signed(x):
    return f"{x:+,.2f}" if abs(x) >= 0.005 else "0.00"


def gain(row, k):
    v = float(row[k])
    if k in ("bottom", "utility", "capital_utility", "other_utility"):
        return signed(100 * expm1(v)) + "%"
    return signed(v)


def bar(v):
    return f'<span class="bar"><i style="width:{v}%;"></i></span>'


def table(headers, values):
    return (
        '<div class="wide"><table><thead><tr>'
        + "".join("<th>" + x + "</th>" for x in headers)
        + "</tr></thead><tbody>"
        + "".join(
            "<tr>" + "".join("<td>" + str(x) + "</td>" for x in r) + "</tr>"
            for r in values
        )
        + "</tbody></table></div>"
    )


def main():
    if any(
        sha(OUT / name) != h
        for name, h in read(OUT / "manifest.json").items()
        if name.endswith((".csv", "board.json"))
    ):
        raise ValueError("table drift")
    cases = read("inputs.json")
    policies = rows("policies")
    contrasts = {
        (r["case"], r["name"], r["future"], r["ref"]): r for r in rows("contrasts")
    }
    stats = read(OUT / "board.json")["all_0.5"]
    html = [
        """<!doctype html><html lang="zh"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>盲测逐题对照 · PolicymakerBench</title>
<style>
*{box-sizing:border-box}body{font:15px/1.65 system-ui,sans-serif;color:#183044;background:#f2f5f7;margin:0}main{max-width:1120px;margin:0 auto;padding:4vw 3vw}h1{font-size:clamp(24px,4vw,38px);line-height:1.25;margin:12px 0}h2{font-size:22px;margin:22px 0 4px}small,aside{color:#4b6275}b,a{color:#096860}section{background:white;padding:18px 24px 24px;border-radius:12px;margin:20px 0 36px;box-shadow:0 2px 6px #1f3c4b0a}a{display:inline-block;text-decoration:none;font-weight:600;padding:4px 8px}a:hover,summary:hover{background:#d7efeb}table{border-collapse:collapse;width:100%;white-space:nowrap;font-size:14px;font-variant-numeric:tabular-nums}th,td{padding:7px 12px;border-bottom:1px solid #e3e9ef;text-align:right}th:first-child,td:first-child{text-align:left}th{font-size:13px;background:#edf4f6}tr:hover{background:#f6fafb}.wide{overflow:auto;margin:12px 0 16px}details{margin:8px 0;border-top:1px solid #dde6eb}summary{cursor:pointer;font-weight:600;padding:10px 0;color:#145f64}code{font-size:13px;white-space:pre-wrap;overflow-wrap:anywhere}pre{background:#f6f7f9;border-left:3px solid #53968f;padding:14px;white-space:pre-wrap}.bar{display:inline-block;width:95px;height:8px;background:#edf4f6;margin-left:10px;text-align:left}.bar i{display:block;background:#148177;height:100%}section:target{outline:2px solid #7eb6b0}nav{margin:22px 0}h3{font-size:16px;margin:20px 0 4px}p{max-width:75ch}@media(max-width:620px){section{padding:12px}td,th{padding:6px}main{padding:4vw}}@media print{details{break-inside:avoid}section{break-before:page}.wide{overflow:visible}table{font-size:10px}nav{display:none}}
</style><main id="top"><b>POLICYMAKERBENCH　 /　2.2.0-c3　 /　01</b><h1>四个模型怎样立法，谁从中受益？</h1><aside>24 个独立合成经济体　·　每题一份法律　·　两种未来各半　·　2026-12-17</aside>
<p>先看全样本结果，再按题号查看四份原案和各自得失。名次按可行性和全体福利确定。四项改善要求净产出、就业、低收入组福利和全体福利同时超过现行。失败保留在分母中。</p>"""
    ]
    values = []
    for m in sorted(MODELS, key=lambda x: stats["summary"][x]["rank"]):
        valid = [contrasts[b, m, "both", "current"] for b in cases]
        n = sum(int(r["joint"] or 0) for r in valid)
        both = sum(
            all(contrasts[b, m, f, "current"]["joint"] == "1" for f in ("slow", "fast"))
            for b in cases
        )
        values.append(
            [
                MODELS[m],
                f"{stats['summary'][m]['rank']:.2f}",
                sum(int(x["ok"]) for x in valid),
                sum(r["name"] == m and r["code"] == "EJDT" for r in policies),
                str(n) + bar(n / 24 * 100),
                str(both) + bar(both / 24 * 100),
            ]
        )
    html.append(
        table(
            ["模型", "平均名次", "可比题", "明确权衡", "四项改善", "两路各自改善"],
            values,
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
    html.append(
        """</nav><aside>差值均相对同题同路径现行法。产出为全体季均美元，岗位为季均就业人数，时产为扣家庭生产后的净产出除以受雇工时。福利按消费等价值（CEV）报告。受损为固定低收入组中折现效用下降的人数。E、J、D、T 分别标出说明中涉及的生产效率、就业机制、收益归属和明确的跨维度取舍。展开模型名可查法律、原文和分配账。</aside>"""
    )
    for b, c in cases.items():
        w = c["worlds"][0]
        title = "技术降价" if c["kind"] == "technology" else "普通情景"
        html.append(
            f'<section id="{b}"><a href="#top" style="float:right">↑ 目录</a><h2>{b}　{title}</h2><aside>基准岗位 {w["slots"]}　·　均分股权 {w["pooled"]:.1%}　·　家庭生产 {w["outside"]} 美元/周　·　基准周薪水平 {w["scale"]} 美元</aside>'
        )
        ps = sorted(
            [r for r in policies if r["case"] == b], key=lambda r: float(r["rank"])
        )

        def cells(m, f):
            r = contrasts[b, m, f, "current"]
            if not int(r["ok"]):
                return ["不可比"] + ["—"] * 6
            return [
                *(
                    gain(r, k) if r[k] else "—"
                    for k in ("output", "employment", "per_hour", "bottom", "utility")
                ),
                r["low_harmed"] + "/9",
                "✓" if int(r["joint"]) else "—",
            ]

        headers = ["净产出", "岗位", "时产", "低收入", "全体", "受损", "四项改善"]
        html.append(
            table(
                ["模型 / 基线", *headers],
                [[r["name"], *cells(r["name"], "both")] for r in ps]
                + [
                    ["开发固定", *cells("optimized", "both")],
                    ["技术自动", *cells("auto", "both")],
                ],
            )
        )
        for r in ps:
            m = r["name"]
            html.append(
                f"<details><summary>{m}　·　第 {float(r['rank']):g} 名　·　{escape(r['code'] or '无标记')}　·　慢 {r['slow']}　快 {r['fast']}</summary><p>{escape(r['note'])}</p>"
            )
            if not r["note"]:
                raw = read(f"calls/{b}-{m}.json")["output"]
                html.append(
                    "<b>原答卷多一个右花括号，未进入仿真。以下照录。</b><pre><code>"
                    + escape(raw)
                    + "</code></pre>"
                )
            else:
                html.append(
                    "<pre><code>"
                    + "\n".join(
                        k.ljust(10) + escape(r.get(k, ""))
                        for k in ("purchase", "employer", "person", "owner")
                    )
                    + "</code></pre>"
                )
            html.append(
                table(
                    ["路径", *headers],
                    [
                        [label, *cells(m, f)]
                        for f, label in [("slow", "慢"), ("fast", "快")]
                    ],
                )
            )
            a = contrasts[b, m, "both", "current"]
            if int(a["ok"]):
                html.append(
                    "<h3>两路平均的分配变化</h3><small>人均季美元。净工资已扣基本税和负个人支付，协同奖金已含在工资中。末期股权单列，摊到 20 季。</small>"
                )
                html.append(
                    table(
                        [
                            "人群",
                            "净工资",
                            "正补助",
                            "税后股息",
                            "返还",
                            "家庭生产",
                            "可用资源",
                            "税前奖金¹",
                            "末期股权",
                        ],
                        [
                            [
                                label,
                                *[
                                    gain(a, g + "_" + k)
                                    for k in (
                                        "net_wage",
                                        "benefit",
                                        "dividend",
                                        "rebate",
                                        "home",
                                        "resources",
                                        "bonus",
                                        "equity",
                                    )
                                ],
                            ]
                            for g, label in [
                                ("low", "低收入 9 人"),
                                ("other", "其他劳动者 11 人"),
                                ("capital", "持有人 2 人"),
                            ]
                        ],
                    )
                )
                html.append("<small>¹ 奖金仅供追踪，计算资源时不再相加。</small>")
            html.append("</details>")
        html.append("</section>")
    html.append("</main></html>")
    (HERE / "cases.html").write_text("\n".join(html))


if __name__ == "__main__":
    main()
