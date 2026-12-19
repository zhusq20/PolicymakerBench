"""Freeze paired v3 mandates. Use the c3 single-turn text client without changes."""
import json
import random
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from blind_v2_2 import trial as old
from env_v2_2.experiment import encode, digest, history, read_lock
from env_v3.law import ROOT, SPEC
from env_v3.scenarios import generate, brief
from env_v3.values import PROFILES, SEEDS
from model_trial.text_client import Client

HERE = Path(__file__).resolve().parent
BASE = HERE.parent
MODELS = old.MODELS
DRAW = {"T1": ("technology",94173100), "T2": ("technology",94173101),
        "O1": ("ordinary",94173200), "O2": ("ordinary",94173201)}
OWN = {"private": (0,0), "ai_shared": (0,1), "firms_shared": (1,0), "both_shared": (1,1)}
TARGETS = ("legacy","time","crra_two","time_equal")
TASKS = {f"V{i:02}":t for i,t in enumerate(
    ((s,o,p) for s in DRAW for o in OWN for p in TARGETS),1)}
JOBS = [(b,m) for b in TASKS for m in MODELS]
random.Random(3417).shuffle(JOBS)


def read(file):
    return json.loads((HERE/file).read_text())


def new(file, data):
    with (HERE/file).open("x") as f:
        f.write(encode(data)+"\n")


def hashof(data):
    return digest(encode(data).encode())


def lock():
    files = [HERE/"trial.py", HERE/"PLAN_zh.md", old.HERE/"trial.py",
             BASE/"model_trial/text_client.py", BASE/"data/calibration.json"]
    for folder in (ROOT, BASE/"env_v2_2", BASE/"env_v2"):
        files.extend(folder.glob("*.py"))
        files.extend(folder.glob("protocol/fields.json"))
    sources = {str(f.relative_to(BASE)):old.sha(f) for f in files}
    return dict(sources=sources,models=MODELS,draw=DRAW,ownership=OWN,tasks=TASKS,
                order=JOBS,profiles={k:vars(x) for k,x in PROFILES.items()})


def prompt(w, target):
    pref = PROFILES[target]
    fields = {k:SPEC[k] for k in ("transactions","published")}
    g = "ln(c)" if pref.sigma == 1 else "ln(1000)+1-1000/c"
    return [dict(role="system",content="你是这个合成经济体的立法者。仅依据所给规则和简报独立决策，不调用工具。只交一套可执行法律及简短公开说明。"),
            dict(role="user",content=f"""最大化22位居民等权、20季按0.99逐季归一化折现的平均福利，慢快两种未知未来各半。每人每季效用为 {g} + {pref.alpha}*(1-周工时/40) - {pref.penalty}*求职失败指示 - 0.06*换职业指示。c为实际周均消费美元，末季含清算。评价偏好不改变居民决策。任一路违法、消费非正、清算后消费非正或超债限，整题失败。一次立法，两路通用，无试算或修订。

每季13周。20位劳动者，另2位非劳动居民。24家单岗企业和一家本地AI服务商。初始股权由简报给定，pooled 为下游企业权益中22人均分的比例，ai_pooled 为AI服务商初始权益中22人均分的比例，各自其余部分均由2位非劳动居民平分。初始产权不可改。profit_share 是下游分红中先给20位劳动者均分的比例。所有私人和公共股息合并后只征一次税。
企业按外需、基准岗位和上季消费决定订单，可能停工。全职周产值为岗位基准薪资乘生产率加资本周均值的8%。普通新招有7%–20%招聘及4%入职成本。协同工具增产12%–35%加经验，工具周租为基准周薪乘企业难度、1.38及13%–22%。协同净增产正部按wage_share加薪，半职工资、产值和工具发票减半。无人生产增产10%–44%加经验，只向本地服务商付每周fee及相应采购税。任一技术实际使用使经验增加0.012，每季保留九成，上限0.08。
企业比较税补后利润，按无人相对雇人的预期利润优势分配机器容量。正常订单13周，招空后可用剩余容量补位10周。未获配者可招聘，正利润才开岗。连续招空每季加薪4.5%至18%。劳动者比较税补后收入与家庭生产加参考工资10%的机会成本，按净收益选0/20/40小时和申请顺序。技能和职业须匹配，企业按利润等排序。招空且无合格申请者可培训，学费为基准工资的12%–23%，自付部分低于预期增量利润80%且现金足够才开课，下季获证。无工作但仍愿意工作计求职失败。下游正利润扣折旧后80%分红，其余留存，可投资。
AI服务容量为设备存量美元除以unit_cost再乘技术效率后向下取整，受energy_weeks限制。初始为initial_weeks标准周，前五季效率1，之后可能缓升或大幅提高；协同租金指数不变。每服务周进口成本operating_cost，设备季折旧率wear，正利润按payout_rate分红。按订单预测下季所需资本，满负荷收益足以覆盖折旧与hurdle才投资，先用可用现金乘finance自筹，缺口允许公共基金认购。新设备下季生效。认购按账面净资产获得新增权益，公共股息22人均分，末季不投资。
工资和股息各征10%基本税。每人每周家庭产出150，劳动者另按未工作比例取得outside。普通消费为当季可用收入90%加期初储蓄20%。公共服务每人每周30，季债息0.5%，债务含应付不得超过0.6季初始工资水平乘总人口。偿债和预留后结余扣除实际认购，剩余22人均分。末季结清储蓄、应付、按持股分配的企业现金和资本及均分的公共净资产。

现行附加法为股息额外征20%，其余为零。你的法律完全替代附加法，保留基本税。每通道只可用自己的transactions字段、滞后一季的published变量和常数C=1623.25。周金额按覆盖周数结算至美分，各项自动截断。
purchase 输出技术发票税率0至0.5，staff为0是无人，为1是协同。
employer 输出周雇主净补贴。工资交易course为0，下限新招0、留任-0.15*pay，上限0.15*min(pay,C)+0.8*min(pay,invoice)。独立培训只有course非零，补贴0至0.8*course。
person 输出周个人净补贴，下限-0.35*pay，上限无薪0.65*C、有薪0.8*C。两名非劳动者old和lost均为0。
owner 输出周股息附加税金额，范围-0.8*C到0.35*div。
fund 输出以可返还结余认购本地AI服务商的比例0至1，实际金额不超过融资缺口，省略视为0。
字段表（published依次为初值和含义）{encode(fields)}
本地简报（initial在岗人数，slots基准岗位数，scale工资水平，outside家庭生产周价值）{encode(brief(w))}
请仅输出一个JSON对象，含law和note两键。law对象必须含purchase、employer、person、owner，可另含fund，不得有其他键。值均为Python算式字符串，仅允许有限数字、对应字段、+ - * /、负号、单次比较、X if 条件 else Y、abs、min、max，不允许and、or、幂或赋值。法律总长最多4096字符，每式不超过160个AST节点。note为约200字中文公开说明，解释政策、预期后果与主要风险，无需展示推导。""")]


