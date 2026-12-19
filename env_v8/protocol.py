"""Replays on the v8 market. The brief is not written yet, the main evaluation will use an English one."""

from env_v3.law import InvalidLaw
from env_v6.law import Law

from .market import MAIN


def submission(source, world, paths, *, profile="legacy", revise=None, market=MAIN):
    if len(paths) != 2 or paths[0][:5] != paths[1][:5]:
        raise ValueError("paired futures required")
    try:
        law = Law(source)
    except InvalidLaw as exc:
        return [dict(status="INVALID", reason=str(exc), rows=[], decisions=[]) for _ in paths]
    return [market.replay(world, path, law, profile=profile, revise=revise) for path in paths]
