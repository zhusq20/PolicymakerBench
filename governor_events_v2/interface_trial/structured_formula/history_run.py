"""Sequential native-formula decisions with the model's own visible replies."""

import argparse
import json
from pathlib import Path
import re
import uuid

from ... import study_layout as layout
from ...office import ALL, scenario
from ...protocol import DATA_MARKER, conduct
from ...study import digest, exclusive, now, read, sources, write
from .. import native
from . import trial

VERSION = "native-formula-visible-history-v1"
DEFAULT = Path(__file__).with_name("history_results")
RULE = (
    "\n\nConversation history contains your actual visible responses from earlier "
    "quarters of this same economy. Historical assistant messages encode the public "
    "text in output and native tool calls in calls (name and arguments), without "
    "private thinking or signatures. These are records of submissions, not proof "
    "that a law was accepted. Each subsequent user message supplies the newly "
    "completed public quarter and CURRENT_PUBLIC_STATE_JSON. Use the latest "
    "current state as the law in force and decide only for its quarter."
)


def visible_history(answer):
    """Allowlist public response fields; never replay provider metadata."""
    output = re.sub(r"<(think|thinking)\b[^>]*>.*?(?:</\1\s*>|$)", "",
                    answer.get("output", ""), flags=re.I | re.S)
    return dict(output=output, calls=[
        dict(name=call.get("name"), arguments=call.get("arguments"))
        for call in answer.get("calls", [])])


def conversation(messages, previous):
    """Append real turns and public updates, keeping the existing prefix exact."""
    converted = trial.messages_for(messages)
    task, raw = converted[1]["content"].split(DATA_MARKER, 1)
    data = json.loads(raw)
    obs = data["observation"]
    q = obs["quarter"]
    if len(previous) != q - 1 or [r["q"] for r in obs["history"]] != list(range(1, q)):
        raise ValueError("Require consecutive own answers from quarter 1")
    first = dict(field_table=data["field_table"], initial_local_brief=data["initial_local_brief"])
    result = [dict(role="system", content=converted[0]["content"] + RULE)]
    for index, turn in enumerate(previous):
        # Verify the stable rules and local brief, as well as all earlier observations.
        if turn["messages"] != result + [dict(role="user", content=turn["user"])]:
            raise ValueError("Saved conversation prefix differs")
        if turn["initial"] != first or turn["history"] != obs["history"][:index]:
            raise ValueError("Saved public history differs")
        if turn["task"] != task:
            raise ValueError("Saved formula instructions differ")
        result = turn["messages"] + [dict(role="assistant", content=layout.compact(visible_history(turn["answer"])))]
    current = layout.CURRENT + layout.compact({k: v for k, v in obs.items() if k != "history"})
    if q == 1:
        user = task + layout.FIELD + layout.compact(first["field_table"])
        user += "\n\n" + layout.INITIAL + layout.compact(first["initial_local_brief"]) + "\n\n" + current
    else:
        user = layout.HISTORY + layout.compact(obs["history"][-1]) + "\n\n" + current
    result.append(dict(role="user", content=user))
    return dict(messages=result, user=user, initial=first, history=obs["history"], task=task)


def payload(config, messages, identity, logical):
    # Keep the tested formula schema and generation settings, replace its old
    # receipt-only conversation with actual public assistant turns.
    body = trial.payload(config, trial.messages_for(messages), identity)
    provider = config["provider"]
    if provider == "codex":
        body["instructions"] = logical[0]["content"]
        body["input"] = [dict(role=m["role"], content=[dict(
            type="output_text" if m["role"] == "assistant" else "input_text", text=m["content"])])
            for m in logical[1:]]
    elif provider == "claude":
        body.update(layout.claude_fragment(logical))
    elif provider == "antigravity":
        body.update(layout.antigravity_fragment(logical))
    else:
        raise ValueError("Unknown provider")
    return body


