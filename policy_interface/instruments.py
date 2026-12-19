"""Parametric policies. Each instrument returns a weekly amount or a fraction."""

from dataclasses import dataclass
from inspect import signature


@dataclass(frozen=True)
class Instrument:
    channel: str
    label: str
    compute: object
    params: dict
    # A ceiling no other call in the channel can offset. A larger value would
    # execute exactly like the ceiling itself, so it is refused.
    limits: dict

    @property
    def note(self):
        scope = "未分段且未用scale时" if "lower" in self.params else "未用scale时"
        return "".join(f"，{scope}{k}不得超过{v:g}" for k, v in self.limits.items())


CATALOG = {}


def instrument(channel, label, **limits):
    def register(fn):
        params = dict(signature(fn).parameters)
        del params["x"]
        if limits.keys() - params.keys():
            raise ValueError(fn.__name__)
        CATALOG[fn.__name__] = Instrument(channel, label, fn, params, limits)
        return fn

    return register


def band(value, lower, upper):
    return max(0, min(value, upper) - lower)


@instrument("owner", "股息总税，税前股息分段计税，取代基本税")
def dividend_tax(x, rate, lower=0, upper=None):
    return rate * band(x["div"], lower, upper)


@instrument("owner", "股息附加税，税前分段后对扣除10%基本税的余额计税")
def dividend_surtax(x, rate, lower=0, upper=None):
    return rate * (0.9 * band(x["div"], lower, upper))


@instrument("owner", "股息税抵免，限于实际税款")
def dividend_credit(x, amount):
    return -amount


@instrument("purchase", "无人生产采购税")
def automation_tax(x, rate):
    return rate * (1 - x["staff"])


@instrument("purchase", "有人工协同的工具采购税")
def assisted_tax(x, rate):
    return rate * x["staff"]


@instrument("employer", "工资补贴，按实付工资分段")
def payroll_subsidy(x, rate, lower=0, upper=None):
    return rate * band(x["pay"], lower, upper)


@instrument("employer", "新聘工资补贴加定额补助")
def hiring(x, rate, amount=0):
    return x["hire"] * (rate * x["pay"] + amount)


@instrument("employer", "留任工资补贴")
def retention(x, rate):
    return (1 - x["hire"]) * rate * x["pay"]


@instrument("employer", "雇主工资附加费，新聘不收，留任岗位的雇主净扣款以工资15%为限")
def payroll_levy(x, rate, lower=0, upper=None):
    return -(1 - x["hire"]) * rate * band(x["pay"], lower, upper)


@instrument("employer", "培训学费报销", rate=0.8)
def training(x, rate):
    return rate * x["course"]


@instrument("employer", "协同工具发票补贴")
def tool_grant(x, rate):
    return rate * x["invoice"]


@instrument("employer", "首次协同工具补贴，按发票比例加定额")
def adoption_grant(x, rate, amount=0):
    return x["first"] * (rate * x["invoice"] + amount)


@instrument("person", "全民定额转移")
def ubi(x, amount):
    return amount


@instrument("person", "劳动者定额转移，含未受雇者")
def worker_grant(x, amount):
    return amount if x["old"] > 0 or x["lost"] else 0


@instrument("person", "无薪劳动者定额补贴")
def nonemployment(x, amount):
    return worker_grant(x, amount) if not x["pay"] else 0


@instrument("person", "离岗且无薪时按原周薪补偿")
def replacement(x, rate):
    return x["lost"] * rate * x["old"] if not x["pay"] else 0


@instrument("person", "离岗后重新就业的工资损失保险")
def wage_insurance(x, rate):
    return rate * x["lost"] * max(0, x["old"] - x["pay"]) if x["pay"] else 0


@instrument("person", "劳动者保底，扣除超出免计额的工资乘退坡率，最低零")
def income_floor(x, amount, taper, disregard=0):
    return worker_grant(x, max(0, amount - taper * max(0, x["pay"] - disregard)))


@instrument("person", "在岗定额补贴")
def employment_bonus(x, amount):
    return amount if x["pay"] > 0 else 0


@instrument("person", "劳动所得抵免，按工资增长至上限，超过起退点后线性退坡")
def earned_credit(x, rate, cap, threshold, taper):
    credit = min(cap, rate * x["pay"])
    return max(0, credit - taper * max(0, x["pay"] - threshold))


@instrument("person", "分段工资附加税，通过负转移征收，个人净扣款以工资35%为限")
def wage_tax(x, rate, lower=0, upper=None):
    return -rate * band(x["pay"], lower, upper)


@instrument("person", "分段工资补贴")
def wage_credit(x, rate, lower=0, upper=None):
    return rate * band(x["pay"], lower, upper)


@instrument("fund", "先留人均周结余reserve，其余按比例认购")
def public_investment(x, rate, reserve=0):
    s = x["surplus"]
    return rate * max(0, s - reserve) / s if s else 0


@instrument("fund", "认购固定人均周金额，受可用结余限制")
def public_budget(x, amount):
    return amount / x["surplus"] if x["surplus"] else 0


@instrument("fund", "公共持股低于目标时按缺口乘响应系数认购")
def ownership_target(x, target, response=1):
    return min(1, response * max(0, target - x["public_share"]))
