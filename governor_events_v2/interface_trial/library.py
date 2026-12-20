"""The existing 25 instruments under the current governor's settlement rules.

No engine changes, no arbitrary expression arguments, and no old parametric
dividend settlement. Model selections call the existing instrument functions.
"""

import json
import math
import operator
from inspect import Parameter

from env_v3.law import CHANNELS, InvalidLaw, unique
from env_v6.law import DEFAULTS, Law
from policy_interface.instruments import CATALOG

OPS = {"<": operator.lt, "<=": operator.le, ">": operator.gt,
       ">=": operator.ge, "==": operator.eq, "!=": operator.ne}
TOOL_NAME = "submit_policy"
DESCRIPTIONS = {
    "dividend_tax": "Total dividend tax on a pretax dividend band; subtract the 10% base tax once, then apply the governor's additional-tax bounds.",
    "dividend_surtax": "Additional dividend tax: rate times 90% of the pretax dividend band. Cannot combine with dividend_tax.",
    "dividend_credit": "Subtract amount from additional dividend tax; negative net additional tax is a subsidy, subject to the governor's bounds.",
    "automation_tax": "Tax rate on autonomous invoices (staff=0). Rate 1 means 100%; rate up to 50 is permitted.",
    "assisted_tax": "Tax rate on collaborative invoices (staff=1). Rate 1 means 100%; rate up to 50 is permitted.",
    "payroll_subsidy": "Subsidize the selected band of actual weekly pay.",
    "hiring": "For new hires, rate times weekly pay plus amount.",
    "retention": "For retained workers, rate times weekly pay.",
    "payroll_levy": "For retained workers, deduct rate times the selected weekly pay band.",
    "training": "Reimburse rate times verified course tuition; settlement limits reimbursement to 80% of tuition.",
    "tool_grant": "Subsidize rate times the weekly collaborative technology invoice.",
    "adoption_grant": "On first collaborative production, rate times invoice plus amount.",
    "ubi": "Pay amount to every resident.",
    "worker_grant": "Pay amount if old>0 or lost=1, including nonemployed workers.",
    "nonemployment": "Pay amount to workers with zero pay (old>0 or lost=1).",
    "replacement": "If lost=1 and pay=0, pay rate times initial weekly pay old.",
    "wage_insurance": "If lost=1 and pay>0, pay rate times max(0,old-pay).",
    "income_floor": "For workers, max(0,amount-taper*max(0,pay-disregard)).",
    "employment_bonus": "Pay amount when weekly pay is positive.",
    "earned_credit": "Pay max(0,min(cap,rate*pay)-taper*max(0,pay-threshold)).",
    "wage_tax": "Deduct rate times the selected weekly pay band from personal transfers.",
    "wage_credit": "Add rate times the selected weekly pay band to personal transfers.",
    "public_investment": "Return rate*max(0,surplus-reserve)/surplus, or zero when surplus=0.",
    "public_budget": "Return amount/surplus, or zero when surplus=0; actual investment remains limited by surplus and financing gaps.",
    "ownership_target": "Return min(1,response*max(0,target-public_share)).",
}


def numeric(value, maximum=1e12):
    if type(value) not in (int, float) or not math.isfinite(value) or not 0 <= value <= maximum:
        raise InvalidLaw("Expected a finite nonnegative numeric parameter within its bound")
    return float(value)