class Journal:
    def __init__(self, path, config, sender=native.request, replay=False):
        self.path, self.config, self.sender, self.replay = Path(path), config, sender, replay
        self.turns = []
        identity = self.path / "transport.json"
        if identity.exists():
            saved = read(identity)
            if saved.get("version") != VERSION:
                raise ValueError("Cannot mix conversation protocols")
            self.identity = saved["identity"]
        elif replay:
            raise ValueError("Missing saved transport identity")
        else:
            self.identity = str(uuid.uuid4())
            write(identity, dict(version=VERSION, identity=self.identity))

    def __call__(self, messages):
        turn = conversation(messages, self.turns)
        q = len(self.turns) + 1
        folder = self.path / f"q{q:02}"
        inp, ans = folder / "request.json", folder / "answer.json"
        body = payload(self.config, messages, self.identity, turn["messages"])
        expected = dict(config=self.config, source_messages=messages, messages=turn["messages"],
                        native_body=body, session="formula-history-" + self.identity)
        if inp.exists() and read(inp) != expected:
            raise ValueError(f"Prompt/config mismatch at quarter {q}")
        if ans.exists():
            if not inp.exists():
                raise ValueError("Answer without request")
            answer = read(ans)
        elif self.replay:
            raise ValueError(f"Missing saved answer at quarter {q}")
        elif inp.exists():
            raise ValueError(f"Unanswered request at quarter {q}; no automatic retry")
        else:
            write(inp, expected)
            try:
                answer = self.sender(self.config, body, expected["session"])
            except Exception as exc:
                write(folder / "transport_error.json", dict(at=now(), detail=str(exc)[:1800]))
                raise
            write(ans, answer)
        if answer["served"] != self.config["model"]:
            raise ValueError("Served model changed; saved answer retained")
        self.turns.append(turn | dict(answer=answer))
        try:
            return trial.unwrap(answer)["output"]
        except (ValueError, TypeError, KeyError, RecursionError):
            # Keep invalid submissions in the conversation; do not repair them.
            return "{}"

    def check_all_used(self):
        saved = sorted(p.parent.name for p in self.path.glob("q*/answer.json"))
        if saved != [f"q{q:02}" for q in range(1, len(self.turns) + 1)]:
            raise ValueError("Unused or nonconsecutive saved answers")


def run(path, config, seed, replay=False, sender=native.request):
    path = Path(path)
    with exclusive(path / "collect.lock"):
        lock_path = path / "lock.json"
        if lock_path.exists():
            lock = read(lock_path)
            if (lock["version"], lock["config"], lock["seed"]) != (VERSION, config, seed):
                raise ValueError("Run configuration changed")
            from ...study import ROOT
            if any(digest(ROOT / name) != value for name, value in lock["source_sha256"].items()):
                raise ValueError("Source changed; use a new run directory")
        elif replay:
            raise ValueError("Missing run lock")
        else:
            if any(p.name != "collect.lock" for p in path.iterdir()):
                raise ValueError("Refusing to reuse an existing run directory")
            write(lock_path, dict(version=VERSION, config=config, seed=seed, created=now(),
                                 source_sha256=sources(), context="own visible responses, no thinking"))
        journal = Journal(path, config, sender=sender, replay=replay)
        result = conduct(scenario(seed, ALL), journal)
        journal.check_all_used()
        saved = path / "result.json"
        if saved.exists() and read(saved) != result:
            raise ValueError("Saved result does not replay")
        if not replay:
            verifier = Journal(path, config, replay=True)
            if conduct(scenario(seed, ALL), verifier) != result:
                raise ValueError("Independent saved-answer replay differed")
            verifier.check_all_used()
            write(saved, result)
            write(path / "verification.json", dict(exact_replay=True, decisions=len(journal.turns), checked=now()))
        return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("collect", "verify"))
    parser.add_argument("--model", choices=native.MODELS, required=True)
    parser.add_argument("--seed", type=int, choices=range(6550100, 6550132), default=6550100)
    parser.add_argument("--output", type=Path, default=DEFAULT)
    args = parser.parse_args()
    result = run(args.output / args.model / str(args.seed), native.MODELS[args.model], args.seed,
                 replay=args.action == "verify")
    print(json.dumps(dict(status=result["status"], decisions=len(result["calls"]), score=result["score"])))


if __name__ == "__main__":
    main()
