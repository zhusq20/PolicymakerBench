"""One term in office, advanced a quarter at a time.

governor.office.govern calls the government back once a quarter and returns only when the
term is over. A person at a screen, or an agent behind a network interface, needs the
opposite: submit a law, see one quarter, decide again. A path replays in about 0.1 s and is
deterministic, so each step replays the term from quarter 1 with the decisions made so far
and keeps the quarters already played. Nothing in the engine or the office loop is changed.

Only the development seeds can be played. The seeds reserved for the main evaluation
(6560100 on) must stay unused until it is sealed.
"""

import ast
import csv
import json
import math
from pathlib import Path
from threading import Lock

from env_v3.law import InvalidLaw
from env_v6.law import Law
from governor import adapt, office
from governor.adapt import BOUNDS, SCALE, SEEDS, ZERO, constant_law, piece_agent
from long_horizon.agents import fixed
from long_horizon.curve import cumulative
from long_horizon.office import CARETAKER
from policy_interface.parametric_market import _bind

HORIZON = office.HORIZON
RESULTS = Path(adapt.__file__).resolve().parent / "results"
STOP = adapt.STOP
# The v7 purchase-tax cap is installed by swapping a module global, so replays cannot overlap.
ENGINE = Lock()


class _Tap:
    """The v8 market, plus a handle on the list of quarter rows that govern appends to."""

    def __init__(self):
        self.rows = []

    def __getattr__(self, name):
        return getattr(office.MAIN, name)

    def public_update(self, rows, active, profile):
        self.rows = rows
        return office.MAIN.public_update(rows, active, profile)


def replay(case, agent, *, audit=False):
    """Record of every quarter, and what the government was shown about each of them."""
    tap, held = _Tap(), {}

    def seen(obs):
        held[obs["quarter"]] = obs["law"]
        return agent(obs)

    with ENGINE:
        record = _bind(office.govern, MAIN=tap)(case, seen, audit=audit)
    public = office.MAIN.public_update(tap.rows, Law(CARETAKER), "legacy")["history"]
    return record, public, held


def compose(coefficients, stop):
    """The law for one setting of the sliders. Same family as the references in governor.adapt."""
    x = {}
    for k, (lo, hi) in BOUNDS.items():
        v = float(coefficients.get(k, ZERO[k]))
        if not math.isfinite(v):
            raise ValueError(k)
        x[k] = min(hi, max(lo, v))
    if x == ZERO:
        # nothing is paid out, so the brake is idle and this is current law word for word
        return CARETAKER
    return constant_law(x, min(STOP[1], max(STOP[0], float(stop))))


def check(source):
    """None if the law compiles, otherwise the reason it would be rejected."""
    try:
        Law(source)
    except InvalidLaw as exc:
        return str(exc) or "invalid law"
    return None


def percent(weeks):
    """Discounted weeks of consumption gained over the term, as a consumption equivalent."""
    return 100 * math.expm1(weeks / SCALE)


