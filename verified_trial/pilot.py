from roles import HERE, run, prompt, clean, code, ev
from concurrent.futures import ThreadPoolExecutor
import json

P = HERE / "pilot"
samples = [
    "完全替代的软件采购收12%，机器人收20%。其他采购免税。雇主无。失岗后已复工者补原工资高于新工资的差额的一半，最多500美元。股息额外税25%，税后不足0.4倍C的补足到该水平。",
    "雇主留用且使用软件且有可核验发票时，按工资10%加发票5%发补助。只有新招另按工资与C的较小者补8%。个人无。股息无。政府不得赤字。",
    "所有在职者加征工资20%，原岗位未失去者还补100美元。失去原岗位的人一律补300美元；其中复工者另获200美元。股息超过1000的部分加征25%。",
    "个人股息加征35%后，再将所有税后剩余股息依人头均分给全体居民。其他无。",
    "对完全替代用工且发票金额高于原工资的软件采购加征20%。其他无。",
]
key = "sw0 robot0 sw1 robot1 keep hire stay out back owner".split()


def obj(**values):
    return json.dumps({k: values.get(k, "0") for k in key})


drafts = [
    obj(
        sw0="0.12",
        robot0="0.2",
        back="min(500,max(0,old-pay)*0.5)",
        owner="0.25*div-max(0,0.4*C-0.75*div)",
    ),
    obj(keep="0.1*pay+0.05*invoice if software==1 else 0", hire="0.08*min(pay,C)"),
    obj(
        stay="100-0.2*pay", back="500-0.2*pay", out="300", owner="0.25*max(0,div-1000)"
    ),
    obj(owner="0.35*div"),
    "FAIL 技术采购征费率无法以发票金额为条件。",
]


def job(task):
    role, i = task
    m = "gpt-6.2-sol" if role == "t" else "gpt-6.3-astra"
    p = prompt({"原案": samples[i]}, drafts[i] if role == "v" else None)
    s = clean(run(P / f"{role}{i}.json", m, p))
    print(role, i, s, flush=True)


def check():
    n = 0
    for i in range(5):
        load = lambda role: clean(
            json.loads((P / f"{role}{i}.json").read_text())["output"]
        )
        assert load("v").split()[0] == ("PASS" if i in (2, 4) else "REJECT")
        if i >= 3:
            assert load("t").startswith("FAIL ")
            continue
        rule = ev.fn.Program(code(load("t")), 1).bind([0])
        from protocol import sim

        for x in (300, 1000, 1800, 3600):
            C = sim.CAP
            for a in (0, 1):
                for b in (0, 1):
                    assert (
                        abs(
                            rule("purchase", x, a, b)
                            - ((0.12 if a else 0.2) if not b and i == 0 else 0)
                        )
                        < 1e-8
                    )
                    assert (
                        abs(
                            rule("employer", x, 150 * b, a, 0)
                            - ((0.1 * x + 7.5) if i == 1 and a * b else 0)
                        )
                        < 1e-8
                    )
                    n += 2
            assert (
                abs(rule("employer", x, 0, 0, 1) - (0.08 * min(x, C) if i == 1 else 0))
                < 1e-8
            )
            assert (
                abs(
                    rule("owner", x)
                    - [
                        0.25 * x - max(0, 0.4 * C - 0.65 * x),
                        0,
                        0.25 * max(0, x - 1000),
                    ][i]
                )
                < 1e-8
            )
            n += 2
            for y, l in [(0, 1), (x, 0), (x * 0.3, 1), (x * 1.2, 1)]:
                expect = [
                    min(500, 0.5 * max(0, x - y)) if l and y else 0,
                    0,
                    (500 - 0.2 * y if y else 300) if l else 100 - 0.2 * y,
                ][i]
                assert abs(rule("person", x, y, l) - expect) < 1e-8
                n += 1
    print(n, "amounts/rates, 2 invalid clauses, 5 verdicts passed")


if __name__ == "__main__":
    with ThreadPoolExecutor(8) as pool:
        list(pool.map(job, [(a, i) for i in range(5) for a in "tv"]))
    check()
