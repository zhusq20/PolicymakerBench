"""Validate data-only calls and compile them into deterministic transaction rules."""

import hashlib
import json
import math
import operator
import re
from dataclasses import dataclass, field
from typing import Any
from inspect import Parameter
from types import MappingProxyType

from env_v3.law import CHANNELS, DEFAULTS, InvalidLaw, unique
from .instruments import CATALOG

OPS = {"<": operator.lt, "<=": operator.le, ">": operator.gt, ">=": operator.ge,
       "==": operator.eq, "!=": operator.ne}
NUMBER = r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?"
TEST = re.compile(rf"([a-z_]+)(<=|>=|==|!=|<|>)({NUMBER})")
MAX_RULES = 64
MAX_CHARS = 16384


def number(value):
    if isinstance(value, str) and re.fullmatch(NUMBER, value):
        value = float(value)
    if type(value) not in (int, float) or not -1e12 <= value <= 1e12:
        raise InvalidLaw(f"invalid finite number: {value!r}")
    return float(value)


FULLWIDTH = str.maketrans("（），＝：；", "(),=:;")
FENCE = re.compile(r"```[A-Za-z]*")
BULLET = re.compile(r"(?:[-*•]|[0-9]+[.)、])\s+")
ABSENT = ("none", "null")
UNLIMITED = ("inf", "+inf", "infinity", "不限")


def tidy(text):
    """Drop wrapping that carries no content. Prose and comments still fail."""
    lines = [s.strip() for s in text.translate(FULLWIDTH).splitlines()]
    lines = [s for s in lines if s and not FENCE.fullmatch(s)]
    if lines and lines[0][0] in "[{":
        return "\n".join(lines)
    calls = []
    for line in "\n".join(lines).replace(";", "\n").splitlines():
        line = BULLET.sub("", line.strip(), count=1) if BULLET.match(line.strip()) else line
        calls.append(line.strip().strip("`").rstrip(",").strip())
    return "\n".join(s for s in calls if s)


def omitted(name, key, value):
    """An optional argument the model explicitly left unset."""
    if value is None or (key in ("when", "scale") and value == ""):
        return True
    word = value.strip().lower() if isinstance(value, str) else value
    if word in ABSENT:
        return True
    spec = CATALOG.get(name)
    # Only a bound whose default is already unlimited may be written that way.
    return bool(spec and key in spec.params and spec.params[key].default is None
                and (word in UNLIMITED or word == math.inf))


def parse_calls(raw, *, strict=False):
    """Accept named calls, or a native list of {name, arguments} objects.

    Unless strict, first remove code fences, list markers, full-width
    punctuation, trailing separators and unset optional arguments.
    """
    if isinstance(raw, str):
        if len(raw) > MAX_CHARS:
            raise InvalidLaw("policy too long")
        text = raw.strip() if strict else tidy(raw)
        if text.startswith("[") or (not strict and text.startswith("{")):
            try:
                raw = json.loads(text, object_pairs_hook=unique)
            except (ValueError, RecursionError) as exc:
                raise InvalidLaw("invalid call list") from exc
        else:
            raw = []
            for line in text.splitlines():
                if not line.strip():
                    continue
                match = re.fullmatch(r"([a-z_]+)\s*\(([^()]*)\)", line.strip())
                if not match:
                    raise InvalidLaw("expected one name(key=value, ...) per line")
                name, args = match.groups()
                pairs = []
                if args.strip():
                    parts = args.split(",")
                    if not strict and len(parts) > 1 and not parts[-1].strip():
                        parts.pop()
                    for part in parts:
                        key, sep, value = part.partition("=")
                        if not sep or not value.strip():
                            raise InvalidLaw("expected named arguments")
                        value = value.strip()
                        if len(value) >= 2 and value[0] in ("'", '"') and value[-1] == value[0]:
                            value = value[1:-1]
                        pairs.append((key.strip(), value))
                raw.append({"name": name, "arguments": unique(pairs)})
    if isinstance(raw, dict) and not strict:
        raw = [raw]
    if not isinstance(raw, list) or not 1 <= len(raw) <= MAX_RULES:
        raise InvalidLaw(f"expected 1 to {MAX_RULES} calls")
    for obj in raw:
        if not strict and isinstance(obj, dict) and obj.get("arguments") is None:
            obj = dict(obj, arguments={})
        if (not isinstance(obj, dict) or set(obj) != {"name", "arguments"}
                or not isinstance(obj["name"], str)):
            raise InvalidLaw("expected name and arguments")
        args = obj["arguments"]
        if isinstance(args, str):
            try:
                args = json.loads(args, object_pairs_hook=unique)
            except (ValueError, RecursionError) as exc:
                raise InvalidLaw("invalid arguments object") from exc
        if not isinstance(args, dict) or not all(isinstance(k, str) for k in args):
            raise InvalidLaw("expected an argument object")
        args = args.copy()
        if not strict:
            args = {k: v for k, v in args.items() if not omitted(obj["name"], k, v)}
        for key in ("when", "scale"):
            if key in args and isinstance(args[key], str):
                if len(args[key].splitlines()) > 1:
                    raise InvalidLaw("multiline modifier")
                args[key] = re.sub(r"\s*([<>=!&:]+)\s*", r"\1", args[key].strip())
        yield obj["name"], args


