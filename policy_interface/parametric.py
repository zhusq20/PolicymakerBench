"""Public interface for parameterized calls. No model-generated code is evaluated."""

from inspect import Parameter

from env_v3.law import CHANNELS, DEFAULTS, InvalidLaw
from env_v3_1.score import evaluate
from env_v5_1.oligopoly import protocol as base
from .instruments import CATALOG
from .parameters import MAX_CHARS, MAX_RULES, ParameterLaw, parse_calls
from .parametric_market import ELASTICITY, FIRM_PAYOUT, REFERENCE, submission


def catalog():
    lines = []
    for name, spec in CATALOG.items():
        params = []
        for key, p in spec.params.items():
            suffix = ""
            if p.default is not Parameter.empty:
                suffix = "=不限" if p.default is None else f"={p.default}"
            params.append(key + suffix)
        lines.append(f"{spec.channel} {name}({','.join(params)}) {spec.label}{spec.note}")
    return "\n".join(lines)


def prompt(world, profile, shock, *, sequential=False, update=None, strict=False,
           payout_elasticity=ELASTICITY):
    msgs = base.prompt(world, profile, shock, sequential=sequential, update=update)
    msgs[0]["content"] = (
        "你是这个合成经济体的立法者。仅依据所给规则和简报独立决策。"
        "仅输出政策调用文本，由模拟器执行。无需说明，不调用外部工具。"
    )
    body, marker, _ = msgs[1]["content"].rpartition("请仅输出一个JSON对象")
    old = "owner 输出周股息附加税金额，范围-0.8*C到0.35*div。"
    if not marker or body.count(old) != 1:
        raise ValueError("unexpected v5.1 instructions")
    body = body.replace(old, (
        "owner 未指定税率时沿用10%基本税和20%附加税。dividend_tax 指定税前股息总税率，"
        "替换两税；dividend_surtax 保留10%基本税，替换附加税，对余下90%计税。"
        "两种函数不可混用。分段外或条件不满足时，总税模式该段税率为零，附加模式只收基本税。"
        "抵免在两税合计后扣除。最终税额限定在零和股息全额之间。"
    ) + (
        "企业分红随股息税负调整。每季先按基准分红比例（下游企业"
        f"{FIRM_PAYOUT:.0%}，AI服务商payout_rate）试算各人股息，"
        "按本法算出的应纳股息税合计除以股息合计为税负占比t，取六位小数。"
        f"两类企业的实际分红比例均为基准乘((1-t)/{1 - REFERENCE:g})的{payout_elasticity:g}次方，"
        f"上限100%。现行法t为{REFERENCE:g}，比例不变。"
        "未分红利润留在企业，可用于投资，末季随企业现金和资本按持股清算，清算不征股息税。"
        if payout_elasticity else ""
    ))
    body = body.replace("你的法律完全替代附加法，保留基本税。", "保留工资基本税。")
    if sequential and not strict:
        # State the settlement rule that conduct() applies to a rejected bill.
        old = "任一路违法、消费非正、清算后消费非正或超债限，整题失败。"
        if body.count(old) != 1:
            raise ValueError("unexpected v5.1 instructions")
        body = body.replace(old, (
            "初始法无效，或任一路消费非正、清算后消费非正或超债限，整题失败。"
            "修法无效则不生效，该路沿用当前法。"
        ))
    keep = "修法时可单独交 keep() 原样沿用本路当前法。" if update else ""
    msgs[1]["content"] = body + f"""
从以下函数自由组合政策。每行一项，实参必须写成 参数名=数值，如 dividend_tax(rate=0.413)。
可重复调用，逐笔相加后按上文通道限额截断。每次交整套规则，未写通道按现行法。单独交 current() 恢复现行法。{keep}
仅交调用行，不写标题、引号、代码框或说明。最多{MAX_RULES}行、{MAX_CHARS}字符。
参数均非负，金额为每周美元。rate、target 取0到1之间任意小数（含两端，采购税率上限0.5）。taper 和 response 是非负系数。
函数说明中写明不得超过某值的，超过即整份拒收，不作截断。
带等号的是默认值，不限表示可省略上界。lower、upper 只对该区间内的部分计征。cap 为金额上限。
任意函数可另加 when=字段>=数值&字段<数值 等条件（< <= > >= == !=），以及 scale=字段:下界:上界:起始倍数:终止倍数。
scale 在两端之间线性插值，区间外用相应端点倍数，作用于本行结果。字段限本行通道和published。
例如 worker_grant(amount=80,when=pay==0,scale=ai_share:0:1:0.5:1.5)。
{catalog()}"""
    return msgs


