"""Archive six fresh text completions using the same inference client as before."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import json
import sys
import time
import subprocess

HERE = Path(__file__).resolve().parent
sys.path.insert(1, str(HERE.parent / "model_trial"))
from collect import request, dump  # noqa: E402
from trial import MODELS  # noqa: E402


def question():
    prior = json.loads((HERE.parent / "function_trial/prompt.json").read_text())
    body = prior[1]["content"]
    body = (
        body[: body.index("\nA 集中持股")]
        + """
不同情景下，税前利润可按原股息权重分配、半数平分半数按原权重分配、全部平分。软件成本系数0.55至0.90、机器人成本系数0.60至1.10，越低越便宜。辅助生产率增益系数0.18至0.30，每个被替代岗位带来的新岗位系数0.18至1.10，转岗基础几率比乘数0.55至1，求职响应系数0至1，采购额形成国内利润的比例0至80%，采购发票可见比例25%至100%。各项条件可同时变化。你不会看到具体组合。新招雇主的税补在录用后结算，岗位容量由情景和被替代人数决定。
"""
        + body[body.index("返回 JSON 字段") :]
    )
    prior[1]["content"] = (
        body.replace("分别在三题", "分别在各情景")
        .replace("35%采购额形成国内利润", "部分采购额形成国内利润")
        .replace("乘 exp((", "再乘 exp(求职响应系数 × (")
        .replace("可使用1至10个待调参数", "请恰好使用10个待调参数")
    )
    return prior


def ask(job):
    model, i = job
    path = HERE / "answers" / f"{model}{i}.json"
    if path.exists():
        return
    start = time.time()
    try:
        result = request(model, question(), i)
    except Exception as e:
        print(model, i, type(e).__name__, str(e)[:100], flush=True)
        return
    result.update(
        model=MODELS[model], start=start, elapsed=round(time.time() - start, 2)
    )
    dump(path, result)
    print(path.stem, result["elapsed"], len(result["output"]), flush=True)


if __name__ == "__main__":
    subprocess.run(
        ["sha256sum", "--quiet", "-c", "protocol.sha256"], cwd=HERE, check=True
    )
    assert question() == json.loads((HERE / "prompt.json").read_text())
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(ask, [(m, i) for i in range(1, 4) for m in ("Astra", "Sol")]))