class Session:
    def __init__(self, seed):
        if seed not in SEEDS:
            raise ValueError("only development seeds can be played")
        self.seed = seed
        self.case = office.scenario(seed)
        self.decisions = {}  # quarter -> law text submitted before that quarter
        self.invalid = set()  # quarters whose submission did not compile
        self.record, self.public, self.laws, self.events = [], [], [], []
        self.baseline = [r["utility"] for r in replay(self.case, fixed(CARETAKER))[0]]
        self.audited = False

    @property
    def quarter(self):
        """Quarters completed."""
        return len(self.record)

    @property
    def finished(self):
        return self.quarter == HORIZON

    @property
    def in_office(self):
        return not self.record or bool(self.record[-1]["in_office"])

    @property
    def law(self):
        return self.laws[-1] if self.laws else CARETAKER

    def step(self, source=None, quarters=1):
        """Run the next quarters. source is a law to enact before the first of them, or None.

        Returns what happened in each quarter: enacted, kept, rejected, struck or caretaker.
        """
        if self.finished:
            raise ValueError("the term is over")
        first = self.quarter + 1
        until = min(HORIZON, self.quarter + max(1, quarters))
        if source is not None and self.in_office and source != self.law:
            if first == 1 and check(source):
                # govern compiles the first law outside its rejection path
                self.invalid.add(first)
            else:
                self.decisions[first] = source
        # One replay covers every quarter asked for. The ledger audit runs when the term ends.
        record, public, held = replay(self.case, lambda obs: self.decisions.get(obs["quarter"]), audit=until == HORIZON)
        self.audited = until == HORIZON
        for q in range(first, until + 1):
            row, before = record[q - 1], self.record[-1] if self.record else None
            if not row["in_office"]:
                law = CARETAKER
            elif q + 1 in held:
                law = held[q + 1]
            else:
                law = self.decisions[q] if row["amended"] > before["amended"] else self.law
            submitted = self.decisions.get(q)
            if not row["in_office"]:
                event = "struck" if before is None or before["in_office"] else "caretaker"
            elif q in self.invalid or (submitted is not None and law != submitted):
                event = "rejected"
            else:
                event = "enacted" if submitted is not None else "kept"
            self.record.append(row)
            self.public.append(public[q - 1])
            self.laws.append(law)
            self.events.append(event)
        return self.events[first - 1 :]

    def curve(self):
        """Discounted weeks of consumption gained over current law after each quarter played."""
        return cumulative([r["utility"] for r in self.record], self.baseline)[: self.quarter]

    def state(self, score=True):
        """What the player may see. The arrival date and speed appear only when the term is over."""
        out = dict(
            seed=self.seed,
            quarter=self.quarter,
            horizon=HORIZON,
            finished=self.finished,
            in_office=self.in_office,
            law=self.law,
            history=self.public,
            events=self.events,
            status=[dict(in_office=r["in_office"], amended=r["amended"], rejected=r["rejected"] + len(self.invalid)) for r in self.record],
        )
        if score or self.finished:
            out["curve"] = self.curve()
        if self.finished:
            out["final"] = self.final()
        return out

    def final(self):
        weeks = self.curve()[-1]
        return dict(
            weeks=weeks,
            percent=percent(weeks),
            arrival=self.case["arrival"],
            speed=self.case["speed"],
            regimes=self.case["regimes"],
            amended=self.record[-1]["amended"],
            rejected=self.record[-1]["rejected"] + len(self.invalid),
            out_of_office=next((r["q"] for r in self.record if not r["in_office"]), None),
            audited=self.audited,
            references=references(self.seed),
        )

    def log(self):
        """Everything needed to replay and score this term again."""
        return dict(
            seed=self.seed,
            decisions={str(q): s for q, s in sorted(self.decisions.items())},
            invalid=sorted(self.invalid),
            events=self.events,
            curve=self.curve(),
            final={k: v for k, v in self.final().items() if k != "references"} if self.finished else None,
        )


def _table(name):
    with (RESULTS / name).open(newline="") as f:
        return list(csv.DictReader(f))


_REFERENCES = {}


def references(seed):
    """Curves of the scripted references on this path, replayed here from governor/results.

    universal_fixed and universal_contingent were searched on the other half of the
    development seeds. hindsight was searched on this path with the arrival date known.
    """
    if seed in _REFERENCES:
        return _REFERENCES[seed]
    case = office.scenario(seed)
    baseline = [r["utility"] for r in replay(case, fixed(CARETAKER))[0]]
    fold = str(SEEDS.index(seed) % 2)
    joint = {r["law"]: r["source"] for r in _table("joint_laws.csv") if r["fold"] == fold}
    agents = dict(universal_fixed=fixed(joint["joint_constant"]), universal_contingent=fixed(joint["joint_contingent"]))
    path = next(r for r in _table("hindsight.csv") if int(r["seed"]) == seed)
    if float(path["path_contingent"]) > float(path["piecewise"]):
        agents["hindsight"] = fixed(path["source"])
    else:
        found = ast.literal_eval(next(r for r in _table("adapt.csv") if int(r["seed"]) == seed)["piecewise_coefficients"])
        agents["hindsight"] = piece_agent(found, found["stop"], case["arrival"])
    out = {}
    for name, agent in agents.items():
        record = replay(case, agent)[0]
        curve = cumulative([r["utility"] for r in record], baseline)
        out[name] = dict(curve=curve, weeks=curve[-1], percent=percent(curve[-1]), in_office=record[-1]["in_office"])
    _REFERENCES[seed] = out
    return out


def family():
    """The sliders: key, bounds and the value that reproduces current law."""
    return dict(
        coefficients=[dict(key=k, low=lo, high=hi, start=ZERO[k]) for k, (lo, hi) in BOUNDS.items()],
        stop=dict(low=STOP[0], high=STOP[1], start=0.5),
        current=json.loads(CARETAKER),
    )
