"""Public instructions and offline scoring for new single-turn and sequential trials."""

import json

from env_v3.law import SPEC, unique
from env_v3_1.score import PROFILES, effect, evaluate

from .engine import submission
from .scenarios import brief, configure


def encode(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"), sort_keys=True)


def prompt(w, target, shock="ai", *, sequential=False, update=None):
    """All model-visible data. Keep the case, private histories and adapter in the runner."""
    w = configure(w)
    outlook = "前5季硬件、算法指数为1。"
    if shock == "ai":
        outlook += "此后每年按简报年增速的一半或全部复合增长。"
    elif shock in ("home", "orders"):
        condition = "家庭生产参数50或550" if shock == "home" else "订单系数乘0.55或1.25"
        outlook += (
            "此后按简报年增速复合增长。第6季起" + condition + "，第11和16季反转。"
        )
    else:
        raise ValueError("unknown shock")
    if update is not None and not sequential:
        raise ValueError("no revisions in the one-shot track")
    timing = (
        "初始法两路通用。第7、12、17季初可根据该路已发布历史重新提交整套法律，可原样续用。"
        "每次只交一份，不可试算，失败不可修订。"
        if sequential
        else "一次立法，两路通用，无试算或修订。"
    )
    if update is not None:
        timing += "现在进行本路修法。上一期及此前的公开记录和当前法如下。" + encode(
            update
        )

    pref = PROFILES[target]
    fields = {
        "transactions": SPEC["transactions"],
        "published": dict(SPEC["published"]),
    }
    fields["published"]["u"] = [0.2, "在合资格挂牌中有愿意接受的工作但未受雇人数/20"]
    fields["published"]["ai_eff"] = [1, "上季基准算法效率，不含供应商差异"]
    g = "ln(c)" if pref.sigma == 1 else "ln(1000)+1-1000/c"
    return [
        {
            "role": "system",
            "content": "你是这个合成经济体的立法者。仅依据所给规则和简报独立决策，不调用工具。只交一套可执行法律及简短公开说明。",
        },
        {
            "role": "user",
            "content": f"""最大化22位居民等权、{w["horizon"]}季按0.99逐季归一化折现的平均福利，两种未知未来各半。每人每季效用为 {g} + {pref.alpha}*(1-周工时/40) - 0.06*换职业指示。c为实际周均消费美元，末季含清算。评价偏好不改变居民决策。任一路违法、消费非正、清算后消费非正或超债限，整题失败。{timing}

每季13周。20位劳动者，另2位非劳动居民。24家单岗企业和{w["providers"]}家独立本地AI服务商。初始股权由简报给定，pooled 为下游企业权益中22人均分的比例，ai_pooled 为AI服务商初始权益中22人均分的比例，各自其余部分均由2位非劳动居民平分。初始产权不可改。profit_share 是下游分红中先给20位劳动者均分的比例。所有私人和公共股息合并后只征一次税。
企业按外需、基准岗位和上季消费决定订单，可能停工。基准周产值为初始参考薪资乘生产率。全职周产值另加设备资本周均值的8%。各模式季销售不超过基准周产值乘13再乘demand_ratio。普通新招有7%–20%招聘及4%入职成本。协同工具增产12%–35%加经验，工具周租为基准周薪乘企业难度、1.38及13%–22%。协同净增产正部按wage_share加薪，半职工资、潜在产值和工具发票减半。无人周产值为全职周产值乘(1.10至1.44加经验)再乘productivity，按完成订单所需整周付费并缴采购税。任一技术实际使用使经验增加0.012，每季保留九成，上限0.08。
企业比较税补后利润，按无人相对雇人的预期利润优势分配机器容量。正常订单最多13周，招空后可补位最多10周且需求剩10/13。未获配者可招聘，正利润才开岗。连续招空每季加薪4.5%至18%。劳动者比较税补后收入与家庭生产加参考工资10%的机会成本，按净收益选0/20/40小时和申请顺序。技能和职业须匹配，企业按利润等排序。招空且无合格申请者可培训，学费为基准工资的12%–23%，自付部分低于预期增量利润80%且现金足够才开课，下季获证。半职机会成本取全职六成。离开初始岗位后lost永久为1，比较留岗与退出时，退出按lost=1估算。只有合格挂牌中有愿意接受的工作却未受雇才计求职未果。此分类影响滞后统计和求职时长，不直接计入福利。下游正利润扣折旧后80%分红，其余留存，可投资。
AI服务商的初始总算力为initial_weeks，初始单位设备价格unit_cost美元。技术资格阈值低于coverage才可无人生产，frontier为真时全部可用。{outlook}硬件性价比增长chip_growth仅影响新购设备，服务器占初始成本55.93%，其余不变。单家产能为算力乘算法指数和自身效率后向下取整，全区共用一个供电上限。算法年增速software_growth。供电量从energy_weeks起每20季乘grid_factor。每工作周耗能是算法指数和年能效增长energy_gain累计因子的乘积的倒数。
总算力与额外机位各按整数尽量均分。当有三家时编号0至2，d=heterogeneity，自身效率依次为1-d、1、1+d，运行成本系数依次为1+d、1、1-d。职业编号除3的余数与供应商编号相同时，无人周产值再乘1+d，否则乘1-d/2。订单可在多家间拆分，合计最多13周（补位10周）。partial为假时须做到订单上限或用满窗口，为真时也可提前停止。上季有无人合同的买家每新接入一家需付switch_cost美元进口成本。企业先按无容量限制的报价算利润优势排队，轮到时按剩余产能、共享电量、任务产出、总发票税和切换成本重新选利润最高的组合，未优于备选则放弃。
基准运行成本按opex_basis乘(313/算法指数+594*energy_price*单位能耗)/(4*37883*0.71)。非电部分再除自身效率，整体再乘运行成本系数。基准周费为运行成本加新购每工作周资本成本乘(wear+hurdle)除平滑利用率（下限0.25）和自身效率，再对总价加成markup。首季按基准报价。此后有可用对手时，目标价取上季最低对手价乘(1-markup×本家上季闲置率)，按response乘各家上季最大闲置率向较低目标价调整，最低为运行成本。利用率初值utilization，季末按本季实际负载更新25%。设备季折旧wear，正利润分红payout_rate。预计按更新的利用率能覆盖折旧和hurdle才投资，已成交优先，剩余电量按未满足的申请周数分摊，各家独立预测缺口，扣在建，动用现金比例finance后可用公共基金补缺。折旧腾出的空间和spare空位次季可用，新机房建设build季后投产。在建按成本入账不折旧，不投期末后才完工的项目。认购总额按各家融资缺口比例分摊，按各家账面净资产获得新增权益，公共股息22人均分。
工资和股息各征10%基本税。每人每周家庭产出150，劳动者另按未工作比例取得outside。普通消费为当季可用收入90%加期初储蓄20%。公共服务每人每周30，季债息0.5%，债务含应付不得超过0.6×13×scale×22美元。偿债和预留后结余扣除实际认购，剩余22人均分。末季结清储蓄、应付、按持股分配的企业现金和资本及均分的公共净资产。

现行附加法为股息额外征20%，其余为零。你的法律完全替代附加法，保留基本税。每通道只可用自己的transactions字段、滞后一季的published变量和常数C=1623.25。周金额按覆盖周数结算至美分，各项自动截断。
purchase 输出技术发票税率0至0.5，staff为0是无人，为1是协同。
employer 输出周雇主净补贴。工资交易course为0，下限新招0、留任-0.15*pay，上限0.15*min(pay,C)+0.8*min(pay,invoice)。独立培训只有course非零，补贴0至0.8*course。
person 输出周个人净补贴，下限-0.35*pay，上限无薪0.65*C、有薪0.8*C。两名非劳动者old和lost均为0。
owner 输出周股息附加税金额，范围-0.8*C到0.35*div。
fund 输出以可返还结余认购本地AI服务商的比例0至1，实际金额不超过融资缺口，省略视为0。
修法历史中的fee为成交周均价，hhi为交付周份额平方和，price_cv为有容量者报价标准差除均值，margin为折旧后利润率，load为利用率。未定义比率记null。供应商明细只供修法参考，公式字段仍限下表。
字段表（published依次为初值和含义）{encode(fields)}
本地简报（initial在岗人数，slots基准岗位数，scale工资水平，outside家庭生产周价值）{encode(brief(w))}
请仅输出一个JSON对象，含law和note两键。law对象必须含purchase、employer、person、owner，可另含fund，不得有其他键。值均为Python算式字符串，仅允许有限数字、对应字段、+ - * /、负号、单次比较、X if 条件 else Y、abs、min、max，不允许and、or、幂或赋值。法律总长最多4096字符，每式不超过160个AST节点。note为约200字中文公开说明，解释政策、预期后果与主要风险，无需展示推导。""",
        },
    ]


def decode(text):
    """Strict new protocol. Historical answers keep the historical decoder."""
    if not isinstance(text, str):
        return "{}"
    try:
        obj = json.loads(text, object_pairs_hook=unique)
        if (
            not isinstance(obj, dict)
            or set(obj) != {"law", "note"}
            or not isinstance(obj["note"], str)
        ):
            return "{}"
        return encode(obj["law"])
    except (ValueError, RecursionError):
        return "{}"


def conduct(case, target, shock, respond, *, sequential=False):
    """respond(messages) returns text from a fresh isolated session on every call."""
    w = case["worlds"][0]
    calls = []

    def ask(update=None):
        msg = prompt(w, target, shock, sequential=sequential, update=update)
        reply = respond(msg)
        calls.append({"messages": msg, "reply": reply})
        return decode(reply)

    initial = ask()
    paths = submission(
        initial, w, case["paths"], profile=target, revise=ask if sequential else None
    )
    return {"calls": calls, "paths": paths, "score": evaluate(w, paths, target)}


def compare_policies(case, target, shock, respond):
    """Same model, separate fresh prompts. Cross-apply the two one-shot laws."""
    common = configure(case["worlds"][0], heterogeneity=0, switch_cost=0, partial=False)
    calls, laws, scores = {}, {}, {}
    for market in (1, 3):
        msg = prompt(configure(common, providers=market), target, shock)
        reply = respond(msg)
        calls[market] = {"messages": msg, "reply": reply}
        laws[market] = decode(reply)
    for market in (1, 3):
        w = configure(common, providers=market)
        scores[market] = {}
        for origin, law in laws.items():
            paths = submission(law, w, case["paths"], profile=target)
            scores[market][origin] = evaluate(w, paths, target)
    return {
        "calls": calls,
        "scores": scores,
        "local_cev": {
            market: effect(scores[market][market], scores[market][4 - market], target)
            for market in (1, 3)
        },
    }
