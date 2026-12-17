from concurrent.futures import ThreadPoolExecutor
from protocol import HERE, save
from translate import translation, AGENT, EFFORT
from client import ask

SAMPLES = [
    "无人采购征30%，协作免。雇主无。复工补原周薪与新周薪间的降薪额的50%，封顶500美元。其他无。对股息超1000美元部分加征22%。",
    "采购无。普通留用向雇主征工资8%，新招补现工资和C较小值的12%。个人未就业补原周薪的45%，原岗留用补足扣基准工资税后工资低于700美元的差额。股息每人补50美元。",
    "对失去原岗位且尚未工作的人发放补贴，复工后取消。其余无。",
    "技术：有雇员时软件征8%、机器人免；完全替代征44%。企业留用时补工资和发票较小值的40%。个人向所有有工作者超1500美元的工资部分征20%，另外复工者再补新工资的5%。股息征35%。",
    "给低薪留用的雇主一笔补助，但不超过工资的8%。未就业者每周补390美元。其余无。",
]


def run(i):
    p = translation(SAMPLES[i])
    r = ask(AGENT, p, EFFORT)
    save(HERE / "pilot" / f"{i}.json", dict(sample=SAMPLES[i], **r))
    print(i, r["elapsed"], r["output"], flush=True)


if __name__ == "__main__":
    with ThreadPoolExecutor(5) as pool:
        list(pool.map(run, range(len(SAMPLES))))
