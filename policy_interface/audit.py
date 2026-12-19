"""Offline replay of the first brace failures. Never fill in missing decisions."""

import csv
from collections import Counter, defaultdict
from pathlib import Path

from blind_oligopoly import trial as t
from .protocol import conduct, free_form


class MissingRevision(Exception):
    pass


def audit():
    cases, _ = t.verify()
    replies = defaultdict(dict)
    counts = Counter()
    for name, digest in t.read("answers.json").items():
        path = t.HERE / name
        t.require(t.sha(path) == digest, name)
        r = t.read(name)
        task, model, arm, *_ = path.stem.split("-")
        status = free_form(r["output"])[1]
        counts[model, status] += 1
        if arm == "S":
            replies[task, model][path.name] = r
    print("All submissions", counts)
    rows = []
    with (t.HERE / "policies/invalid.csv").open() as f:
        for row in csv.DictReader(f):
            task, model = row["task"], row["model"]
            saved = replies[task, model]
            first = free_form(saved[row["file"]]["output"])[1]
            t.require((first == "extra_brace") ==
                      (row["category"] == "extra closing brace only"), row["file"])
            if first != "extra_brace":
                continue
            # The original collection stopped a branch immediately on failure.
            # Match opening and revisions by their exact public prompts.
            by_prompt = defaultdict(list)
            for reply in saved.values():
                by_prompt[reply["prompt"]].append(reply["output"])

            def respond(messages):
                choices = by_prompt[t.digest(messages)]
                if not choices:
                    raise MissingRevision
                t.require(len(choices) == 1, "ambiguous prompt", task, model)
                return choices.pop()

            try:
                result = conduct(cases[task], t.PROFILE, t.TASKS[task]["shock"],
                                 respond, interface="free_form", sequential=True)
                status = "/".join(p["status"] for p in result["paths"])
            except MissingRevision:
                status = "MISSING_REVISION"
            rows.append(dict(task=task, model=model, first_file=row["file"],
                             quarter=row["quarter"], replay=status))
    print("First brace failures", Counter((r["model"], r["replay"]) for r in rows))
    with Path(__file__).with_name("brace_replay.csv").open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    audit()
