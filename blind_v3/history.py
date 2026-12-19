"""Supplementary counterfactual. Transfer the original c3 answers without rewriting."""

import sys
from env_v3.scenarios import generate
from env_v3.audit import require
from .trial import HERE, OWN, MODELS, PROFILES, old, verify
from .evaluate import CONTROLS, simulate, group_table, ranked, save, pipeline


def build(dest):
    verify()
    old.verify()
    require(old.answers() == old.read("answers.json"), "c3 answer drift")
    dest.mkdir(exist_ok=False)
    rows, paths, controls = [], [], {}
    for b, (kind, seed) in old.DRAW.items():
        sources = {m: old.decode(old.read(f"calls/{b}-{m}.json"))[0] for m in MODELS}
        for o, (f, a) in OWN.items():
            case = generate(kind, seed, pooled=f, ai_pooled=a)
            data = {}
            for name, src in (sources | CONTROLS).items():
                data[name], details = simulate(case, src, PROFILES)
                paths.extend(
                    dict(case=b, ownership=o, model=name, **x) for x in details
                )
            for p in PROFILES:
                controls[b, o, p] = {k: data[k][p] for k in CONTROLS}
                choices = {m: data[m][p] for m in MODELS}
                rows.extend(ranked("old", b, o, p, choices, controls[b, o, p]))
    board, pairwise, _ = group_table(rows, controls)
    for name, data in (
        ("tasks", rows),
        ("paths", paths),
        ("summary", board),
        ("pairwise", pairwise),
    ):
        save(dest, name, data)
    files = {p.name: old.sha(p) for p in sorted(dest.iterdir())}
    for name in (
        "../evaluate.py",
        "../history.py",
        "../sample.json",
        "../../blind_v2_2/answers.json",
    ):
        files[name] = old.sha((HERE / "history" / name).resolve())
    return files


if __name__ == "__main__":
    pipeline(sys.argv[1], HERE / "history", build)