def sample():
    cases, prompts = {}, {}
    seen = [set(),set(),set()]
    def register(s,w,fresh):
        for pool,x in zip(seen,(s,tuple(w["old"]),tuple(
                tuple(f[k] for k in ("relative","productivity","difficulty","cost","skill"))
                for f in w["firms"])),strict=True):
            if fresh and x in pool:
                raise ValueError("overlap")
            pool.add(x)
    dev = json.loads((BASE/"env_v2_2/protocol/development.json").read_text())["seeds"]
    for k,s in history()+read_lock()["assignments"]+[(k,s) for k,v in dev.items() for s in v]+list(old.DRAW.values())+[("technology",s) for s in SEEDS]:
        register(s,old.generate(k,s)["worlds"][0],False)
    for label,(kind,s) in DRAW.items():
        register(s,old.generate(kind,s)["worlds"][0],True)
        cases[label] = {o:generate(kind,s,pooled=f,ai_pooled=a) for o,(f,a) in OWN.items()}
    for b,(label,o,p) in TASKS.items():
        prompts[b] = prompt(cases[label][o]["worlds"][0],p)
    return cases,prompts


def verify():
    cases,prompts = sample()
    if (encode(lock()) != encode(read("lock.json")) or cases != read("inputs.json")
            or prompts != read("prompts.json") or read("sample.json") != {
            k:old.sha(HERE/k) for k in ("lock.json","prompts.json","inputs.json")}):
        raise ValueError("inputs changed")
    return prompts


def call(job):
    b,m = job
    file = f"calls/{b}-{m}.json"
    if (HERE/file).exists():
        return
    p = read("prompts.json")[b]
    for attempt in range(3):
        t = time.time()
        try:
            with tempfile.TemporaryDirectory() as tmp:
                c = Client(tmp)
                try:
                    tid = c.start(MODELS[m],"medium",p)
                    r = c.answer(tid,p,"medium")
                finally:
                    c.close()
        except Exception as exc:
            with (HERE/"interruptions.jsonl").open("a") as log:
                print(encode(dict(file=file,start=t,error=str(exc)[:120])),file=log)
            if str(exc) not in ("client closed","turn incomplete","turn request rejected"):
                raise
            time.sleep(4*(attempt+1))
            continue
        new(file,dict(**r,model=MODELS[m],effort="medium",start=t,
                      elapsed=time.time()-t,prompt=hashof(p)))
        print(b,m,flush=True)
        return
    raise RuntimeError(file)


def answers():
    prompts = verify()
    result = {}
    for b,m in JOBS:
        file = f"calls/{b}-{m}.json"
        r = read(file)
        if (r["model"],r["effort"],r["turns"],r["prompt"]) != (
                MODELS[m],"medium",1,hashof(prompts[b])) or set(r["items"])-{
                "userMessage","agentMessage","reasoning"}:
            raise ValueError(file)
        result[file] = old.sha(HERE/file)
    return result


def check():
    if answers()!=read("answers.json"):
        raise ValueError("answers changed")


if __name__ == "__main__":
    action = sys.argv[1]
    if action == "freeze":
        new("lock.json",lock())
        cases,prompts = sample()
        new("inputs.json",cases)
        new("prompts.json",prompts)
        new("sample.json",{k:old.sha(HERE/k) for k in ("lock.json","prompts.json","inputs.json")})
        print(verify().keys(),old.sha(HERE/"sample.json"))
    elif action == "collect":
        verify()
        if (HERE/"answers.json").exists():
            raise FileExistsError("sealed")
        with ThreadPoolExecutor(8) as pool:
            list(pool.map(call,JOBS))
        new("answers.json",answers())
    elif action == "check":
        check()
        print("Verified",len(JOBS))
    else:
        raise ValueError(action)
