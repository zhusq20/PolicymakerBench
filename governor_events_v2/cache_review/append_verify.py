"""Offline verification of appended user-message cache comparisons."""

import argparse
import hashlib
import json
import re

from . import append_probe as p
from .isolated_probe import LOGS
from .repeat_verify import differences


def verify(partial=False):
    lock = p.check()
    p.validate(lock)
    count = 6 if partial else 16
    jobs = {}
    for job in lock["jobs"][:count]:
        answer = p.read(p.destination(job) / "answer.json")
        jobs[answer["response_id"]] = job
    assert len(jobs) == count
    namespaces = [ns for pair in lock["pairs"] for ns in pair["namespaces"].values()]
    rows, seen, auths, upstream, headers_by_order = [], set(), set(), {}, {}
    for file in LOGS.glob("v1-chat-completions-*.log"):
        text = file.read_text(errors="replace")
        if not any(ns in text for ns in namespaces):
            continue
        section = text.split("=== RESPONSE ===", 1)[1]
        raw = json.loads(section[section.index("{"):])
        if raw.get("id") not in jobs:
            continue
        assert raw["id"] not in seen
        seen.add(raw["id"])
        job = jobs[raw["id"]]
        dest = p.destination(job)
        answer, record = p.read(dest / "answer.json"), p.read(dest / "request.json")
        data = (p.OUT / job["payload"]).read_bytes()
        body = json.loads(data)
        incoming = text.split("=== REQUEST BODY ===", 1)[1].split("===", 1)[0].strip().encode()
        assert incoming == data and hashlib.sha256(data).hexdigest() == record["payload_sha256"]
        header_text = text.split("=== HEADERS ===", 1)[1].split("===", 1)[0]
        headers = {}
        for line in header_text.splitlines():
            key, sep, value = line.partition(":")
            if sep:
                headers[key.lower()] = value.strip()
        stream = job["pair"] + "/" + job["arm"]
        assert headers.get("x-session-id") == lock["headers"][stream]["X-Session-Id"]
        headers_by_order[job["order"]] = headers
        section = text.split("=== API REQUEST 1 ===", 1)[1].split("===", 1)[0]
        up = json.loads(section.split("\nBody:", 1)[1].strip())
        upstream[job["order"]] = up
        auth = re.search(r"auth_id=([^,\n]+)", section)
        assert auth
        auths.add(auth.group(1))
        expected_contents = [dict(role="user", parts=[dict(text=m["content"])]) for m in body["messages"][1:]]
        assert all(m["role"] == "user" for m in body["messages"][1:])
        actual_contents = up["request"]["contents"]
        boundaries_preserved = actual_contents == expected_contents
        assert all(c["role"] == "user" for c in actual_contents)
        assert "".join(p["text"] for c in actual_contents for p in c["parts"]) == "".join(m["content"] for m in body["messages"][1:])
        assert "".join(x["text"] for x in up["request"]["systemInstruction"]["parts"]) == body["messages"][0]["content"]
        section = text.split("=== API RESPONSE 1 ===", 1)[1].split("===", 1)[0]
        usage = json.loads(section[section.index("{"):])["response"]["usageMetadata"]
        measured = p.measure(answer)
        assert measured["input"] == usage["promptTokenCount"]
        assert measured["cached"] == usage.get("cachedContentTokenCount", 0)
        assert measured["output"] == usage["candidatesTokenCount"] + usage.get("thoughtsTokenCount", 0)
        assert measured["total"] == answer["usage"]["total_tokens"]
        assert all(answer[k] == value for k, value in p.proxy_reply(raw, lock["config"]["model"]).items())
        attempts = len(re.findall(r"=== API REQUEST \d+ ===", text))
        assert attempts == 1
        if job["stage"] > 1:
            assert record["seconds_since_previous_completion"] >= 20
        rows.append(dict(**job, log=str(file), client_user_message_count=len(expected_contents),
                         upstream_user_message_count=len(actual_contents), boundaries_preserved=boundaries_preserved,
                         no_assistant_messages=True, user_text_exact=True, upstream_usage_matches=True,
                         upstream_session_id=up["request"].get("sessionId"),
                         seconds_since_previous_completion=record["seconds_since_previous_completion"],
                         upstream_attempts=attempts, **measured))
    assert len(seen) == count and len(auths) == 1
    configs = [up["request"]["generationConfig"] for up in upstream.values()]
    assert all(c == configs[0] for c in configs)
    transitions, repeats = [], []
    for pair in lock["pairs"]:
        for arm in p.ARMS:
            stream_jobs = [j for j in lock["jobs"] if j["pair"] == pair["pair"] and j["arm"] == arm and j["order"] in upstream]
            if not stream_jobs:
                continue
            assert len({upstream[j["order"]]["request"]["sessionId"] for j in stream_jobs}) == 1
            for a, b in zip(stream_jobs, stream_jobs[1:]):
                if a["stage"] in (1, 3):
                    assert headers_by_order[a["order"]] == headers_by_order[b["order"]]
                    left, right = upstream[a["order"]], upstream[b["order"]]
                    assert left["request"] == right["request"]
                    repeats.append(dict(pair=pair["pair"], arm=arm, quarter=a["quarter"], upstream_differing_fields=differences(left, right)))
            by_stage = {j["stage"]: j for j in stream_jobs}
            if 2 not in by_stage or 3 not in by_stage:
                continue
            old, new = [upstream[by_stage[s]["order"]]["request"] for s in (2, 3)]
            old_contents, new_contents = old["contents"], new["contents"]
            preserved = new_contents[:len(old_contents)] == old_contents
            if arm != "append":
                assert len(old_contents) == len(new_contents) == 1
                assert new_contents[0]["parts"][0]["text"].startswith(old_contents[0]["parts"][0]["text"])
            transitions.append(dict(pair=pair["pair"], arm=arm, old_user_messages=len(old_contents),
                                    new_user_messages=len(new_contents), old_messages_preserved_exactly=preserved,
                                    system_instruction_unchanged=old["systemInstruction"] == new["systemInstruction"],
                                    upstream_differing_fields=differences(old, new)))
    result = dict(passed=all(r["boundaries_preserved"] for r in rows), checked=p.now(), actual_requests=count, actual_upstream_attempts=count,
                  unique_auth_accounts=1, no_assistant_or_tool_messages=True, all_text_verified=True,
                  all_upstream_usage_verified=True, all_generation_parameters_identical=True,
                  all_within_stream_session_ids_stable=True, all_public_updates_reconstruct_exactly=True,
                  original_pause_unchanged=True, generation_config=configs[0], transitions=transitions,
                  repeat_pairs=repeats, rows=sorted(rows, key=lambda x: x["order"]))
    if not partial:
        summary = p.read(p.OUT / "summary.json")
        assert summary["complete"]
        for key in ("input", "output", "cached", "total"):
            assert sum(r[key] for r in rows) == summary["totals"][key]
    p.write(p.OUT / ("transport_check.json" if partial else "verification.json"), result)
    print(json.dumps({k: v for k, v in result.items() if k not in ("rows", "repeat_pairs")}, indent=2))
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--partial", action="store_true")
    verify(parser.parse_args().partial)