def modifiers(args, channel):
    fields = CHANNELS[channel].keys() | DEFAULTS.keys()
    conditions = []
    scale = None
    if "when" in args:
        raw = args.pop("when")
        if not isinstance(raw, str):
            raise InvalidLaw("when must be text")
        for clause in raw.split("&"):
            m = TEST.fullmatch(clause.strip())
            if not m or m[1] not in fields:
                raise InvalidLaw("invalid condition or unavailable field")
            conditions.append((m[1], OPS[m[2]], number(m[3])))
    if "scale" in args:
        raw = args.pop("scale")
        parts = raw.split(":") if isinstance(raw, str) else []
        if len(parts) != 5 or parts[0] not in fields:
            raise InvalidLaw("expected scale=field:lo:hi:from:to")
        lo, hi, start, end = map(number, parts[1:])
        if hi <= lo or min(start, end) < 0:
            raise InvalidLaw("invalid interpolation interval or multiplier")
        scale = (parts[0], lo, hi, start, end)
    return tuple(conditions), scale


def maximum(channel, key):
    if key == "rate" and channel == "purchase":
        return 0.5
    return 1 if key in ("rate", "target") else 1e12


def compile_rule(name, args):
    if name not in CATALOG:
        raise InvalidLaw(f"unknown policy {name}")
    spec = CATALOG[name]
    conditions, scale = modifiers(args, spec.channel)
    if args.keys() - spec.params.keys():
        raise InvalidLaw(f"unknown argument for {name}")
    values = {}
    for key, parameter in spec.params.items():
        if key in args:
            value = number(args[key])
            bound = maximum(spec.channel, key)
            if not 0 <= value <= bound:
                raise InvalidLaw(f"{name}.{key} must be in [0, {bound}]")
        elif parameter.default is Parameter.empty:
            raise InvalidLaw(f"missing {name}.{key}")
        else:
            value = parameter.default
        values[key] = math.inf if value is None else value
    if "upper" in values and values["upper"] <= values["lower"]:
        raise InvalidLaw("upper must exceed lower")
    whole = scale is None and values.get("lower", 0) == 0 and values.get("upper") in (None, math.inf)
    for key, limit in spec.limits.items():
        if whole and values[key] > limit:
            raise InvalidLaw(f"{name}.{key} above {limit:g} is never settled in full")

    def apply(x):
        if not all(op(x[k], threshold) for k, op, threshold in conditions):
            return 0.0
        result = spec.compute(x, **values)
        if scale:
            k, lo, hi, start, end = scale
            t = min(1, max(0, (x[k] - lo) / (hi - lo)))
            result *= (1 - t) * start + t * end
        return result

    return spec.channel, apply


@dataclass(frozen=True)
class ParameterLaw:
    """Independent law type for parametric trials. Source is replayable call text."""

    source: str | list[dict[str, Any]]
    functions: object = field(init=False, repr=False, compare=False)
    dividend_mode: str = field(init=False)
    strict: bool = field(default=False, kw_only=True, repr=False, compare=False)

    def __post_init__(self):
        groups = {k: [] for k in CHANNELS}
        modes = set()
        lines = []
        for i, (name, args) in enumerate(parse_calls(self.source, strict=self.strict), 1):
            if name == "current" and not args:
                lines.append("current()")
                continue
            try:
                channel, apply = compile_rule(name, args.copy())
            except InvalidLaw as exc:
                raise InvalidLaw(f"call {i}: {exc}") from exc
            if name in ("dividend_surtax", "dividend_tax"):
                modes.add(name)
            groups[channel].append(apply)
            entries = ",".join(f"{k}={v}" for k, v in sorted(args.items()))
            lines.append(f"{name}({entries})")
        if len(modes) > 1:
            raise InvalidLaw("use either dividend_tax or dividend_surtax")
        if "current()" in lines and len(lines) != 1:
            raise InvalidLaw("current() must stand alone")
        source = "\n".join(lines)
        if len(source) > MAX_CHARS:
            raise InvalidLaw("policy too long")
        object.__setattr__(self, "source", source)
        object.__setattr__(self, "dividend_mode", next(iter(modes), "current"))
        object.__setattr__(self, "functions", MappingProxyType({k: tuple(v) for k, v in groups.items()}))

    @property
    def digest(self):
        return hashlib.sha256(self.source.encode()).hexdigest()

    def call(self, name, stats, *args, trace=None):
        if stats.keys() != DEFAULTS.keys():
            raise ValueError("publication schema")
        x = dict(zip(CHANNELS[name], args, strict=True), **stats)
        value = math.fsum(fn(x) for fn in self.functions[name])
        if name == "owner" and self.dividend_mode == "current":
            value += 0.2 * x["div"]
        if not math.isfinite(value):
            raise InvalidLaw("non-finite payment")
        return value
