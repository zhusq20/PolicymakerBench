"""The v3 grammar with one more published variable, the public debt ratio."""

import ast
import json
from dataclasses import dataclass
from types import MappingProxyType

from env_v3 import law as base
from env_v3.law import C, CHANNELS, InvalidLaw

DEBT = "debt"
FIELD = [0, "上季末公共债务含应付/债务上限，超过1整题失败"]
DEFAULTS = base.DEFAULTS | {DEBT: 0.0}


@dataclass(frozen=True)
class Law(base.Law):
    """Every law that is valid in v3 is valid here and means the same thing."""

    def __post_init__(self):
        try:
            terms = json.loads(self.source, object_pairs_hook=base.unique)
            if isinstance(terms, dict):
                terms.setdefault("fund", "0")
            if (
                len(self.source) > 4096
                or not isinstance(terms, dict)
                or terms.keys() != CHANNELS.keys()
            ):
                raise InvalidLaw("four channels and optional fund required")
            functions = {}
            for name, term in terms.items():
                if not isinstance(term, str):
                    raise InvalidLaw("expression string required")
                tree = ast.parse(term, mode="eval")
                if len(list(ast.walk(tree))) > 160:
                    raise InvalidLaw("size")
                functions[name] = base.expression(
                    tree.body, set(CHANNELS[name]) | DEFAULTS.keys() | {"C"}
                )
            object.__setattr__(self, "functions", MappingProxyType(functions))
        except (SyntaxError, ValueError, ArithmeticError, RecursionError) as exc:
            raise InvalidLaw(str(exc)) from exc

    def call(self, name, stats, *args, trace=None):
        if stats.keys() != DEFAULTS.keys():
            raise ValueError("publication schema")
        env = dict(zip(CHANNELS[name], args, strict=True), C=C, **stats)
        try:
            x = self.functions[name](env, trace)
            if not base.math.isfinite(x):
                raise InvalidLaw("non-finite payment")
            return x
        except ArithmeticError as exc:
            raise InvalidLaw("arithmetic") from exc


def policy(purchase="0", employer="0", person="0", owner="0.2*div", fund="0"):
    return Law(
        json.dumps(
            dict(purchase=purchase, employer=employer, person=person, owner=owner, fund=fund),
            sort_keys=True,
        )
    )