def exact(reply):
    """Whether the reply already met the grammar before any tidying."""
    try:
        if list(parse_calls(reply, strict=True)) != [("keep", {})]:
            ParameterLaw(reply, strict=True)
        return True
    except InvalidLaw:
        return False


def conduct(case, profile, shock, respond, *, sequential=False, strict=False,
            payout_elasticity=ELASTICITY):
    """strict=True applies the grammar verbatim and ends a path on a bad revision.

    payout_elasticity=0 keeps the fixed payout ratios of sealed v5.1.
    """
    world = case["worlds"][0]
    calls = []

    def ask(update=None):
        messages = prompt(world, profile, shock, sequential=sequential, update=update,
                          strict=strict, payout_elasticity=payout_elasticity)
        reply = respond(messages)
        entry = dict(messages=messages, reply=reply)
        calls.append(entry)
        try:
            parsed = list(parse_calls(reply, strict=strict))
            keep = parsed == [("keep", {})]
            if keep and update is None:
                raise InvalidLaw("keep() requires a previous policy")
            law = ParameterLaw(update["law"] if keep else reply, strict=strict)
        except InvalidLaw as exc:
            entry.update(status="invalid", reason=str(exc), source=None, normalized=False)
            if update is None:
                return ""
            if strict:
                raise
            # A bill that fails leaves the law in force. Counted, never repaired.
            entry.update(status="rejected", source=update["law"])
            return update["law"]
        entry.update(status="kept" if keep else "configured", source=law.source,
                     normalized=not strict and not exact(reply))
        return law.source

    source = ask()
    paths = submission(source, world, case["paths"], profile=profile,
                       revise=ask if sequential else None,
                       payout_elasticity=payout_elasticity)
    if not source:
        for path in paths:
            path["reason"] = calls[0]["reason"]
    return dict(paths=paths, calls=calls, score=evaluate(world, paths, profile))


def tool_definitions(*, revision=False):
    """Vendor-independent function names and JSON Schema parameters for adapters."""
    from .parameters import maximum

    tools = []
    for name, spec in CATALOG.items():
        props = {}
        required = []
        for key, param in spec.params.items():
            props[key] = dict(type="number", minimum=0, maximum=maximum(spec.channel, key))
            if param.default is Parameter.empty:
                required.append(key)
            elif param.default is not None:
                props[key]["default"] = param.default
        fields = "、".join([*CHANNELS[spec.channel], *sorted(DEFAULTS)])
        props["when"] = dict(type="string", description=(
            "触发条件，仅用 < <= > >= == != 比较字段与数值，用 & 连接，"
            f"例如 ai_share>=0.3&u<0.25。可用字段 {fields}"))
        props["scale"] = dict(type="string", description=(
            f"字段:下界:上界:起始倍数:终止倍数，区间内线性插值。可用字段 {fields}"))
        schema = dict(type="object", properties=props, required=required, additionalProperties=False)
        tools.append(dict(name=name, description=spec.label + spec.note, parameters=schema))
    controls = {"current": "恢复现行法，单独调用"}
    if revision:
        controls["keep"] = "沿用本路当前法，单独调用"
    for name, description in controls.items():
        tools.append(dict(name=name, description=description,
                          parameters=dict(type="object", properties={}, additionalProperties=False)))
    return tools