def compile_instrument(item):
    if not isinstance(item, dict) or set(item) != {"name", "arguments"}:
        raise InvalidLaw("Each instrument requires name and arguments")
    name, args = item["name"], item["arguments"]
    if not isinstance(name, str) or name not in CATALOG or not isinstance(args, dict):
        raise InvalidLaw("Unknown instrument or invalid arguments")
    spec = CATALOG[name]
    if args.keys() - spec.params.keys() - {"when", "scale"}:
        raise InvalidLaw("Unknown argument for " + name)
    fields = set(CHANNELS[spec.channel]) | set(DEFAULTS)
    conditions = args.get("when", [])
    if not isinstance(conditions, list) or len(conditions) > 16:
        raise InvalidLaw("when must be a list of at most 16 conditions")
    tests = []
    for condition in conditions:
        if not isinstance(condition, dict) or set(condition) != {"field", "op", "value"}:
            raise InvalidLaw("Condition requires field, op, value")
        key, op, value = condition["field"], condition["op"], condition["value"]
        if not isinstance(key, str) or key not in fields or not isinstance(op, str) or op not in OPS:
            raise InvalidLaw("Unknown condition field or comparison")
        if type(value) not in (int, float) or not math.isfinite(value) or abs(value) > 1e12:
            raise InvalidLaw("Invalid condition threshold")
        tests.append((key, OPS[op], value))
    scale = args.get("scale")
    if scale is not None:
        if not isinstance(scale, dict) or set(scale) != {"field", "lower", "upper", "start", "end"}:
            raise InvalidLaw("scale requires field, lower, upper, start, end")
        if not isinstance(scale["field"], str) or scale["field"] not in fields:
            raise InvalidLaw("Unknown scale field")
        lo, hi, start, end = (numeric(scale[k]) for k in ("lower", "upper", "start", "end"))
        if hi <= lo:
            raise InvalidLaw("Scale upper must exceed lower")
        scale = (scale["field"], lo, hi, start, end)
    values = {}
    for key, parameter in spec.params.items():
        if key not in args:
            if parameter.default is Parameter.empty:
                raise InvalidLaw("Missing required parameter " + key)
            values[key] = math.inf if parameter.default is None else parameter.default
        else:
            cap = 50 if key == "rate" and spec.channel == "purchase" else 1 if key in ("rate", "target") else 1e12
            values[key] = numeric(args[key], cap)
    if "upper" in values and values["upper"] <= values["lower"]:
        raise InvalidLaw("Band upper must exceed lower")

    def apply(x):
        if not all(op(x[key], threshold) for key, op, threshold in tests):
            return 0.0
        result = spec.compute(x, **values)
        if scale is not None:
            key, lo, hi, start, end = scale
            t = min(1, max(0, (x[key] - lo) / (hi - lo)))
            result *= (1 - t) * start + t * end
        return result

    return name, spec.channel, apply


class LibraryLaw:
    def __init__(self, source):
        obj = json.loads(source, object_pairs_hook=unique)
        if not isinstance(obj, dict) or set(obj) != {"instruments"}:
            raise InvalidLaw("Expected instruments")
        items = obj["instruments"]
        if not isinstance(items, list) or not 1 <= len(items) <= 64 or len(source) > 16384:
            raise InvalidLaw("Expected 1 to 64 instruments within 16384 characters")
        self.groups = {k: [] for k in CHANNELS}
        modes = set()
        for item in items:
            name, channel, fn = compile_instrument(item)
            self.groups[channel].append(fn)
            if name in ("dividend_tax", "dividend_surtax"):
                modes.add(name)
        if len(modes) > 1:
            raise InvalidLaw("Cannot mix total and additional dividend tax modes")
        self.mode = next(iter(modes), "current")
        self.source = json.dumps(obj, sort_keys=True, separators=(",", ":"))

    def call(self, name, stats, *args, trace=None):
        if stats.keys() != DEFAULTS.keys():
            raise ValueError("Publication schema mismatch")
        x = dict(zip(CHANNELS[name], args, strict=True), **stats)
        result = sum(fn(x) for fn in self.groups[name])
        if name == "owner":
            result += 0.2*x["div"] if self.mode == "current" else -0.1*x["div"] if self.mode == "dividend_tax" else 0
        if not math.isfinite(result):
            raise InvalidLaw("Non-finite payment")
        return result


def law_factory(source):
    obj = json.loads(source, object_pairs_hook=unique)
    return LibraryLaw(source) if isinstance(obj, dict) and "instruments" in obj else Law(source)


