"""The oligopoly market of v5.1. Each quarter also publishes the debt ratio."""

from dataclasses import dataclass
from statistics import fmean

from env_v3.engine import initial
from env_v3.law import SPEC, InvalidLaw, money
from env_v3.production import W
from env_v3.welfare import low_ids, weighted
from env_v3_1.score import PROFILES
from env_v5.engine import REVIEWS, quarter
from env_v5_1.granularity.model import finalize
from env_v5_1.oligopoly import market as base

from .law import DEBT, DEFAULTS, Law

configure = base.configure
TICKS = base.TICKS


def debt_limit(world):
    """Same expression as the feasibility test in the quarterly engine, in cents."""
    return SPEC["debt_quarters"] * money(world["scale"], W) * (len(world["old"]) + 2)


@dataclass(frozen=True)
class Market(base.Market):
    def replay(
        self,
        world,
        shocks,
        law,
        *,
        profile="legacy",
        revise=None,
        detail=False,
        logging=True,
        technology=True,
        path="sample",
    ):
        """One path. The loop follows env_v5.engine.replay line by line."""
        w = configure(world)
        if len(shocks) != w["horizon"]:
            raise ValueError("horizon must match shocks")
        if not isinstance(law, Law):
            raise ValueError("a compiled v6 law required")
        pref = PROFILES[profile]
        people, firms = initial(w)
        providers = self.initial(w)
        gov = {"debt": 0, "due": 0, "assets": w.get("assets", 0)}
        stats, demand, anchor = dict(DEFAULTS), 1, None
        rows, decisions = [], []
        bottom = low_ids(w)
        limit = debt_limit(w)
        active = law
        info = {"rows": rows, "law": law.digest, "profile": profile, "decisions": decisions}
        r = None
        for q, shock in enumerate(shocks, 1):
            try:
                if q in REVIEWS and revise is not None:
                    source = revise(self.public_update(rows, active, profile))
                    if not isinstance(source, str):
                        raise InvalidLaw("law string required")
                    active = Law(source)
                if q == 1 or (q in REVIEWS and revise is not None):
                    decisions.append(
                        {"q": q, "digest": active.digest, "source": active.source}
                    )
                row = quarter(
                    w,
                    shock,
                    active,
                    stats,
                    people,
                    firms,
                    providers,
                    gov,
                    demand,
                    q,
                    path,
                    technology=technology,
                    remaining=len(shocks) - q,
                    anchor=anchor,
                    logging=logging,
                    provider_model=self,
                )
            except InvalidLaw as exc:
                r = dict(status="INVALID", q=q, reason=str(exc), **info)
                break
            # The one addition. A law in quarter q+1 reads the ratio that decided feasibility in q.
            row["published"][DEBT] = (gov["debt"] + gov["due"]) / limit
            stats = row["published"]
            if q == SPEC["fork"]:
                anchor = row["published"]
            demand = row["demand"]
            rows.append(row)
            if detail:
                row.update(
                    residents=[p.copy() for p in people], firms=[f.copy() for f in firms]
                )
            if row["status"] != "FEASIBLE":
                r = dict(status=row["status"], q=q, **info)
                break
            row.update(pref.quarter(people, row["ai"]["algorithm"], bottom))
        if r is None:
            scores = weighted(rows, [pref.beta**t for t in range(len(rows))])
            r = dict(
                status="FEASIBLE",
                **scores,
                **info,
                employment=fmean(x["employment"] for x in rows),
                output=fmean(x["net_output"] for x in rows),
                debt=gov["debt"],
            )
        self.audit(w, r)
        return finalize(r, TICKS)


MAIN = Market()
