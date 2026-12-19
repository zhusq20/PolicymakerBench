"""Read-only adapter to the frozen round. No API credentials, history, or tools."""

import hashlib
import json
import re
from pathlib import Path

from blind_v2_2 import trial as base
from env_v2_2.experiment import encode, digest

HERE = Path(__file__).resolve().parent
ORIGINAL = base.HERE
ADDED = {"Qwen": "Qwen3.5-4B", "Gemma": "gemma-4-E4B-it"}
MODELS = base.MODELS | ADDED
DRAW = base.DRAW
OUT = HERE / "results"
WEIGHTS = {
    "Qwen": (
        "e87f176479d0855a907a41277aca2f8ee7a09523",
        "00fe7986ff5f6b463e62455821146049db6f9313603938a70800d1fb69ef11a4",
    ),
    "Gemma": (
        "bfc15c382204943c3a8fff0c750b94ae2364d7a3",
        "85a896a047553e842f25297ee5b031d64ff30147d9c4af17b1e4b394cd1fab87",
    ),
}
ARCHIVE = "b8fc9481304339d3cc5f65765c15a586ac23685a889e7f1c0d72a2e3218240b4"


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def read(file):
    return json.loads((HERE / file).read_text())


def new(file, data):
    with (HERE / file).open("x") as f:
        f.write(encode(data) + "\n")


def sha(p):
    with p.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def original():
    base.verify()
    require(
        base.answers() == base.read("answers.json")
        and base.notes() == base.read("notes.json"),
        "original submissions changed",
    )
    for name, h in base.read("results/manifest.json").items():
        p = ORIGINAL / "results" / name
        require(sha(p if p.exists() else ORIGINAL / name) == h, name)
    return {
        str(f.relative_to(ORIGINAL)): sha(f)
        for f in sorted(ORIGINAL.rglob("*"))
        if f.is_file()
        and "__pycache__" not in f.parts
        and not f.name.startswith(".")
        and f.suffix != ".zip"
    }


def request(b, m):
    return dict(
        model=ADDED[m],
        messages=base.read("prompts.json")[b],
        reasoning_effort="medium",
        stream=False,
    )


def body_hash(b, m):
    return digest(encode(request(b, m)).encode())


def inventory():
    return dict(
        old=original(),
        model=MODELS,
        weights=WEIGHTS,
        engine_archive=ARCHIVE,
        requests={b + "-" + m: body_hash(b, m) for b in DRAW for m in ADDED},
        code={
            k: sha(HERE / k) for k in ["registry.py", "collect.py", "EXTENSION_zh.md"]
        },
    )


def check():
    require(encode(inventory()) == encode(read("lock.json")), "extension seal mismatch")


def raw(b, m):
    return (HERE if m in ADDED else ORIGINAL) / "calls" / f"{b}-{m}.json"


def additions():
    for b in DRAW:
        for m in ADDED:
            file = raw(b, m)
            r = read(file)
            p = request(b, m)
            require(
                r["request"] == body_hash(b, m)
                and r["model"] == ADDED[m]
                and r["prompt"] == digest(encode(p["messages"]).encode()),
                file,
            )
            require(
                r["weight_sha256"] == WEIGHTS[m][1]
                and r["turns"] == 1
                and r["finish"] in ("stop", "length")
                and isinstance(r["output"], str),
                file,
            )
            yield b, m, sha(file), *base.decode(r)


def answers():
    return {b + "-" + m: h for b, m, h, _, _ in additions()}


def notes():
    # Only a literal explanation can be read from malformed JSON. Never repair a law.
    rows = {}
    for b, m, h, src, n in additions():
        note = n if isinstance(n, str) else ""
        if not note:
            raw_text = read(raw(b, m))["output"]
            matches = re.findall(r'"note"\s*:\s*("(?:[^"\\]|\\.)*")', raw_text)
            if len(matches) == 1:
                try:
                    note = json.loads(matches[0])
                except ValueError:
                    pass
        rows[h[:12]] = note
    return rows


def records():
    yield from base.records()
    yield from additions()


def response_check():
    check()
    require(
        answers() == read("answers.json")
        and notes() == read("notes.json")
        and len(notes()) == 48,
        "answer drift",
    )


def labels():
    response_check()
    tags = read("labels.json")
    require(tags.keys() == notes().keys(), "not all notes annotated")
    require(
        all("".join(k for k in "EJDT" if k in t) == t for t in tags.values()),
        "invalid code",
    )
    require(
        len(tags.keys() & base.read("labels.json").keys()) == 0,
        "anonymous id collision",
    )
    return base.read("labels.json") | tags