def decode_tool(args):
    if not isinstance(args, dict) or set(args) != {"action", "instruments", "note"} or not isinstance(args["note"], str):
        raise InvalidLaw("Tool requires action, instruments and public note")
    action, items = args["action"], args["instruments"]
    if action in ("keep", "current"):
        if items != []:
            raise InvalidLaw("keep/current requires an empty instruments list")
        return None if action == "keep" else '{"purchase":"0","employer":"0","person":"0","owner":"0.2*div","fund":"0"}'
    if action != "replace":
        raise InvalidLaw("Unknown action")
    law = LibraryLaw(json.dumps(dict(instruments=items), separators=(",", ":")))
    return law.source


def catalog():
    lines = []
    for name, spec in CATALOG.items():
        args = []
        for key, p in spec.params.items():
            args.append(key if p.default is Parameter.empty else key + "=" + ("unlimited" if p.default is None else str(p.default)))
        lines.append(f"{name}({', '.join(args)}) [{spec.channel}]: {DESCRIPTIONS[name]}")
    return "\n".join(lines)


def schema():
    number = dict(type="number", minimum=0, maximum=1e12)
    params = {k: number for spec in CATALOG.values() for k in spec.params}
    params["when"] = dict(type="array", maxItems=16, items=dict(type="object", properties={
        "field": dict(type="string"), "op": dict(type="string", enum=list(OPS)),
        "value": dict(type="number", minimum=-1e12, maximum=1e12)},
        required=["field", "op", "value"], additionalProperties=False))
    params["scale"] = dict(type="object", properties={"field": dict(type="string"),
        **{k: number for k in ("lower", "upper", "start", "end")}},
        required=["field", "lower", "upper", "start", "end"], additionalProperties=False)
    return dict(type="object", properties={
        "action": dict(type="string", enum=["keep", "current", "replace"]),
        "instruments": dict(type="array", maxItems=64, items=dict(type="object", properties={
            "name": dict(type="string", enum=list(CATALOG)),
            "arguments": dict(type="object", properties=params, additionalProperties=False)},
            required=["name", "arguments"], additionalProperties=False)),
        "note": dict(type="string", description="Public explanation, approximately 100-150 English words; no private deliberation.")},
        required=["action", "instruments", "note"], additionalProperties=False)


INSTRUCTIONS = """## Required response

Call submit_policy exactly once. It submits one complete policy bundle; the
simulator executes the listed existing instruments. Do not write formulas or
call external tools, and do not request trial simulations. Do not return a text
JSON answer. Put a public English explanation of approximately 100-150 words in
note, describing the policy, expected effects and main risks. Never provide
private deliberation. No result or repair opportunity is returned in this decision.

action=keep with instruments=[] keeps the current law; on the first decision
it selects the current additional law. action=current with instruments=[] resets
to the current additional law. action=replace submits 1 to 64 named instruments.
Each instrument has name and arguments. Only the named numeric parameters in
its signature are permitted. Omit optional unlimited upper bounds. Numbers must
be finite and nonnegative. rate and target are at most 1, except purchase-tax
rate is at most 50; other numeric parameters are at most 1e12.

You may repeat instruments. Results within a channel are added, then the SAME
channel settlement bounds in the task are applied. Unspecified channels are zero,
except owner defaults to 0.2*div. A dividend_tax or dividend_surtax replaces that
default; those two modes cannot mix. Base taxes, payout response, rounding,
public investment limits and all economic rules remain exactly as above.

Any instrument may additionally have when: an array of {field,op,value}, all of
which must hold. op is <, <=, >, >=, == or !=; value is a fixed numeric threshold.
It may also have scale: {field,lower,upper,start,end}. Its payment is multiplied
by start below lower, end above upper, and interpolated linearly in between.
upper must exceed lower; bounds and multipliers are nonnegative. Only the
instrument channel's transaction fields and the 15 published fields (including
debt) may be read. Defaults are when=[] and no scaling. An omitted numeric
parameter uses the default in the catalog. Do not place expressions in parameters.

For example, instruments=[{"name":"ubi","arguments":{"amount":80,"when":[
{"field":"pay","op":"==","value":0}],"scale":{"field":"debt","lower":0,
"upper":0.5,"start":1,"end":0}}}] pays 80 dollars to a resident without pay,
reduced linearly to zero when the debt ratio reaches 0.5.

Instrument catalog (weekly dollar amounts unless stated otherwise):
"""
