"""Rebuild and verify the blinded translation ledger before scoring."""

from hashlib import sha256
from io import StringIO
import csv, json, sys
from protocol import MODELS, HERE, prompt, followup, WORLDS
from pipeline import KEYS, origin, target, text, AGENT, EFFORT, first
from recheck import reread, question
from check_ambiguity import question_input
from enact import code

LEDGER = HERE / "audit/selection.csv"


def load(path):
    return json.loads(path.read_text())


def author(r, t, m):
    assert r["model"] == MODELS[m]
    if "served" in r:
        assert r["served"] == MODELS[m] and r["seed"] == 2026121700 + int(t[1:])
    else:
        hosted(r, "medium")


def hosted(r, effort):
    assert r["effort"] == effort and r["turns"] == r["final_messages"] == 1
    assert set(r["items"]) <= {"reasoning", "agentMessage", "userMessage"}


def kind(s):
    if s.startswith("ASK "):
        return "ASK"
    if s.startswith("FAIL "):
        return "FAIL"
    try:
        code(s)
    except (SyntaxError, ValueError, TypeError):
        return "SYNTAX"
    return "OK"


def build():
    assert len(KEYS) == 72 and len(WORLDS) == 18
    assert {origin(k) for k in KEYS} == set((HERE / "policies").glob("*.json"))
    for t in WORLDS:
        assert prompt(t) == load(HERE / "prompts" / f"{t}.json")
    notes = {}
    for f in sorted((HERE / "audit").glob("*.json")):
        for k, v in load(f).items():
            st = "query" if f.stem.startswith("ambiguity") else f.stem
            assert (k, st) not in notes
            notes[k, st] = v
    expected = set()
    out = StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(
        [
            "key",
            "first_type",
            "automatic",
            "automatic_type",
            "question_at",
            "reviewed",
            "reviewed_type",
            "record",
        ]
    )
    for k, (t, m) in KEYS.items():
        r = load(origin(k))
        author(r, t, m)
        assert r["task"] == t and text(origin(k))
        q = question(k)
        steps = ["first"]
        if (k, "query") in notes:
            assert not first(k).startswith("ASK ")
            steps.append("query")
        asked = steps[-1] if text(target(k, steps[-1])).startswith("ASK ") else ""
        assert bool(asked) == bool(q)
        if q:
            steps += ["reply", "second"]
        steps += [s for a, s in notes if k == a and s.startswith("review")]
        for stage in steps:
            path = target(k, stage)
            expected.add(path)
            obj = load(path)
            note = notes.get((k, stage))
            assert note == obj["note"]
            if stage == "reply":
                author(obj, t, m)
                req = followup(t, text(origin(k)), q)
            else:
                assert obj["model"] == AGENT
                hosted(obj, EFFORT)
                if stage == "query":
                    req = question_input(k, note)
                elif stage == "first":
                    from translate import translation

                    req = translation(text(origin(k)))
                else:
                    req = reread(k, note)
            assert (
                obj["prompt_sha256"]
                == sha256(json.dumps(req, ensure_ascii=False).encode()).hexdigest()
            ), (k, stage)
        auto = "second" if asked == "first" else "first"
        final = steps[-1]
        status = kind(text(target(k, final)))
        assert status in {"OK", "FAIL"}, (k, status)
        writer.writerow(
            [
                k,
                kind(first(k)),
                auto,
                kind(text(target(k, auto))),
                asked,
                final,
                status,
                " ".join(steps),
            ]
        )
    assert set(notes.keys()) <= {
        (p.stem.split("-")[0], p.stem.split("-")[1]) for p in expected
    }
    assert expected == set((HERE / "translated").glob("*.json")) | set(
        (HERE / "clarify").glob("*.json")
    )
    return out.getvalue()


def check():
    ledger = build()
    assert ledger == LEDGER.read_text()
    return {r["key"]: r for r in csv.DictReader(StringIO(ledger))}


if __name__ == "__main__":
    if "--create" in sys.argv:
        content = build()
        with LEDGER.open("x") as f:
            f.write(content)
    rows = check()
    from collections import Counter

    for field in (
        "first_type",
        "automatic_type",
        "question_at",
        "reviewed",
        "reviewed_type",
    ):
        print(field, Counter(r[field] for r in rows.values()))
