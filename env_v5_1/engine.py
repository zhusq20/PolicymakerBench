"""Use v5 clearing and settlement with a per-run supplier decision module."""

from env_v5 import engine as base

from . import capital
from .scenarios import configure


def replay(world, shocks, law, **options):
    return base.replay(configure(world), shocks, law, provider_model=capital, **options)


def submission(source, world, paths, **options):
    return base.submission(
        source, configure(world), paths, provider_model=capital, **options
    )
