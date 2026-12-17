"""Paired Latin hypercube, deterministic, independent of submitted answers."""

import random

SEED = 2026121701
N = 24
RANGES = dict(
    software_cost=(0.55, 0.90),
    robot_cost=(0.60, 1.10),
    assist_gain=(0.18, 0.30),
    new_tasks=(0.18, 1.10),
    search_response=(0, 1),
    mobility=(0.55, 1),
    supplier_rent=(0, 0.80),
    invoice_share=(0.25, 1),
)
OWNERSHIP = dict(C=0.0, H=0.5, E=1.0)


def build(sim):
    rng = random.Random(SEED)
    cells = [{} for _ in range(N)]
    for field, (low, high) in RANGES.items():
        published = [getattr(w, field) for w in sim.WORLDS.values()]
        assert (low, high) == (min(published), max(published))
        vals = [round(low + (high - low) * (i + 0.5) / N, 9) for i in range(N)]
        rng.shuffle(vals)
        for row, value in zip(cells, vals, strict=True):
            row[field] = value
    batch = {
        f"{i:02d}{label}": sim.World(**row, pooled=p)
        for i, row in enumerate(cells, 1)
        for label, p in OWNERSHIP.items()
    }
    assert len(set(batch.values())) == 3 * N
    assert set(batch.values()).isdisjoint([*sim.WORLDS.values(), sim.CONTROL])
    return batch
