"""Run the exact original engine, board and ablations with the six entrant names."""

import gzip
import json
import csv
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path
from blind_v2_2 import evaluate, study
from env_v2_2.experiment import save
from .registry import (
    HERE,
    ORIGINAL,
    ADDED,
    MODELS,
    OUT,
    base,
    read,
    sha,
    require,
    records,
    labels,
)


@contextmanager
def entrants():
    """Scoped injection of the entrant list and record loader only. No file changes."""
    old = evaluate.MODELS, study.records
    try:
        evaluate.MODELS = MODELS
        study.records = records
        yield
    finally:
        evaluate.MODELS, study.records = old


def table(name, folder=OUT):
    with (folder / (name + ".csv")).open() as f:
        return list(csv.DictReader(f))


def unchanged(folder):
    # Match status, ledger trace and every statistic for all old paths and baselines.
    def rawpaths(dest):
        with gzip.open(dest / "paths.jsonl.gz", "rt") as fp:
            for line in fp:
                row = json.loads(line)
                if row["name"].split(".")[0] not in ADDED:
                    yield row

    old = ORIGINAL / "results"
    n = 0
    for x, y in zip(rawpaths(old), rawpaths(folder), strict=True):
        require(x == y, (x["b"], x["name"], x["j"]))
        n += 1
    require(n == 1680, n)
    for key, t in read(old / "board.json").items():
        now = read(folder / "board.json")[key]
        for b, original in t["tasks"].items():
            require(
                all(
                    now["tasks"][b]["scores"][m] == u
                    for m, u in original["scores"].items()
                ),
                b,
            )
        for x in t["shared"]:
            require(x in now["shared"], x)
    for name in ("policies", "levels", "feedback", "summary", "contrasts"):
        orig = table(name, old)
        extended = [r for r in table(name, folder) if r["name"] not in ADDED]
        for a, b in zip(orig, extended, strict=True):
            if name == "policies":
                del a["rank"], b["rank"]
            require(a == b, (name, a.get("case"), a["name"]))
    return n


def manifest(folder):
    return {
        f.name: sha(f)
        for f in [
            *folder.iterdir(),
            HERE / "labels.json",
            HERE / "answers.json",
            HERE / "lock.json",
            Path(__file__),
        ]
        if f.name != "manifest.json"
    }


def main(action):
    code = labels()
    laws = {}
    tags = {}
    for b, m, h, source, note in records():
        laws[b, m] = source
        tags[b, m] = code[h[:12]], note
    require(len(laws) == 144, "incomplete field")
    with tempfile.TemporaryDirectory() as tmp, entrants():
        if action == "build":
            OUT.mkdir()
            dest = OUT
        elif action == "verify":
            require(
                manifest(OUT) == read(OUT / "manifest.json"), "existing results changed"
            )
            dest = Path(tmp)
        else:
            raise ValueError(action)
        paths = evaluate.run(base.read("inputs.json"), laws, dest)
        evaluate.analyze(paths, laws, tags, dest)
        print("verified original paths", unchanged(dest))
        if action == "build":
            save(dest / "manifest.json", manifest(dest))
        else:
            require(manifest(dest) == read(OUT / "manifest.json"), "replay drift")
        print(action, len(laws), sum(len(x) * 2 for x in paths.values()), "paths")


if __name__ == "__main__":
    main(sys.argv[1])
