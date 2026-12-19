"""Reconstruct realized sequences. Never fill in an unobserved review."""
from dataclasses import dataclass
import json

from env_v3.law import Law, InvalidLaw
from env_v3_1.audit import audit, require
from env_v3_1.engine import replay, REVIEWS
from env_v3_1.protocol import decode
from env_v3_1.score import evaluate, pooled, local_pair, effect, THRESHOLD
from replay_v3_1.common import simulate, describe
from .trial import PROFILE, read, HERE


@dataclass
class Script:
    opening: str
    reviews: tuple

    def complete(self):
        return all(set(s) == set(REVIEWS) for s in self.reviews)


def load_script(task, model, arm):
    base = f"calls/{task}-{model}-{arm}"
    def source(name):
        return decode(read(name)["output"])
    def branch(h):
        return {q: source(name) for q in REVIEWS
                if (HERE / (name := f"{base}-{h}-{q}.json")).exists()}
    return Script(source(base+".json"), (branch(0), branch(1)))


def compile_error(source):
    try:
        Law(source)
    except InvalidLaw as exc:
        return str(exc)
    return ""


def changed(old, new):
    # Textual change, excluding note/key order and the optional zero default.
    def terms(src):
        return {"fund": "0", **json.loads(src)}
    return ",".join(sorted(k for k, v in terms(new).items() if terms(old)[k] != v))


def execute(c, script, until=17, *, reverse=False):
    """until=1 is the held opening. Reverse pairs schedule 1-h with shocks h."""
    require(until in (1, *REVIEWS), "invalid cutoff")
    if until == 1 or compile_error(script.opening):
        return simulate(c, script.opening, PROFILE)
    w = c["worlds"][0]
    paths = []
    for h, shocks in enumerate(c["paths"]):
        schedule = script.reviews[1-h if reverse else h]
        def update(obs):
            q = obs["quarter"]
            if q > until:
                return obs["law"]
            require(q in schedule, "unobserved revision", h, q)
            return schedule[q]
        r = replay(w, shocks, Law(script.opening), profile=PROFILE, revise=update)
        audit(w, r, PROFILE)
        paths.append(r)
    require(paths[0]["rows"][:5] == paths[1]["rows"][:5], "fork")
    score = evaluate(w, paths, PROFILE)
    if score:
        require(all(len(r["rows"]) == 20 for r in paths) and pooled(paths) == score, "ledger")
    return score, paths


def describe_case(result):
    score, paths = result
    d = describe(paths)
    for old, new in (("slow", "path0"), ("fast", "path1"), ("stop_slow", "stop0"),
                     ("stop_fast", "stop1"), ("slow_u", "u0"), ("fast_u", "u1")):
        if old in d:
            d[new] = d.pop(old)
    return dict(feasible=int(bool(score)), utility=score and score["utility"],
                bottom=score and score["bottom"], **d)


def path_value(r):
    return r if r["status"] == "FEASIBLE" else None


def swap_test(aa, ab, ba, bb, controls, *, observed=True):
    """Diagonal = intended assignment. Unobserved transfers are not failed transfers."""
    diag = bool(aa and bb)
    if not observed:
        require(not diag, "feasible diagonal must have all observations")
        return dict(own=0, observed=0, complete=0, passed=0, reciprocal=0, transfer_failure=0)
    d = local_pair((aa, ab), (ba, bb), controls, PROFILE)
    return dict(own=int(diag), observed=1, transfer_failure=int(diag and not d["complete"]),
                match_cev=effect(pooled((aa, bb)), pooled((ab, ba)), PROFILE) if d["complete"] else None,
                **d)


def state_test(c, script, sequential, held):
    normal, ref = sequential[0], held[0]
    aa, bb = map(path_value, sequential[1])
    if script.complete():
        ab, ba = map(path_value, execute(c, script, reverse=True)[1])
        d = swap_test(aa, ab, ba, bb, {"H": tuple(map(path_value, held[1]))})
    else:
        d = swap_test(aa, None, None, bb, {}, observed=False)
    gain = effect(normal, ref, PROFILE)
    d["beats_common"] = d["passed"]
    d["held_cev"] = gain
    d["held_feasible"] = int(bool(ref))
    d["passed"] = int(d["passed"] and gain is not None and gain > THRESHOLD)
    d["eligible"] = int(d["complete"] and ref is not None)
    return d


def stage_log(script, paths):
    for h, schedule in enumerate(script.reviews):
        previous = script.opening
        for q, src in schedule.items():
            err = compile_error(src)
            fields = None if err else changed(previous, src)
            yield dict(path=h, quarter=q, invalid=int(bool(err)), error=err,
                       changed=int(bool(fields)), fields=fields)
            previous = src
        r = paths[h]
        expected = {q for q in REVIEWS if q <= r.get("q", 20)}
        if not r["decisions"]:
            expected = set()
        require(set(schedule) == expected, "review history mismatch", h)
