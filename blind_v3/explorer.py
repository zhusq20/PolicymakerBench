"""Build the Chinese offline explorer with embedded public answers and scores."""

import csv
import json
from .trial import HERE, TASKS, MODELS, read, old, check
from .evaluate import OUT


def records(folder, name):
    with (folder / (name + ".csv")).open() as f:
        return list(csv.DictReader(f))


def build():
    check()
    history = HERE / "history"
    for folder in (OUT, history):
        for k, h in read(folder / "manifest.json").items():
            if old.sha(folder / k) != h:
                raise ValueError(k)
    data = dict(
        summary=records(OUT, "summary") + records(history, "summary"),
        policies=records(OUT, "policies"),
        tasks=records(OUT, "tasks"),
        cases=TASKS,
        labor=records(HERE, "labor_summary"),
        raw={
            f"{b}-{m}": read(f"calls/{b}-{m}.json")["output"]
            for b in TASKS
            for m in MODELS
        },
    )
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace(
        "<", "\\u003c"
    )
    html = (HERE / "template.html").read_text().replace("/*__DATA__*/", payload)
    (HERE / "cases.html").write_text(html)


if __name__ == "__main__":
    build()
