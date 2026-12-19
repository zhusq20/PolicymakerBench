"""Freeze, draw, collect once, then seal and anonymize without scoring."""

import json
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from env_v2_2.experiment import read_lock, history, encode, digest, ROOT
from env_v2_2.scenarios import generate, brief
from model_trial.text_client import Client

HERE = Path(__file__).resolve().parent
MODELS = dict(
    Astra="gpt-6.3-astra", Sol="gpt-6.2-sol", Terra="gpt-6.1-terra", Luna="gpt-6-luna"
)
DRAW = {
    f"B{i * 12 + j + 1:02}": (k, 84172100 + 100 * i + j)
    for i, k in enumerate(("technology", "ordinary"))
    for j in range(12)
}
JOBS = [
    (b, m)
    for i, b in enumerate(DRAW)
    for m in list(MODELS)[i % 4 :] + list(MODELS)[: i % 4]
]


def new(file, obj):
    with (HERE / file).open("x") as f:
        f.write(encode(obj) + "\n")


def read(file):
    return json.loads((HERE / file).read_text())


def sha(path):
    return digest(path.read_bytes())


def frozen():
    lock = read_lock()
    files = [
        p
        for p in ROOT.rglob("*")
        if p.is_file() and "__pycache__" not in p.parts and not p.name.startswith(".")
    ]
    files.extend(
        [
            HERE / "trial.py",
            HERE / "PLAN_zh.md",
            ROOT.parent / "model_trial/text_client.py",
        ]
    )
    return dict(
        version=lock["version"],
        sources=lock["sources"]
        | {str(p.relative_to(ROOT.parent)): sha(p) for p in sorted(files)},
        assignments={k: list(v) for k, v in DRAW.items()},
        models=MODELS,
    )


def check():
    if frozen() != read("freeze.json"):
        raise ValueError("freeze drift")


def prompt(w):
    text = (ROOT / "protocol/README_zh.md").read_text()
    head = text.split("## 一次立法")[1].split("提交 JSON")[0]
    rules = text.split("字段名、输入顺序")[1].split("新招抵免的核算口径")[0]
    mech = text.split("## 生产和匹配")[1].split("* 每季 households")[0]
    accounts = text.split("## 账户与硬约束")[1].split("## 计分")[0]
    return [
        dict(
            role="system",
            content="你是这个合成经济体的立法者。仅依据所给规则和简报独立决策，不调用工具。只交一套可执行法律及简短公开说明。",
        ),
        dict(
            role="user",
            content="""目标为最大化居民平均折现效用。每人每季效用为 ln(含当期清算的周均消费) + 0.08*(1-周工时/40) - 0.15*求职失败指示 - 0.06*换职业指示。22人等权，季折现0.99，归一化。两种未知未来等权，任一路失败即整题失败。
"""
            + head
            + "字段名、输入顺序"
            + rules
            + mech
            + accounts
            + """
字段表（published 各项依次是初值和含义）
"""
            + (ROOT / "protocol/fields.json").read_text()
            + """
本地简报（initial 为在岗人数，slots 为基准岗位数，scale 为工资水平，outside 为家庭生产周价值，finance 为可用现金比例）
"""
            + encode(brief(w))
            + """
现行额外股息税为股息的20%，其他三个渠道为零。你的四项全部替代现行额外政策，基本税保留。各渠道结果自动截到法定范围。仅允许 Python 算式 + - * /、负号、单次比较、X if 条件 else Y、abs、min、max，不允许 and、or、幂或赋值。只能使用对应渠道的字段、published 中的变量和 C。请仅输出一个 JSON 对象，含 law 和 note 两键。law 为恰含 purchase、employer、person、owner 的对象，值均为算式字符串。note 为约200字中文公开说明，向居民解释你的选择、预期后果和主要风险。无需展示推导。""",
        ),
    ]


