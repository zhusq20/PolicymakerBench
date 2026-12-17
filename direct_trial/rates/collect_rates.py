"""Additional single-decision test on the seven original statutory instruments."""

from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import subprocess
import sys
from time import time

DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(DIR.parent))
from questions import MODELS, draw, prompt, save  # noqa: E402
from collect import request  # noqa: E402


def question(w):
    body = prompt(w)[1]["content"].split("按下面四个函数名")[0]
    body = body.replace(
        "请自行设计一套完整制度，写死所有金额、门槛和税率。",
        "请直接决定七项税补的具体比例。",
    )
    body += """
只提交一套完整政策，按顺序写七个小数，10%填0.10，未使用的项目填0。任一超出范围就失败。
1. 软件服务采购征费率 [0,0.50]，按可核验的发票计，含辅助和替代。
2. 机器人采购征费率 [0,0.50]，同上。
3. 雇主工资抵免率 [0,0.15]，基数为工资与C的较小值，含留用和新招。
4. 协作抵免率 [0,0.80]，同一生产单位同时使用人工和技术时，基数为工资与可核验发票的较小值。
5. 利润额外税率 [0,0.35]，按税前利润计，在10%基准之外。
6. 失岗后未就业补助率 [0,0.65]，乘以原工资与C的较小值。
7. 复工降薪补偿率 [0,0.80]，乘以周薪下降额，下降额以C封顶，没降薪时为0。
复工后的税后工资加补助若少于该人的未就业补助，政府还须自动补足差额。
仅返回含七个数字的 JSON 数组。不要解释、键名或代码围栏。"""
    return [
        dict(
            role="system",
            content="独立制定一次政策。禁止调用工具。仅返回一个数字数组。",
        ),
        dict(role="user", content=body),
    ]


def submit(job):
    t, m = job
    path = DIR / "answers" / f"{t}-{m}.json"
    if path.exists():
        return
    p = json.loads((DIR / "prompts" / (t + ".json")).read_text())
    start = time()
    try:
        row = request(m, p, 2026121700 + int(t[1:]))
    except Exception as e:
        print(t, m, "NO RESPONSE", type(e).__name__, str(e)[:90], flush=True)
        return
    row.update(task=t, model=MODELS[m], start=start, elapsed=round(time() - start, 2))
    save(path, row)
    print(t, m, row["elapsed"], len(row["output"]), flush=True)


if __name__ == "__main__":
    if sys.argv[1] == "prepare":
        for t, w in draw().items():
            save(DIR / "prompts" / f"{t}.json", question(w))
    else:
        subprocess.run(
            ["sha256sum", "--quiet", "-c", "protocol.sha256"], cwd=DIR, check=True
        )
        jobs = [(t, m) for t in draw() for m in sys.argv[2:]]
        with ThreadPoolExecutor(int(sys.argv[1])) as pool:
            list(pool.map(submit, jobs))
