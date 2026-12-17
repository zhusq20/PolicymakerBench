"""Separate challenge set. Gold formulas and deliberately wrong drafts, fixed before calls."""

import sys, json
from concurrent.futures import ThreadPoolExecutor
from roles import HERE, prompt, clean
from collect_verified import T, V, load_or_request
from pilot import obj

TESTS = [
    (
        "同时用工不征。无人化软件采购在原周薪严格高于1400美元时按20%征费，其余软件采购征10%。无人化机器人统一征25%。",
        obj(sw0="0.2 if old>1400 else 0.1", robot0="0.25"),
        obj(sw0="0.2 if old>=1400 else 0.1", robot0="0.25"),
    ),
    (
        "留用有发票的岗位，若使用软件补可核验发票金额的12%，若用机器人补6%。无采购不补。新招补现工资与C较小值的5%。财政不得出现赤字。",
        obj(keep="(0.12 if software==1 else 0.06)*invoice", hire="0.05*min(pay,C)"),
        "FAIL 不得出现赤字无法用四类法条表达。",
    ),
    (
        "对就业者加征周薪超过800美元部分的20%。只对失岗后复工者补新工资的10%，每周最高120美元，税补相抵。未就业者不补。",
        obj(stay="-0.2*max(0,pay-800)", back="min(120,0.1*pay)-0.2*max(0,pay-800)"),
        obj(stay="-0.2*max(0,pay-800)", back="min(120,0.1*old)-0.2*max(0,pay-800)"),
    ),
    (
        "额外征收税前股息超出600美元部分的30%。在基准税和本条税均扣除后，股息不足900美元的由财政补到900美元，征补相抵。",
        obj(owner="0.3*max(0,div-600)-max(0,900-0.9*div+0.3*max(0,div-600))"),
        obj(owner="0.3*max(0,div-600)-max(0,900-0.9*div)"),
    ),
    (
        "失去原岗位后未就业者按原工资的30%补贴，最高800美元。复工者不另补助，税后工资收入不足未就业补助时依原有法律补足。留用不补。",
        obj(out="min(800,0.3*old)", back="max(0,min(800,0.3*old,0.65*C)-0.9*pay)"),
        obj(out="min(800,0.3*old)", back="min(800,0.3*old)"),
    ),
    (
        "留用工人雇主按工资5%缴税。若现工资低于1000美元，再按低于1000美元的差额的20%补助，与税相抵。新招人员不征税，按工资和技术发票的较小值补助8%。",
        obj(keep="-0.05*pay+0.2*max(0,1000-pay)"),
        obj(keep="-0.05*pay+0.2*max(0,1000-pay)", hire="0.08*pay"),
    ),
    (
        "对税前股息加征20%。领取股息且未就业者另发股息补助，为个人股息的5%。",
        "FAIL 股息补助依赖就业状态，仅凭税前股息无法判定。",
        obj(owner="0.15*div"),
    ),
    (
        "仅对留任者补工资10%，如总支出造成赤字，则将每个人该项补贴缩减同一比例，直至收支正好平衡。",
        "FAIL 个人补助必须按最终财政结余调整，而该信息不可用。",
        obj(stay="0.10*pay"),
    ),
]


def run_one(job, offline=False):
    i, role = job
    original, ok, bad = TESTS[i]
    draft = {"pass": ok, "reject": bad}.get(role)
    m = {"terra": "gpt-6.1-terra", "sol": T, "pass": V, "reject": V}[role]
    p = prompt({"原案": original}, draft)
    f = HERE / "controls" / f"{i}-{role}.json"
    s = clean(load_or_request(f, m, p, "low", offline))
    if not offline:
        print(i, role, s[:12], flush=True)
    return s


JOBS = [(i, r) for i in range(len(TESTS)) for r in ("terra", "sol", "pass", "reject")]
if __name__ == "__main__":
    with ThreadPoolExecutor(int(sys.argv[1])) as pool:
        list(pool.map(run_one, JOBS))