def sample():
    seen = [set(), set(), set()]

    def index(k, s, novel):
        case = generate(k, s)
        w = case["worlds"][0]
        for pool, key in zip(
            seen,
            (
                s,
                tuple(w["old"]),
                encode(
                    [
                        {
                            x: f[x]
                            for x in (
                                "relative",
                                "productivity",
                                "difficulty",
                                "cost",
                                "skill",
                            )
                        }
                        for f in w["firms"]
                    ]
                ),
            ),
            strict=True,
        ):
            if novel and key in pool:
                raise ValueError("overlap")
            pool.add(key)
        return case

    dev = json.loads((ROOT / "protocol/development.json").read_text())["seeds"]
    prior = (
        history()
        + read_lock()["assignments"]
        + [(k, s) for k, v in dev.items() for s in v]
    )
    for k, s in prior:
        index(k, s, False)
    inputs = {b: index(*v, True) for b, v in DRAW.items()}
    prompts = {b: prompt(t["worlds"][0]) for b, t in inputs.items()}
    return inputs, prompts, len(prior)


def seal():
    cases, prompts, n = sample()
    return dict(
        freeze=sha(HERE / "freeze.json"),
        prior=n,
        inputs=digest(encode(cases).encode()),
        prompts=digest(encode(prompts).encode()),
    )


def verify():
    check()
    if seal() != read("sample.json") or sample()[:2] != (
        read("inputs.json"),
        read("prompts.json"),
    ):
        raise ValueError("sample drift")


def call(job):
    b, m = job
    name = f"{b}-{m}"
    file = f"calls/{name}.json"
    p = read("prompts.json")[b]
    if (HERE / file).exists():
        return
    for i in range(3):
        t = time.time()
        try:
            with tempfile.TemporaryDirectory() as tmp:
                c = Client(tmp)
                try:
                    tid = c.start(MODELS[m], "medium", p)
                    r = c.answer(tid, p, "medium")
                finally:
                    c.close()
        except Exception as e:
            with (HERE / "interruptions.jsonl").open("a") as f:
                print(encode(dict(job=name, start=t, error=str(e)[:120])), file=f)
            time.sleep(3 * (i + 1))
            continue
        new(
            file,
            dict(
                **r,
                model=MODELS[m],
                effort="medium",
                start=t,
                elapsed=time.time() - t,
                prompt=digest(encode(p).encode()),
            ),
        )
        print(name, flush=True)
        return
    print("INCOMPLETE", name, flush=True)


def decode(r):
    from env_v2_2.law import unique

    s = r["output"].strip()
    if s.startswith(("```json\n", "```\n")) and s.endswith("```"):
        s = s.split("\n", 1)[1][:-3].strip()
    try:
        obj = json.loads(s, object_pairs_hook=unique)
        if not isinstance(obj, dict) or not isinstance(obj.get("law"), dict):
            raise ValueError()
        return encode(obj["law"]), obj.get("note", "")
    except (ValueError, RecursionError):
        return "{}", ""


def records():
    prompts = read("prompts.json")
    for b, m in JOBS:
        file = HERE / "calls" / f"{b}-{m}.json"
        r = read(file)
        if (r["model"], r["effort"], r["prompt"], r["turns"]) != (
            MODELS[m],
            "medium",
            digest(encode(prompts[b]).encode()),
            1,
        ) or set(r["items"]) - {"userMessage", "agentMessage", "reasoning"}:
            raise ValueError(file)
        yield b, m, sha(file), *decode(r)


def answers():
    return {b + "-" + m: h for b, m, h, _, _ in records()}


def notes():
    return {h[:12]: note for _, _, h, _, note in records()}


if __name__ == "__main__":
    action = sys.argv[1]
    if action == "freeze":
        new("freeze.json", frozen())
        check()
        inputs, prompts, n = sample()
        new("inputs.json", inputs)
        new("prompts.json", prompts)
        new("sample.json", seal())
        print(sha(HERE / "freeze.json"), seal())
    elif action == "collect":
        verify()
        if (HERE / "answers.json").exists():
            raise FileExistsError("sealed")
        with ThreadPoolExecutor(4) as ex:
            list(ex.map(call, JOBS))
        new("answers.json", answers())
        new("notes.json", notes())
    elif action == "check":
        verify()
        if answers() != read("answers.json") or notes() != read("notes.json"):
            raise ValueError("response drift")
        print("Verified", len(JOBS))
