"""Offline verification of whole-text versus text-block proxy requests."""

import hashlib
import json
import re

from . import blocks_probe as p
from .isolated_probe import LOGS
from .repeat_verify import differences


def verify():
    lock = p.check()
    p.validate(lock)
    summary = p.read(p.OUT / "summary.json")
    assert summary["complete"]
    jobs = {}
    for job in lock["jobs"]:
        answer = p.read(p.destination(job) / "answer.json")
        jobs[answer["response_id"]] = job
    assert len(jobs) == 16
    namespaces = [ns for pair in lock["pairs"] for ns in pair["namespaces"].values()]
    rows, auths, upstream, headers_by_order = [], set(), {}, {}
    seen = set()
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
        answer = p.read(p.destination(job) / "answer.json")
        record = p.read(p.destination(job) / "request.json")
        data = (p.OUT / job["payload"]).read_bytes()
        body = json.loads(data)
        expected = p.flatten(body)["messages"]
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
        contents = up["request"]["contents"]
        assert len(contents) == 1 and contents[0]["role"] == "user"
        parts = contents[0]["parts"]
        assert all(list(part) == ["text"] for part in parts)
        assert "".join(part["text"] for part in parts) == expected[1]["content"]
        assert "".join(part["text"] for part in up["request"]["systemInstruction"]["parts"]) == expected[0]["content"]
        expected_parts = [dict(text=x["text"]) for x in body["messages"][1]["content"]] if job["arm"] == "blocks" else [dict(text=expected[1]["content"])]
        assert parts == expected_parts
        section = text.split("=== API RESPONSE 1 ===", 1)[1].split("===", 1)[0]
        usage = json.loads(section[section.index("{"):])["response"]["usageMetadata"]
        measured = p.measure(answer)
        assert measured["input"] == usage["promptTokenCount"]
        assert measured["cached"] == usage.get("cachedContentTokenCount", 0)
        assert measured["output"] == usage["candidatesTokenCount"] + usage.get("thoughtsTokenCount", 0)
        assert measured["total"] == answer["usage"]["total_tokens"]
        assert all(answer[key] == value for key, value in p.proxy_reply(raw, lock["config"]["model"]).items())
        attempts = len(re.findall(r"=== API REQUEST \d+ ===", text))
        assert attempts == 1
        if job["stage"] > 1:
            assert record["seconds_since_previous_completion"] >= 20
        rows.append(dict(**job, log=str(file), upstream_text_parts=len(parts),
                         upstream_session_id=up["request"].get("sessionId"),
                         exact_text_preserved=True, exact_blocks_preserved=True, upstream_usage_matches=True,
                         seconds_since_previous_completion=record["seconds_since_previous_completion"],
                         upstream_attempts=attempts, **measured))
    assert len(seen) == 16 and len(auths) == 1
    configs = [up["request"]["generationConfig"] for up in upstream.values()]
    assert all(config == configs[0] for config in configs)
    transitions, repeat_pairs = [], []
    for pair in lock["pairs"]:
        for arm in p.ARMS:
            stream_jobs = [j for j in lock["jobs"] if j["pair"] == pair["pair"] and j["arm"] == arm]
            assert len({upstream[j["order"]]["request"]["sessionId"] for j in stream_jobs}) == 1
            for a, b in ((stream_jobs[0], stream_jobs[1]), (stream_jobs[2], stream_jobs[3])):
                assert headers_by_order[a["order"]] == headers_by_order[b["order"]]
                left, right = upstream[a["order"]], upstream[b["order"]]
                assert left["request"] == right["request"]
                repeat_pairs.append(dict(pair=pair["pair"], arm=arm, quarter=a["quarter"],
                                         exact_client_headers=True, upstream_differing_fields=differences(left, right)))
            old, new = [upstream[j["order"]]["request"] for j in (stream_jobs[1], stream_jobs[2])]
            old_parts, new_parts = old["contents"][0]["parts"], new["contents"][0]["parts"]
            stable = 0
            for a, b in zip(old_parts, new_parts):
                if a != b:
                    break
                stable += 1
            if arm == "blocks":
                assert len(old_parts) == 22 and len(new_parts) == 23 and stable == 21
            else:
                assert len(old_parts) == len(new_parts) == 1 and stable == 0
            transitions.append(dict(pair=pair["pair"], arm=arm, old_parts=len(old_parts), new_parts=len(new_parts),
                                    unchanged_prefix_parts=stable,
                                    unchanged_prefix_characters=sum(len(part["text"]) for part in old_parts[:stable]),
                                    system_instruction_unchanged=old["systemInstruction"] == new["systemInstruction"],
                                    generation_config_unchanged=old["generationConfig"] == new["generationConfig"],
                                    upstream_differing_fields=differences(old, new)))
    for key in ("input", "output", "cached", "total"):
        assert sum(row[key] for row in rows) == summary["totals"][key]
    result = dict(checked=p.now(), actual_requests=16, actual_upstream_attempts=16, unique_auth_accounts=1,
                  all_text_and_blocks_verified=True, all_upstream_usage_verified=True,
                  all_generation_parameters_identical=True, all_within_stream_session_ids_stable=True,
                  all_repeat_payloads_and_headers_verified=True, original_pause_unchanged=True,
                  generation_config=configs[0], transitions=transitions, repeat_pairs=repeat_pairs,
                  rows=sorted(rows, key=lambda x: x["order"]))
    p.write(p.OUT / "verification.json", result)
    print(json.dumps({key: value for key, value in result.items() if key not in ("rows", "repeat_pairs")}, indent=2))
    return result


if __name__ == "__main__":
    verify()
